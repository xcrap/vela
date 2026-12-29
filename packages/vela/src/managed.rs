// Hosted programs using only managed values and descriptor operations can
// share the standalone ARM64 helpers. Leave other language services, native
// links and separately callable assembly on their ordinary runtime path.
use crate::ir::{Function, Inst, Val};
mod maps;

// Remap the remaining JSON services only in a candidate that owns the
// managed dictionary ABI. The public JSON wrappers may already be inlined.
pub fn portable_json(functions: &mut [Function]) {
    crate::freestanding::portable_json(functions);
    for f in functions {
        let mut i = 0;
        while i < f.code.len() {
            let mut reset = None;
            if let Inst::Call(_, name, args) = &mut f.code[i] {
                let helper = match name.as_str() {
                    "vx_json_fields" => {
                        reset = Some(Inst::Call(None, "vx_dict_reset".into(), vec![args[4], args[3]]));
                        Some("json.portableFields")
                    }
                    "vx_json_events" => Some("json.portableEvents"),
                    "vx_json_rows" => Some("json.portableRows"),
                    "vx_json_numeric_rows" => Some("json.portableNumericRows"),
                    _ => None,
                };
                if let Some(helper) = helper {
                    *name = crate::runtime::symbol(helper);
                }
            }
            if let Some(reset) = reset {
                f.code.insert(i, reset);
                i += 1;
            }
            i += 1;
        }
    }
}

pub fn supported(functions: &[Function]) -> bool {
    // Eligibility depends on reachable services. The driver has already
    // resolved the bundled HTTP module, even when every call was inlined.
    for op in functions.iter().flat_map(|f| &f.code) {
        let (Inst::Call(_, name, _) | Inst::Invoke(_, name, _)) = op else {
            continue;
        };
        match name.as_str() {
            n if n.starts_with("vx_host_os") => {}
            "vx_retain"
            | "vx_release"
            | "vx_contains"
            | "vx_equal"
            | "vx_concat"
            | "vx_text"
            | "vx_i64_text"
            | "vx_f64_text"
            | "vx_append_num"
            | "vx_format_into"
            | "vx_sum_words"
            | "vx_sum_bits"
            | "vx_sum_bytes"
            | "vx_arg"
            | "vx_read_file"
            | "vx_read_blob"
            | "vx_write_file"
            | "vx_fail"
            | "vx_fail_owned"
            | "vx_failure_result"
            | "vx_slice"
            | "vx_blob_from_text"
            | "vx_blob_to_text"
            | "vx_blob_share_text"
            | "vx_snapshot"
            | "vx_freeze"
            | "vx_text_less"
            | "vx_concat_many"
            | "vx_byte_copy"
            | "vx_append_bytes"
            | "vx_vector_drop"
            | "vx_vector_reserve"
            | "vx_vector_extend"
            | "vx_strings_clear"
            | "vx_strings_free"
            | "vx_strings_clone"
            | "vx_strings_join"
            | "vx_strings_join_into" => {}
            n if crate::freestanding::helper(n).is_some() || maps::supported(n) => {}
            n if n.starts_with("vx_") && !n.starts_with("vx_user.") => return false,
            _ => {}
        }
    }
    true
}

// Expand the private map ABI and route both forms of numeric output
// through the same formatter. Each temporary owns one reference.
pub fn prepare(functions: &mut [Function]) {
    for f in functions {
        if !f.code.iter().any(|op| matches!(op, Inst::Print(_, false) | Inst::PrintNumber(..)
            | Inst::Call(_, _, _))) {
            continue;
        }
        let mut code = Vec::with_capacity(f.code.len());
        for mut op in f.code.drain(..) {
            let (value, formatter) = match op {
                Inst::Call(dst, ref name, ref args) if maps::supported(name) => {
                    maps::emit(&mut code, &mut f.regs, dst, name, args);
                    continue;
                }
                Inst::Print(v, false) | Inst::PrintNumber(v, "%llu\n") => (v, "vx_text"),
                Inst::PrintNumber(v, "%lld\n") => (v, "vx_managed_signed"),
                Inst::PrintNumber(v, "%.17g\n") => (v, "vx_managed_float"),
                _ => {
                    if let Inst::Call(_, name, _) = &mut op {
                        match name.as_str() {
                            "vx_i64_text" => *name = "vx_managed_signed".into(),
                            "vx_f64_text" => *name = "vx_managed_float".into(),
                            _ => {}
                        }
                    }
                    code.push(op);
                    continue;
                }
            };
            let text = f.regs;
            f.regs += 1;
            code.push(Inst::Call(Some(text), formatter.into(), vec![value]));
            code.push(Inst::Call(None, "puts".into(), vec![Val::Reg(text)]));
            code.push(Inst::Call(None, "vx_release".into(), vec![Val::Reg(text)]));
        }
        f.code = code;
    }
}

const SHARED: &str = concat!(
    "\n",
    include_str!("freestanding/text.s"),
    "\n",
    include_str!("freestanding/collections.s"),
);

pub fn append(text: &mut String, linux: bool) -> Result<(), String> {
    if linux {
        text.push_str(include_str!("managed_linux.s"));
        let code = format!(
            "{}\n{}\n{}",
            include_str!("freestanding/memory.s"),
            SHARED,
            include_str!("freestanding/files.s")
        );
        text.push_str(&crate::linux::assembly(&code, &[])?);
    } else {
        text.push_str("\n.text\nLmanaged_aborted:\n    b Lvx_failure\n");
        // Darwin uses Mach-O page relocations and L-prefixed local labels.
        for line in SHARED.lines() {
            let code = line.split("//").next().unwrap().trim_end();
            if code.starts_with(".section .rodata") {
                text.push_str(".section __TEXT,__const");
            } else if let Some(name) = code.strip_prefix("entry ") {
                text.push_str(".text\nhos_entry ");
                text.push_str(name);
            } else {
                let code = code.replace(".L", "Lmanaged_");
                if code.trim_start().starts_with("adrp ") {
                    text.push_str(&code);
                    text.push_str("@PAGE");
                } else if code.contains(":lo12:") {
                    text.push_str(&code.replace(":lo12:", ""));
                    text.push_str("@PAGEOFF");
                } else {
                    text.push_str(&code);
                }
            }
            text.push('\n');
        }
        text.push_str(include_str!("managed_darwin.s"));
    }
    Ok(())
}
