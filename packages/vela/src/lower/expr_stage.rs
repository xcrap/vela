// Bridge to bootstrap/exprtypes.vel. Vela reads the flat tree itself. The host
// describes the names in scope as words and keeps the text of diagnostics.
use super::*;

#[path = "expr_catalog.rs"]
mod catalog;
pub(super) use catalog::Catalog;

// What Vela found in one expression.
pub(super) enum Outcome {
    Type(Ty),
    Constant(Ty, u64),
    Failed(Error),
    // Vela does not read this node. Everything evaluated before it is valid.
    Open(Id),
}

// The words of ExprType, in order. A zero type means the walk stopped.
#[repr(C)]
#[derive(Default)]
struct Verdict {
    ty: u64,
    fixed: u64,
    bits: u64,
    code: u64,
    pos: u64,
    left: u64,
    right: u64,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_expression_type")]
    fn vela_expression_type(
        tree: *const u64,
        tree_len: usize,
        source: *const u8,
        source_len: usize,
        names: *const u8,
        names_len: usize,
        scope: *const u64,
        scope_len: usize,
        fields: *const u64,
        fields_len: usize,
        labels: *const u8,
        labels_len: usize,
        calls: *const u64,
        calls_len: usize,
        side: *const u8,
        side_len: usize,
        id: u64,
        want: u64,
        propagates: u64,
        out: *mut Verdict,
        out_len: usize,
    );
}

const RESULT: u64 = 1 << 8;
const CONSTANT: u64 = 1 << 9;
const ENTRY: usize = 5;

// The words of a Scope, laid out as exprLookup in bootstrap/exprtypes.vel
// reads them. A hash table comes first, then one entry per live name in order
// of declaration. Reading a name costs the same however many are alive.
#[derive(Default)]
pub(super) struct Names {
    text: String,
    prefix_len: u64,
    scope: Vec<u64>,
    pub(super) catalog: std::rc::Rc<Catalog>,
}

// Keep in step with exprLookup. The result has 32 bits.
fn hash(name: &str) -> u64 {
    let hash = name.bytes().fold(name.len() as u64, |hash, byte| {
        (hash ^ u64::from(byte)).wrapping_mul(0x100_0000_01b3)
    });
    (hash ^ hash >> 32) & u64::from(u32::MAX)
}

// The low byte identifies the storage for ownership and statement checks.
// The expression type alone cannot distinguish a byte from a word store.
pub(super) fn access(binding: &Binding) -> (u64, u64) {
    use Binding::*;
    let (kind, writable) = match *binding {
        Buffer(.., w) => (b'B', w),
        Vector(Ty::StringVector, _, w) => (b'S', w),
        Vector(.., w) => (b'V', w),
        Rows(.., w) => (b'R', w),
        Dict(_, w) => (b'D', w),
        WordMap(_, w) => (b'H', w),
        Socket(_, w) => (b'N', w),
        Reactor(_, w) => (b'A', w),
        Scalar(Ty::Str | Ty::Blob, _, w) => (b'T', w),
        Scalar(_, _, w) => (b'X', w),
        Element(.., w) => (b'E', w),
        Moved | Loaned | Unknown => (b'?', false),
    };
    (kind.into(), writable.into())
}

// Fifth scope word: storage, write access, byte width and declaring block.
// A temporary loop loan never changes a name's declaration depth.
pub(super) fn place(binding: &Binding, depth: usize) -> u64 {
    let (kind, writable) = access(binding);
    let byte = matches!(
        binding,
        Binding::Buffer(Ty::Bytes, ..)
            | Binding::Vector(Ty::ByteVector, ..)
            | Binding::Rows(Ty::ByteVectors, ..)
            | Binding::Element(Ty::Bytes, ..)
    );
    kind | writable << 8 | u64::from(byte) << 9 | (depth as u64) << 32
}

