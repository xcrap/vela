// Type checking, lexical ownership, checked memory operations, and lowering.
use crate::ast::*;
use crate::ir::{Inst::*, Op::*, Val::*, *};
use std::collections::{HashMap, HashSet};
use std::fmt;
mod advice;
mod buffers;
mod builtins;
mod calls;
mod callbacks;
mod closures;
mod constants;
#[cfg(vela_bootstrap)]
mod expr_stage;
#[cfg(vela_bootstrap)]
mod expr_walk;
mod expressions;
mod inline;
mod jumps;
mod layout;
mod loops;
mod matches;
mod nested;
mod numbers;
mod ownership;
mod repeat;
mod results;
mod statements;
mod vectors;
mod lists;
mod loans;
mod network;
mod typed_jobs;
mod rows;
mod views;
pub use constants::constant;
use crate::names::Names;
pub mod recover;

impl fmt::Display for Ty {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Ty::U64 => "u64",
            Ty::I64 => "i64",
            Ty::F64 => "f64",
            Ty::Words => "u64[]",
            Ty::Floats => "f64[]",
            Ty::Dict => "dict",
            Ty::Socket => "Socket",
            Ty::Reactor => "Reactor",
            Ty::WordMap => "wordMap",
            Ty::Vector => "vector",
            Ty::ByteVector => "byteVector",
            Ty::StringVector => "stringVector",
            Ty::Vectors => "vectors",
            Ty::ByteVectors => "byteVectors",
            Ty::Result => "Result",
            Ty::Checked(value) => return write!(f, "Result<{value}>"),
            Ty::Callback(inputs, output) | Ty::Scoped(inputs, output) => {
                if matches!(self, Ty::Scoped(..)) { f.write_str("scoped ")?; }
                f.write_str("fn(")?;
                for (i, (mutable, ty)) in inputs.iter().enumerate() {
                    if i != 0 { f.write_str(", ")?; }
                    if *mutable { f.write_str("mut ")?; }
                    write!(f, "{ty}")?;
                }
                return write!(f, ") -> {output}");
            }
            Ty::Bool => "bool",
            Ty::Bytes => "u8[]",
            Ty::Void => "void",
            Ty::Str => "string",
            Ty::Blob => "Blob",
            Ty::Struct(name) | Ty::Enum(name) => name.as_str(),
        })
    }
}
#[cfg(not(vela_bootstrap))]
type Sigs<'a> = HashMap<&'a str, &'a Func>;
#[cfg(vela_bootstrap)]
use expr_walk::Sigs;
type Records<'a> = HashMap<&'a str, layout::RecordInfo<'a>>;
#[derive(Clone, Copy)]
enum DropAction {
    Release(Val),
    Free(Val),
    Dict(Val),
    Socket(Val),
    Reactor(Val),
    WordMap(Val),
    Vector(Val, u64),
    Strings(Val),
    Rows(Val),
}
#[derive(Clone)]
enum Binding {
    Scalar(Ty, R, bool),
    Buffer(Ty, Val, Val, bool),
    Dict(Val, bool),
    Socket(Val, bool),
    Reactor(Val, bool),
    WordMap(Val, bool),
    Vector(Ty, Val, bool),
    Rows(Ty, Val, bool),
    // A loop's element is an alias of a checked in-bounds element.
    Element(Ty, Val, Val, bool),
    Loaned,
    Moved,
    // Its declaration failed. Only error recovery creates this binding.
    Unknown,
}
mod scope;
use scope::Scope;

fn expect(p: Pos, want: Ty, got: Ty) -> Res<()> {
    if want == got {
        Ok(())
    } else {
        err(p, "type_mismatch", format!("expected {want}, found {got}"))
    }
}

