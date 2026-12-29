// Cache only the hosted x86-64 C runtime. The preprocessor includes all
// runtime, package and system headers plus compiler and CPU macros (-dD).
// Compile that same snapshot even if a source changes during the build.
use std::collections::hash_map::DefaultHasher;
use std::fs;
use std::hash::{Hash, Hasher};
use std::path::{Path, PathBuf};
use std::process::Command;

const FLAGS: &[&str] = &[
    "-O3",
    "-march=native",
    "-ffp-contract=off",
    "-fno-strict-aliasing",
    "-fPIE",
    "-ffunction-sections",
    "-fdata-sections",
    "-g0",
];

pub fn object(runtime: &Path, source: &Path, variant: &str) -> Result<PathBuf, String> {
    // Bootstrap executables see the same packages through a staging symlink.
    let core = runtime.canonicalize().map_err(|e| e.to_string())?;
    let root = core.ancestors().nth(4).ok_or("missing compiler checkout")?;
    let input = Command::new("cc")
        .args(FLAGS)
        .arg(variant)
        .args(["-E", "-dD"])
        .arg(&core)
        .output()
        .map_err(|e| format!("cannot preprocess runtime: {e}"))?;
    if !input.status.success() {
        return Err(format!(
            "cannot preprocess runtime: {}",
            String::from_utf8_lossy(&input.stderr)
        ));
    }
    let mut hash = DefaultHasher::new();
    FLAGS.hash(&mut hash);
    variant.hash(&mut hash);
    hash.write(&input.stdout);
    let cached = root.join(format!(".build/runtime-x86-{:016x}.o", hash.finish()));
    if cached.is_file() {
        return Ok(cached);
    }
    // The program's private build directory is writable even if the
    // checkout is read-only. Publish the object atomically when possible.
    let snapshot = source.with_extension("i");
    let object = source.with_extension("o");
    fs::write(&snapshot, input.stdout).map_err(|e| e.to_string())?;
    let status = Command::new("cc")
        .args(FLAGS)
        .arg("-c")
        .arg(snapshot)
        .arg("-o")
        .arg(&object)
        .status()
        .map_err(|e| format!("cannot compile runtime: {e}"))?;
    if !status.success() {
        return Err("runtime compilation failed".into());
    }
    let data = fs::read(&object).map_err(|e| e.to_string())?;
    let _ = crate::publish(&cached, &data, false);
    Ok(object)
}
