// Standalone scalar libraries. Use the checked word IR before native register
// allocation and runtime selection. The module needs no linker or JS glue.
use crate::ast::{err, Error, Func, Pos, Res, Ty};
use crate::ir::Function;
use std::collections::HashMap;
mod body;
mod flow;

pub const TARGET: &str = "wasm32-unknown-unknown";
type Symbols<'a> = HashMap<&'a str, (usize, &'a Func)>;

// Section lengths, vector counts and indices use unsigned LEB128. Word
// constants use signed LEB128, even for an unsigned Vela value.
fn index(out: &mut Vec<u8>, mut n: usize) {
    while n >= 128 {
        out.push(n as u8 | 128);
        n >>= 7;
    }
    out.push(n as u8);
}

fn bytes(out: &mut Vec<u8>, data: &[u8]) -> Res<()> {
    if data.len() > u32::MAX as usize {
        return err(0, "wasm_limit", "WebAssembly section exceeds 4 GiB");
    }
    index(out, data.len());
    out.extend(data);
    Ok(())
}

fn scalar(ty: &Ty, pos: Pos) -> Res<u8> {
    match ty {
        Ty::Bool => Ok(0x7f), // i32
        Ty::I64 | Ty::U64 => Ok(0x7e),
        Ty::F64 => Ok(0x7c),
        _ => err(
            pos,
            "wasm_type",
            format!("WebAssembly signatures support u64, i64, f64 and bool. Found {ty}"),
        ),
    }
}

fn signature(out: &mut Vec<u8>, f: &Func) -> Res<()> {
    // Portable engine limits. Check before writing a module that a browser
    // would refuse to instantiate, even if the Vela ABI accepts more words.
    if f.params.len() > 1000 {
        return err(
            f.pos,
            "wasm_limit",
            "WebAssembly accepts at most 1000 parameters",
        );
    }
    out.push(0x60);
    index(out, f.params.len());
    for p in &f.params {
        out.push(scalar(&p.ty, p.pos)?);
    }
    if f.ret == Ty::Void {
        out.push(0);
    } else {
        out.push(1);
        out.push(scalar(&f.ret, f.pos)?);
    }
    Ok(())
}

pub fn generate(declarations: &[Func], mut functions: Vec<Function>) -> Res<Vec<u8>> {
    let exported = |name: &str| !name.contains('.');
    let mut count = 0;
    for f in declarations.iter().filter(|f| exported(&f.name)) {
        if f.external {
            return err(
                f.pos,
                "wasm_extern",
                "WebAssembly libraries cannot link extern functions",
            );
        }
        count += 1;
    }
    if count == 0 {
        return err(
            0,
            "wasm_export",
            "define a function in this file to export it to WebAssembly",
        );
    }

    // IR call targets use host-specific symbol names, including a prefix
    // for names that would collide with libc. Export original source names.
    let sources: HashMap<_, _> = declarations
        .iter()
        .map(|f| (crate::runtime::symbol(&f.name), f))
        .collect();
    crate::reachability::retain_used(&mut functions, |name| {
        exported(name.strip_prefix("vx_user.").unwrap_or(name))
    });
    let mut symbols = Symbols::new();
    let mut types = Vec::new();
    let mut ids = Vec::new();
    let mut exports = Vec::new();
    let mut code = Vec::new();
    index(&mut types, functions.len());
    index(&mut ids, functions.len());
    index(&mut exports, count);
    index(&mut code, functions.len());
    for (i, fun) in functions.iter().enumerate() {
        let Some(&f) = sources.get(&fun.name) else {
            return err(
                0,
                "wasm_unsupported",
                "WebAssembly libraries cannot use closures",
            );
        };
        signature(&mut types, f)?;
        index(&mut ids, i);
        symbols.insert(&fun.name, (i, f));
        if exported(&f.name) {
            bytes(&mut exports, f.name.as_bytes())?;
            exports.push(0); // function
            index(&mut exports, i);
        }
    }
    for fun in &functions {
        let (_, f) = symbols[fun.name.as_str()];
        let body = body::emit(fun, f, &symbols).map_err(|why| Error {
            pos: f.pos,
            code: "wasm_unsupported",
            message: format!("cannot build '{}' for WebAssembly: {why}", f.name),
        })?;
        bytes(&mut code, &body)?;
    }
    let mut module = b"\0asm\x01\0\0\0".to_vec();
    for (id, section) in [(1, types), (3, ids), (7, exports), (10, code)] {
        module.push(id);
        bytes(&mut module, &section)?;
    }
    Ok(module)
}