fn width(ty: &Ty, records: &Records) -> usize {
    layout::of(ty, records).words
}
#[cfg(vela_bootstrap)]
#[path = "lower/type_stage.rs"]
mod type_stage;
#[cfg(vela_bootstrap)]
use type_stage::valid_type;
#[cfg(not(vela_bootstrap))]
fn valid_type(p: Pos, t: &Ty, records: &Records) -> Res<()> {
    if let Ty::Checked(value) = t {
        return valid_type(p, value, records);
    }
    if let Ty::Struct(name) = t {
        if !records.contains_key(name.as_str()) {
            return err(p, "unknown_type", format!("unknown type '{name}'"));
        }
    }
    Ok(())
}
fn signatures<'a>(program: &'a [Func], declarations: &'a [Record], names: &Names, executable: bool, trusted: bool) -> Res<(Sigs<'a>, Records<'a>)> {
    let mut sigs: HashMap<&str, &Func> = HashMap::with_capacity(program.len());
    let mut records = Records::with_capacity(declarations.len());
    // Flat structs come first so a nested field can find its layout.
    let nests = |r: &Record| r.fields.iter().any(|f| matches!(f.ty, Ty::Struct(_)));
    let order = declarations.iter().filter(|r| !nests(r)).chain(declarations.iter().filter(|r| nests(r)));
    for record in order {
        if records.contains_key(record.name.as_str()) {
            return err(
                record.pos,
                "duplicate",
                format!("duplicate struct '{}'", record.name),
            );
        }
        if record.fields.is_empty() || record.fields.len() > 8 {
            return err(
                record.pos,
                "field_limit",
                "a struct must have between one and eight fields",
            );
        }
        let shape = nested::layout(record, &records, declarations)?;
        for (i, field) in record.fields.iter().enumerate() {
            if field.name == "len" || record.fields[..i].iter().any(|other| other.name == field.name) {
                return err(
                    field.pos,
                    "duplicate_field",
                    format!("duplicate or reserved field '{}'", field.name),
                );
            }
            if matches!(shape, Err(index) if i == index) {
                return err(
                    field.pos,
                    "field_type",
                    "use a Blob, string, number, bool or enum for a field",
                );
            }
        }
        records.insert(record.name.as_str(), layout::RecordInfo {
            fields: &record.fields,
            layout: shape.expect("field types checked above"),
        });
    }
    if program.is_empty() && declarations.is_empty() && names.is_empty() {
        return err(0, "empty", "expected a function");
    }
    let mut externs = HashSet::new();
    for f in program {
        // Only asm or a trusted native manifest can link a host adapter. Keep the host
        // namespace separate from user exports, libc and runtime helpers.
        if f.external && !f.name.starts_with("http.linuxsys.") {
            let symbol = f.name.rsplit('.').next().unwrap();
            if (executable && !trusted) || symbol == "main" {
                return err(
                    f.pos,
                    "extern_link",
                    "use --native FILE.link with a trusted adapter or link vela asm output externally",
                );
            }
            if !externs.insert(symbol) {
                return err(
                    f.pos,
                    "extern_duplicate",
                    format!("duplicate external symbol 'vx_ext_{symbol}'"),
                );
            }
            if !layout::native(&f.ret, true) {
                return err(
                    f.pos,
                    "extern_type",
                    "external calls may return u64, i64, an owned string, u8[], Result, Result<u64> or nothing",
                );
            }
            for p in &f.params {
                if p.ty == Ty::Socket && !p.mutable {
                    return err(p.pos, "extern_type", "use mut Socket for a native readiness adapter");
                }
                if !layout::native(&p.ty, false) {
                    return err(
                        p.pos,
                        "extern_type",
                        "use integers, strings, borrowed buffers or mut Socket for native calls",
                    );
                }
            }
        }
        valid_type(f.pos, &f.ret, &records)?;
        if records.contains_key(f.name.as_str()) {
            return err(
                f.pos,
                "duplicate",
                "function and constructor have the same name",
            );
        }
        if f.name.starts_with("vx_")
            || matches!(
                f.name.as_str(),
                "heap"
                    | "freeze"
                    | "thaw"
                    | "snapshot"
                    | "text"
                    | "floatBits"
                    | "fromBits"
                    | "contains"
                    | "free"
                    | "malloc"
                    | "calloc"
                    | "memcpy"
                    | "memcmp"
                    | "strstr"
                    | "print"
                    | "bytes"
                    | "puts"
                    | "printf"
                    | "snprintf"
                    | "strlen"
                    | "fopen"
                    | "fclose"
                    | "fread"
                    | "fwrite"
                    | "ferror"
                    | "feof"
                    | "memchr"
                    | "realloc"
                    | "strerror"
                    | "fprintf"
                    | "fputs"
                    | "fputc"
                    | "strcmp"
                    | "memmove"
                    | "abort"
                    | "fstat"
                    | "fileno"
                    | "_NSGetArgc"
                    | "_NSGetArgv"
                    | "write"
                    | "exit"
                    | "memset"
                    | "bzero"
                    | "_mh_execute_header"
                    | "_mh_dylib_header"
            )
        {
            return err(
                f.pos,
                "reserved",
                format!("'{}' is a reserved function name", f.name),
            );
        }
        if sigs.insert(&f.name, f).is_some() {
            return err(
                f.pos,
                "duplicate",
                format!("duplicate function '{}'", f.name),
            );
        }
        if f.name == "main" && (f.ret != Ty::Void || !f.params.is_empty()) {
            return err(
                f.pos,
                "entry",
                "use fn main() with no parameters or return value",
            );
        }
        if f.ret == Ty::Reactor {
            return err(f.pos, "reactor_escape", "borrow a Reactor parameter instead of returning a reactor");
        }
        if f.ret == Ty::Socket {
            return err(f.pos, "socket_escape", "borrow a Socket parameter instead of returning a socket");
        }
        if f.ret.collection() && !matches!(f.ret, Ty::Bytes | Ty::Words | Ty::Floats) {
            return err(
                f.pos,
                "buffer_escape",
                "a dictionary or vector cannot escape its function",
            );
        }
        let mut words = 0;
        let mut names = HashSet::new();
        for p in &f.params {
            if !names.insert(&p.name) {
                return err(
                    p.pos,
                    "duplicate",
                    format!("duplicate parameter '{}'", p.name),
                );
            }
            if p.ty == Ty::Void || (p.mutable && !p.ty.collection()) {
                return err(
                    p.pos,
                    "parameter",
                    "use mut only for collections, and pass scalars by value",
                );
            }
            if let Ty::Callback(inputs, output) | Ty::Scoped(inputs, output) = &p.ty {
                callbacks::validate(f, p, inputs, output, &records)?;
            }
            valid_type(p.pos, &p.ty, &records)?;
            words += width(&p.ty, &records);
            if words > MAX_ARG_WORDS {
                return err(
                    p.pos,
                    "parameter_limit",
                    format!("parameters exceed {MAX_ARG_WORDS} machine words (u8[] uses two)"),
                );
            }
        }
    }
    if executable && !sigs.contains_key("main") {
        return err(0, "entry", "add fn main() to build an executable");
    }
    #[cfg(vela_bootstrap)]
    let sigs = Sigs::from_checked(sigs, &records, names);
    Ok((sigs, records))
}
pub fn lower(program: &[Func], declarations: &[Record], names: &Names, executable: bool, trusted: bool, optimize: bool) -> Res<Vec<Function>> {
    with_runtime(program, declarations, names, executable, trusted, optimize, false)
}

