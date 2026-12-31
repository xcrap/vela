mod arm;
mod x86;
mod driver;
mod ast;
mod explain;
mod fix;
mod freestanding;
mod inspect;
mod ir;
mod lower;
mod link;
mod linux;
mod opt;
mod origins;
mod parse;
mod position;
mod project;
mod reachability;
use reachability::Roots;
mod wasm;
mod portable;
mod recover;
mod report;
mod hostsys;
mod managed;
mod names;
#[cfg(vela_bootstrap)]
mod names_stage;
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

const HELP: &str = "vela 0.9.0-dev · native compiler for ARM64 and Linux x86-64

  vela run   FILE [--native FILE.link] [-- ARGS...]  Compile, link and run in a temporary directory
  vela build FILE [--native FILE.link] [-o EXE]     Build a standalone executable (default FILE without .vel)
  vela build FILE --no-foreign [-o EXE]   Require the standalone Linux runtime, rejecting foreign services
  vela build FILE --target aarch64-linux-gnu [--sysroot DIR] [--native FILE.link] -o EXE   Build for Linux ARM64 (experimental)
  vela build FILE --target aarch64-linux-freestanding -o EXE   Link a static Linux ARM64 executable without libc
  vela build FILE --target wasm32-unknown-unknown -o FILE.wasm   Export a standalone WebAssembly library (experimental)
  vela bootstrap-link        Rebuild and compare the Vela Linux assembler/linker twice
  vela bootstrap             Build and verify both Vela stages (use VELA_STAGE=1 or 2)
  vela rebuild               Rebuild the modules against a verified host without rustc
  vela asm   FILE [-o FILE.s]  Write assembly (stdout by default)
  vela asm   FILE --no-runtime [-o FILE.s]  Emit Linux ARM64 functions, traps and literals only
  vela check FILE [--json]     Validate a program or library and list every independent error
  vela fix   FILE [--write]    Show exact fixes as a diff, or apply them
  vela brief FILE [--module NAME | --symbol NAME] [--entry FILE] [--json]
                              Show what an edit to one file needs to know
  vela map FILE [--module NAME [--offset N] | --symbol NAME] [--limit BYTES] [--json]
                              Inspect signatures, modules and caller relationships
  vela explain FILE [--json]   Show missed optimizations and the source changes that allow them
  vela primer                  Print a one-page language guide for coding agents
  vela tokens [OPTIONS]       Show local AI usage and costs
  vela web COMMAND            Scaffold, migrate and serve web apps
  vela agent [--root DIR]      Serve read-only Vela tools over MCP stdio
  vela test                    Run compiler and native language tests
  vela bench [--json PATH]     Compare Vela, Blood and Rust
  vela verify [--json PATH]    Run tests and require wins against both rivals";

#[cfg(vela_bootstrap)]
fn quote(text: &str) -> String {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_quote_json")]
        fn vela_quote_json(src: *const u8, len: usize, out: *mut u8, capacity: usize) -> usize;
    }
    // Each byte can expand to six ASCII bytes, plus the two quotes.
    let capacity = text.len().checked_mul(6).and_then(|n| n.checked_add(2))
        .expect("quoted JSON string too large");
    let mut out = vec![0; capacity];
    // SAFETY: the two disjoint slices remain live for this call and do not escape.
    let used = unsafe { vela_quote_json(text.as_ptr(), text.len(), out.as_mut_ptr(), out.len()) };
    assert!((2..=capacity).contains(&used));
    out.truncate(used);
    String::from_utf8(out).expect("JSON quoting preserves UTF-8")
}

