// Native Linux x86-64. Lower the checked word IR to a private GNU C
// translation unit, then let cc allocate registers and implement SysV.
// Link adapters and the runtime separately so only ABI words cross the boundary.
mod rows;
pub mod runtime;

use crate::arm::{Locate, Origin};
use crate::ir::{Conversion::*, Inst::*, Op::*, Val::*, *};
use std::collections::BTreeMap;
use std::fmt::Write;
use std::process::Command;

fn val(v: Val) -> String {
    match v {
        Reg(r) => format!("r{r}"),
        Imm(n) => format!("{n}UL"),
    }
}

fn args(v: &[Val]) -> String {
    v.iter().copied().map(val).collect::<Vec<_>>().join(",")
}

fn operator(op: Op) -> &'static str {
    match op {
        Eq => "==",
        Ne => "!=",
        Lt | SLt => "<",
        Le | SLe => "<=",
        Gt | SGt => ">",
        Ge | SGe => ">=",
        Add => "+",
        Sub => "-",
        Mul => "*",
        Div => "/",
        Rem => "%",
        Shl => "<<",
        Shr | AShr => ">>",
        Or => "|",
        And => "&",
        Xor => "^",
        SDiv | SRem => unreachable!(),
    }
}

fn binary(op: Op, a: Val, b: Val) -> String {
    // Let GCC strength-reduce literal divisors. For a changing divisor
    // use the cheaper 32-bit instruction only if both operands fit.
    if let (Div | Rem, Reg(_)) = (op, b) {
        let fun = if op == Div { "udiv" } else { "urem" };
        return format!("{fun}({},{})", val(a), val(b));
    }
    let (a, b) = (val(a), val(b));
    match op {
        SDiv => format!("sdiv({a},{b})"),
        SRem => format!("srem({a},{b})"),
        AShr => format!("(S){a} >> ({b}&63)"),
        Shl | Shr => format!("{a} {} ({b}&63)", operator(op)),
        SLt | SLe | SGt | SGe => format!("(S){a} {} (S){b}", operator(op)),
        _ => format!("{a} {} {b}", operator(op)),
    }
}

// Octal escapes have a fixed maximum width. No source bytes become C tokens.
fn string(s: &str) -> String {
    let mut out = String::from("\"");
    for b in s.bytes() {
        match b {
            b' '..=b'~' if !matches!(b, b'\\' | b'"' | b'?') => out.push(b as char),
            _ => write!(out, "\\{b:03o}").unwrap(),
        }
    }
    out.push('"');
    out
}

fn result(n: usize) -> String {
    if n <= 1 {
        "W".into()
    } else {
        format!("Words{n}")
    }
}

fn params(n: usize) -> String {
    if n == 0 {
        return "void".into();
    }
    (0..n)
        .map(|i| format!("W a{i}"))
        .collect::<Vec<_>>()
        .join(",")
}

fn signature(f: &Function) -> (usize, usize) {
    let inputs = f
        .code
        .iter()
        .filter_map(|op| match op {
            Arg(_, i) => Some(i + 1),
            _ => None,
        })
        .max()
        .unwrap_or(0);
    let outputs = f
        .code
        .iter()
        .find_map(|op| match op {
            Yield(xs) => Some(xs.len()),
            _ => None,
        })
        .unwrap_or(1);
    (inputs, outputs)
}

// A loop-carried double kept as a word may cross from XMM to an
// integer register and back on every iteration. Keep arithmetic-only
// temporaries in their natural class. A word use anywhere in the function
// (including a call, raw bit access or return) keeps the ordinary ABI.
fn float_locals(f: &Function) -> Vec<bool> {
    let mut floats = vec![false; f.regs];
    for op in &f.code {
        if let FloatBin(r, kind, ..) = op {
            if !kind.comparison() {
                floats[*r] = true;
            }
        }
    }
    if floats.contains(&true) {
        for op in &f.code {
            match op {
                FloatBin(r, kind, ..) => {
                    if kind.comparison() {
                        floats[*r] = false;
                    }
                }
                Copy(_, Imm(_)) => {}
                _ => op.visit(|r| floats[r] = false),
            }
        }
    }
    floats
}

