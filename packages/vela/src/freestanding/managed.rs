// Build the Vela helpers independently of user declarations. A caller
// named hexEncode, for example, cannot override the implementation of
// the reserved vx_hex_encode runtime symbol.
use crate::ast::{Func, Ty};
use crate::ir::{Function, Inst};
use std::collections::BTreeMap;

// The ABI has no dynamic type tags. Check parameter ownership and the
// two-word scan.Integer shape before lowering these private implementations.
fn valid(f: &Func, source: &crate::parse::Unit) -> bool {
    use Ty::*;
    let params = f.params.iter().map(|p| (&p.ty, p.mutable));
    !f.external
        && match f.name.as_str() {
            "thawBlob" => f.ret == Bytes && params.eq([(&Blob, false)]),
            "hexEncode" => f.ret == Str && params.eq([(&Bytes, false)]),
            "hexDecode" => f.ret == Bool && params.eq([(&Str, false), (&Bytes, true)]),
            "scanUtf8" => {
                f.ret == Bool && params.eq([(&Bytes, false), (&U64, false), (&U64, false)])
            }
            "scanInteger" => {
                params.eq([(&Str, false), (&U64, false)])
                    && f.ret == Struct("DecimalPrefix".into())
                    && source.records.iter().any(|r| {
                        r.name == "DecimalPrefix" && r.fields.iter().map(|p| &p.ty).eq([&I64, &U64])
                    })
            }
            _ => false,
        }
}

pub(super) fn add_managed(functions: &mut Vec<Function>) -> Result<(), String> {
    let mut needed = BTreeMap::new();
    for op in functions.iter().flat_map(|f| &f.code) {
        let symbol = match op {
            Inst::Call(_, name, _) | Inst::Invoke(_, name, _) | Inst::FunctionAddress(_, name) => {
                name.as_str()
            }
            _ => continue,
        };
        let helper = match symbol {
            "vx_thaw" => "thawBlob",
            "vx_hex_encode" => "hexEncode",
            "vx_hex_decode" => "hexDecode",
            "vx_scan_integer" => "scanInteger",
            "vx_scan_utf8" => "scanUtf8",
            _ => continue,
        };
        needed.insert(symbol, helper);
    }
    if needed.is_empty() {
        return Ok(());
    }

    let report = |e: crate::ast::Error| format!("internal managed helper [{}] {}", e.code, e.message);
    let text = include_str!("../runtime/managed.vel");
    let mut source = crate::parse::unit(&text.into(), 0).map_err(report)?;
    source.seal();
    let mut helpers = Vec::new();
    for (symbol, helper) in needed {
        let Some(f) = source.funcs.iter().find(|f| f.name == helper) else {
            return Err(format!("missing managed helper {helper}"));
        };
        if !valid(f, &source) {
            return Err(format!("invalid ABI for managed helper {helper}"));
        }
        let mut lowered =
            crate::lower::lower(std::slice::from_ref(f), &source.records, &Default::default(), false, false, true)
                .map_err(report)?;
        let [implementation] = &mut lowered[..] else {
            return Err(format!("expected a single function for {helper}"));
        };
        // Lowering may prepend vx_user. on Linux. Use the same private
        // symbol on every compiler host, as in the assembly runtime.
        implementation.name = symbol.to_owned();
        implementation.forget_sources();
        helpers.append(&mut lowered);
    }
    functions.append(&mut helpers);
    Ok(())
}
