// Lower only the trusted service module. User declarations cannot supply
// these entry points or gain access to the private descriptor adapters.
use crate::ast::{Func, Ty};
use crate::ir::{Function, Inst};
use std::collections::BTreeMap;

fn valid(f: &Func) -> bool {
    use Ty::*;
    let args = f.params.iter().map(|p| (&p.ty, p.mutable));
    match (f.external, f.name.as_str()) {
        (false, "listFiles") => f.ret == Result && args.eq([(&Str, false)]),
        (false, "listUnder") => f.ret == Result && args.eq([(&Str, false), (&Str, false)]),
        (false, "sortStrings") => f.ret == Void && args.eq([(&StringVector, true)]),
        (false, "clockMilliseconds") => f.ret == U64 && args.len() == 0,
        (true, "monotonicClock") => f.ret == U64 && args.eq([(&Bytes, true)]),
        (true, "directoryOpen") => f.ret == U64 && args.eq([(&U64, false), (&Str, false), (&U64, false)]),
        (true, "directoryClose") => f.ret == Void && args.eq([(&U64, false)]),
        (true, "directoryStat" | "directoryRead") => f.ret == U64 && args.eq([(&U64, false), (&Bytes, true)]),
        (true, "directoryEntry") => f.ret == U64 && args.eq([(&U64, false), (&Str, false), (&Bytes, true)]),
        (true, "directoryError") => f.ret == Result && args.eq([(&Str, false), (&U64, false)]),
        (true, _) => false,
        (false, _) => true,
    }
}

pub fn add(functions: &mut Vec<Function>) -> Result<(), String> {
    let mut roots = BTreeMap::new();
    for inst in functions.iter().flat_map(|f| &f.code) {
        if let Inst::Call(_, name, _) | Inst::Invoke(_, name, _) = inst {
            match name.as_str() {
                "vx_files" => roots.insert("listFiles", "vx_files"),
                "vx_files_under" => roots.insert("listUnder", "vx_files_under"),
                "vx_sort_strings" => roots.insert("sortStrings", "vx_service_sortStrings"),
                "vx_net_now" => roots.insert("clockMilliseconds", "vx_net_now"),
                _ => continue,
            };
        }
    }
    if roots.is_empty() { return Ok(()); }
    let report = |e: crate::ast::Error| format!("internal service [{}] {}", e.code, e.message);
    let mut source = crate::parse::unit(&include_str!("../runtime/services.vel").into(), 0)
        .map_err(report)?;
    source.seal();
    let mut symbols = BTreeMap::new();
    for f in &source.funcs {
        let name = f.name.as_str();
        if !valid(f) { return Err(format!("invalid managed service ABI for {name}")); }
        if !f.external {
            let private = match roots.get(name) {
                Some(&root) => root.to_owned(),
                None => format!("vx_service_{name}"),
            };
            symbols.insert(crate::runtime::symbol(name), private);
        }
    }
    let mut code = crate::lower::with_runtime(
        &source.funcs, &source.records, &Default::default(), false, true, true, true,
    ).map_err(report)?;
    crate::reachability::retain_services(&mut code, |name| roots.contains_key(name));
    rename(&mut code, &symbols);
    if roots.contains_key("sortStrings") {
        functions.push(sort_entry());
    }
    functions.append(&mut code);
    Ok(())
}

pub(super) fn rename(code: &mut [Function], symbols: &BTreeMap<String, String>) {
    for f in code {
        f.name = symbols[&f.name].clone();
        f.forget_sources();
        for op in &mut f.code {
            if let Inst::Call(_, name, _) | Inst::Invoke(_, name, _) = op {
                if let Some(target) = symbols.get(name) {
                    *name = target.clone();
                }
            }
        }
    }
}

// The sort ABI lends only the populated slots. Give Vela a private
// fixed-length header, with no transfer of the backing allocation.
fn sort_entry() -> Function {
    use crate::ir::{Inst::*, Val::*};
    Function {
        name: "vx_sort_strings".into(),
        regs: 3,
        storage: 24,
        code: vec![
            Arg(0, 0), Arg(1, 1), Address(2, 0),
            StoreWord(Reg(2), Imm(0), Reg(0)),
            StoreWord(Reg(2), Imm(1), Reg(1)),
            StoreWord(Reg(2), Imm(2), Reg(1)),
            Call(None, "vx_service_sortStrings".into(), vec![Reg(2)]),
            Return(None),
        ],
    }
}
