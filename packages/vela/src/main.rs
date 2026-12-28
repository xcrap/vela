mod arm;
mod ast;
mod inspect;
mod ir;
mod lower;
mod link;
mod linux;
mod opt;
mod parse;
mod project;
mod runtime_http;
#[cfg(not(target_os = "linux"))]
mod runtime;
#[cfg(target_os = "linux")]
mod runtime {
    // All user symbols are distinct from libc, without using Darwin's
    // generated runtime symbol list on the Linux host.
    pub fn symbol(name: &str) -> String {
        if name == "main" { name.to_owned() } else { format!("vx_user.{name}") }
    }
}
use std::os::unix::fs::DirBuilderExt;
use std::{
    env, fs,
    io::Write,
    path::{Path, PathBuf},
    process::{Command, ExitCode},
};

const HELP: &str = "vela 0.6.0-dev · native compiler for ARM64

  vela run   FILE [--native FILE.link] [-- ARGS...]  Compile, link and run in a temporary directory
  vela build FILE [--native FILE.link] [-o EXE]     Build a standalone executable (default FILE without .vel)
  vela build FILE --target aarch64-linux-gnu [--sysroot DIR] [--native FILE.link] -o EXE   Cross-build for Linux ARM64 with Zig (experimental)
  vela bootstrap             Rebuild the compiler with a Vela scanner and compare assembly
  vela asm   FILE [-o FILE.s]  Write assembly (stdout by default)
  vela check FILE [--json]     Validate a program or library
  vela map FILE [--json]       Inspect signatures, modules and caller relationships
  vela tokens [OPTIONS]       Show local AI usage and costs
  vela web COMMAND            Scaffold, migrate and serve web apps
  vela agent [--root DIR]      Serve read-only Vela tools over MCP stdio
  vela test                    Run compiler and native language tests
  vela bench [--json PATH]     Compare Vela, Blood and Rust
  vela verify [--json PATH]    Run tests and require wins against both rivals";

fn quote(text: &str) -> String {
    let mut s = String::from("\"");
    for c in text.chars() {
        match c {
            '"' => s.push_str("\\\""),
            '\\' => s.push_str("\\\\"),
            c if c.is_control() => s.push_str(&format!("\\u{:04x}", c as u32)),
            c => s.push(c),
        }
    }
    s.push('"');
    s
}
fn diagnose(file: &str, src: &str, error: ast::Error, json: bool) {
    let before = &src[..error.pos];
    let line = before.matches('\n').count() + 1;
    let col = before.rsplit('\n').next().unwrap().chars().count() + 1;
    if json {
        println!("{{\"ok\":false,\"file\":{},\"line\":{line},\"column\":{col},\"code\":{},\"message\":{}}}",quote(file),quote(error.code),quote(&error.message));
    } else {
        eprintln!("{file}:{line}:{col} [{}] {}", error.code, error.message);
        if let Some(s) = src.lines().nth(line - 1) {
            eprintln!("  {s}\n  {}^", " ".repeat(col - 1));
        }
    }
}

