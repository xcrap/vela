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

// A user function called e.g. request or close must never shadow a C helper
// or libc dependency. Keep other exported names stable for native callers.
pub fn symbol(name: &str) -> String {
    const SYSTEM: &str = include_str!(concat!(env!("VX_RUNTIME"), "/symbols"));
    // The launcher sorts in byte order (LC_ALL=C). Index it once per
    // process instead of walking the full runtime for every call site.
    static SYMBOLS: std::sync::OnceLock<Vec<&str>> = std::sync::OnceLock::new();
    if name.starts_with("vx_host_") || (name != "main"
        && SYMBOLS.get_or_init(|| SYSTEM.lines().collect()).binary_search(&name).is_ok())
    {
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
    emit_assembly: bool,
    native: bool,
) -> Option<&'static [u8]> {
    let (mut core, mut sql, mut server, mut adapter) = (native, false, false, native);
    for inst in functions.iter().flat_map(|f| &f.code) {
        if matches!(inst, Inst::Push(..)) {
            core = true;
        }
        let (Inst::Call(_, name, _) | Inst::Invoke(_, name, _)) = inst else {
            continue;
        };
        match name.as_str() {
            "vx_sql" => sql = true,
            n if n.starts_with("vx_ext_") => {
                adapter = true;
                core = true;
            }
            n if n.starts_with("vx_net_") => server = true,
            "vx_retain" | "vx_release" | "vx_append_num" | "vx_format_into" | "vx_text"
            | "vx_i64_text" | "vx_f64_text" | "vx_contains" | "vx_equal" | "vx_concat"
            | "vx_sum_words" | "vx_sum_bits" => {}
            n if n.starts_with("vx_") && !n.starts_with("vx_user.") => core = true,
            _ => {}
        }
    }
    if core || sql || server {
        let package = match (sql, server) {
            (false, false) => package!("core"),
            (true, false) => package!("db"),
            (false, true) => package!("server"),
            (true, true) => package!("dbserver"),
        };
        if sql {
            assembly.push_str("\n.linker_option \"-lsqlite3\"\n");
        }
        // Even a query-only entry point may link an adapter object containing
        // a watcher. Ordinary programs never need its fallback symbol.
        if adapter && !server {
            assembly.push_str(include_str!("watch_fallback.s"));
        }
        if !emit_assembly && !native {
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