pub fn with_runtime(program: &[Func], declarations: &[Record], names: &Names, executable: bool, trusted: bool, optimize: bool, portable: bool) -> Res<Vec<Function>> {
    let (sigs, records) = signatures(program, declarations, names, executable, trusted)?;
    let mut closures = Vec::new();
    let mut functions = program
        .iter()
        .filter(|f| !f.external)
        .map(|f| {
            let mut ctx = Ctx::new(&sigs, &records, names, f.ret.clone(), f.name == "main", optimize);
            ctx.portable = portable;
            ctx.function(f, &mut closures)
        })
        .collect::<Res<Vec<_>>>()?;
    functions.extend(closures);
    if optimize {
        crate::opt::small_calls(&mut functions);
    }
    Ok(functions)
}

struct Ctx<'a> {
    sigs: &'a Sigs<'a>,
    records: &'a Records<'a>,
    names: &'a Names,
    // Variable lifetimes end at block exit. Expression temporaries end earlier.
    drops: Vec<DropAction>,
    temps: Vec<Val>,
    ret: Ty,
    entry: bool,
    optimize: bool,
    // Keep a checked Vela loop when its fast path would need a C helper.
    portable: bool,
    prefix: String,
    imports: std::rc::Rc<[String]>,
    vars: Scope,
    #[cfg(vela_bootstrap)]
    walk: expr_walk::Walk,
    static_lengths: HashMap<R, (R, u64)>,
    regs: usize,
    labels: usize,
    code: Vec<Inst>,
    closures: Vec<Function>,
    storage: usize,
    // The innermost loop is last.
    exits: Vec<jumps::Exit>,
    // Only `vela explain` collects remarks.
    notes: Option<Box<crate::explain::Notes>>,
    recovery: recover::Shared,
}
impl<'a> Ctx<'a> {
    fn new(sigs: &'a Sigs<'a>, records: &'a Records<'a>, names: &'a Names, ret: Ty, entry: bool, optimize: bool) -> Self {
        let vars = Scope::default();
        #[cfg(vela_bootstrap)]
        let vars = {
            let mut vars = vars;
            vars.names.catalog = sigs.catalog.clone();
            vars
        };
        Self {
            sigs,
            records,
            names,
            drops: vec![],
            temps: vec![],
            ret,
            entry,
            optimize,
            portable: false,
            prefix: String::new(),
            imports: Default::default(),
            vars,
            #[cfg(vela_bootstrap)]
            walk: Default::default(),
            static_lengths: HashMap::new(),
            regs: 0,
            labels: 0,
            code: Vec::new(),
            closures: Vec::new(),
            storage: 0,
            exits: Vec::new(),
            notes: crate::explain::notes(),
            recovery: None,
        }
    }
    fn reg(&mut self) -> R {
        let r = self.regs;
        self.regs += 1;
        r
    }
    fn label(&mut self) -> Label {
        let l = self.labels;
        self.labels += 1;
        l
    }
    fn function(mut self, f: &Func, generated: &mut Vec<Function>) -> Res<Function> {
        self.imports = f.imports.clone();
        if let Some((module, _)) = f.name.rsplit_once('.') {
            self.prefix = format!("{module}.");
        }
        self.parameters(&f.params);
        let function = self.finish_function(&f.name, f.pos, f.body())?;
        generated.append(&mut self.closures);
        Ok(function)
    }
    fn parameters(&mut self, params: &[Param]) -> usize {
        #[cfg(vela_bootstrap)]
        if !self.prefix.is_empty() && params.iter().any(|p| matches!(p.ty, Ty::Callback(..) | Ty::Scoped(..))) {
            self.vars.names.handler_prefix(&self.prefix);
        }
        let mut slot = 0;
        for p in params {
            let r = self.reg();
            self.code.push(Arg(r, slot));
            slot += 1;
            let bind = if matches!(p.ty, Ty::Bytes | Ty::Words | Ty::Floats) {
                let len = self.reg();
                self.code.push(Arg(len, slot));
                slot += 1;
                Binding::Buffer(p.ty.clone(), Reg(r), Reg(len), p.mutable)
            } else if matches!(p.ty, Ty::Vector | Ty::ByteVector | Ty::StringVector) {
                Binding::Vector(p.ty.clone(), Reg(r), p.mutable)
            } else if p.ty == Ty::Reactor {
                Binding::Reactor(Reg(r), p.mutable)
            } else if p.ty == Ty::Socket {
                Binding::Socket(Reg(r), p.mutable)
            } else if matches!(p.ty, Ty::Vectors | Ty::ByteVectors) {
                Binding::Rows(p.ty.clone(), Reg(r), p.mutable)
            } else if p.ty == Ty::WordMap {
                Binding::WordMap(Reg(r), p.mutable)
            } else if p.ty == Ty::Dict {
                Binding::Dict(Reg(r), p.mutable)
            } else {
                for _ in 1..width(&p.ty, self.records) {
                    let part = self.reg();
                    self.code.push(Arg(part, slot));
                    slot += 1;
                }
                Binding::Scalar(p.ty.clone(), r, false)
            };
            self.vars.insert(p.name.clone(), bind);
        }
        slot
    }
    fn finish_function(&mut self, name: &str, pos: Pos, body: Block<'_>) -> Res<Function> {
        if !self.block(body)? {
            if self.ret != Ty::Void {
                return err(
                    pos,
                    "missing_return",
                    if name.starts_with("vx_closure.") {
                        format!("closure must return {} on every path", self.ret)
                    } else {
                        format!("'{name}' must return {} on every path", self.ret)
                    },
                );
            }
            self.code.push(Return(None));
        }
        // check still lowers every body, closure and cleanup edge, but
        // does not need to rewrite the finished IR into machine idioms.
        if self.optimize {
            crate::opt::local_text(&mut self.code, &mut self.regs, &mut self.storage);
            crate::opt::fuse_bitsets(&mut self.code, &mut self.labels);
            crate::opt::combine(&mut self.code, self.regs);
        }
        let function = Function {
            name: crate::runtime::symbol(name),
            code: std::mem::take(&mut self.code),
            storage: self.storage,
            regs: self.regs,
        };
        if let Some(notes) = self.notes.take() {
            crate::explain::collect(*notes, &function);
        }
        Ok(function)
    }

