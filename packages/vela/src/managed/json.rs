use crate::ir::{Function, Inst};
use std::collections::{BTreeMap, BTreeSet};

pub fn helper(name: &str) -> Option<&'static str> {
    Some(match name {
        "vx_quote" => "portableQuote",
        "vx_unquote" => "portableUnquote",
        "vx_json_scan" => "portableScan",
        "vx_json_fields" => "portableFields",
        "vx_json_events" => "portableEvents",
        "vx_json_rows" => "portableRows",
        "vx_json_numeric_rows" => "portableNumericRows",
        _ => return None,
    })
}

// The public wrappers may already have been inlined. Reset the map at
// the same point as the original builtin, before any validation can fail.
pub fn redirect(functions: &mut [Function], mut symbol: impl FnMut(&'static str) -> String) {
    for f in functions {
        let mut at = 0;
        while at < f.code.len() {
            let mut reset = None;
            if let Inst::Call(_, name, args) | Inst::Invoke(_, name, args) = &mut f.code[at] {
                if let Some(target) = helper(name) {
                    if name == "vx_json_fields" {
                        reset = Some(Inst::Call(None, "vx_dict_reset".into(), vec![args[4], args[3]]));
                    }
                    *name = symbol(target);
                }
            }
            if let Some(reset) = reset {
                f.code.insert(at, reset);
                at += 1;
            }
            at += 1;
        }
    }
}

// Direct calls to jsonQuote, jsonFields etc. do not require import json.
// Compile their transitive Vela implementation in a private namespace,
// never resolving dependencies to a similarly named application function.
pub fn direct(functions: &mut Vec<Function>) -> Result<(), String> {
    let mut roots = BTreeSet::new();
    redirect(functions, |name| {
        roots.insert(name);
        format!("vx_service_json_{name}")
    });
    if roots.is_empty() { return Ok(()); }
    let text = concat!(
        "import scan\n",
        include_str!("../../../vela-json/src/json.vel"), "\n",
        include_str!("../../../vela-json/src/portable.vel"),
    );
    let report = |e: crate::ast::Error| format!("internal JSON [{}] {}", e.code, e.message);
    let mut source = crate::parse::unit(&text.into(), 0).map_err(report)?;
    source.seal();
    let mut code = crate::lower::with_runtime(
        &source.funcs, &source.records, &Default::default(), false, false, true, true,
    ).map_err(report)?;
    redirect(&mut code, |name| crate::runtime::symbol(name));
    crate::reachability::retain_services(&mut code, |name| roots.contains(name));
    let symbols = source.funcs.iter().map(|f| {
        (crate::runtime::symbol(&f.name), format!("vx_service_json_{}", f.name))
    }).collect::<BTreeMap<_, _>>();
    super::services::rename(&mut code, &symbols);
    functions.append(&mut code);
    Ok(())
}
