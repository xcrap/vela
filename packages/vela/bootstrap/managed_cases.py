"""Compare both runtime selectors on typed IR, including unsupported services."""
from pathlib import Path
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


# Link only the real IR and runtime selector. No target assembly is emitted.
PROBE = r"""
#![allow(dead_code)]
#[path = "SRC/ir.rs"] mod ir;
#[path = "SRC/managed.rs"] mod managed;
use ir::{Function, Inst::*, Val::Imm};
use std::io::{self, BufRead};
mod linux {
    pub fn assembly(_: &str, _: &[super::Function]) -> Result<String, String> { unreachable!() }
}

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
        println!("{}", managed::supported(&functions));
    }
}
"""


def check(folder, assembly):
    src = Path(__file__).resolve().parents[1] / "src"
    names = re.findall(r'"(vx_\w+)"', (src / "managed.rs").read_text())
    helpers = set(names) - {"vx_host_os"}
    if not helpers:
        raise ValueError("empty seed runtime helper list")
    tests = list(cases(helpers))
    payload = "".join("\t".join(case) + "\n" for case in tests)
    probe = folder / "managed_probe.rs"
    probe.write_text(PROBE.replace("SRC", src.as_posix().replace("\\", "\\\\").replace('"', '\\"')))
    obj = assembly.with_suffix(".o")

    def run(label, *options):
        exe = (folder / label).resolve()
        subprocess.run(["rustc", "--edition=2021", probe, "-o", exe, *options], check=True)
        return subprocess.check_output([exe], input=payload, text=True).splitlines()

    expected = run("seed-managed")
    actual = run("stage-managed", "--cfg", "vela_bootstrap", "-C", f"link-arg={obj}")
    if len(actual) != len(tests) or len(expected) != len(tests):
        raise ValueError("incomplete managed runtime comparison")
    for test, a, b in zip(tests, expected, actual):
        if a != b:
            raise ValueError(f"managed runtime mismatch for {test[:5]!r}: seed {a}, stage {b}")
    print(f"Managed runtime matched {len(tests):,} IR cases including {len(helpers)} native helpers")
