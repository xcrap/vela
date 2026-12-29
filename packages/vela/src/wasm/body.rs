use super::{flow, index, Func, Symbols, Ty};
use crate::ir::{Conversion, Function, Inst, Op, Val, R};

// All IR registers are i64 locals. The actual Wasm parameters precede
// them, with conversions at the ABI boundary and for float operations.
struct Body {
    out: Vec<u8>,
    params: usize,
}

impl Body {
    fn indexed(&mut self, opcode: u8, n: usize) {
        self.out.push(opcode);
        index(&mut self.out, n);
    }

    fn set(&mut self, r: R) {
        self.indexed(0x21, self.params + r);
    }

    fn value(&mut self, v: Val) {
        match v {
            Val::Reg(r) => self.indexed(0x20, self.params + r),
            Val::Imm(bits) => {
                self.out.push(0x42); // i64.const
                let mut n = bits as i64;
                while !(-64..64).contains(&n) {
                    self.out.push(n as u8 | 128);
                    n >>= 7;
                }
                self.out.push(n as u8 & 127);
            }
        }
    }

    fn to_word(&mut self, ty: &Ty) {
        match ty {
            Ty::Bool => self.out.extend([0x45, 0x45, 0xad]), // normalize nonzero, extend to i64
            Ty::F64 => self.out.push(0xbd),                  // i64.reinterpret_f64
            _ => {}
        }
    }

    fn argument(&mut self, value: Val, ty: &Ty) {
        self.value(value);
        match ty {
            Ty::Bool => self.out.push(0xa7), // i32.wrap_i64
            Ty::F64 => self.out.push(0xbf),  // f64.reinterpret_i64
            _ => {}
        }
    }

    fn binary(&mut self, op: Op, a: Val, b: Val) {
        use Op::*;
        if op == SDiv {
            // Wasm div_s traps on MIN / -1. Vela requires wrapping negation.
            self.binary(Eq, b, Val::Imm(u64::MAX));
            self.out.extend([0x04, 0x7e]); // if (result i64)
            self.binary(Sub, Val::Imm(0), a);
            self.out.push(0x05); // else
            self.value(a);
            self.value(b);
            self.out.extend([0x7f, 0x0b]); // i64.div_s, end
            return;
        }
        self.value(a);
        self.value(b);
        self.out.push(match op {
            Eq => 0x51,
            Ne => 0x52,
            SLt => 0x53,
            Lt => 0x54,
            SGt => 0x55,
            Gt => 0x56,
            SLe => 0x57,
            Le => 0x58,
            SGe => 0x59,
            Ge => 0x5a,
            Add => 0x7c,
            Sub => 0x7d,
            Mul => 0x7e,
            SDiv => unreachable!(),
            Div => 0x80,
            SRem => 0x81,
            Rem => 0x82,
            And => 0x83,
            Or => 0x84,
            Xor => 0x85,
            Shl => 0x86,
            AShr => 0x87,
            Shr => 0x88,
        });
    }

    fn float(&mut self, op: Op, a: Val, b: Val) -> Result<(), &'static str> {
        use Op::*;
        self.argument(a, &Ty::F64);
        self.argument(b, &Ty::F64);
        self.out.push(match op {
            Eq => 0x61,
            Ne => 0x62,
            Lt => 0x63,
            Gt => 0x64,
            Le => 0x65,
            Ge => 0x66,
            Add => 0xa0,
            Sub => 0xa1,
            Mul => 0xa2,
            Div => 0xa3,
            _ => return Err("unsupported floating-point operation"),
        });
        self.out.push(if op.comparison() { 0xad } else { 0xbd });
        Ok(())
    }

    fn convert(&mut self, op: Conversion, value: Val) {
        self.value(value);
        use Conversion::*;
        match op {
            SignedToFloat => self.out.extend([0xb9, 0xbd]),
            UnsignedToFloat => self.out.extend([0xba, 0xbd]),
            // trunc_sat preserves Vela's saturation and NaN-to-zero rule.
            FloatToSigned => self.out.extend([0xbf, 0xfc, 6]),
            FloatToUnsigned => self.out.extend([0xbf, 0xfc, 7]),
        }
    }
}