impl Names {
    // The module prefix precedes every name, so it survives scope truncation.
    // A handler pairs this byte count with its signature table index.
    pub(super) fn handler_prefix(&mut self, prefix: &str) {
        debug_assert!(self.text.is_empty());
        self.text.push_str(prefix);
        self.prefix_len = prefix.len() as u64;
    }

    pub(super) fn words(&self) -> (&[u8], &[u64]) {
        (self.text.as_bytes(), &self.scope)
    }

    pub(super) fn bind(&mut self, name: &str, binding: &Binding, depth: usize) {
        let [kind, length] = self.describe(binding);
        if self.len() == self.buckets() {
            self.grow();
        }
        let reference = Tree::span(self.text.len(), name.len());
        self.text.push_str(name);
        self.scope.extend([reference, kind, length, hash(name) << 32, place(binding, depth)]);
        self.link(self.scope.len() - ENTRY);
    }

    // A move, a loan or its end changes a name without declaring it again.
    pub(super) fn rebind(&mut self, name: &str, binding: &Binding) {
        let bound = self.describe(binding);
        let at = self.find(name).expect("name in scope");
        self.scope[at + 1..at + 3].copy_from_slice(&bound);
        let depth = (self.scope[at + 4] >> 32) as usize;
        self.scope[at + 4] = place(binding, depth);
    }

    pub(super) fn len(&self) -> usize {
        self.scope.len().saturating_sub(1 + self.buckets()) / ENTRY
    }

    // Drop the names declared after the first count.
    pub(super) fn truncate(&mut self, count: usize) {
        while self.len() > count {
            // The newest entry is still the head of its bucket.
            let at = self.scope.len() - ENTRY;
            let link = self.scope[at + 3];
            let bucket = self.bucket(link >> 32);
            self.scope[bucket] = link & u64::from(u32::MAX);
            self.text.truncate(self.scope[at] as u32 as usize);
            self.scope.truncate(at);
        }
    }

    // The latest names, newest first.
    pub(super) fn newest(&self, count: usize) -> impl Iterator<Item = &str> {
        (self.len() - count..self.len()).rev().map(|index| {
            let reference = self.scope[self.entry(index)];
            let start = reference as u32 as usize;
            &self.text[start..start + (reference >> 32) as usize]
        })
    }

    // Error recovery takes back the latest change to a name.
    pub(super) fn restore(&mut self, name: &str, slot: Option<&(usize, Binding)>) {
        match slot {
            Some((_, binding)) if self.find(name).is_some() => self.rebind(name, binding),
            Some((level, binding)) => self.bind(name, binding, *level),
            None => {
                debug_assert_eq!(self.newest(1).next(), Some(name));
                self.truncate(self.len() - 1);
            }
        }
    }

    fn buckets(&self) -> usize {
        self.scope.first().map_or(0, |&size| size as usize)
    }

    fn bucket(&self, hash: u64) -> usize {
        1 + (hash as usize & (self.buckets() - 1))
    }

    fn entry(&self, index: usize) -> usize {
        1 + self.buckets() + index * ENTRY
    }

    // Put an entry that knows its hash at the head of its bucket.
    fn link(&mut self, at: usize) {
        let hash = self.scope[at + 3] >> 32;
        let bucket = self.bucket(hash);
        self.scope[at + 3] = hash << 32 | self.scope[bucket];
        self.scope[bucket] = at as u64;
    }

    // Double the table and link every entry again, oldest first. The new
    // buffer holds as many entries as there are buckets.
    #[cold]
    fn grow(&mut self) {
        let size = (self.buckets() * 2).max(16);
        let mut scope = Vec::with_capacity(1 + size + size * ENTRY);
        scope.push(size as u64);
        scope.resize(1 + size, 0);
        scope.extend_from_slice(self.scope.get(self.entry(0)..).unwrap_or_default());
        self.scope = scope;
        (0..self.len()).for_each(|index| self.link(self.entry(index)));
    }