    fn lookup(&self, p: Pos, name: &str) -> Res<Binding> {
        match self.vars.get(name) {
            Some(Binding::Moved) => err(
                p,
                "use_after_move",
                format!("ownership of '{name}' was already transferred"),
            ),
            Some(Binding::Loaned) => err(
                p,
                "borrow_conflict",
                format!("'{name}' is exclusively borrowed by this loop"),
            ),
            Some(Binding::Unknown) => err(p, recover::SILENT, ""),
            Some(b) => Ok(b.clone()),
            None => err(p, "unknown_name", format!("undefined name '{name}'")),
        }
    }
    fn buffer(&self, p: Pos, name: &str, write: bool) -> Res<(Val, Val)> {
        match self.lookup(p, name)? {
            Binding::Scalar(Ty::Blob, ..) if write => err(p, "read_only", "a Blob is immutable, use thaw to make a writable copy"),
            Binding::Buffer(_, _, _, false) if write => err(
                p,
                "read_only",
                format!("'{name}' is read-only here, a write requires mut"),
            ),
            Binding::Buffer(_, base, len, _) => Ok((base, len)),
            _ => err(p, "not_buffer", format!("'{name}' must be a u8[]")),
        }
    }
    fn block(&mut self, stmts: Block<'_>) -> Res<bool> {
        if stmts.is_empty() {
            return Ok(false);
        }
        let outer = self.vars.enter();
        let mark = self.drops.len();
        let mut done = self.salvage(stmts);
        // Recovery has checked them all, one at a time.
        let stmts = if self.recovery.is_some() { None } else { Some(stmts) };
        let mut exit = "return";
        for stmt in stmts.into_iter().flat_map(Block::iter) {
            if done {
                return err(stmt.pos(), "unreachable", format!("unreachable statement after {exit}"));
            }
            exit = match stmt.node() {
                S::Break => "break",
                S::Continue => "continue",
                _ => "return",
            };
            done = self.stmt(stmt)?;
            self.finish(0);
        }
        if !done {
            self.cleanup(mark)
        }
        self.drops.truncate(mark);
        self.vars.leave(outer);
        Ok(done)
    }
    fn guard(&mut self, p: Pos, op: Op, a: Val, b: Val, why: &'static str) -> Res<()> {
        if let (Imm(x), Imm(y)) = (a, b) {
            if op.fold(x, y) != 0 {
                return err(p, "invalid_constant", why);
            }
        } else {
            // The same condition just passed, or a bit mask proves the value fits.
            if let Some(prev) = self.code.last() {
                if matches!(prev,Guard(o,x,y,_) if (*o,*x,*y)==(op,a,b)) {
                    return Ok(());
                }
                if let (Gt, Reg(src), Imm(cap), Bin(d, And, _, Imm(mask))) = (op, a, b, prev) {
                    if src == *d && *mask <= cap {
                        return Ok(());
                    }
                }
            }
            if let Some(notes) = &mut self.notes {
                notes.check(p, op, a, b);
            }
            self.code.push(Guard(op, a, b, Fault::new(why, p)))
        }
        Ok(())
    }
    fn binary(&mut self, op: Op, a: Val, b: Val) -> Val {
        if let (Imm(x), Imm(y)) = (a, b) {
            return Imm(op.fold(x, y));
        }
        let r = self.reg();
        self.code.push(Bin(r, op, a, b));
        Reg(r)
    }
    // A newly computed, single-use value may be written straight into its destination.
    fn assign(&mut self, dst: R, v: Val, fresh: usize) {
        if let Reg(r) = v {
            if r == dst {
                return;
            }
            if r >= fresh {
                match self.code.last_mut() {
                    Some(
                        Bin(d, ..)
                        | LoadWord(d, ..)
                        | FloatBin(d, ..)
                        | Sqrt(d, _)
                        | Popcount(d, _)
                        | Convert(d, ..)
                        | Load(d, ..)
                        | Madd(d, ..)
                        | Call(Some(d), ..),
                    ) if *d == r => {
                        *d = dst;
                        return;
                    }
                    _ => {}
                }
            }
        }
        self.code.push(Copy(dst, v));
    }
}

pub fn builtin_type(name: &str) -> Option<Ty> {
    builtins::signature(name).map(|(_, _, output)| output)
}

#[cfg(test)]
pub(crate) use builtins::signature as native_signature;

pub fn is_builtin(name: &str) -> bool {
    matches!(
        name,
        "print"
            | "success"
            | "bytes"
            | "heap"
            | "floatBits"
            | "fromBits"
            | "sqrt"
            | "popcount"
            | "contains"
            | "text"
            | "i64"
            | "u64"
            | "f64"
            | "dict"
            | "array"
            | "floats"
            | "vector"
            | "byteVector"
            | "stringVector"
            | "vectors"
            | "byteVectors"
            | "swapRow"
            | "sort"
            | "clear"
            | "joinText"
            | "push"
            | "pop"
            | "hasKey"
            | "keyAt"
            | "valueAt"
            | "wordMap"
    ) || builtin_type(name).is_some()
}
