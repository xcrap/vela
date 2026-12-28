// The launcher builds runtime variants from the same C sources.
// Embed them so "vela asm" yields a directly linkable native translation unit.
use crate::ir::{Function, Inst};

// Keep the preassembled object separate from Vela's hand-written code.
// Darwin can then strip C functions independently without a false promise
// that the hand-written assembly never branches between local symbols.
struct Package {
    assembly: &'static str,
    object: &'static [u8],
}
macro_rules! package {
    ($name:literal) => {
        Package {
            assembly: include_str!(concat!(env!("VX_RUNTIME"), "/", $name, ".s")),
            object: include_bytes!(concat!(env!("VX_RUNTIME"), "/", $name, ".o")),
        }
    };
}

pub use crate::runtime_http::needs_transport;

// A user function called e.g. request or close must never shadow a C helper
// or libc dependency. Keep other exported names stable for native callers.
pub fn symbol(name: &str) -> String {
    const SYSTEM: &str = include_str!(concat!(env!("VX_RUNTIME"), "/symbols"));
    // The launcher sorts in byte order (LC_ALL=C). Index it once per
    // process instead of walking the full runtime for every call site.
    static SYMBOLS: std::sync::OnceLock<Vec<&str>> = std::sync::OnceLock::new();
    if name != "main" && SYMBOLS.get_or_init(|| SYSTEM.lines().collect()).binary_search(&name).is_ok() {
        format!("vx_user.{name}")
    } else {
        name.to_owned()
    }
}

#[test]
fn runtime_names_are_reserved_exactly() {
    let names = include_str!(concat!(env!("VX_RUNTIME"), "/symbols"));
    let mut previous = "";
    for name in names.lines() {
        assert!(previous < name);
        previous = name;
        if name != "main" {
            assert_eq!(symbol(name), format!("vx_user.{name}"));
        }
    }
    assert!(!previous.is_empty());
    assert_eq!(symbol("main"), "main");
    assert_eq!(symbol("user.close"), "user.close");
}

pub fn append(
    assembly: &mut String,
    functions: &[Function],
    separate: bool,
) -> Option<&'static [u8]> {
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
            n if n.starts_with("vx_net_") => server = true,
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
                package!("service")
            }
            (false, false, false) => package!("core"),
            (true, false, false) => package!("db"),
            (false, true, false) => package!("server"),
            (true, true, false) => package!("dbserver"),
            (false, _, true) => package!("web"),
            (true, _, true) => package!("full"),
        };
        if sql {
            assembly.push_str("\n.linker_option \"-lsqlite3\"\n");
        }
        if client {
            assembly.push_str("\n.linker_option \"-lcurl\"\n");
        }
        if separate {
            return Some(package.object);
        }
        // Keep asm and native adapter builds self-contained.
        assembly.push_str(
            package
                .assembly
                .trim_end()
                .trim_end_matches(".subsections_via_symbols"),
        );
        assembly.push('\n');
    }
    None
}

// Build only the optional TLS/QUIC transport. Library inspection and plain
// clients never invoke Cargo. Cargo's lock protects concurrent builds.
pub fn link_transport(link: &mut std::process::Command) -> Result<(), String> {
    link.arg(crate::runtime_http::transport_archive(false)?)
        .args([
            "-framework",
            "Security",
            "-framework",
            "CoreFoundation",
            "-Wl,-dead_strip",
        ]);
    Ok(())
}