    fn find(&self, name: &str) -> Option<usize> {
        let hash = hash(name);
        let follow = |link: u64| Some(link as u32 as usize).filter(|&at| at != 0);
        let newest = follow(*self.scope.get(self.bucket(hash))?);
        std::iter::successors(newest, |&at| follow(self.scope[at + 3])).find(|&at| {
            let start = self.scope[at] as u32 as usize;
            let len = (self.scope[at] >> 32) as usize;
            self.scope[at + 3] >> 32 == hash && &self.text[start..start + len] == name
        })
    }

    fn describe(&mut self, binding: &Binding) -> [u64; 2] {
        let (kind, length) = match binding {
            Binding::Scalar(ty @ (Ty::Callback(..) | Ty::Scoped(..)), ..) => {
                (b'C'.into(), self.prefix_len << 32 | self.catalog.handler(ty))
            }
            Binding::Scalar(ty, ..) => (self.word(ty), 0),
            // Reading an element loads a byte or a word.
            Binding::Element(Ty::Floats, ..) => (b'f'.into(), 0),
            Binding::Element(..) => (b'u'.into(), 0),
            // A local array has a constant length, which can be a zero divisor.
            Binding::Buffer(Ty::Floats, ..) => (b'g'.into(), 0),
            Binding::Buffer(_, _, Imm(n), _) => (u64::from(b'a') | CONSTANT, *n),
            Binding::Dict(..) => (b'd'.into(), 0),
            Binding::Vector(Ty::StringVector, ..) => (b't'.into(), 0),
            Binding::Rows(..) => (b'r'.into(), 0),
            Binding::Buffer(..) | Binding::WordMap(..) | Binding::Vector(..) => (b'a'.into(), 0),
            Binding::Socket(..) | Binding::Reactor(..) => (b'S'.into(), 0),
            Binding::Moved => (b'm'.into(), 0),
            Binding::Loaned => (b'l'.into(), 0),
            Binding::Unknown => (0, 0),
        };
        [kind, length]
    }

    pub(super) fn word(&self, ty: &Ty) -> u64 {
        self.catalog.word(ty)
    }
}

// Without a wanted type this follows Ctx::expr, otherwise Ctx::value.
// propagates tells whether the function around the expression is main or
// returns a Result, which is where ? may leave.
pub(super) fn check(
    e: Expr,
    want: Option<&Ty>,
    propagates: bool,
    names: &Names,
) -> Outcome {
    let want = match want {
        Some(ty) => match names.word(ty) {
            0 => return Outcome::Open(e.id),
            word => word,
        },
        None => 0,
    };
    let catalog = &names.catalog;
    let out = inspect(e, want, propagates, names);
    match out {
        Verdict { ty: 0, code: 0, left, .. } => Outcome::Open(left as Id),
        Verdict { ty: 0, .. } => Outcome::Failed(diagnose(e.tree, &out, catalog)),
        Verdict { ty, fixed: 0, .. } => Outcome::Type(catalog.ty(ty)),
        Verdict { ty, bits, .. } => Outcome::Constant(catalog.ty(ty), bits),
    }
}

// A call in statement position does not go through the expression walk.
// Keep the original lookup path available for unresolved recovery bindings.
pub(super) fn output(e: Expr, ty: &Ty, names: &Names) -> Result<bool, Error> {
    let want = names.catalog.builtin_param(ty);
    let out = inspect(e, want, false, names);
    if out.code != 0 {
        return Err(diagnose(e.tree, &out, &names.catalog));
    }
    Ok(out.ty == want)
}

fn inspect(e: Expr, want: u64, propagates: bool, names: &Names) -> Verdict {
    let catalog = &names.catalog;
    let fields = catalog.fields.as_flattened();
    let mut out = Verdict::default();
    // SAFETY: Vela reads the eight live slices and writes the seven words of
    // out during this call only.
    unsafe {
        vela_expression_type(
            e.tree.words.as_ptr(),
            e.tree.words.len(),
            e.tree.source.as_ptr(),
            e.tree.source.len(),
            names.text.as_ptr(),
            names.text.len(),
            names.scope.as_ptr(),
            names.scope.len(),
            fields.as_ptr(),
            fields.len(),
            catalog.labels.as_ptr(),
            catalog.labels.len(),
            catalog.calls.as_ptr(),
            catalog.calls.len(),
            e.tree.text.as_ptr(),
            e.tree.text.len(),
            e.id.into(),
            want,
            propagates.into(),
            &mut out,
            7,
        );
    }
    out
}

