// Hosted programs using only managed values and descriptor operations can
// share the standalone ARM64 helpers. Leave other language services, native
// links and separately callable assembly on their ordinary runtime path.
use crate::ir::{Function, Inst, Val};
mod maps;
mod json;
mod services;
mod sockets;

// Prefer the already lowered standard module whenever it is imported.
pub fn portable_json(functions: &mut [Function]) {
    json::redirect(functions, |name| crate::runtime::symbol(&format!("json.{name}")));
}

pub fn supported(functions: &[Function], linux: bool) -> bool {
    // The staged Vela planner recognizes the original HTTP subset.
    // Additional hosted services need the target-specific check below.
    #[cfg(vela_bootstrap)]
    if http_subset(functions) {
        return true;
    }
    unsupported(functions, linux).is_none()
}

pub fn unsupported(functions: &[Function], linux: bool) -> Option<&str> {
    // Eligibility depends on the reachable services and target ABI.
    for op in functions.iter().flat_map(|f| &f.code) {
        let (Inst::Call(_, name, _) | Inst::Invoke(_, name, _)) = op else {
            continue;
        };
        match name.as_str() {
            n if linux && sockets::supported(n) => {}
            "vx_home" | "vx_files" | "vx_files_under" | "vx_sort_strings" | "vx_net_now"
            | "vx_net_worker_id"
            | "vx_rows_new" | "vx_rows_swap" | "vx_rows_free" if linux => {}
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
            n if crate::freestanding::helper(n).is_some() || maps::supported(n) || json::helper(n).is_some() => {}
            n if n.starts_with("vx_") && !n.starts_with("vx_user.") => return Some(n),
            _ => {}
        }
    }
    None
}

// Expand the private map ABI and route both forms of numeric output
// through the same formatter. Each temporary owns one reference.
pub fn prepare(functions: &mut Vec<Function>) -> Result<(), String> {
    json::direct(functions)?;
    sockets::add(functions)?;
    services::add(functions)?;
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
    Ok(())
}

#[cfg(vela_bootstrap)]
fn http_subset(functions: &[Function]) -> bool {
    fn observe(state: u64, event: u8, name: &str) -> u64 {
        extern "C" {
            #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_managed")]
            fn vela_managed(state: u64, event: u64, name: *const u8, len: usize) -> u64;
        }
        // SAFETY: the name remains live and the planner only reads its
        // explicit length during the call. Empty markers need no storage.
        unsafe { vela_managed(state, event.into(), name.as_ptr(), name.len()) }
    }

    let mut state = 0;
    for f in functions {
        state = observe(state, b'F', &f.name);
        for op in &f.code {
            state = match op {
                Inst::Push(..) => observe(state, b'P', ""),
                Inst::Call(_, name, _) | Inst::Invoke(_, name, _) => observe(state, b'C', name),
                _ => continue,
            };
            if state == u64::MAX {
                return false;
            }
        }
    }
    observe(state, b'E', "") == 1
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
        text.push_str(include_str!("managed/sockets.s"));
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
