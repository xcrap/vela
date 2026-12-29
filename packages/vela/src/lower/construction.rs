// Plan declarations before lowering their operands. The Vela stage borrows
// the tree and local table while the seed classifies its own AST independently.
use super::*;

#[cfg(vela_bootstrap)]
fn plan(s: Stmt<'_>, vars: &Scope, used: usize) -> u8 {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_construct")]
        fn vela_construct(
            tree: *const u64,
            tree_len: usize,
            source: *const u8,
            source_len: usize,
            names: *const u8,
            names_len: usize,
            scope: *const u64,
            scope_len: usize,
            side: *const u8,
            side_len: usize,
            id: u64,
            used: usize,
        ) -> u64;
    }
    let (names, scope) = vars.names.words();
    let tree = s.tree;
    // SAFETY: all five borrowed slices remain live and immutable during this call.
    let code = unsafe {
        vela_construct(
            tree.words.as_ptr(),
            tree.words.len(),
            tree.source.as_ptr(),
            tree.source.len(),
            names.as_ptr(),
            names.len(),
            scope.as_ptr(),
            scope.len(),
            tree.text.as_ptr(),
            tree.text.len(),
            s.id.into(),
            used,
        )
    };
    u8::try_from(code).expect("invalid Vela constructor plan")
}

#[cfg(not(vela_bootstrap))]
fn plan(s: Stmt<'_>, vars: &Scope, used: usize) -> u8 {
    let S::Assign(name, value) = s.node() else {
        unreachable!()
    };
    let occupied = || vars.contains_key(name);
    let fixed = |n: usize, code| {
        if occupied() {
            b'r'
        } else if n > 16384 - used {
            b'!'
        } else {
            code
        }
    };
    let (f, args) = match value.node() {
        E::Array(items) => return fixed(items.len(), b'A'),
        E::Call(f, args) => (f, args),
        _ => return 0,
    };
    let single = || matches!(args.exact(), Some([(false, _)]));
    match f {
        "bytes" => {
            if let Some([(false, length)]) = args.exact() {
                if let E::Num(n) = length.node() {
                    return fixed(n as usize, b'Z');
                }
            }
            b'l'
        }
        "net.socket" | "net.reactor" if !args.is_empty() => b'n',
        "net.socket" | "net.reactor" if occupied() => b's',
        "net.socket" => b'N',
        "net.reactor" => b'E',
        "vectors" | "byteVectors" if occupied() => b't',
        "vectors" | "byteVectors" if !single() => b'a',
        "vectors" => b'R',
        "byteVectors" => b'P',
        "dict" | "wordMap" if occupied() => b'm',
        "dict" | "wordMap" if !args.is_empty() && !single() => b'd',
        "dict" => b'D',
        "wordMap" => b'H',
        "vector" | "byteVector" | "stringVector" if occupied() => b'w',
        "vector" | "byteVector" | "stringVector" if !args.is_empty() && !single() => b'v',
        "vector" => b'V',
        "byteVector" => b'U',
        "stringVector" => {
            if let Some((_, arg)) = args.first() {
                if let E::Var(id) = arg.node() {
                    if matches!(vars.get(id), Some(Binding::Vector(Ty::StringVector, ..))) {
                        return b'C';
                    }
                }
            }
            b'S'
        }
        _ => 0,
    }
}

impl Ctx<'_> {
    pub(super) fn construct(&mut self, s: Stmt<'_>, name: &str, e: Expr<'_>) -> Res<bool> {
        use Binding::*;
        let p = s.pos();
        let code = plan(s, &self.vars, self.storage);
        let (f, args) = match e.node() {
            E::Call(f, args) => (f, args),
            E::Array(items) => ("", items),
            _ => unreachable!(),
        };
        // A user call returning owned storage can take precedence over bytes.
        if (code == 0 || f == "bytes") && self.produces_buffer(f) {
            self.bind_buffer(p, name, e, f, args)?;
            return Ok(true);
        }
        match code {
            0 => return Ok(false),
            b'l' => {
                return err(
                    e.pos(),
                    "buffer_length",
                    "bytes requires one constant length, e.g. bytes(256)",
                )
            }
            b'r' => return err(p, "buffer_rebind", "use a fresh name for a new buffer"),
            b'!' => {
                return err(
                    p,
                    "buffer_limit",
                    "local byte storage exceeds 16384 bytes per function",
                )
            }
            b'A' => self.array(name, args.len(), Some(args))?,
            b'Z' => {
                let E::Num(n) = args.first().unwrap().1.node() else {
                    unreachable!()
                };
                self.array(name, n as usize, None)?;
            }
            b'n' => return err(e.pos(), "arity", format!("{f} takes no arguments")),
            b's' => return err(p, "buffer_rebind", format!("use a fresh name for {f}()")),
            b'N' => {
                let ptr = self.native("vx_net_new", vec![]);
                self.vars.insert(name.to_string(), Socket(ptr, true));
                self.drops.push(DropAction::Socket(ptr));
            }
            b'E' => {
                let ptr = self.native("vx_net_reactor", vec![]);
                self.vars.insert(name.to_string(), Reactor(ptr, true));
                self.drops.push(DropAction::Reactor(ptr));
            }
            b't' => return err(p, "buffer_rebind", "use a fresh name for a row table"),
            b'a' => return err(p, "arity", format!("{f} expects a row count")),
            b'R' | b'P' => {
                let ty = if code == b'R' {
                    Ty::Vectors
                } else {
                    Ty::ByteVectors
                };
                self.new_rows(name, ty, args.first().unwrap().1)?;
            }
            b'w' => return err(p, "buffer_rebind", "use a fresh name for a vector"),
            b'v' | b'd' => {
                return err(
                    if code == b'v' { p } else { e.pos() },
                    "arity",
                    format!("{f} accepts an optional initial capacity"),
                )
            }
            b'V' | b'U' | b'S' | b'C' => self.new_vector(p, name, code, args)?,
            b'm' => return err(p, "buffer_rebind", "use a fresh name for a dictionary"),
            b'H' | b'D' => {
                let capacity = match args.first() {
                    None => Imm(0),
                    Some((_, count)) => self.value(count, Ty::U64)?,
                };
                if code == b'H' {
                    let ptr = self.native("vx_word_new", vec![capacity]);
                    self.vars.insert(name.to_string(), WordMap(ptr, true));
                    self.drops.push(DropAction::WordMap(ptr));
                } else {
                    let ptr = if capacity == Imm(0) {
                        self.native("vx_dict_new", vec![])
                    } else {
                        self.native("vx_dict_reserved", vec![capacity])
                    };
                    self.vars.insert(name.to_string(), Dict(ptr, true));
                    self.drops.push(DropAction::Dict(ptr));
                }
            }
            _ => unreachable!("invalid Vela constructor plan"),
        }
        Ok(true)
    }
}
