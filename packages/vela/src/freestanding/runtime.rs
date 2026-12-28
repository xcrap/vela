// Build one assembler input. All ABI entries have separate sections and
// the linker discards those that the program cannot reach. The freestanding
// target keeps the leading underscore regardless of the compiler host.
fn shared(out: &mut String, asm: &str) {
    for line in asm.lines() {
        let line = line.split("//").next().unwrap().trim_end();
        if line == "_vx_sum_words:" {
            // Freestanding reductions are compiled directly from Vela.
            break;
        }
        if line.starts_with(".globl ") || line.is_empty() {
            continue;
        }
        if line.starts_with("_vx_") && line.ends_with(':') {
            out.push_str("entry ");
            out.push_str(line.trim_end_matches(':'));
        } else if line == ".section __TEXT,__const" {
            out.push_str(".section .rodata.managed,\"a\",@progbits");
        } else if let Some(prefix) = line.strip_suffix("@PAGEOFF") {
            let (op, sym) = prefix.rsplit_once(' ').unwrap();
            out.push_str(op);
            out.push_str(" :lo12:");
            out.push_str(sym);
        } else {
            out.push_str(line.trim_end_matches("@PAGE"));
        }
        out.push('\n');
    }
}

pub(super) fn assembly() -> String {
    let source = include_str!("../freestanding.s");
    let mut out = source.to_owned();
    out.push('\n');
    // Most descriptor operations are identical. Keep one implementation
    // and let both the private and public declarations target that entry.
    for line in source.lines() {
        if let Some(name) = line.strip_prefix("entry _vx_ext_os") {
            if !matches!(name, "SetOption" | "Arg") {
                out.push_str(&format!(
                    "entry _vx_host_os{name}\n    b _vx_ext_os{name}\n"
                ));
            }
        }
    }
    out.push_str(&include_str!("../hostsys_linux.s").replace("_vx_ext_os", "_vx_host_os"));
    out.push_str("\n.bss\n.p2align 3\nLhostWords: .skip 2097152\nLhostBlobs: .skip 524288\n");
    shared(&mut out, include_str!("../hostsys_cells.s"));
    out.push_str("\n.p2align 3\n.quad 0, 0\nLhostEmpty: .quad 0\n");
    shared(&mut out, include_str!("../runtime.s"));
    shared(&mut out, include_str!("../decimal.s"));
    out.push_str(concat!(
        "\n",
        include_str!("memory.s"),
        "\n",
        include_str!("text.s"),
        "\n",
        include_str!("collections.s"),
        "\n",
        include_str!("files.s"),
    ));
    out
}
