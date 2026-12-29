// Feed the real seed and rebuilt scalar writers the same IR. Keep enough
// words live to force stack transfers, and mark two inputs as floating.
#![allow(dead_code)]
#[path = "../src/ir.rs"]
mod ir;
#[path = "../src"]
mod backend {
    #[allow(unused_imports)]
    pub mod arm;
}
// No source locations are supplied, so the diagnostic renderer is unused.
mod inspect {
    pub mod text {
        pub fn clean(_: &str, _: usize) -> String {
            unreachable!()
        }
    }
}
// This probe uses neither indirect calls nor function addresses.
mod runtime {
    pub fn symbol(_: &str) -> String {
        unreachable!()
    }
}
use backend::arm;
use ir::{Inst::*, Op::*, Val::*, *};

const LARGE: u64 = 0xffee_0022_1234_abcd;

fn emit(code: Vec<Inst>) {
    let f = Function {
        name: "test".into(),
        regs: 32,
        storage: 0,
        code,
    };
    let text = arm::generate(&[f], false, &mut |_| None).unwrap();
    print!("{text}");
}

fn main() {
    let mut constants = vec![
        0, 1, 3, 10, 4095, 4096, 4097, 8192, 0xfff000, 1 << 24, LARGE, u64::MAX,
    ];
    for bit in 1..64 {
        constants.extend([(1 << bit) - 1, 1 << bit, (1 << bit) + 1]);
    }
    for dst in [0, 1, 30] {
        let mut code: Vec<_> = (0..32).map(|r| Arg(r, r)).collect();
        code.push(FloatBin(1, Add, Reg(1), Reg(2)));
        for a in [Reg(0), Reg(1), Reg(30), Imm(0), Imm(LARGE)] {
            code.push(Copy(dst, a));
            for b in constants.iter().copied().map(Imm).chain([Reg(0), Reg(2), Reg(31)]) {
                for op in [Add, Sub, Mul, Div, Rem, SDiv, SRem, Shl, Shr, AShr, And, Or, Xor] {
                    if b == Imm(0) && matches!(op, Div | Rem | SDiv | SRem) {
                        continue;
                    }
                    code.push(Bin(dst, op, a, b));
                }
                for c in [Imm(0), Imm(4095), Imm(4096), Imm(LARGE), Reg(2), Reg(31)] {
                    code.push(Madd(dst, a, b, c));
                    code.push(Madd(dst, b, a, c));
                }
            }
        }
        code.extend((0..32).map(|r| Copy(r, Reg(r))));
        emit(code);
    }
    // Both sides of the long-branch threshold, including branches that
    // fold away entirely and branches with unencodable immediates.
    for far in [false, true] {
        for op in [Eq, Ne, Lt, Le, Gt, Ge, SLt, SLe, SGt, SGe] {
            let mut code: Vec<_> = (0..32).map(|r| Arg(r, r)).collect();
            code.push(FloatBin(1, Add, Reg(1), Reg(2)));
            for a in [Reg(0), Reg(1), Reg(30), Imm(0), Imm(LARGE)] {
                for b in [Reg(2), Reg(31), Imm(0), Imm(4095), Imm(4096), Imm(LARGE)] {
                    code.push(Branch(op, a, b, usize::MAX));
                    code.push(Guard(op, a, b, "test".into()));
                    for dst in [0, 1, 30] {
                        code.push(Bin(dst, op, a, b));
                        code.push(SelectInc(dst, op, a, b, Imm(LARGE), Reg(31)));
                        code.push(Select(dst, op.invert(), a, b, Reg(2), Imm(0)));
                        code.push(Select(dst, op, a, b, Imm(LARGE), Imm(LARGE)));
                    }
                }
            }
            code.extend((0..32).map(|r| Copy(r, Reg(r))));
            if far {
                code.extend((0..4096).map(|_| Copy(0, Reg(0))));
            }
            code.push(Mark(usize::MAX));
            emit(code);
        }
    }
}
