// Experimental AArch64 ELF target. Translate the compiler's assembly and
// hand-written helpers only. The C runtime is compiled for the target ABI.
use crate::ir::{Function, Inst};
use std::collections::HashSet;
use std::path::Path;
use std::process::Command;

pub const TARGET: &str = "aarch64-linux-gnu";

pub fn assembly(darwin: &str, funcs: &[Function]) -> Result<String, String> {
    let users: HashSet<_> = funcs.iter().map(|f| f.name.as_str()).collect();
    let mut result = String::new();
    for line in darwin.lines() {
        let line = line.split("//").next().unwrap().trim_end();
        if line.is_empty() {
            continue;
        }
        if line == ".section __TEXT,__const" {
            result.push_str(".section .rodata\n");
            continue;
        }
        // String literals from programs use .byte. The hand-written helpers
        // use .ascii and .asciz, which should never undergo symbol rewriting.
        if line.trim_start().starts_with(".asci") {
            result.push_str(line);
            result.push('\n');
            continue;
        }
        if line.trim() == "bl _snprintf" {
            // numbers.s stores its floating variadic argument at [sp].
            result.push_str("    ldr d0, [sp]\n");
        }
        for word in line.split_inclusive(char::is_whitespace) {
            let item = word.trim_end();
            let text = item.trim_end_matches(':');
            let off = text.ends_with("@PAGEOFF");
            let name = text.trim_end_matches("@PAGEOFF").trim_end_matches("@PAGE");
            if off {
                result.push_str(":lo12:");
            }
            if let Some(symbol) = name.strip_prefix('_') {
                // Keep all user symbols separate from glibc and crt names.
                if symbol == "main" {
                    result.push_str("vx_linux_entry");
                } else {
                    if users.contains(symbol) && !symbol.starts_with("vx_user.") {
                        result.push_str("vx_user.");
                    }
                    result.push_str(symbol);
                }
            } else {
                result.push_str(name);
            }
            result.push_str(&word[text.len()..]);
        }
        result.push('\n');
    }
    result.push_str(".section .note.GNU-stack,\"\",%progbits\n");
    Ok(result)
}

// Keep Zig's target libc and compiler headers. Add only explicitly supplied
// target dependencies, never the build host's package directories.
fn packages(cmd: &mut Command, funcs: &[Function], sysroot: Option<&Path>) -> Result<(), String> {
    let (mut sql, mut curl, mut extended) = (false, false, false);
    for inst in funcs.iter().flat_map(|f| &f.code) {
        if let Inst::Call(_, name, _) | Inst::Invoke(_, name, _) = inst {
            match name.as_str() {
                "vx_sql" => sql = true,
                "vx_http_get" | "vx_http_post" => curl = true,
                "vx_http_serve" => {}
                n if n.starts_with("vx_http_") => extended = true,
                _ => {}
            }
        }
    }
    if curl && !extended {
        cmd.arg("-DVX_SIMPLE_CLIENT");
    }
    cmd.arg(match (sql, curl || extended) {
        (true, true) => "-DVX_full",
        (false, true) => "-DVX_web",
        (true, false) => "-DVX_dbserver",
        (false, false) => "-DVX_server",
    });
    let deps = [
        (sql, "SQLite", "sqlite3.h", "sqlite3"),
        (
            curl || extended,
            "the libcurl HTTP client",
            "curl/curl.h",
            "curl",
        ),
        (
            extended,
            "the HTTP WebSocket handshake",
            "openssl/sha.h",
            "crypto",
        ),
    ];
    let Some(path) = sysroot else {
        for (used, package, _, lib) in deps {
            if used && cfg!(target_os = "linux") {
                cmd.arg(format!("-l{lib}"));
            } else if used {
                return Err(format!(
                    "{TARGET} needs --sysroot DIR with {package} development files"
                ));
            }
        }
        return Ok(());
    };
    let root = path
        .canonicalize()
        .map_err(|e| format!("--sysroot {}: {e}", path.display()))?;
    if !root.is_dir() {
        return Err("--sysroot must be a target directory".into());
    }
    let usr = root.join("usr");
    let headers = [usr.join("include").join(TARGET), usr.join("include")];
    let libraries = [
        usr.join("lib").join(TARGET),
        usr.join("lib64"),
        usr.join("lib"),
    ];
    for dir in headers.iter().filter(|d| d.is_dir()) {
        cmd.arg("-idirafter").arg(dir);
    }
    for dir in libraries.iter().filter(|d| d.is_dir()) {
        cmd.arg("-L").arg(dir);
    }
    for (used, package, header, lib) in deps {
        if !used {
            continue;
        }
        if !headers.iter().any(|d| d.join(header).is_file()) {
            return Err(format!(
                "{package} needs {header} in --sysroot {}",
                root.display()
            ));
        }
        let name = format!("lib{lib}.so");
        if !libraries.iter().any(|d| d.join(&name).is_file()) {
            return Err(format!(
                "{package} needs {name} in --sysroot {}",
                root.display()
            ));
        }
        cmd.arg(format!("-l{lib}"));
    }
    Ok(())
}

pub fn compiler(
    source: &Path,
    funcs: &[Function],
    sysroot: Option<&Path>,
) -> Result<Command, String> {
    let compiler = std::env::current_exe().map_err(|e| e.to_string())?;
    let root = compiler
        .parent()
        .and_then(Path::parent)
        .ok_or("missing compiler checkout")?;
    let runtime = root.join("packages/vela/src/core.c");
    if !runtime.is_file() {
        return Err("Linux builds require the Vela runtime sources beside the checkout".into());
    }
    let mut cmd = if cfg!(target_os = "linux") && sysroot.is_none() {
        Command::new("cc")
    } else {
        let mut zig = Command::new("zig");
        zig.args([
            "cc",
            "-target",
            // Debian 13 packages reference glibc 2.38 (e.g. fmod). Keep
            // the older Zig baseline for self-contained builds.
            if sysroot.is_some() {
                "aarch64-linux-gnu.2.38"
            } else {
                TARGET
            },
            "-Wno-unused-command-line-argument",
        ]);
        zig
    };
    cmd.args([
        "-O3",
        "-fPIE",
        "-pie",
        "-ffunction-sections",
        "-fdata-sections",
        "-Wl,--gc-sections",
        "-g0",
    ])
    .arg(source)
    .arg(runtime);
    packages(&mut cmd, funcs, sysroot)?;
    if crate::runtime_http::needs_transport(funcs) {
        cmd.arg("-DVX_service")
            .arg(crate::runtime_http::transport_archive(true)?)
            .args(["-pthread", "-ldl", "-lm", "-lrt", "-lutil"]);
        if sysroot.is_some() {
            // Zig does not implicitly link the Rust standard library's
            // unwinder. Use the runtime SONAME from the GNU target only.
            cmd.arg("-l:libgcc_s.so.1");
        }
    }
    Ok(cmd)
}
