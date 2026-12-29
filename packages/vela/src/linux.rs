// Experimental AArch64 ELF target. Translate the compiler's assembly and
// hand-written helpers. Only native services need the system compiler.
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
fn packages(cmd: &mut Command, sql: bool, sysroot: Option<&Path>) -> Result<(), String> {
    let deps = [(sql, "SQLite", "sqlite3.h", "sqlite3")];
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
    let root = sysroot_dir(path)?;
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
    x86: bool,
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
        Command::new(if x86 || cfg!(target_arch = "aarch64") { "cc" } else { "aarch64-linux-gnu-gcc" })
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
    .arg(source);
    if x86 {
        cmd.args(["-fno-strict-aliasing", "-march=native", "-ffp-contract=off"]);
    }
    let sql = funcs.iter().flat_map(|f| &f.code).any(
        |i| matches!(i, Inst::Call(_, name, _) | Inst::Invoke(_, name, _) if name == "vx_sql"),
    );
    let variant = if sql { "-DVX_dbserver" } else { "-DVX_server" };
    if x86 {
        cmd.arg(crate::x86::runtime::object(&runtime, source, variant)?);
    } else {
        cmd.arg(runtime);
    }
    cmd.arg(variant);
    packages(&mut cmd, sql, sysroot)?;
    Ok(cmd)
}

pub fn sysroot_dir(path: &Path) -> Result<std::path::PathBuf, String> {
    let root = path
        .canonicalize()
        .map_err(|e| format!("--sysroot {}: {e}", path.display()))?;
    if !root.is_dir() {
        return Err("--sysroot must be a target directory".into());
    }
    Ok(root)
}

// Only compiler-generated assembly is accepted. Keep the hosted PIE and
// non-executable stack, without a CRT, dynamic loader or archive search.
pub fn linker(inputs: &[&Path], pie: bool) -> Result<Command, String> {
    let linux = cfg!(target_os = "linux");
    let native = linux && cfg!(target_arch = "aarch64");
    // Keep the original Apple Silicon freestanding toolchain. The hosted
    // target uses direct GNU binutils on both native and cross hosts.
    let llvm = !linux && !pie;
    let mut link = Command::new(if llvm {
        "ld.lld"
    } else if native {
        "ld"
    } else {
        "aarch64-linux-gnu-ld"
    });
    link.args(["-static", "--no-undefined", "--gc-sections", "-z", "noexecstack", "-e", "_start"]);
    if pie {
        link.args(["-pie", "--no-dynamic-linker", "-z", "text", "-z", "relro", "-z", "now"]);
    }
    for input in inputs {
        let object = input.with_extension("o");
        let mut assembler = if !llvm {
            Command::new(if native { "as" } else { "aarch64-linux-gnu-as" })
        } else {
            let mut clang = Command::new("clang");
            clang.args(["--target=aarch64-linux-gnu", "-c"]);
            clang
        };
        let status = assembler
            .arg(input)
            .arg("-o")
            .arg(&object)
            .status()
            .map_err(|e| format!("cannot run Linux ARM64 assembler: {e}"))?;
        if !status.success() {
            return Err(format!("cannot assemble {}", input.display()));
        }
        link.arg(object);
    }
    Ok(link)
}

// Accept a deliberate executable path only. Never search the source tree,
// current project or PATH for a program that can replace the linker.
pub fn vela_linker(path: &Path, source: &Path) -> Result<Command, String> {
    if !path.is_absolute() || !path.is_file() {
        return Err("VELA_LINKER must name an absolute path to the Vela ELF linker".into());
    }
    let mut cmd = if cfg!(all(target_os = "linux", target_arch = "aarch64")) {
        Command::new(path)
    } else {
        let mut runner = Command::new("qemu-aarch64");
        runner.arg(path);
        runner
    };
    cmd.arg(source);
    Ok(cmd)
}
