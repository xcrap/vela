// Hosted programs using only managed values and descriptor operations can
// share the standalone ARM64 helpers. Leave other language services, native
// links and separately callable assembly on their ordinary runtime path.
use crate::ir::{Function, Inst};

#[cfg(not(vela_bootstrap))]
pub fn supported(functions: &[Function]) -> bool {
    let mut needs_values = false;
    let mut http = false;
    for f in functions {
        let name = f.name.strip_prefix("vx_user.").unwrap_or(&f.name);
        if name.starts_with("http.") {
            http = true;
            break;
        }
    }
    for op in functions.iter().flat_map(|f| &f.code) {
        if matches!(op, Inst::Push(..)) {
            needs_values = true;
        }
        let (Inst::Call(_, name, _) | Inst::Invoke(_, name, _)) = op else {
            continue;
        };
        match name.as_str() {
            n if n.starts_with("vx_host_os") => needs_values = true,
            "vx_retain"
            | "vx_release"
            | "vx_contains"
            | "vx_equal"
            | "vx_concat"
            | "vx_text"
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
            | "vx_strings_join_into"
            | "vx_hex_encode"
            | "vx_hex_decode"
            | "vx_scan_integer"
            | "vx_scan_utf8" => needs_values = true,
            n if n.starts_with("vx_") && !n.starts_with("vx_user.") => return false,
            _ => {}
        }
    }
    http && needs_values
}

#[cfg(vela_bootstrap)]
pub fn supported(functions: &[Function]) -> bool {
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
        // This is the hosted ABI. Keep the system's startup, allocator and
        // C library, but no C translation unit or HTTP-specific archive.
        let code = format!(
            "{}\n{}\n{}",
            include_str!("managed_linux.s"),
            SHARED,
            include_str!("freestanding/files.s").replace("entry _puts", "entry _vx_line")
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
