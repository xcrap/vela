// Bridge to bootstrap/exprtypes.vel. Vela reads the flat tree itself. The host
// describes the names in scope as words and keeps the text of diagnostics.
use super::*;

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
        id: u64,
        want: u64,
        propagates: u64,
        out: *mut Verdict,
        out_len: usize,
    );
}

const RESULT: u64 = 1 << 8;
const CONSTANT: u64 = 1 << 9;
const ENTRY: usize = 4;

// The words of a Scope, laid out as exprLookup in bootstrap/exprtypes.vel
// reads them. A hash table comes first, then one entry per live name in order
// of declaration. Reading a name costs the same however many are alive.
#[derive(Default)]
pub(super) struct Names {
    text: String,
    scope: Vec<u64>,
    // Structs and enums, and the type word of each.
    declared: Vec<Ty>,
    numbered: HashMap<String, u64>,
    // At most eight (name span, type) pairs per declaration. Field names
    // outlive the local name that first introduced their type.
    fields: Vec<[u64; 16]>,
    labels: String,
}

// Keep in step with exprLookup. The result has 32 bits.
fn hash(name: &str) -> u64 {
    let hash = name.bytes().fold(name.len() as u64, |hash, byte| {
        (hash ^ u64::from(byte)).wrapping_mul(0x100_0000_01b3)
    });
    (hash ^ hash >> 32) & u64::from(u32::MAX)
}

impl Names {
    pub(super) fn bind(&mut self, name: &str, binding: &Binding) {
        let [kind, length] = self.describe(binding);
        if self.len() == self.buckets() {
            self.grow();
        }
        let reference = Tree::span(self.text.len(), name.len());
        self.text.push_str(name);
        self.scope.extend([reference, kind, length, hash(name) << 32]);
        self.link(self.scope.len() - ENTRY);
    }

    // A move, a loan or its end changes a name without declaring it again.
    pub(super) fn rebind(&mut self, name: &str, binding: &Binding) {
        let bound = self.describe(binding);
        let at = self.find(name).expect("name in scope");
        self.scope[at + 1..at + 3].copy_from_slice(&bound);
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
    pub(super) fn restore(&mut self, name: &str, binding: Option<&Binding>) {
        match binding {
            Some(binding) if self.find(name).is_some() => self.rebind(name, binding),
            Some(binding) => self.bind(name, binding),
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
            Binding::Scalar(Ty::Callback(..) | Ty::Scoped(..), ..) => (b'C'.into(), 0),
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

    // Zero for a type that no expression in the subset can have.
    pub(super) fn word(&mut self, ty: &Ty) -> u64 {
        let tag = match ty {
            Ty::U64 => b'u',
            Ty::I64 => b'i',
            Ty::F64 => b'f',
            Ty::Bool => b'b',
            Ty::Str => b's',
            Ty::Blob => b'B',
            // The two cannot share a name.
            Ty::Struct(name) | Ty::Enum(name) => {
                if let Some(&word) = self.numbered.get(name) {
                    return word;
                }
                let tag = if matches!(ty, Ty::Enum(_)) { b'e' } else { b'#' };
                let word = u64::from(tag) | (self.declared.len() as u64) << 32;
                self.declared.push(ty.clone());
                self.numbered.insert(name.clone(), word);
                return word;
            }
            Ty::Result => return RESULT | u64::from(b's'),
            Ty::Checked(value) => return RESULT | self.word(value),
            _ => return 0,
        };
        tag.into()
    }

    // Describe just the types seen by this function, once each. A field
    // may itself introduce the number of an enum.
    fn describe_fields(&mut self, records: &Records) {
        while self.fields.len() < self.declared.len() {
            let mut row = [0; 16];
            if let Ty::Struct(name) = &self.declared[self.fields.len()] {
                for (i, field) in records[name.as_str()].fields.iter().enumerate() {
                    row[2 * i] = Tree::span(self.labels.len(), field.name.len());
                    self.labels.push_str(&field.name);
                    row[2 * i + 1] = self.word(&field.ty);
                }
            }
            self.fields.push(row);
        }
    }

    fn ty(&self, word: u64) -> Ty {
        let value = match word as u8 {
            b'u' => Ty::U64,
            b'i' => Ty::I64,
            b'f' => Ty::F64,
            b'b' => Ty::Bool,
            b's' => Ty::Str,
            b'B' => Ty::Blob,
            b'#' | b'e' => self.declared[(word >> 32) as usize].clone(),
            _ => unreachable!("invalid Vela expression type"),
        };
        match (word & RESULT != 0, value) {
            (false, value) => value,
            (true, Ty::Str) => Ty::Result,
            (true, value) => Ty::Checked(Box::new(value)),
        }
    }
}

// Without a wanted type this follows Ctx::expr, otherwise Ctx::value.
// propagates tells whether the function around the expression is main or
// returns a Result, which is where ? may leave.
pub(super) fn check(
    e: Expr,
    want: Option<&Ty>,
    propagates: bool,
    names: &mut Names,
    records: &Records,
) -> Outcome {
    let want = match want {
        Some(ty) => match names.word(ty) {
            0 => return Outcome::Open(e.id),
            word => word,
        },
        None => 0,
    };
    names.describe_fields(records);
    let fields = names.fields.as_flattened();
    let mut out = Verdict::default();
    // SAFETY: Vela reads the six live slices and writes the seven words of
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
            names.labels.as_ptr(),
            names.labels.len(),
            e.id.into(),
            want,
            propagates.into(),
            &mut out,
            7,
        );
    }
    match out {
        Verdict { ty: 0, code: 0, left, .. } => Outcome::Open(left as Id),
        Verdict { ty: 0, .. } => Outcome::Failed(diagnose(e.tree, &out, names)),
        Verdict { ty, fixed: 0, .. } => Outcome::Type(names.ty(ty)),
        Verdict { ty, bits, .. } => Outcome::Constant(names.ty(ty), bits),
    }
}

#[cold]
fn diagnose(tree: &Tree, out: &Verdict, names: &Names) -> Error {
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
            format!("Cannot convert {} to {}", names.ty(out.left), names.ty(out.right)),
        ),
        b'N' => ("not_struct", format!("'{}' is not a struct", name())),
        b'R' => ("unknown_field", "a Result has ok, value and error fields".into()),
        b'F' => {
            let E::Field(_, field) = tree.expr(out.left as Id).node() else { unreachable!() };
            ("unknown_field", format!("'{}' has no field '{field}'", names.ty(out.right)))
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
            format!("expected {}, found {}", names.ty(out.left), names.ty(out.right)),
        ),
        b'r' => (
            "type_mismatch",
            format!("expected Result, found {}", names.ty(out.right)),
        ),
        b'o' => {
            let op = Operator((out.left as u16).to_le_bytes());
            let ty = names.ty(out.right);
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
