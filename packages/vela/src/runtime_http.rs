use crate::ir::{Function, Inst};
use std::collections::{HashMap, HashSet};

pub fn retain_used(functions: &mut Vec<Function>, root: impl Fn(&str) -> bool) {
    let ids: HashMap<_, _> = functions
        .iter()
        .enumerate()
        .map(|(i, f)| (f.name.as_str(), i))
        .collect();
    let mut pending: Vec<_> = (0..functions.len())
        .filter(|&i| {
            // Root predicates use source names. The native Linux compiler
            // prefixes user symbols, including the bundled HTTP module.
            let name = functions[i].name.as_str();
            #[cfg(target_os = "linux")]
            let name = name.strip_prefix("vx_user.").unwrap_or(name);
            root(name)
        })
        .collect();
    let mut keep = HashSet::new();
    while let Some(i) = pending.pop() {
        if !keep.insert(i) {
            continue;
        }
        for inst in &functions[i].code {
            // Direct calls already carry their emitted symbol. A callback
            // keeps its source name for inspection until assembly emission.
            let callee = match inst {
                Inst::Call(_, name, _) | Inst::Invoke(_, name, _) => ids.get(name.as_str()),
                Inst::FunctionAddress(_, name) => ids.get(crate::runtime::symbol(name).as_str()),
                _ => None,
            };
            if let Some(&j) = callee {
                pending.push(j);
            }
        }
    }
    let mut index = 0;
    functions.retain(|_| {
        index += 1;
        keep.contains(&(index - 1))
    });
}

// Look at checked calls, never source text or identifiers in the user's files.
pub fn needs_transport(functions: &[Function]) -> bool {
    functions.iter().flat_map(|f| &f.code).any(|i| {
        matches!(i, Inst::Invoke(_, name, _) if name == "vx_http_listen_tls"
            || name == "vx_http_listen_concurrent" || name == "vx_http_run_policy_v2")
    })
}

// Cargo serializes builds in this target directory. Only a concurrent
// listener or run call can request this optional native dependency.
pub fn transport_archive(linux: bool) -> Result<std::path::PathBuf, String> {
    use std::{env, process::Command};
    if linux {
        // Explicit opt-in for offline Linux builds and isolated test guests.
        if let Some(value) = env::var_os("VELA_LINUX_HTTP_ARCHIVE") {
            let path = std::path::PathBuf::from(value);
            if !path.is_absolute() || !path.is_file() || path.extension().is_none_or(|x| x != "a") {
                return Err("VELA_LINUX_HTTP_ARCHIVE must name an absolute path to a trusted Linux .a archive".into());
            }
            return Ok(path);
        }
    }
    let compiler = env::current_exe().map_err(|e| e.to_string())?;
    let build = compiler
        .parent()
        .ok_or("cannot locate the Vela build folder")?;
    let root = build.parent().ok_or("cannot locate the Vela workspace")?;
    let mut target = build.join("http-transport");
    let mut cargo = Command::new("cargo");
    cargo
        .current_dir(root.join("packages/vela-http/transport"))
        .args(["build", "--release", "--locked", "--quiet", "--target-dir"])
        .arg(&target);
    let cross = linux && !cfg!(target_os = "linux");
    if cross {
        let triple = "aarch64-unknown-linux-gnu";
        cargo
            .args(["--target", triple])
            .env(
                "CC_aarch64_unknown_linux_gnu",
                root.join("tools/linux/zig-cc.sh"),
            )
            .env(
                "AR_aarch64_unknown_linux_gnu",
                root.join("tools/linux/zig-ar.sh"),
            );
        target.push(triple);
    } else if !linux {
        // Avoid defaulting dependency build scripts to a newer SDK.
        let macos = env::var("MACOSX_DEPLOYMENT_TARGET").unwrap_or_else(|_| "14.0".into());
        cargo.env("MACOSX_DEPLOYMENT_TARGET", macos);
    }
    let status = cargo
        .status()
        .map_err(|e| format!("native HTTP servers require Cargo: {e}"))?;
    if !status.success() {
        let help = if cross {
            ". Install the aarch64-unknown-linux-gnu Rust target and Zig"
        } else {
            ""
        };
        return Err(format!("could not build the native HTTP transport{help}"));
    }
    Ok(target.join("release/libvela_http_transport.a"))
}