#[cold]
fn diagnose(tree: &Tree, out: &Verdict, catalog: &Catalog) -> Error {
    let name = || match tree.expr(out.left as Id).node() {
        E::Var(name) | E::Len(name) | E::Index(name, _) | E::Field(name, _) => name,
        _ => unreachable!("invalid Vela name diagnostic"),
    };
    let (code, message) = match u8::try_from(out.code).expect("invalid Vela type diagnostic") {
        b'n' => ("unknown_name", format!("undefined name '{}'", name())),
        b'm' => (
            "use_after_move",
            format!("ownership of '{}' was already transferred", name()),
        ),
        b'l' => (
            "borrow_conflict",
            format!("'{}' is exclusively borrowed by this loop", name()),
        ),
        b'a' => ("not_buffer", format!("'{}' must be a u8[]", name())),
        b'D' => {
            let E::Call(name, args) = tree.expr(out.left as Id).node() else { unreachable!() };
            ("arity", format!("'{name}' expects {} arguments, got {}", out.right, args.len()))
        }
        b'J' => {
            let E::Call(name, _) = tree.expr(out.left as Id).node() else { unreachable!() };
            ("arity", format!("'{name}' needs {} fields", out.right))
        }
        b'j' => ("borrow_mode", "struct fields take values".into()),
        b'E' => {
            let E::Call(name, _) = tree.expr(out.left as Id).node() else { unreachable!() };
            ("arity", format!("{name} takes one number"))
        }
        b'e' => ("invalid_constant", "number is not a case of this enum".into()),
        b'S' => ("arity", "success takes one value".into()),
        b's' => (
            "result_type",
            "a Result can carry text, a Blob, a number, a bool, an enum or a struct".into(),
        ),
        b'B' => {
            let E::Call(name, _) = tree.expr(out.left as Id).node() else { unreachable!() };
            ("arity", format!("{name} expects {} arguments", out.right))
        }
        b'b' => ("borrow_mode", "pass this argument by value".into()),
        b'U' => match out.right as u8 {
            b'd' => ("borrow_mode", "use mut for the dictionary".into()),
            b'w' => ("borrow_mode", "use mut for the output buffer".into()),
            b'N' => ("buffer_argument", "expected a named dictionary".into()),
            b'n' => ("buffer_argument", "expected a named buffer".into()),
            b'D' => ("type_mismatch", "expected a dictionary".into()),
            b'W' => ("type_mismatch", "expected u64[]".into()),
            b'b' => ("type_mismatch", "expected u64[], found u8[]".into()),
            b'f' => ("type_mismatch", "expected u64[], found f64[]".into()),
            b'R' => ("read_only", "dictionary mutation requires mut".into()),
            b'r' => ("read_only", format!("'{}' is read-only here, a write requires mut", name())),
            _ => unreachable!("invalid native output diagnostic"),
        },
        b'z' => match out.right as u8 {
            b'N' => {
                let E::Call(name, _) = tree.expr(out.left as Id).node() else { unreachable!() };
                ("buffer_argument", format!("{name} needs a named vector"))
            }
            b'M' => ("borrow_mode", format!("add mut before '{}' for pop", name())),
            b'J' => ("arity", "use joinText(strings, separator)".into()),
            b'S' => ("type_mismatch", "joinText expects a stringVector".into()),
            b'V' => ("type_mismatch", "pop expects a vector".into()),
            b'R' => ("read_only", "vector mutation requires mut".into()),
            b'P' => ("arity", "use pop(mut items)".into()),
            _ => unreachable!("invalid vector diagnostic"),
        },
        b'd' | b'k' => {
            let E::Call(name, _) = tree.expr(out.left as Id).node() else { unreachable!() };
            if out.code == u64::from(b'd') {
                ("arity", format!("use {name}(dictionary, keyOrIndex)"))
            } else if out.right == u64::from(b's') {
                ("type_mismatch", format!("{name} expects a string dictionary"))
            } else {
                ("type_mismatch", format!("{name} expects a dictionary"))
            }
        }
        b'Q' => ("arity", "expected a database path, SQL and up to four text bindings".into()),
        b'q' => ("borrow_mode", "pass text parameters by value".into()),
        b'T' => ("arity", "text takes a number".into()),
        b'p' => ("type_mismatch", format!("text requires a number, found {}", catalog.ty(out.left))),
        b'h' => ("arity", "contains takes two strings".into()),
        b'M' => {
            let param = catalog.label(out.left);
            ("borrow_mode", format!("remove mut for parameter '{param}'"))
        }
        b'V' => ("void_value", "a void function has no value".into()),
        b'P' => {
            let E::Call(name, _) = tree.expr(out.left as Id).node() else { unreachable!() };
            let message = match name {
                "i64" | "u64" | "f64" => format!("{name} requires one numeric value"),
                _ => format!("{name} expects one argument"),
            };
            ("arity", message)
        }
        b'K' => (
            "type_mismatch",
            format!("Cannot convert {} to {}", catalog.ty(out.left), catalog.ty(out.right)),
        ),
        b'N' => ("not_struct", format!("'{}' is not a struct", name())),
        b'R' => ("unknown_field", "a Result has ok, value and error fields".into()),
        b'G' | b'H' => {
            let E::Field(base, field) = tree.expr(out.left as Id).node() else { unreachable!() };
            if out.code == u64::from(b'H') {
                ("nested_field", format!("assign '{base}' to a local before using its '{field}'"))
            } else {
                let (_, inner) = base.split_once('.').unwrap();
                ("unknown_field", format!("'{}' has no field '{inner}'", catalog.ty(out.right)))
            }
        }
        b'F' => {
            let E::Field(_, field) = tree.expr(out.left as Id).node() else { unreachable!() };
            ("unknown_field", format!("'{}' has no field '{field}'", catalog.ty(out.right)))
        }
        b'W' => ("buffer_copy", "pass the row to a vector parameter or use swapRow".into()),
        b'I' => ("invalid_constant", "byte index out of bounds".into()),
        b'A' => ("array_context", "assign the buffer to a local name first".into()),
        b'L' => ("closure_context", "pass the closure directly to a scoped fn parameter".into()),
        b'C' => (
            "callback_value",
            "call the handler or forward it as a callback argument".into(),
        ),
        b'c' => (
            "buffer_copy",
            "buffers cannot be copied, pass a loan or move an owner".into(),
        ),
        b't' => (
            "type_mismatch",
            format!("expected {}, found {}", catalog.ty(out.left), catalog.ty(out.right)),
        ),
        b'r' => (
            "type_mismatch",
            format!("expected Result, found {}", catalog.ty(out.right)),
        ),
        b'o' => {
            let op = Operator((out.left as u16).to_le_bytes());
            let ty = catalog.ty(out.right);
            ("type_mismatch", format!("Cannot apply '{}' to {ty}", op.as_str()))
        }
        b'-' => (
            "unsigned_negation",
            "Convert with i64(x) before negating a u64, or use 0 - x to wrap".into(),
        ),
        b'>' => ("integer_overflow", "Literal exceeds the i64 maximum".into()),
        b'<' => ("integer_overflow", "Literal is below the i64 minimum".into()),
        b'f' => ("operator", "f64 supports +, -, *, / and comparisons".into()),
        b'0' => ("invalid_constant", "division by zero".into()),
        b'?' => (
            "propagation",
            "use ? in main or a function returning Result".into(),
        ),
        _ => unreachable!("invalid Vela type diagnostic"),
    };
    Error { pos: out.pos as Pos, code, message }
}
