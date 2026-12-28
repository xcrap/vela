// The launcher builds runtime variants from the same C sources.
// Embed them so "vela asm" yields a directly linkable native translation unit.
use crate::ir::{Function, Inst};

const CORE: &str = include_str!(concat!(env!("VX_RUNTIME"), "/core.s"));
const DB: &str = include_str!(concat!(env!("VX_RUNTIME"), "/db.s"));
const SERVER: &str = include_str!(concat!(env!("VX_RUNTIME"), "/server.s"));
const DB_SERVER: &str = include_str!(concat!(env!("VX_RUNTIME"), "/dbserver.s"));
const WEB: &str = include_str!(concat!(env!("VX_RUNTIME"), "/web.s"));
const FULL: &str = include_str!(concat!(env!("VX_RUNTIME"), "/full.s"));

const SERVICE: &str = include_str!(concat!(env!("VX_RUNTIME"), "/service.s"));

// Look at checked calls, never source text or identifiers in the user's files.
pub fn needs_transport(functions: &[Function]) -> bool {
    functions.iter().flat_map(|f| &f.code).any(|i| {
        matches!(i, Inst::Invoke(_, name, _) if name == "vx_http_listen_tls"
            || name == "vx_http_listen_concurrent" || name == "vx_http_run")
    })
}

// A user function called e.g. request or close must never shadow a C helper
// or libc dependency. Keep other exported names stable for native callers.
pub fn symbol(name: &str) -> String {
    const SYSTEM: &str = include_str!(concat!(env!("VX_RUNTIME"), "/symbols"));
    if name != "main" && SYSTEM.lines().any(|symbol| symbol == name) {
        format!("vx_user.{name}")
    } else {
        name.to_owned()
    }
}

pub fn append(assembly: &mut String, functions: &[Function]) {
    let (mut core, mut sql, mut server, mut client) = (false, false, false, false);
    for inst in functions.iter().flat_map(|f| &f.code) {
        if matches!(inst, Inst::Push(..)) {
            core = true;
        }
        let (Inst::Call(_, name, _) | Inst::Invoke(_, name, _)) = inst else {
            continue;
        };
        match name.as_str() {
            "vx_sql" => sql = true,
            n if n.starts_with("vx_net_") || n == "vx_http_serve" => server = true,
            n if n.starts_with("vx_http_") => client = true,
            "vx_retain" | "vx_release" | "vx_append_num" | "vx_format_into" | "vx_text"
            | "vx_i64_text" | "vx_f64_text" | "vx_contains" | "vx_equal" | "vx_concat"
            | "vx_sum_words" | "vx_sum_bits" => {}
            n if n.starts_with("vx_") && !n.starts_with("vx_user.") => core = true,
            _ => {}
        }
    }
    if core || sql || server || client {
        // A local preview listener uses sockets alone. Keep libcurl and its
        // dynamic dependencies out of applications that issue no requests.
        let package = match (sql, server, client) {
            _ if needs_transport(functions) => {
                sql = true;
                SERVICE
            }
            (false, false, false) => CORE,
            (true, false, false) => DB,
            (false, true, false) => SERVER,
            (true, true, false) => DB_SERVER,
            (false, _, true) => WEB,
            (true, _, true) => FULL,
        };
        // The hand-written assembly shares local labels across routines.
        // Clang's promise that all symbols can be stripped independently
        // would apply to the entire translation unit, including our labels.
        assembly.push_str(
            package
                .trim_end_matches('\n')
                .trim_end_matches(".subsections_via_symbols"),
        );
        assembly.push('\n');
        if sql {
            assembly.push_str("\n.linker_option \"-lsqlite3\"\n");
        }
        if client {
            assembly.push_str("\n.linker_option \"-lcurl\"\n");
        }
    }
}

// Build only the optional TLS/QUIC transport. Library inspection and plain
// clients never invoke Cargo. Cargo's lock protects concurrent builds.
pub fn link_transport(link: &mut std::process::Command) -> Result<(), String> {
    let compiler = std::env::current_exe().map_err(|e| e.to_string())?;
    let build = compiler
        .parent()
        .ok_or("cannot locate the Vela build folder")?;
    let root = build.parent().ok_or("cannot locate the Vela workspace")?;
    let package = root.join("packages/vela-http/transport");
    let target = build.join("http-transport");
    // Native dependency build scripts otherwise target the SDK, which may
    // be newer than the host. Leave the final link to the host toolchain.
    let macos = std::env::var("MACOSX_DEPLOYMENT_TARGET").unwrap_or_else(|_| "14.0".into());
    let status = std::process::Command::new("cargo")
        .env("MACOSX_DEPLOYMENT_TARGET", &macos)
        .current_dir(&package)
        .args(["build", "--release", "--locked", "--quiet", "--target-dir"])
        .arg(&target)
        .status()
        .map_err(|e| format!("native HTTP servers require Cargo: {e}"))?;
    if !status.success() {
        return Err("could not build the native HTTP transport".into());
    }
    link.arg(target.join("release/libvela_http_transport.a"))
        .args([
            "-framework",
            "Security",
            "-framework",
            "CoreFoundation",
            "-Wl,-dead_strip",
        ]);
    Ok(())
}
