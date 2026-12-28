// The compiler owns both inputs to the static link. Never run a hosted
// compiler driver as the linker or add a user-specified native library.
mod abi;

use crate::ast::{self, Func, Ty};
use crate::ir::{Function, Inst};
use std::fs;
use std::path::Path;
use std::process::Command;

pub const TARGET: &str = "aarch64-linux-freestanding";

pub fn validate(funcs: &[Func]) -> ast::Res<()> {
    abi::validate(funcs)
}

// A mutable slice has the same two argument words as the compiler's internal
// bzero call. Lower the helper separately so it can't bind to user functions.
pub fn add_memory(functions: &mut Vec<Function>) -> Result<(), String> {
    if !functions
        .iter()
        .flat_map(|f| &f.code)
        .any(|i| matches!(i, Inst::Zero(..)))
    {
        return Ok(());
    }
    let report = |e: ast::Error| format!("internal zero.vel [{}] {}", e.code, e.message);
    let source = crate::parse::unit(include_str!("runtime/zero.vel"), 0).map_err(report)?;
    let [clear] = &source.funcs[..] else {
        return Err("expected one zeroing helper".into());
    };
    if clear.external
        || clear.ret != Ty::Void
        || !matches!(&clear.params[..], [p] if p.mutable && p.ty == Ty::Bytes)
    {
        return Err("invalid zeroing helper signature".into());
    }
    let mut helpers =
        crate::lower::lower(&source.funcs, &[], false, false, true).map_err(report)?;
    let [zero] = &mut helpers[..] else {
        return Err("expected one zeroing function".into());
    };
    if zero
        .code
        .iter()
        .any(|i| matches!(i, Inst::Zero(..) | Inst::Call(..) | Inst::Invoke(..)))
    {
        return Err("the zeroing helper must be a leaf function".into());
    }
    zero.name = "bzero".into();
    functions.append(&mut helpers);
    Ok(())
}

pub fn linker(source: &Path, dir: &Path) -> Result<Command, String> {
    let kernel = dir.join("entry.s");
    fs::write(&kernel, include_bytes!("freestanding.s")).map_err(|e| e.to_string())?;
    let native = cfg!(target_os = "linux");
    let mut link = Command::new(if native { "ld" } else { "ld.lld" });
    link.args([
        "-static",
        "--no-undefined",
        "--gc-sections",
        "-z",
        "noexecstack",
        "-e",
        "_start",
    ]);
    for input in [source, &kernel] {
        let object = input.with_extension("o");
        let mut assembler = if native {
            Command::new("as")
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