pub(super) fn emit(fun: &Function, f: &Func, symbols: &Symbols) -> Result<Vec<u8>, &'static str> {
    use Inst::*;
    if fun.regs + f.params.len() > 50_000 {
        return Err("exceeds 50000 Wasm locals");
    }
    let mut body = Body {
        out: vec![1],
        params: f.params.len(),
    };
    index(&mut body.out, fun.regs);
    body.out.push(0x7e); // one group of i64 locals
    let mut active = Vec::new();
    for (at, boundary) in flow::plan(&fun.code)?.iter().enumerate() {
        for _ in 0..boundary.close {
            active.pop();
            body.out.push(0x0b);
        }
        for &(name, back) in boundary.open.iter().rev() {
            active.push(name);
            body.out.extend([if back { 0x03 } else { 0x02 }, 0x40]); // loop or block
        }
        let Some(inst) = fun.code.get(at) else { break };
        match *inst {
            Mark(_) => {}
            Jump(label) | Branch(_, _, _, label) => {
                let depth = active
                    .iter()
                    .rev()
                    .position(|&l| l == label)
                    .ok_or("invalid branch")?;
                if let Branch(op, a, b, _) = *inst {
                    body.binary(op, a, b);
                    body.indexed(0x0d, depth); // br_if
                } else {
                    body.indexed(0x0c, depth); // br
                }
            }
            Guard(op, a, b, _) => {
                body.binary(op, a, b);
                body.out.extend([0x04, 0x40, 0x00, 0x0b]); // if, unreachable, end
            }
            Arg(r, i) => {
                let param = f.params.get(i).ok_or("unsupported parameter layout")?;
                body.indexed(0x20, i);
                body.to_word(&param.ty);
                body.set(r);
            }
            Copy(r, a) => {
                body.value(a);
                body.set(r);
            }
            Bin(r, op, a, b) => {
                body.binary(op, a, b);
                if op.comparison() {
                    body.out.push(0xad); // i64.extend_i32_u
                }
                body.set(r);
            }
            Madd(r, a, b, c) => {
                body.binary(Op::Mul, a, b);
                body.value(c);
                body.out.push(0x7c);
                body.set(r);
            }
            Select(r, op, a, b, yes, no) | SelectInc(r, op, a, b, yes, no) => {
                body.value(yes);
                if matches!(inst, SelectInc(..)) {
                    body.binary(Op::Add, no, Val::Imm(1));
                } else {
                    body.value(no);
                }
                body.binary(op, a, b);
                body.out.push(0x1b);
                body.set(r);
            }
            Popcount(r, v) => {
                body.value(v);
                body.out.push(0x7b);
                body.set(r);
            }
            FloatBin(r, op, a, b) => {
                body.float(op, a, b)?;
                body.set(r);
            }
            Sqrt(r, a) => {
                body.argument(a, &Ty::F64);
                body.out.extend([0x9f, 0xbd]);
                body.set(r);
            }
            Convert(r, op, v) => {
                body.convert(op, v);
                body.set(r);
            }
            Call(dst, ref name, ref args) => {
                let &(id, callee) = symbols
                    .get(name.as_str())
                    .ok_or("requires a runtime or external call")?;
                if args.len() != callee.params.len() || dst.is_none() != (callee.ret == Ty::Void) {
                    return Err("unsupported call layout");
                }
                for (&value, param) in args.iter().zip(&callee.params) {
                    body.argument(value, &param.ty);
                }
                body.indexed(0x10, id);
                if let Some(r) = dst {
                    body.to_word(&callee.ret);
                    body.set(r);
                }
            }
            Return(value) => {
                if let Some(v) = value {
                    body.argument(v, &f.ret);
                }
                body.out.push(0x0f);
            }
            Print(..) | PrintNumber(..) | Text(..) => return Err("print needs a host runtime"),
            Literal(..) | Length(..) => return Err("text and blobs require memory"),
            FunctionAddress(..) | Indirect(..) => return Err("callbacks require a function table"),
            Invoke(..) | Yield(..) => return Err("multiple result words are unsupported"),
            _ => return Err("requires storage or a native runtime instruction"),
        }
    }
    // A block whose arms both return still has an empty stack at its end
    // according to the Wasm validator. Lowering has checked every return.
    body.out.extend([0x00, 0x0b]); // unreachable, end
    Ok(body.out)
}
