// Checked application backend. Each Vela register is a 64-bit word, even on
// wasm32. Suspended calls keep their own registers and local storage. No host
// pointer, exception or live C stack escapes a return to the event loop.
use crate::ir::{Conversion::*, Function, Inst::*, Op, Val};
use std::{collections::HashMap, fmt::Write, fs, process::Command};

fn val(v: Val) -> String {
    match v {
        Val::Reg(r) => format!("r[{r}]"),
        Val::Imm(x) => format!("{x}ULL"),
    }
}
fn expr(op: Op, a: Val, b: Val, float: bool) -> String {
    use Op::*;
    let (mut x, mut y) = (val(a), val(b));
    if float {
        x = format!("real({x})");
        y = format!("real({y})");
    } else if matches!(op, SLt | SLe | SGt | SGe | AShr) {
        x = format!("(int64_t){x}");
        y = format!("(int64_t){y}");
    }
    let token = match op {
        Add => "+",
        Sub => "-",
        Mul => "*",
        Div => "/",
        Rem => "%",
        And => "&",
        Or => "|",
        Xor => "^",
        Eq => "==",
        Ne => "!=",
        Lt | SLt => "<",
        Le | SLe => "<=",
        Gt | SGt => ">",
        Ge | SGe => ">=",
        Shl => return format!("{x} << ({y} & 63)"),
        Shr | AShr => return format!("{x} >> ({y} & 63)"),
        SDiv | SRem => return format!("signed_div({x},{y},{})", u8::from(op == SRem)),
    };
    let e = format!("{x} {token} {y}");
    if float && matches!(op, Add | Sub | Mul | Div) {
        format!("bits({e})")
    } else {
        e
    }
}
fn escaped(s: &str) -> String {
    s.as_bytes().iter().map(|b| format!("\\{b:03o}")).collect()
}
// Use an allow-list. A user symbol can never become an arbitrary C call.
fn service(name: &str, args: &[Val], dest: &[usize]) -> Result<String, String> {
    let sig = match name {
        "vx_retain" | "vx_release" | "vx_fail" | "vx_fail_owned" | "puts" => "s",
        "vx_text" | "vx_i64_text" | "vx_f64_text" | "vx_arg" => "u",
        "vx_slice" => "suu",
        "vx_blob_to_text" => "pu",
        "vx_append_num" | "vx_scan_integer" => "su",
        "vx_failure_result" | "vx_success" | "vx_error" => "s",
        "vx_contains" | "vx_equal" | "vx_text_less" | "vx_concat" => "ss",
        "vx_concat_many" => "ssssssss",
        "vx_dict_new" => "",
        "vx_dict_reserved" | "vx_word_new" => "u",
        "vx_dict_free" | "vx_strings_clear" | "vx_strings_free" | "vx_dict_len"
        | "vx_word_free" | "vx_word_len" | "free" => "p",
        "vx_dict_set" | "vx_dict_add" => "psu",
        "vx_dict_get" | "vx_dict_has" | "vx_dict_intern" | "vx_strings_join"
        | "vx_append_bytes" => "ps",
        "vx_strings_clone" => "pp",
        "vx_dict_reset" | "vx_dict_key" | "vx_dict_value" | "vx_vector_drop" | "vx_word_get"
        | "vx_word_has" => "pu",
        "vx_vector_extend" | "vx_vector_reserve" | "vx_word_set" | "vx_word_add" => "puu",
        "calloc" => "uu",
        _ => return Err(format!("unsupported application runtime service '{name}'")),
    };
    if sig.len() != args.len() {
        return Err(format!("unsupported application signature '{name}'"));
    }
    let args = args
        .iter()
        .zip(sig.bytes())
        .map(|(&v, t)| match t {
            b's' => format!("STR({})", val(v)),
            b'p' => format!("PTR({})", val(v)),
            _ => val(v),
        })
        .collect::<Vec<_>>()
        .join(",");
    let symbol = match name {
        "calloc" => "allocate",
        "puts" => "write_line",
        _ => name,
    };
    let call = format!("{symbol}({args})");
    Ok(match dest {
        [] => format!("{call};"),
        [r] => format!("r[{r}]=WORD({call});"),
        [a, b] if name == "vx_scan_integer" => {
            format!("{{vx_integer t={call};r[{a}]=t.value;r[{b}]=t.end;}}")
        }
        [a, b] => format!("{{vx_result t={call};r[{a}]=WORD(t.value);r[{b}]=WORD(t.error);}}"),
        _ => return Err(format!("unsupported result '{name}'")),
    })
}
fn generate(funcs: &[Function]) -> Result<String, String> {
    let ids: HashMap<_, _> = funcs
        .iter()
        .enumerate()
        .map(|(i, f)| (f.name.as_str(), i))
        .collect();
    // A return may span several registers (for instance Result<Record>).
    // Size the scratch area from checked yields, including indirect calls.
    let results = funcs
        .iter()
        .flat_map(|f| f.code.iter())
        .filter_map(|op| match op {
            Yield(values) => Some(values.len()),
            _ => None,
        })
        .max()
        .unwrap_or(0)
        .max(2);
    let mut out = String::from("#include \"portable.h\"\n");
    for i in 0..funcs.len() {
        writeln!(out, "static int f{i}(W*, W*);").unwrap();
    }
    for (i, f) in funcs.iter().enumerate() {
        let mut resume = String::new();
        let mut code = String::new();
        let n = f.regs;
        let size = n + f.storage.div_ceil(8) + 1;
        for (ix, op) in f.code.iter().enumerate() {
            let mut statement = match op {
                Arg(r, k) => format!("r[{r}]=a[{k}];"),
                Literal(r, s) => format!(
                    "{{static const struct {{W refs,len;char data[{}];}} t={{0,{},\"{}\"}}; r[{r}]=WORD(t.data);}}",
                    s.len() + 1,
                    s.len(),
                    escaped(s)
                ),
                FunctionAddress(r, name) => format!("r[{r}]=WORD(f{});", ids.get(crate::runtime::symbol(name).as_str()).ok_or_else(|| format!("unknown callback {name}"))?),
                Copy(r, v) => format!("r[{r}]={};", val(*v)),
                Bin(r, op, a, b) | FloatBin(r, op, a, b) => format!("r[{r}]={};", expr(*op, *a, *b, matches!(f.code[ix], FloatBin(..)))),
                Sqrt(r, a) => format!("r[{r}]=bits(sqrt(real({})));", val(*a)),
                Popcount(r, a) => format!("r[{r}]=__builtin_popcountll({});", val(*a)),
                Convert(r, how, v) => {
                    let x = val(*v);
                    let e = match how {
                        SignedToFloat => format!("bits((double)(int64_t){x})"),
                        UnsignedToFloat => format!("bits((double){x})"),
                        FloatToSigned => format!("to_signed(real({x}))"),
                        FloatToUnsigned => format!("to_unsigned(real({x}))"),
                    };
                    format!("r[{r}]={e};")
                }
                CountBytes(r, base, n, mask, target, equal) => format!("{{for(W j=0;j<{};j++)r[{r}]+=((((uint8_t*)PTR({}))[j]&{mask})=={target})=={};}}", val(*n), val(*base), u8::from(*equal)),
                PackedRows(..) | FloatRepeat { .. } | SweepRows { .. } => String::new(), // checked scalar loop follows
                Madd(r, a, b, c) => format!("r[{r}]={}*{}+{};", val(*a), val(*b), val(*c)),
                Select(r, op, a, b, c, d) | SelectInc(r, op, a, b, c, d) => format!("r[{r}]={}?{}:{}+{};", expr(*op, *a, *b, false), val(*c), val(*d), u8::from(matches!(f.code[ix], SelectInc(..)))),
                Mark(l) => format!("L{l}:;"),
                Jump(l) => format!("goto L{l};"),
                Branch(op, a, b, l) => format!("if({})goto L{l};", expr(*op, *a, *b, false)),
                Guard(op, a, b, why) => format!("if({})trap(\"{}\");", expr(*op, *a, *b, false), escaped(why.why)),
                Length(r, v) => format!("r[{r}]=vx_len(STR({}));", val(*v)),
                Address(r, k) => format!("r[{r}]=WORD((uint8_t*)(r+{n})+{k});"),
                Zero(a, k) => format!("memset(PTR({}),0,{k});", val(*a)),
                Load(r, p, k) | LoadWord(r, p, k) => format!("r[{r}]=(({}*)PTR({}))[{}];", if matches!(op, LoadWord(..)) { "W" } else { "uint8_t" }, val(*p), val(*k)),
                Store(p, k, v) | StoreWord(p, k, v) => format!("(({}*)PTR({}))[{}]={};", if matches!(op, StoreWord(..)) { "W" } else { "uint8_t" }, val(*p), val(*k), val(*v)),
                Push(p, v, w) => format!("vec_push(PTR({}),{w},{});", val(*p), val(*v)),
                Pop(r, p, w, _) => format!("r[{r}]=vec_pop(PTR({}),{w});", val(*p)),
                Yield(values) => {
                    let mut s = String::new();
                    for (j, &v) in values.iter().enumerate() {
                        write!(s, "out[{j}]={};", val(v)).unwrap();
                    }
                    s + "goto done;"
                }
                Return(v) => format!("out[0]={};goto done;", val(v.unwrap_or(Val::Imm(0)))),
                Text(s) => format!("write_line(\"{}\");", escaped(s)),
                Print(v, true) => format!("write_line({}?\"true\":\"false\");", val(*v)),
                Print(v, false) | PrintNumber(v, _) => {
                    let conv = match op {
                        PrintNumber(_, "%.17g\n") => "vx_f64_text",
                        PrintNumber(_, "%lld\n") => "vx_i64_text",
                        _ => "vx_text",
                    };
                    format!("{{const char* s={conv}({});write_line(s);vx_release(s);}}", val(*v))
                }
                Call(..) | Invoke(..) | Indirect(..) => {
                    let (dests, name, args) = match op {
                        Call(d, k, a) => (d.iter().copied().collect::<Vec<_>>(), Some(k.as_str()), a),
                        Invoke(d, k, a) => (d.clone(), Some(k.as_str()), a),
                        Indirect(d, _, a, _) => (d.clone(), None, a),
                        _ => unreachable!(),
                    };
                    if let Some(k) = name {
                        if !ids.contains_key(k) && k != "vx_read_file" {
                            writeln!(code, "{}", service(k, args, &dests)?).unwrap();
                            continue;
                        }
                    }
                    let call = match op {
                        Indirect(_, target, ..) => format!("((Exec)(uintptr_t){})", val(*target)),
                        _ if name == Some("vx_read_file") => "read_input".to_string(),
                        _ => format!("f{}", ids[name.unwrap()]),
                    };
                    let args = args.iter().map(|&v| val(v)).collect::<Vec<_>>().join(",");
                    let pc = ix + 1;
                    writeln!(resume, "case {pc}:goto back{pc};").unwrap();
                    let mut s = format!("back{pc}: if({call}((W[]){{{args}}},ret)){{frame->pc={pc};depth--;return 1;}}");
                    for (j, r) in dests.iter().enumerate() {
                        write!(s, "r[{r}]=ret[{j}];").unwrap();
                    }
                    s
                }
                _ => return Err(format!("unsupported portable instruction {op:?} in {}", f.name)),
            };
            statement.push('\n');
            code.push_str(&statement);
        }
        writeln!(
            out,
            "static int f{i}(W* a,W* out){{Frame *frame=enter({size}); W *r=frame->words,ret[{results}];switch(frame->pc){{{resume}}}\n{code}\ndone:frame->pc=0;depth--;return 0;}}"
        )
        .unwrap();
    }
    writeln!(
        out,
        "int resume_app(void){{W result[{results}];return f{}(NULL,result);}}",
        ids["main"]
    )
    .unwrap();
    Ok(out)
}
pub fn build(funcs: &[Function], target: &str) -> Result<Vec<u8>, String> {
    let source = generate(funcs)?;
    let stage = crate::Temp::new()?;
    let c = stage.0.join("program.c");
    fs::write(&c, source).map_err(|e| e.to_string())?;
    let src = std::env::current_exe()
        .map_err(|e| e.to_string())?
        .ancestors()
        .find(|dir| dir.join("packages/vela/src/portable.h").is_file())
        .ok_or("missing compiler directory")?
        .join("packages/vela/src");
    let mut cmd = Command::new("zig");
    cmd.args([
        "cc",
        "-std=c11",
        "-O1",
        "-g0",
        "-ffp-contract=off",
        "-fno-strict-aliasing",
        "-I",
    ])
    .arg(src);
    let wasm = target == "wasm32-vela";
    let out = stage
        .0
        .join(if wasm { "program.wasm" } else { "program.exe" });
    if wasm {
        cmd.args([
            "-target",
            "wasm32-wasi",
            "-mexec-model=reactor",
            "-Wl,--export=resume_app",
            "-Wl,--export=provide_input",
            "-Wl,-z,stack-size=4194304",
        ]);
    } else {
        cmd.args(["-target", "x86_64-windows-gnu", "-Wl,--stack,8388608"]);
    }
    let status = cmd
        .arg(c)
        .arg("-o")
        .arg(&out)
        .status()
        .map_err(|e| format!("zig cc is required for application targets: {e}"))?;
    if !status.success() {
        return Err("application link failed".into());
    }
    fs::read(out).map_err(|e| e.to_string())
}