// In a counted reduction the divisor can depend on the cursor without
// waiting for the previous remainder. Use this only as a scheduling hint:
// the helper itself checks the operand widths and computes the exact result.
fn remainder_fold(f: &Function, code: &[Inst]) -> Option<String> {
    let [Bin(state, Rem, Reg(n), Reg(d)), Bin(index, Add, Reg(prev), Imm(_)),
        Branch(_, _, _, back), ..] = code
    else {
        return None;
    };
    if prev != index || state == index {
        return None;
    }
    let before = &f.code[..f.code.len() - code.len()];
    let head = before.iter().rposition(|i| !matches!(i, Copy(..) | Bin(..) | Madd(..) | Guard(..)))?;
    if !matches!(before[head], Mark(label) if label == *back) {
        return None;
    }
    let mut deps = vec![0u8; f.regs];
    deps[*state] = 1;
    deps[*index] = 2;
    for op in &before[head + 1..] {
        let dst = match op {
            Copy(r, _) | Bin(r, ..) | Madd(r, ..) => *r,
            Guard(..) => continue,
            _ => return None,
        };
        // Include prior dependencies when a register is reused.
        let mut sources = 0;
        op.visit(|r| sources |= deps[r]);
        deps[dst] = sources;
    }
    if deps[*n] & 1 == 0 || deps[*d] != 2 {
        return None;
    }
    Some(format!("r{state}=fold_rem(r{n},r{d});"))
}

struct Unit<'a> {
    floats: Vec<bool>,
    out: String,
    names: BTreeMap<&'a str, usize>,
    locations: BTreeMap<usize, Option<Origin>>,
}

macro_rules! line { ($s:expr, $($arg:tt)*) => {writeln!($s.out, $($arg)*).unwrap()}; }

mod parity;

