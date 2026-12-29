"""Compare both runtime selectors on typed IR, including unsupported services."""
from pathlib import Path
import ctypes as c
import sys
import re
import subprocess


def cases(symbols):
    yield []
    for definition in ("http.", "http.run", "vx_user.http.run", "http", "httpX.run",
                       "xhttp.run", "vx_user.vx_user.http.run", "vx_user.http", ""):
        for op in ("", "P", "Fvx_arg", "Cvx_arg", "Ivx_host_os.open", "Avx_arg", "Cvx_user.pipe"):
            yield ["F" + definition, op]
    # Exercise exact symbol boundaries and the difference between helper
    # prefixes and ordinary user names. Preserve an embedded zero in the IR.
    names = {"vx", "vx_", "vx_user", "vx_user.", "vx_user.vx_arg", "vx_user.vx_bad",
             "vx_host_o", "vx_host_os", "vx_host_osx", "vx_host_os.close", "pipe",
             "http.run", "vx_x", "vx_retäin", "vx_retain\0", "", "x" * 8192}
    for helper in symbols:
        names.update([helper, helper[:-1], helper + "x", helper.upper(), "vx_user." + helper])
    for name in sorted(names):
        for kind in "CI":
            yield ["Fhttp.run", kind + name]
            yield ["Fmain", "P", kind + name, "Fvx_user.http.run"]
            yield ["Fmain", kind + name, "Fhttp.run", "Ivx_retain"]
            yield ["Fhttp.run", kind + name, "Cvx_unsupported"]
    yield ["Fmain", "Ivx_arg", "Fhttp.run"]
    yield ["Fhttp.run", "P"] + ["Cvx_user.pipe"] * 8192 + ["Ivx_unsupported"]


# Compile the real runtime selector, including its target-specific
# helpers. Only generated assembly needs the system symbol resolver.
PROBE = r"""
#![allow(dead_code, unused_imports)]
mod explain;
mod inspect;
mod recover;
mod ast;
fn quote(_: &str) -> String { unreachable!() }
mod ir;
mod linux {
    pub fn assembly(_: &str, _: &[super::Function]) -> Result<String, String> { unreachable!() }
    pub fn linker(_: &[&std::path::Path], _: bool) -> Result<std::process::Command, String> { unreachable!() }
}
mod freestanding;
mod managed;
mod lower;
mod arm;
mod opt;
mod origins;
mod parse;
mod position;
mod names;
mod project;
mod reachability;
mod hostsys;
mod report;
#[cfg(vela_bootstrap)]
mod names_stage;
mod runtime {
    pub fn symbol(_: &str) -> String { unreachable!() }
}
use ir::{Function, Inst::*, Val::Imm};
use std::io::{self, BufRead};

fn main() {
    for line in io::stdin().lock().lines() {
        let mut functions = Vec::new();
        for token in line.unwrap().split('\t').filter(|s| !s.is_empty()) {
            let name = token[1..].to_owned();
            let op = match token.as_bytes()[0] {
                b'F' => {
                    functions.push(Function { name, code: Vec::new(), regs: 1, storage: 0 });
                    continue;
                }
                b'P' => Push(Imm(0), Imm(1), 1),
                b'C' => Call(None, name, vec![]),
                b'I' => Invoke(vec![], name, vec![]),
                b'A' => FunctionAddress(0, name),
                _ => unreachable!(),
            };
            functions.last_mut().unwrap().code.push(op);
        }
        println!("{} {}", managed::supported(&functions, false), managed::supported(&functions, true));
    }
}
"""


# A false rejection by the Vela planner could be hidden by the general
# selector, which also handles non-HTTP targets. Check its narrower
# contract separately against the original portable operation set.
HTTP_HELPERS = frozenset("""
vx_retain vx_release vx_contains vx_equal
vx_concat vx_text vx_append_num vx_format_into
vx_sum_words vx_sum_bits vx_sum_bytes vx_arg
vx_read_file vx_read_blob vx_write_file vx_fail
vx_fail_owned vx_failure_result vx_slice vx_blob_from_text
vx_blob_to_text vx_blob_share_text vx_snapshot vx_freeze
vx_text_less vx_concat_many vx_byte_copy vx_append_bytes
vx_vector_drop vx_vector_reserve vx_vector_extend vx_strings_clear
vx_strings_free vx_strings_clone vx_strings_join vx_strings_join_into
vx_hex_encode vx_hex_decode vx_scan_integer vx_scan_utf8
""".split())


def check_http(folder, assembly, tests):
    linux = sys.platform == "linux"
    lib = folder / "http-planner.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, assembly, "-o", lib], check=True)
    name = "vx_user.vela_managed" if linux else "vela_managed"
    plan = getattr(c.CDLL(str(lib)), name)
    plan.argtypes = [c.c_uint64, c.c_uint64, c.c_void_p, c.c_uint64]
    plan.restype = c.c_uint64
    for test in tests:
        state = 0
        http = needs = rejected = False
        for op in test:
            if not op or op[0] == "A":
                continue
            event, symbol = op[:1], op[1:]
            if event == "F":
                http |= symbol.startswith(("http.", "vx_user.http."))
            elif event == "P":
                needs = True
            else:
                event = "C"
                if symbol.startswith("vx_") and not symbol.startswith("vx_user."):
                    if symbol.startswith("vx_host_os") or symbol in HTTP_HELPERS:
                        needs = True
                    else:
                        rejected = True
            data = symbol.encode()
            state = plan(state, ord(event), data, len(data))
        if plan(state, ord("E"), b"", 0) != (http and needs and not rejected):
            raise ValueError(f"HTTP planner mismatch for {test[:5]!r}")


def check(folder, assembly):
    src = Path(__file__).resolve().parents[1] / "src"
    inputs = [src / "managed.rs", src / "freestanding/managed.rs", *sorted((src / "managed").glob("*.rs"))]
    names = re.findall(r'"(vx_\w+)"', "\n".join(path.read_text() for path in inputs))
    helpers = set(names) - {"vx_host_os"}
    if not helpers:
        raise ValueError("empty seed runtime helper list")
    tests = list(cases(helpers | HTTP_HELPERS))
    check_http(folder, assembly, tests)
    payload = "".join("\t".join(case) + "\n" for case in tests)
    obj = assembly.with_suffix(".o")

    def run(label, *options):
        exe = (folder / label).resolve()
        # Read the probe on stdin so Rust resolves mod declarations from
        # src, including managed/ and freestanding/ submodules.
        subprocess.run(["rustc", "--edition=2021", "-", "-o", exe, *options],
                       cwd=src, input=PROBE, text=True, check=True)
        return subprocess.check_output([exe], input=payload, text=True).splitlines()

    expected = run("seed-managed")
    actual = run("stage-managed", "--cfg", "vela_bootstrap", "-C", f"link-arg={obj}")
    if len(actual) != len(tests) or len(expected) != len(tests):
        raise ValueError("incomplete managed runtime comparison")
    for test, a, b in zip(tests, expected, actual):
        if a != b:
            raise ValueError(f"managed runtime mismatch for {test[:5]!r}: seed {a}, stage {b}")
    print(f"Managed runtime matched {len(tests):,} IR cases on both targets, including the HTTP subset")