struct Temp(PathBuf);
impl Temp {
    fn new() -> Result<Self, String> {
        let dir = env::temp_dir().join(format!(
            "vela-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos()
        ));
        fs::DirBuilder::new()
            .mode(0o700)
            .create(&dir)
            .map_err(|e| e.to_string())?;
        Ok(Temp(dir))
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

// Write beside the destination, then atomically replace it. A failed transfer
// cannot truncate an older executable or mutate a different hard link.
fn publish(path: &Path, data: &[u8], executable: bool) -> Result<(), String> {
    use std::os::unix::fs::OpenOptionsExt;
    let temp = path.with_file_name(format!(".vela-{}.tmp", std::process::id()));
    let mut file = fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .mode(if executable { 0o755 } else { 0o644 })
        .open(&temp)
        .map_err(|e| format!("{}: {e}", path.display()))?;
    if let Err(e) = file.write_all(data).and_then(|_| fs::rename(&temp, path)) {
        let _ = fs::remove_file(temp);
        return Err(format!("{}: {e}", path.display()));
    }
    Ok(())
}

fn driver() -> Result<u8, String> {
    let args: Vec<_> = env::args().skip(1).collect();
    let cmd = args.first().map(String::as_str).unwrap_or("--help");
    match cmd {
        "--help" | "-h" | "help" => {
            println!("{HELP}");
            return Ok(0);
        }
        "--version" | "-V" => {
            let os = if cfg!(target_os = "linux") { "Linux" } else { "macOS" };
            println!("vela 0.6.0-dev (arm64 {os})");
            return Ok(0);
        }
        "run" | "check" | "build" | "asm" | "map" => {}
        _ => return Err(format!("unknown command '{cmd}'. See --help")),
    }
    let file = args.get(1).ok_or("expected an input path")?;
    let mut output = None;
    let mut json = false;
    let mut run_args: &[String] = &[];
    let mut options = &args[2..];
    let mut explicit_target = false;
    if let [flag, target, rest @ ..] = options {
        if cmd == "build" && flag == "--target" {
            if target != linux::TARGET {
                return Err(format!("unsupported target '{target}'. Try {}", linux::TARGET));
            }
            explicit_target = true;
            options = rest;
        }
    }
    let mut sysroot = None;
    if let [flag, path, rest @ ..] = options {
        if flag == "--sysroot" {
            if !explicit_target {
                return Err("--sysroot requires --target aarch64-linux-gnu".into());
            }
            sysroot = Some(Path::new(path));
            options = rest;
        }
    }
    let mut native = None;
    if matches!(cmd, "run" | "build") {
        if let [flag, file, rest @ ..] = options {
            if flag == "--native" {
                native = Some(link::Link::load(Path::new(file))?);
                options = rest;
            }
        }
    }
    if explicit_target && !matches!(options, [flag, _] if flag == "-o") {
        return Err("Linux builds require an explicit -o EXE destination".into());
    }
    match options {
        [flag, rest @ ..] if cmd == "run" && flag == "--" => run_args = rest,
        [] => {}
        [flag] if flag == "--json" && matches!(cmd, "check" | "map") => json = true,
        [flag, path] if flag == "-o" && matches!(cmd, "asm" | "build") => {
            output = Some(PathBuf::from(path))
        }
        _ => return Err(format!("invalid options for '{cmd}'. See --help")),
    }
    let mut project = project::Project::new();
    let mut funcs = match project.load(file).and_then(|_| {
        lower::lower(
            &project.funcs,
            &project.records,
            matches!(cmd, "run" | "build"),
            native.is_some(),
        )
    }) {
        Ok(x) => x,
        Err(mut e) => {
            let (path, source, pos) = project.location(e.pos);
            e.pos = pos;
            diagnose(path, source, e, json);
            return Ok(1);
        }
    };
    if cmd == "map" {
        inspect::map(&project, &funcs, json);
        return Ok(0);
    }
    if cmd == "check" {
        if json {
            println!("{{\"ok\":true,\"functions\":{}}}", project.funcs.len())
        } else {
            println!("OK  {file}  ({} functions)", project.funcs.len())
        }
        return Ok(0);
    }
    // A standalone program has only one entry point. Keep any transitive
    // calls and function addresses as well, including checked callbacks.
    // Assembly and native adapters can have external callers.
    if cmd != "asm" && native.is_none() {
        runtime_http::retain_used(&mut funcs, |name| name == "main");
    } else if project.modules.iter().any(|m| m.path == "@std/http.vel") {
        runtime_http::retain_used(&mut funcs, |name| !name.starts_with("http."));
    }
    let linux = explicit_target || cfg!(target_os = "linux");
    let mut assembly = arm::generate(&funcs, linux)?;
    if linux {
        assembly = linux::assembly(&assembly, &funcs)?;
    }
    #[cfg(not(target_os = "linux"))]
    let runtime_object = if linux {
        None
    } else {
        runtime::append(&mut assembly, &funcs, cmd != "asm" && native.is_none())
    };
    if cmd == "build" && output.is_none() {
        let path = Path::new(file);
        output = Some(if path.extension().is_some() {
            path.with_extension("")
        } else {
            PathBuf::from(format!("{file}.out"))
        });
    }
    if let Some(out) = &output {
        use std::os::unix::fs::MetadataExt;
        if out
            .extension()
            .is_some_and(|s| s.eq_ignore_ascii_case("vel"))
        {
            return Err("output cannot be a .vel source file".into());
        }
        if let Ok(existing) = fs::symlink_metadata(out) {
            if !existing.file_type().is_file() {
                return Err("output must be a regular file, not a link or directory".into());
            }
            let compiler = env::current_exe().map_err(|e| e.to_string())?;
            let mut protected = vec![PathBuf::from(file), compiler.clone()];
            if let Some(link) = &native {
                protected.push(link.manifest.clone());
                protected.extend(link.inputs.iter().cloned());
            }
            if let Some(root) = compiler.parent().and_then(Path::parent) {
                protected.push(root.join("vela"));
            }
            for path in protected {
                if let Ok(a) = fs::metadata(path) {
                    if (a.dev(), a.ino()) == (existing.dev(), existing.ino()) {
                        return Err("output conflicts with the source or compiler. Choose another path with -o".into());
                    }
                }
            }
            if cmd == "build" && options.is_empty() {
                let mut magic = [0u8; 4];
                use std::io::Read;
                if fs::File::open(out)
                    .and_then(|mut f| f.read_exact(&mut magic))
                    .is_err()
                    || magic != if linux { *b"\x7fELF" } else { [0xcf, 0xfa, 0xed, 0xfe] }
                {
                    return Err(
                        "default output already exists. Choose a different path with -o".into(),
                    );
                }
            }
        }
    }
    if cmd == "asm" {
        if let Some(out) = output {
            publish(&out, assembly.as_bytes(), false)?
        } else {
            std::io::stdout()
                .write_all(assembly.as_bytes())
                .map_err(|e| e.to_string())?
        }
        return Ok(0);
    }
    let dir = Temp::new()?;
    let source = dir.0.join("program.s");
    let exe = dir.0.join("program");
    fs::write(&source, &assembly).map_err(|e| e.to_string())?;
    let mut clang = if linux {
        linux::compiler(&source, &funcs, sysroot)?
    } else {
        let mut cmd = Command::new("/usr/bin/clang");
        cmd.arg("-arch").arg("arm64").arg(&source);
        #[cfg(not(target_os = "linux"))]
        if let Some(bytes) = runtime_object {
            let path = dir.0.join("runtime.o");
            fs::write(&path, bytes).map_err(|e| e.to_string())?;
            cmd.arg(path).arg("-Wl,-dead_strip");
        }
        #[cfg(not(target_os = "linux"))]
        if runtime::needs_transport(&funcs) { runtime::link_transport(&mut cmd)?; }
        cmd
    };
    if let Some(link) = native {
        link.apply(&mut clang, &dir.0)?;
    }
    let compiler = clang.get_program().to_string_lossy().into_owned();
    let status = clang.arg("-o")
        .arg(&exe)
        .status()
        .map_err(|e| format!("cannot run {compiler}: {e}"))?;
    if !status.success() {
        return Err("assembly or linking failed".into());
    }
    if let Some(dest) = output {
        publish(&dest, &fs::read(&exe).map_err(|e| e.to_string())?, true)?;
        println!("Built {}", dest.display());
        Ok(0)
    } else {
        let status = Command::new(&exe)
            .args(run_args)
            .status()
            .map_err(|e| e.to_string())?;
        Ok(status.code().unwrap_or(1) as u8)
    }
}
fn main() -> ExitCode {
    match driver() {
        Ok(n) => ExitCode::from(n),
        Err(e) => {
            eprintln!("vela: {e}");
            ExitCode::FAILURE
        }
    }
}
