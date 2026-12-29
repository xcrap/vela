// The compiler owns both inputs to the static link. Never run a hosted
// compiler driver as the linker or add a user-specified native library.
mod abi;
mod runtime;
mod managed;
pub use managed::helper;

use crate::ast::{self, Func, Ty};
use crate::ir::{Function, Inst};
use std::fs;
use std::path::Path;
use std::process::Command;

pub const TARGET: &str = "aarch64-linux-freestanding";

pub fn validate(funcs: &[Func]) -> ast::Res<()> {
    abi::validate(funcs)
}

// The freestanding ABI has no external JSON scanner. Select the matching
// Vela implementations before pruning so their lexical helpers stay live.
pub fn portable_json(functions: &mut [Function]) {
    for op in functions.iter_mut().flat_map(|f| &mut f.code) {
        if let Inst::Call(_, name, _) | Inst::Invoke(_, name, _) = op {
            let helper = match name.as_str() {
                "vx_quote" => "json.portableQuote",
                "vx_unquote" => "json.portableUnquote",
                "vx_json_scan" => "json.portableScan",
                _ => continue,
            };
            *name = crate::runtime::symbol(helper);
        }
    }
}

// Lower only the helpers referenced by reachable code, in isolation from the
// user's functions. A Vela slice is the (base, count) pair these calls expect.
pub fn add_memory(functions: &mut Vec<Function>, standalone: bool, zero: bool) -> Result<(), String> {
    managed::add_managed(functions)?;
    let mut needed = std::collections::BTreeMap::new();
    for inst in functions.iter().flat_map(|f| &f.code) {
        match inst {
            Inst::Zero(..) if zero => {
                needed.insert("zeroBytes", ("bzero", None));
            }
            Inst::Call(_, symbol, _) => {
                let (name, elements) = match symbol.as_str() {
                    "vx_sum_bytes" => ("sumBytes", Ty::Bytes),
                    "vx_sum_words" if standalone => ("sumWords", Ty::Words),
                    "vx_sum_bits" if standalone => ("sumBits", Ty::Words),
                    _ => continue,
                };
                needed.insert(name, (symbol.as_str(), Some(elements)));
            }
            _ => {}
        }
    }
    if needed.is_empty() {
        return Ok(());
    }

    let report = |e: ast::Error| format!("internal buffer helper [{}] {}", e.code, e.message);
    let text = concat!(
        include_str!("runtime/zero.vel"),
        "\n",
        include_str!("runtime/reductions.vel"),
    );
    let mut source = crate::parse::unit(&text.into(), 0).map_err(report)?;
    source.seal();
    let mut helpers = Vec::new();
    for (name, (symbol, elements)) in needed {
        let Some(f) = source.funcs.iter().find(|f| f.name == name) else {
            return Err(format!("missing buffer helper {name}"));
        };
        let valid = match (elements, &f.params[..]) {
            (None, [p]) => p.mutable && p.ty == Ty::Bytes && f.ret == Ty::Void,
            (Some(ty), [p, seed]) => {
                !p.mutable && p.ty == ty && !seed.mutable && seed.ty == Ty::U64 && f.ret == Ty::U64
            }
            _ => false,
        };
        if f.external || !valid {
            return Err(format!("invalid buffer helper signature for {name}"));
        }
        let mut lowered = crate::lower::lower(std::slice::from_ref(f), &[], &Default::default(), false, false, true)
            .map_err(report)?;
        let [helper] = &mut lowered[..] else {
            return Err(format!("expected a single function for {name}"));
        };
        if helper.code.iter().any(|i| {
            matches!(
                i,
                Inst::Zero(..) | Inst::Call(..) | Inst::Invoke(..) | Inst::Indirect(..)
            )
        }) {
            return Err(format!("buffer helper {name} must be a leaf function"));
        }
        helper.name = symbol.into();
        helper.forget_sources();
        helpers.append(&mut lowered);
    }
    functions.append(&mut helpers);
    Ok(())
}

pub fn linker(source: &Path, dir: &Path) -> Result<Command, String> {
    let kernel = dir.join("entry.s");
    fs::write(&kernel, runtime::assembly()).map_err(|e| e.to_string())?;
    crate::linux::linker(&[source, &kernel], false)
}