impl Unit<'_> {
    fn trap(&self, fault: Fault, op: Op, a: Val, b: Val) -> String {
        let mut message = fault.why.to_string();
        if let Some(Some((path, line, col))) = self.locations.get(&fault.pos) {
            let path = crate::inspect::text::clean(path, usize::MAX);
            let mut start = path.len().saturating_sub(1024);
            while !path.is_char_boundary(start) {
                start += 1;
            }
            write!(message, " at {}:{line}:{col}", &path[start..]).unwrap();
        }
        let details = match op {
            Ge if fault.why.ends_with(" index out of bounds") => format!("1,{},{}", val(a), val(b)),
            Gt if fault.why == "64-bit read out of bounds" => format!("1,{},{}+8", val(a), val(b)),
            Lt if fault.why == "64-bit read out of bounds" => format!("3,{},0", val(a)),
            Gt if fault.why == "byte exceeds 255" => format!("2,{},0", val(a)),
            _ => "0,0,0".into(),
        };
        format!("fault({},{details})", string(&message))
    }

    fn call(&mut self, dest: &[R], target: String, words: &[Val]) {
        let expr = format!("{target}({})", args(words));
        match dest {
            [] => line!(self, "{expr};"),
            [r] => line!(self, "r{r}={expr};"),
            _ => {
                line!(self, "{{ {} res={expr};", result(dest.len()));
                for (i, r) in dest.iter().enumerate() {
                    line!(self, "r{r}=res.w[{i}];");
                }
                line!(self, "}}");
            }
        }
    }

    fn floating(&self, value: Val) -> String {
        match value {
            Reg(r) if self.floats[r] => val(value),
            _ => format!("fp({})", val(value)),
        }
    }

    // Keep contraction disabled in general. Only use a hardware FMA when
    // the multiplication cannot round, preserving the original order of
    // both operations on the fallback path.
    fn scaled_add(&mut self, f: &Function, code: &[Inst], refs: &[usize]) -> bool {
        let Some(ScaledAdd { x, addend, dst, bits, low, width, integer_difference }) = ScaledAdd::from_pair(code, refs)
        else {
            return false;
        };
        // The host can already discard a unit scale without a runtime test.
        if bits == 1.0f64.to_bits() {
            return false;
        }
        // An immediately converted nonzero integer has no distinct double
        // neighbor closer than 2^-53. For a qualifying downscale, test the
        // original integer in parallel with subtraction. Zero still needs
        // separate rounding, as do overwritten inputs and smaller scales.
        let before = &f.code[..f.code.len() - code.len()];
        let sample = match *before {
            [.., Convert(t, SignedToFloat | UnsignedToFloat, Reg(raw)),
             FloatBin(diff, Sub, Reg(input), _)]
                if integer_difference && diff == x && t == input && raw != t && raw != diff =>
            {
                Some(raw)
            }
            _ => None,
        };
        let x = self.floating(Reg(x));
        let y = self.floating(Reg(addend));
        let fused = format!("__builtin_fma({x},fp({bits}UL),{y})");
        let expr = if self.floats[dst] { fused } else { format!("bits({fused})") };
        line!(self, "#ifdef __FMA__");
        if let Some(raw) = sample {
            line!(self, "if (__builtin_expect(r{raw} != 0,1))");
        } else {
            line!(self, "if (__builtin_expect(((bits({x})>>52)&2047UL)-{low}UL < {width}UL,1))");
        }
        line!(self, "r{dst}={expr}; else");
        line!(self, "#endif");
        line!(self, "{{");
        self.emit(&code[0]);
        self.emit(&code[1]);
        line!(self, "}}");
        true
    }

    // Narrow the independent operand before adding a shifted word.
    // ADDW/ADDB wrap at the mask width and preserve the zero upper bits.
    // This lets the next iteration use the result immediately, without
    // extending it after the add. A shared full sum must stay available.
    fn narrow_add(&mut self, code: &[Inst], refs: &[usize]) -> bool {
        let [Bin(shifted, Shl | Shr | AShr, ..), Bin(sum, Add, Reg(x), Reg(y)),
            Bin(dst, And, Reg(input), Imm(mask)), ..] = code
        else {
            return false;
        };
        if sum != input || refs[*sum] != 2 || x == y {
            return false;
        }
        let other = if x == shifted { y } else if y == shifted { x } else { return false };
        let width = match mask {
            255 => 'b',
            65535 => 'w',
            _ => return false,
        };
        self.emit(&code[0]);
        line!(self, "{{W low=r{other} & {mask}UL;");
        line!(self, "__asm__(\"add{width} %{width}1,%{width}0\" : \"+r\"(low) : \"r\"(r{shifted}) : \"cc\");");
        line!(self, "r{dst}=low;}}");
        true
    }

    // For "even ? x >> 1 : a*b + 1", the shift already puts the
    // low bit of x in CF. CMOV preserves CF, so ADC supplies exactly the
    // extra one on the odd path. Only fold single-use intermediate values.
    fn parity_select(&mut self, f: &Function, code: &[Inst], refs: &[usize]) -> bool {
        let [Bin(bit, And, Reg(x), Imm(1)), Bin(half, Shr, Reg(y), Imm(1)), mul, pick, ..] = code
        else {
            return false;
        };
        let (p, a, b, bias, dst, test, even, odd) = match (mul, pick) {
            (Madd(p, a, b, Imm(c)), Select(dst, Eq, Reg(t), Imm(0), Reg(e), Reg(o))) =>
                (p, *a, *b, *c, dst, t, e, o),
            (Bin(p, Mul, a, b), SelectInc(dst, Eq, Reg(t), Imm(0), Reg(e), Reg(o))) =>
                (p, *a, *b, 1, dst, t, e, o),
            _ => return false,
        };
        if (x, bit, half, p) != (y, test, even, odd)
            || [*bit, *half, *p].iter().any(|&r| refs[r] != 2)
        {
            return false;
        }
        let batched = match (a, b) {
            (Reg(r), Imm(k)) | (Imm(k), Reg(r)) if r == *x && x == dst =>
                parity::batch(self, f, code, r, k, bias).is_some(),
            _ => false,
        };
        if bias != 1 {
            if !batched {
                return false;
            }
            for op in &code[..4] {
                self.emit(op);
            }
            line!(self, "}}");
            return true;
        }
        // The shifted register is written before the product is read.
        // Early-clobber keeps the two operands distinct even if equal.
        line!(self, "{{W shifted=r{x}, product={}*{};", val(a), val(b));
        line!(self, "__asm__(\"shrq %0; cmovcq %1,%0; adcq $0,%0\" : \"+&r\"(shifted) : \"r\"(product) : \"cc\");");
        line!(self, "r{dst}=shifted;}}");
        if batched {
            line!(self, "}}");
        }
        true
    }

    // In a word fold of the form (state ^ load) ^ carry, the previous
    // iteration may have just shifted state to produce carry. Keep the
    // first XOR independent of that shift instead of reassociating it
    // to (state ^ carry) ^ load. Only the grouping is a scheduling hint.
    fn shifted_fold(&mut self, code: &[Inst]) -> bool {
        let [Mark(head), LoadWord(word, ..), Bin(part, Xor, Reg(state), Reg(input)),
            Bin(_, Xor, Reg(lhs), Reg(carry)), tail @ ..] = code
        else {
            return false;
        };
        if word != input || part != lhs || state == carry {
            return false;
        }
        let mut shifted = false;
        for inst in tail {
            match inst {
                Bin(dst, op, src, _) if dst == carry => {
                    shifted = matches!(op, Shl | Shr | AShr) && *src == Reg(*state);
                }
                Bin(..) => {}
                Branch(_, _, _, label) if label == head && shifted => {
                    self.emit(&code[0]);
                    self.emit(&code[1]);
                    line!(self, "r{part}=group_xor(r{state} ^ r{word});");
                    return true;
                }
                _ => break,
            }
        }
        false
    }

    // A masked fold picks zero for the additive operand and one for the
    // multiplier on a skipped iteration. GCC can merge two ternaries back
    // into an unpredictable branch. Materialize the shared mask instead.
    fn masked_inputs(&mut self, code: &[Inst]) -> bool {
        let [Select(data, op, x, y, Imm(0), value), Select(scale, next, a, b, Imm(1), factor), ..] =
            code
        else {
            return false;
        };
        // The second select must still observe the original comparison.
        if (op, x, y) != (next, a, b) || [*x, *y].contains(&Reg(*data)) || !op.comparison() {
            return false;
        }
        // The comparison yields 0 or 1. Unsigned subtraction makes active
        // all ones or zero, including when the multiplier itself is zero.
        line!(self, "{{W active=(W)({})-1UL;", binary(*op, *x, *y));
        line!(self, "r{data}=active & {};", val(*value));
        line!(self, "r{scale}=1UL+(active & ({}-1UL));}}", val(*factor));
        true
    }

    fn emit(&mut self, inst: &Inst) {
        match *inst {
            Arg(r,i) => line!(self,"r{r}=a{i};"),
            Literal(r,ref s) => line!(self,
                "{{static const struct {{W refs,len;char data[{}];}} t={{0,{}, {}}}; r{r}=(W)t.data;}}",
                s.len()+1, s.len(), string(s)),
            Length(r,a) => line!(self,"r{r}=load({}-8);",val(a)),
            FunctionAddress(r,ref name) => {
                let key = crate::runtime::symbol(name);
                line!(self,"r{r}=(W)&f{};",self.names[key.as_str()]);
            }
            Indirect(ref dst, target, ref words, scoped) => {
                // In C the function pointer type must match the target,
                // even when an extra SysV argument would be ignored.
                let ty = result(dst.len());
                let callee = |n| format!("(({ty}(*)({})){})", params(n), val(target));
                if scoped {
                    let (&env, plain) = words.split_last().expect("scoped call environment");
                    line!(self, "if ({} == 0) {{", val(env));
                    self.call(dst, callee(plain.len()), plain);
                    line!(self, "}} else {{");
                    self.call(dst, callee(words.len()), words);
                    line!(self, "}}");
                } else {
                    self.call(dst, callee(words.len()), words);
                }
            }
            Invoke(ref dst,ref name,ref words) => self.call(dst,format!("f{}",self.names[name.as_str()]),words),
            Call(dst,ref name,ref words) => self.call(dst.as_slice(),format!("f{}",self.names[name.as_str()]),words),
            Yield(ref values) if values.len() > 1 =>
                line!(self,"return ({}){{{{{}}}}};",result(values.len()),args(values)),
            Yield(ref values) => line!(self,"return {};",val(values.first().copied().unwrap_or(Imm(0)))),
            Return(v) => line!(self,"return {};",val(v.unwrap_or(Imm(0)))),
            Copy(r, Imm(k)) if self.floats[r] => line!(self, "r{r}=fp({k}UL);"),
            Copy(r,v) => line!(self,"r{r}={};",val(v)),
            Bin(r,op,a,b) => line!(self,"r{r}={};",binary(op,a,b)),
            FloatBin(r,op,a,b) => {
                let expr = format!("{} {} {}", self.floating(a), operator(op), self.floating(b));
                if op.comparison() || self.floats[r] { line!(self,"r{r}={expr};"); }
                else { line!(self,"r{r}=bits({expr});"); }
            }
            FloatPair(pair) => match pair {
                Pair::Load(q,r,i) => line!(self,"memcpy(&q{q},(void*)(r{r}+{}),16);",i*8),
                Pair::Store(r,i,q) => line!(self,"memcpy((void*)(r{r}+{}),&q{q},16);",i*8),
                Pair::Arithmetic(d,op,a,b) => line!(self,"q{d}=q{a} {} q{b};",operator(op)),
                Pair::Scale(d,a,s,true) => line!(self,"q{d}=fp({})*q{a};",val(s)),
                Pair::Scale(d,a,s,false) => line!(self,"q{d}=q{a}*fp({});",val(s)),
                Pair::Sum(d,a) => line!(self,"r{d}=bits(q{a}[0]+q{a}[1]);"),
            },
            // The checked loops following these hints remain the fallback.
            SweepRows { .. } => { rows::sweep(&mut self.out, inst); }
            PackedRows(..) | FloatRepeat{..} => {}
            Sqrt(r,a) => line!(self,"r{r}=bits(sqrt(fp({})));",val(a)),
            Popcount(r,a) => line!(self,"r{r}=__builtin_popcountll({});",val(a)),
            Convert(r,how,a) => {
                let x = val(a);
                let expr = match how {
                    SignedToFloat => format!("bits((double)(S){x})"),
                    UnsignedToFloat => format!("bits((double){x})"),
                    FloatToSigned => format!("to_signed(fp({x}))"),
                    FloatToUnsigned => format!("to_unsigned(fp({x}))"),
                };
                line!(self,"r{r}={expr};");
            }
            Madd(r,a,b,c) => line!(self,"r{r}={}*{}+{};",val(a),val(b),val(c)),
            Select(r,op,a,b,t,f) | SelectInc(r,op,a,b,t,f) => {
                let test = binary(op, a, b);
                if matches!(inst, SelectInc(..)) {
                    // Both operands have already been evaluated. The mask
                    // keeps a pure update branchless even in nested loops.
                    line!(self, "r{r}=choose({test},{},{}+1UL);", val(t), val(f));
                } else {
                    line!(self, "r{r}=({test}) ? {} : {};", val(t), val(f));
                }
            }
            Mark(l) => line!(self,"L{l}:;"),
            Jump(l) => line!(self,"goto L{l};"),
            Branch(op,a,b,l) => line!(self,"if({}) goto L{l};",binary(op,a,b)),
            Guard(op,a,b,fault) =>
                line!(self,"if({}) {};",binary(op,a,b),self.trap(fault,op,a,b)),
            Address(r,n) => line!(self,"r{r}=(W)(storage+{n});"),
            Push(p,v,stride) => line!(self,"push({},{},{stride});",val(p),val(v)),
            Pop(r,p,stride,fault) => {
                let trap=self.trap(fault,Eq,Imm(0),Imm(0));
                line!(self,"{{W p={}, n=load(p+8); if(!n) {trap}; store(p+8,--n);",val(p));
                if stride==1 { line!(self,"r{r}=((uint8_t*)load(p))[n];}}"); }
                else { line!(self,"r{r}=load(load(p)+n*8);}}"); }
            }
            Load(r,p,i) => line!(self,"r{r}=((uint8_t*){})[{}];",val(p),val(i)),
            Store(p,i,v) => line!(self,"((uint8_t*){})[{}]={};",val(p),val(i),val(v)),
            LoadWord(r,p,i) => line!(self,"r{r}=load({}+{}*8);",val(p),val(i)),
            StoreWord(p,i,v) => line!(self,"store({}+{}*8,{});",val(p),val(i),val(v)),
            CountBytes(r,p,n,mask,target,equal) => {
                let test = if equal {"=="} else {"!="};
                line!(self,"{{W k=0; for(W i=0;i<{};i++) k+=((((uint8_t*){})[i]&{mask}){test}{target}); r{r}+=k;}}",val(n),val(p));
            }
            Print(v,true) => line!(self,"puts({}?\"true\":\"false\");",val(v)),
            PrintNumber(v,"%.17g\n") => line!(self,"printf(\"%.17g\\n\",fp({}));",val(v)),
            PrintNumber(v,"%lld\n") => line!(self,"printf(\"%ld\\n\",(S){});",val(v)),
            Print(v,false) | PrintNumber(v,_) => line!(self,"printf(\"%lu\\n\",{});",val(v)),
            Text(ref s) => line!(self,"puts({});",string(s)),
            Zero(p,n) => line!(self,"memset((void*){},0,{n});",val(p)),
        }
    }
}

