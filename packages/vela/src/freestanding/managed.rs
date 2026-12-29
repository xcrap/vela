// Build the Vela helpers independently of user declarations. A caller
// named hexEncode, for example, cannot override the implementation of
// the reserved vx_hex_encode runtime symbol.
use crate::ast::{Func, Ty};
use crate::ir::{Function, Inst};
use std::collections::BTreeMap;

// The ABI has no dynamic type tags. Check parameter ownership and the
// two-word scan results before lowering these private implementations.
fn valid(f: &Func, source: &crate::parse::Unit) -> bool {
    use Ty::*;
    let params = f.params.iter().map(|p| (&p.ty, p.mutable));
    let pair = |name: &str, a: Ty, b: Ty| {
        f.ret == Struct(name.into()) && source.records.iter().any(|r| {
            r.name == name && r.fields.iter().map(|p| &p.ty).eq([&a, &b])
        })
    };
    !f.external
        && match f.name.as_str() {
            "mapAction" => f.ret == U64 && params.eq([
                (&StringVector, true), (&Vector, true), (&Vector, true),
                (&Vector, true), (&Vector, true), (&Str, false),
                (&U64, false), (&U64, false), (&U64, false),
            ]),
            "signedText" => f.ret == Str && params.eq([(&I64, false)]),
            "floatText" => f.ret == Str && params.eq([(&F64, false)]),
            "encodeHtml" => f.ret == Str && params.eq([(&Str, false)]),
            "thawBlob" => f.ret == Bytes && params.eq([(&Blob, false)]),
            "equalBytes" => f.ret == Bool && params.eq([(&Bytes, false), (&Bytes, false)]),
            "findBytes" => f.ret == U64 && params.eq([(&Bytes, false), (&U64, false), (&Str, false)]),
            "wordCount" => f.ret == U64 && params.eq([(&Str, false)]),
            "lineLengths" => f.ret == Words && params.eq([(&Bytes, false)]),
            "sortBytes" => f.ret == Void && params.eq([(&Bytes, true)]),
            "sortWords" => f.ret == Void && params.eq([(&Words, true)]),
            "hexEncode" => f.ret == Str && params.eq([(&Bytes, false)]),
            "hexDecode" => f.ret == Bool && params.eq([(&Str, false), (&Bytes, true)]),
            "scanUtf8" => {
                f.ret == Bool && params.eq([(&Bytes, false), (&U64, false), (&U64, false)])
            }
            "scanInteger" => {
                params.eq([(&Str, false), (&U64, false)]) && pair("DecimalPrefix", I64, U64)
            }
            "scanUnsigned" => {
                params.eq([(&Bytes, false), (&U64, false), (&U64, false)]) && pair("DecimalSpan", U64, Bool)
            }
            "readVarint" => {
                params.eq([(&Bytes, false), (&U64, false), (&U64, false)]) && pair("VarintSpan", U64, U64)
            }
            "writeVarint" => {
                f.ret == U64 && params.eq([(&Bytes, true), (&U64, false), (&U64, false)])
            }
            _ => false,
        }
}

pub fn helper(symbol: &str) -> Option<&'static str> {
    Some(match symbol {
        "vx_map_action" => "mapAction",
        "vx_managed_signed" => "signedText",
        "vx_managed_float" => "floatText",
        "vx_hex_encode" => "hexEncode",
        "vx_hex_decode" => "hexDecode",
        "vx_scan_integer" => "scanInteger",
        "vx_scan_utf8" => "scanUtf8",
        "vx_scan_unsigned" => "scanUnsigned",
        "vx_varint_read" => "readVarint",
        "vx_varint_write" => "writeVarint",
        "vx_scan_words" => "wordCount",
        "vx_scan_equal" => "equalBytes",
        "vx_scan_find" => "findBytes",
        "vx_line_lengths" => "lineLengths",
        "vx_html" => "encodeHtml",
        "vx_thaw" => "thawBlob",
        "vx_sort_bytes" => "sortBytes",
        "vx_sort_words" => "sortWords",
        _ => return None,
    })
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
        if let Some(name) = helper(symbol) {
            needed.insert(symbol, name);
        }
    }
    if needed.is_empty() {
        return Ok(());
    }

    let report = |e: crate::ast::Error| format!("internal managed helper [{}] {}", e.code, e.message);
    let parse = |text: &'static str| {
        let mut source = crate::parse::unit(&text.into(), 0).map_err(report)?;
        source.seal();
        Ok::<_, String>(source)
    };
    let values = parse(include_str!("../runtime/managed.vel"))?;
    let numbers = parse(include_str!("../runtime/format.vel"))?;
    let maps = parse(include_str!("../runtime/maps.vel"))?;
    let mut helpers = Vec::new();
    for (symbol, helper) in needed {
        let source = match symbol {
            "vx_map_action" => &maps,
            "vx_managed_float" | "vx_managed_signed" => &numbers,
            _ => &values,
        };
        let Some(f) = source.funcs.iter().find(|f| f.name == helper) else {
            return Err(format!("missing managed helper {helper}"));
        };
        if !valid(f, source) {
            return Err(format!("invalid ABI for managed helper {helper}"));
        }
        let mut lowered =
            crate::lower::with_runtime(std::slice::from_ref(f), &source.records, &Default::default(), false, false, true, true)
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