#[cfg(not(vela_bootstrap))]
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
    let mut args: Vec<_> = env::args().skip(1).collect();
    // A build policy shared by the independent seed and stage parsers.
    // Accept it only immediately after the source, never in program args.
    let strict = matches!(args.first().map(String::as_str), Some("build" | "run"))
        && args.get(2).is_some_and(|s| s == "--no-foreign");
    if strict {
        args.remove(2);
        if args.iter().skip(2).take_while(|s| s.as_str() != "--").any(|s| s == "--native" || s == "--sysroot") {
            return Err("--no-foreign excludes --native and --sysroot".into());
        }
    }
    // Application targets use the checked register IR, before architecture-specific
    // optimizations. They have a main and an explicit destination, like native builds.
    let application = if args.first().map(String::as_str) == Some("build")
        && args.get(2).map(String::as_str) == Some("--target")
        && matches!(args.get(3).map(String::as_str), Some("wasm32-vela" | "x86_64-windows-gnu"))
    {
        if strict || args.len() != 6 || args[4] != "-o" {
            return Err("application targets require -o FILE and exclude --native".into());
        }
        let name = args[3].clone();
        args.drain(2..4);
        Some(name)
    } else {
        None
    };
    let cmd = args.first().map(String::as_str).unwrap_or("--help");
    match cmd {
        "--help" | "-h" | "help" => {
            println!("{HELP}");
            return Ok(0);
        }
        "--version" | "-V" => {
            let os = if cfg!(target_os = "linux") { "Linux" } else { "macOS" };
            let arch = if cfg!(target_arch = "x86_64") { "x86_64" } else { "arm64" };
            println!("vela 0.9.0-dev ({arch} {os})");
            return Ok(0);
        }
        "fix" => return fix::run(&args[1..]),
        "brief" => return inspect::brief::command(&args[1..]),
        "primer" => {
            print!("{}", include_str!("../../../docs/primer.md"));
            return Ok(0);
        }
        "map" if inspect::select::selects(&args[1..]) => return inspect::select::command(&args[1..]),
        "run" | "check" | "build" | "asm" | "map" | "explain" => {}
        _ => return Err(format!("unknown command '{cmd}'. See --help")),
    }
    use driver::Target;
    let driver::Plan {
        file, target, mut output, json, run_args, sysroot, native, needs_main,
        trusted, optimize, standalone, default_output,
    } = driver::parse(cmd, &args)?;
    // Strict builds use the standalone ABI even when the reference host
    // normally emits native Linux x86-64 programs.
    let target = if strict && target == Target::LinuxX86 { Target::LinuxArm } else { target };
    let x86 = target == Target::LinuxX86;
    let linux = matches!(target, Target::LinuxArm | Target::LinuxX86 | Target::Freestanding);
    if strict && !matches!(target, Target::LinuxArm | Target::Freestanding) {
        return Err("--no-foreign requires a Linux ARM64 executable".into());
    }
    let bare = target == Target::Freestanding;
    let freestanding_build = bare && needs_main;
    if cmd == "explain" {
        explain::start();
    }
    let mut project = project::Project::new();
    let mut funcs = match project.load(file).and_then(|_| {
        if freestanding_build {
            freestanding::validate(&project.funcs)?;
        }
        let portable = application.is_none() && standalone && !x86
            && (linux || project.modules.iter().any(|m| m.path == "@std/http.vel"));
        lower::with_runtime(
            &project.funcs,
            &project.records,
            &project.names,
            needs_main,
            trusted,
            optimize && application.is_none(),
            portable,
        )
    }) {
        Ok(x) => x,
        Err(e) => {
            let options = recover::Options {
                executable: needs_main,
                trusted,
            };
            report::failure(&project, file, e, options, json);
            return Ok(1);
        }
    };
    if cmd == "map" {
        inspect::map(&project, &funcs, json);
        return Ok(0);
    }
    if cmd == "explain" {
        explain::report(&project, &funcs, file, json);
        return Ok(0);
    }
    if cmd == "check" {
        if json {
            println!("{{\"ok\":true,\"functions\":{}}}", project.funcs.len())
        } else {
            println!("OK  {}  ({} functions)", inspect::text::clean(file, inspect::text::PATH), project.funcs.len())
        }
        return Ok(0);
    }
    if default_output {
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
            if default_output {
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
    if let Some(name) = application {
        reachability::retain_used(&mut funcs, Roots::Main);
        let bytes = portable::build(&funcs, &name)?;
        let dest = output.expect("application destination");
        publish(&dest, &bytes, name == "x86_64-windows-gnu")?;
        println!("Built {}", inspect::text::clean(&dest.display().to_string(), usize::MAX));
        return Ok(0);
    }
    if target == Target::Wasm {
        let bytes = match wasm::generate(&project.funcs, funcs) {
            Ok(bytes) => bytes,
            Err(error) => {
                report::alone(&project, error, false);
                return Ok(1);
            }
        };
        let dest = output.expect("explicit WebAssembly destination");
        publish(&dest, &bytes, false)?;
        println!("Built {}", inspect::text::clean(&dest.display().to_string(), usize::MAX));
        return Ok(0);
    }
    let bundled_http = project.modules.iter().any(|m| m.path == "@std/http.vel");
    let bundled_json = project.modules.iter().any(|m| m.path == "@std/json.vel");
    // Resolve the managed JSON implementations before reachability pruning.
    // Keep the original calls if a native service needs the C ABI.
    let candidate = standalone && !x86 && !bare && (linux || bundled_http);
    if candidate && bundled_json {
        // Copy only what either version can reach, not every bundled function.
        reachability::retain_used(&mut funcs, Roots::PortableJson);
        let mut portable = funcs.clone();
        managed::portable_json(&mut portable);
        reachability::retain_used(&mut portable, Roots::Main);
        if managed::supported(&portable, linux) {
            funcs = portable;
        }
    } else if standalone && bare && bundled_json {
        freestanding::portable_json(&mut funcs);
    }
    // A standalone program has only one entry point. Keep any transitive
    // calls and function addresses as well, including checked callbacks.
    // Assembly and native adapters can have external callers.
    if standalone {
        reachability::retain_used(&mut funcs, Roots::Main);
    } else if bundled_http {
        reachability::retain_used(&mut funcs, Roots::OutsideHttp);
    }
    let managed = candidate && managed::supported(&funcs, linux);
    if strict && !bare && !managed {
        let service = managed::unsupported(&funcs, linux).unwrap_or("unknown");
        return Err(format!("--no-foreign excludes native runtime service '{service}'"));
    }
    let managed_linux = managed && linux;
    let user_count = funcs.len();
    if managed {
        managed::prepare(&mut funcs)?;
    }
    if managed || freestanding_build {
        freestanding::add_memory(&mut funcs, bare, bare || managed_linux)?;
    }
    let mut origins = origins::Origins::new(&project);
    let mut assembly = if x86 {
        x86::generate(&funcs, &mut origins.locate())?
    } else if bare {
        arm::generate_freestanding(&funcs, &mut origins.locate())?
    } else {
        let text = arm::generate(&funcs, linux, managed, &mut origins.locate())?;
        // Only user definitions need the hosted namespace. Runtime helpers
        // injected by add_memory use their reserved ABI names.
        if linux { linux::assembly(&text, &funcs[..user_count])? } else { text }
    };
    if managed || (!x86 && !bare && funcs.iter().flat_map(|f| &f.code).any(|op| {
        matches!(op, ir::Inst::Call(_, name, _) | ir::Inst::Invoke(_, name, _)
            if name.starts_with("vx_host_os"))
    })) {
        hostsys::append(&mut assembly, linux);
        if managed {
            managed::append(&mut assembly, linux)?;
        }
    }
    #[cfg(not(target_os = "linux"))]
    let (assembly, runtime_object) = if linux || managed {
        (assembly, None)
    } else {
        let mut text = assembly;
        let object = runtime::append(&mut text, &funcs, cmd == "asm", native.is_some());
        (text, object)
    };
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
    // Only the standalone Linux ABI can use the Vela assembler. An explicit
    // request must never silently select cc or the platform assembler.
    let vela_linker = match env::var_os("VELA_LINKER") {
        Some(path) if path == "system" => None,
        Some(_) if !managed_linux => {
            return Err("VELA_LINKER requires the managed Linux runtime".into());
        }
        Some(path) => Some(path),
        None if managed_linux => env::var_os("VELA_INSTALLED_LINKER"),
        None => None,
    };
    let mut clang = if bare {
        freestanding::linker(&source, &dir.0)?
    } else if managed_linux {
        if let Some(path) = sysroot {
            linux::sysroot_dir(path)?;
        }
        if let Some(path) = &vela_linker {
            linux::vela_linker(Path::new(path), &source)?
        } else {
            linux::linker(&[&source], true)?
        }
    } else if linux {
        linux::compiler(&source, &funcs, sysroot, x86)?
    } else {
        let mut cmd = Command::new("/usr/bin/clang");
        cmd.arg("-arch").arg("arm64").arg(&source);
        #[cfg(not(target_os = "linux"))]
        if let Some(bytes) = runtime_object {
            let path = dir.0.join("runtime.o");
            fs::write(&path, bytes).map_err(|e| e.to_string())?;
            cmd.arg(path).arg("-Wl,-dead_strip");
        }
        cmd
    };
    if let Some(link) = native {
        link.apply(&mut clang, &dir.0)?;
    }
    if x86 { clang.arg("-lm"); }
    let compiler = clang.get_program().to_string_lossy().into_owned();
    let status = clang.arg("-o")
        .arg(&exe)
        .status()
        .map_err(|e| format!("cannot run {compiler}: {e}"))?;
    if !status.success() {
        if bare {
            return Err("freestanding link failed. This target provides Linux syscalls, buffers and managed text. Unsupported runtime calls require aarch64-linux-gnu".into());
        }
        return Err("assembly or linking failed".into());
    }
    if vela_linker.is_some() {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(&exe, fs::Permissions::from_mode(0o700))
            .map_err(|e| format!("cannot prepare Vela ELF: {e}"))?;
    }
    if let Some(dest) = output {
        publish(&dest, &fs::read(&exe).map_err(|e| e.to_string())?, true)?;
        println!("Built {}", inspect::text::clean(&dest.display().to_string(), usize::MAX));
        Ok(0)
    } else {
        let mut run = if linux && !x86 && cfg!(all(target_os = "linux", not(target_arch = "aarch64"))) {
            let mut runner = Command::new("qemu-aarch64");
            if !managed_linux && env::var_os("QEMU_LD_PREFIX").is_none() {
                runner.args(["-L", "/usr/aarch64-linux-gnu"]);
            }
            runner.arg(&exe);
            runner
        } else {
            Command::new(&exe)
        };
        let status = run.args(run_args)
            .status()
            .map_err(|e| e.to_string())?;
        Ok(status.code().unwrap_or(1) as u8)
    }
}
pub fn main() -> ExitCode {
    match driver() {
        Ok(n) => ExitCode::from(n),
        Err(e) => {
            // A message can name a file or quote its text, and a file can be
            // called anything. It must not control the terminal.
            for (i, line) in e.split('\n').enumerate() {
                eprintln!("{}{}", if i == 0 { "vela: " } else { "" }, inspect::text::clean(line, usize::MAX));
            }
            ExitCode::FAILURE
        }
    }
}
