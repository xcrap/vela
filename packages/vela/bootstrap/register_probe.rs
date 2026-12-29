// Compile the actual allocator twice with only the emitter's output types.
// No generated assembly or interpreter is needed to inspect unused homes,
// save lists, frame offsets and spill-limit errors.
#![allow(dead_code)]
#[path = "../src/ir.rs"]
mod ir;
use ir::{Inst::*, Val::*, *};
#[path = "../src/arm/registers.rs"]
mod registers;

#[derive(Clone, Copy, Debug)]
enum Home {
    Cpu(u8),
    Fpu(u8),
    Stack(usize),
}

#[derive(Debug)]
struct Frame {
    homes: Vec<Home>,
    saved: Vec<u8>,
    bytes: usize,
    base: usize,
    calls: bool,
}

fn probe(regs: usize, code: Vec<Inst>) {
    let frame = registers::allocate(&Function {
        name: "test".into(),
        code,
        regs,
        storage: 24,
    });
    println!("{frame:?}");
}

fn live_cases() {
    // Targeting a forward label cannot extend a lifetime. A backwards
    // branch can, including one that crosses a previous loop extension.
    let outer = usize::MAX;
    let inner = 11;
    for target in [outer, inner] {
        let mut code = vec![
            Arg(0, 0),
            Jump(inner),
            Mark(outer),
            Copy(1, Reg(0)),
            Mark(inner),
            Copy(2, Reg(1)),
            Mark(3),
            Jump(outer),
            Text("crossed".into()),
            Branch(Op::Eq, Reg(2), Imm(0), target),
        ];
        probe(4, code.clone());
        // Repeated labels use the most recent mark.
        code.extend([Mark(target), Copy(3, Reg(1)), Jump(target)]);
        probe(4, code);
    }
    // Exercise both sides of the dense limit with a live value that
    // needs a saved register only if the branch reaches the first mark.
    for label in [0, 6, 7, usize::MAX - 1, usize::MAX] {
        for other in [label, label ^ usize::MAX] {
            probe(
                2,
                vec![
                    Arg(0, 0),
                    Mark(label),
                    Copy(1, Reg(0)),
                    Mark(other),
                    Text("call".into()),
                    Branch(Op::Eq, Reg(1), Imm(0), label),
                    Jump(other),
                ],
            );
        }
    }
    for n in [0, 1, 7, 8, 24, 56, 63, 64, 65, 72, usize::MAX] {
        probe(3, vec![Arg(1, 0), Zero(Reg(1), n), Copy(2, Reg(1))]);
    }
    // A terminating call needs a frame but does not force a saved home.
    for name in ["vx_fail", "vx_fail_owned", "ordinary"] {
        for dest in [None, Some(1)] {
            probe(
                2,
                vec![
                    Arg(0, 0),
                    Call(dest, name.into(), vec![Reg(0)]),
                    Return(Some(Reg(0))),
                ],
            );
        }
    }
    // Register order must resolve ties even when operands arrive backwards.
    for n in [0, 1, 8, 9, 10, 11, 18, 19, 257, MAX_ARG_WORDS] {
        let args: Vec<Val> = (0..n).rev().map(Reg).collect();
        probe(n, vec![Yield(args.clone())]);
        probe(n + 2, vec![Indirect(vec![n], Reg(n + 1), args.clone(), false)]);
        probe(n, vec![Call(None, "normal".into(), args)]);
    }
    let mut random = 0xa151_26f1u64;
    let mut draw = |n: usize| {
        random = random.wrapping_mul(6364136223846793005).wrapping_add(1);
        ((random >> 32) as usize) % n
    };
    for _ in 0..400 {
        let regs = 1 + draw(64);
        let mut code = Vec::new();
        for _ in 0..100 {
            let (r, a, b) = (draw(regs), Reg(draw(regs)), Reg(draw(regs)));
            let q = draw(32) as u8;
            let make = match draw(25) {
                0 => Mark(draw(10)),
                1 => Jump(draw(10)),
                2 => Branch(Op::Ne, a, b, draw(10)),
                3 => Sqrt(r, a),
                4 => FloatBin(r, Op::Add, a, b),
                5 => FloatBin(r, Op::Le, a, b),
                6 => Convert(r, Conversion::UnsignedToFloat, a),
                7 => Convert(r, Conversion::FloatToSigned, b),
                8 => FloatPair(Pair::Scale(q, 3, a, true)),
                9 => FloatPair(Pair::Sum(r, q)),
                10 => FloatPair(Pair::Arithmetic(q, Op::Mul, 2, 3)),
                11 => FloatPair(Pair::Store(r, 8, q)),
                12 => FloatPair(Pair::Load(q, r, 8)),
                13 => Push(a, b, 1),
                14 => PrintNumber(b, "i64"),
                15 => Call(None, "vx_fail_owned".into(), vec![a]),
                16 => Invoke(vec![r], "nested".into(), vec![b; draw(32)]),
                17 => Indirect(vec![r], a, vec![b; draw(32)], false),
                18 => Zero(a, draw(12) * 8),
                _ => Copy(r, b),
            };
            code.push(make);
        }
        probe(regs, code);
    }
}

fn main() {
    live_cases();
    probe(0, vec![]);
    probe(4, vec![Arg(3, 0), Sqrt(1, Reg(3)), Return(Some(Reg(1)))]);
    probe(
        3,
        vec![
            Arg(0, 0),
            Mark(1),
            Copy(1, Reg(0)),
            Text("x".into()),
            Copy(2, Reg(1)),
            Jump(1),
        ],
    );
    // Both endpoints of a call are inclusive. Cover stacked arguments,
    // a simultaneous tie at instruction zero and reuse after the call.
    for width in [1, 8, 9, 10, 11, 18, 19, 32, 63] {
        let regs = width * 2;
        probe(
            regs,
            vec![
                Invoke(
                    (width..regs).collect(),
                    "callee".into(),
                    (0..width).map(Reg).collect(),
                ),
                Yield((width..regs).map(Reg).collect()),
            ],
        );
        probe(
            regs,
            vec![
                Yield((0..width).map(Reg).collect()),
                Yield((width..regs).map(Reg).collect()),
            ],
        );
    }
    // Vary the number of scalar FP homes, first call and count of values
    // dying before that call. The rest must use saved registers or spills.
    for limit in 16..=32 {
        for cut in [0, 1, 8, 10, 18, 24, 34, 40] {
            let mut deaths = vec![0, cut / 2, cut];
            deaths.dedup();
            for dead in deaths {
                let mut code = vec![Arg(40, 0)];
                if limit < 32 {
                    code.push(FloatPair(Pair::Load(limit, 40, 0)));
                }
                code.extend((0..cut).map(|r| Sqrt(r, Imm(0))));
                code.push(Yield((0..dead).map(Reg).collect()));
                code.push(Text("call".into()));
                code.push(Text("next".into()));
                code.extend((cut..40).map(|r| Sqrt(r, Imm(0))));
                code.push(Yield((dead..40).map(Reg).collect()));
                probe(41, code);
            }
        }
    }
    // Eighteen GP homes, then 4093 addressable slots and one too many.
    for width in [4111, 4112] {
        probe(width, vec![Yield((0..width).map(Reg).collect())]);
    }
}
