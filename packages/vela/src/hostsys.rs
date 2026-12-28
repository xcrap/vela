// Reuse freestanding syscall adapters as complete assembly entries. The
// hosted runtime owns process startup, argv, allocation and libc symbols.
// Its option allowlist adds IPV6_V6ONLY alongside SO_REUSEADDR.
fn linux_syscalls() -> String {
    let mut code = String::new();
    let mut emit = false;
    for line in include_str!("freestanding.s").lines() {
        let directive = line.split("//").next().unwrap().trim();
        if let Some(entry) = directive.strip_prefix("entry ") {
            if entry == "_calloc" {
                break;
            }
            emit = !matches!(entry, "_start" | "_vx_ext_osArg" | "_vx_ext_osSetOption");
        } else if directive.starts_with(".macro ") {
            emit = true;
        }
        if emit {
            code.push_str(line);
            code.push('\n');
        }
    }
    code.push_str(include_str!("hostsys_linux.s"));
    code.replace("_vx_ext_os", "vx_host_os")
        .replace("_exit", "vx_host_exit")
        .replace("_write", "vx_host_write")
}

pub fn append(text: &mut String, linux: bool) {
    let cells = concat!(
        include_str!("hostsys_cells.s"),
        "\n.p2align 3\n.quad 0, 0\nLhostEmpty: .quad 0\n"
    );
    text.push('\n');
    if linux {
        text.push_str(&linux_syscalls());
        text.push_str("\n.bss\n.p2align 3\nLhostWords: .skip 2097152\nLhostBlobs: .skip 524288\n");
        text.push_str(&crate::linux::assembly(cells, &[]).expect("hosted cell adapters"));
    } else {
        text.push_str(&include_str!("hostsys_darwin.s").replace("_vx_ext_os", "_vx_host_os"));
        text.push_str("\n.zerofill __DATA,__bss,LhostWords,2097152,3\n.zerofill __DATA,__bss,LhostBlobs,524288,3\n");
        text.push_str(cells);
    }
}