fn source(funcs: &[Function], locate: &mut Locate) -> Result<String, String> {
    let mut signatures = BTreeMap::new();
    let mut locations = BTreeMap::new();
    for f in funcs {
        signatures.insert(f.name.as_str(), signature(f));
    }
    for op in funcs.iter().flat_map(|f| &f.code) {
        let (name, shape) = match op {
            Call(_, name, words) => (name.as_str(), (words.len(), 1)),
            Invoke(dest, name, words) => (name.as_str(), (words.len(), dest.len())),
            Guard(.., fault) | Pop(.., fault) if fault.pos != Fault::NOWHERE => {
                locations.insert(fault.pos, None);
                continue;
            }
            _ => continue,
        };
        if *signatures.entry(name).or_insert(shape) != shape {
            return Err(format!("inconsistent ABI for {name}"));
        }
    }
    for (&pos, origin) in &mut locations {
        *origin = locate(pos);
    }
    let mut unit = Unit {
        out: include_str!("x86/prelude.h").to_owned(),
        floats: Vec::new(),
        names: BTreeMap::new(),
        locations,
    };
    if funcs.iter().any(|f| f.code.iter().any(|op| matches!(op, SweepRows { .. }))) {
        rows::declarations(&mut unit.out);
    }
    for n in 2..=9 {
        line!(unit, "typedef struct {{W w[{n}];}} Words{n};");
    }
    for (id, (name, (n, m))) in signatures.into_iter().enumerate() {
        unit.names.insert(name, id);
        let symbol = if name == "main" {
            "vx_linux_entry"
        } else {
            name
        };
        if !symbol
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.'))
        {
            return Err(format!("invalid native symbol {symbol}"));
        }
        if symbol == "vx_scan_integer" && (n, m) == (2, 2) {
            unit.out.push_str(include_str!("x86/integer.h"));
            line!(unit, "#define f{id} scan_integer");
            continue;
        }
        // These runtime exits cannot return to a caller. Matching text.c
        // avoids keeping the live state of a loop across an error exit.
        let ret = if matches!(symbol, "vx_fail" | "vx_fail_owned") {
            "_Noreturn void".to_owned()
        } else {
            result(m)
        };
        line!(
            unit,
            "extern {} f{id}({}) __asm__(\"{symbol}\");",
            ret,
            params(n)
        );
    }
    // GCC annotates inline assembly with its source path. Keep the
    // ephemeral build directory out of reproducible assembly listings.
    line!(unit, "#line 1 \"program.c\"");
    for f in funcs {
        let id = unit.names[f.name.as_str()];
        let (n, m) = signature(f);
        line!(unit, "{} f{id}({}) {{", result(m), params(n));
        // An empty literal still needs a non-null address even when
        // there are no other stack allocations in this function.
        if f.storage != 0 || f.code.iter().any(|op| matches!(op, Address(..))) {
            line!(unit, "_Alignas(16) uint8_t storage[{}];", f.storage.max(1));
        }
        if f.code.iter().any(|op| matches!(op, FloatPair(..))) {
            for i in 0..32 {
                line!(unit, "Pair q{i};");
            }
        }
        unit.floats = float_locals(f);
        let mut refs = None;
        for r in 0..f.regs {
            let ty = if unit.floats[r] { "double" } else { "W" };
            line!(unit, "{ty} r{r};");
        }
        let mut code = f.code.as_slice();
        while let [op, rest @ ..] = code {
            if let Some(rem) = remainder_fold(f, code) {
                line!(unit, "{rem}");
                code = rest;
            } else if matches!(op, FloatBin(_, Mul, ..))
                && unit.scaled_add(f, code, refs.get_or_insert_with(|| f.reference_counts()))
            {
                code = &code[2..];
            } else if matches!(op, Bin(_, Shl | Shr | AShr, ..))
                && unit.narrow_add(code, refs.get_or_insert_with(|| f.reference_counts()))
            {
                code = &code[3..];
            } else if matches!(op, Bin(_, And, _, Imm(1)))
                && unit.parity_select(f, code, refs.get_or_insert_with(|| f.reference_counts()))
            {
                code = &code[4..];
            } else if unit.shifted_fold(code) {
                code = &code[3..];
            } else if unit.masked_inputs(code) {
                code = &code[2..];
            } else {
                unit.emit(op);
                code = rest;
            }
        }
        line!(unit, "}}");
    }
    Ok(unit.out)
}

pub fn generate(funcs: &[Function], locate: &mut Locate) -> Result<String, String> {
    let dir = crate::Temp::new()?;
    let input = dir.0.join("program.c");
    std::fs::write(&input, source(funcs, locate)?).map_err(|e| e.to_string())?;
    // A fixed basename keeps the assembler's .file reproducible across stages.
    let output = Command::new("cc")
        .args([
            "-std=gnu11",
            "-O3",
            "-march=native",
            "-fPIC",
            "-fno-semantic-interposition",
            "-ffp-contract=off",
            "-fno-math-errno",
            "-fno-strict-aliasing",
            "-ffunction-sections",
            "-fdata-sections",
            "-S",
            "-o",
            "-",
        ])
        .arg(&input)
        .output()
        .map_err(|e| format!("cannot run cc: {e}"))?;
    if !output.status.success() {
        return Err(format!(
            "x86-64 code generation failed: {}",
            String::from_utf8_lossy(&output.stderr)
        ));
    }
    String::from_utf8(output.stdout).map_err(|e| e.to_string())
}
