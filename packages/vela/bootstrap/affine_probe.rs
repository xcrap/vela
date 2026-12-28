// Exercise the complete batch_affine pass, including its emitted control flow.
// Check each accepted rewrite against a separate scalar interpreter.
#![allow(dead_code)]
#[path = "../src/ir.rs"]
mod ir;
#[path = "../src/opt/loops.rs"]
mod loops;
use ir::{Inst::*, Op::*, Val::*, *};
use std::collections::BTreeMap;
#[cfg(not(vela_bootstrap))]
use std::collections::BTreeSet;

fn fresh(next: &mut usize) -> usize {
    let n = *next;
    *next += 1;
    n
}

const COUNT: R = 4;
const LIMIT: R = COUNT + 1;
const FIRST_FREE: R = 10;

fn run(code: &[Inst], words: &mut [u64]) -> bool {
    let mut pc = 0;
    let mut steps = 0;
    while let Some(ins) = code.get(pc) {
        pc += 1;
        steps += 1;
        assert!(steps <= 4 * code.len());
        let value = |x| match x {
            Imm(n) => n,
            Reg(r) => words[r],
        };
        match *ins {
            Copy(d, x) => words[d] = value(x),
            Bin(d, Add, x, y) => words[d] = value(x).wrapping_add(value(y)),
            Bin(d, Sub, x, y) => words[d] = value(x).wrapping_sub(value(y)),
            Bin(d, Mul, x, y) => words[d] = value(x).wrapping_mul(value(y)),
            Madd(d, x, y, z) => words[d] = value(x).wrapping_mul(value(y)).wrapping_add(value(z)),
            Mark(_) => {}
            Branch(op, x, y, label) => {
                let taken = match op {
                    Lt => value(x) < value(y),
                    Ge => value(x) >= value(y),
                    Eq => value(x) == value(y),
                    _ => unreachable!(),
                };
                if taken {
                    if label == 0 {
                        return true;
                    }
                    pc = code
                        .iter()
                        .position(|i| matches!(i, Mark(l) if *l == label))
                        .unwrap();
                }
            }
            _ => panic!("unexpected instruction {ins:?}"),
        }
    }
    false
}

fn check(body: &[Inst], eligible: bool) {
    let (mut regs, mut labels) = (FIRST_FREE, 1);
    let mut code = Vec::new();
    loops::batch_affine(&mut code, body, LIMIT, COUNT, &mut regs, &mut labels, 0);
    assert_eq!(!code.is_empty(), eligible, "{body:?}");
    println!("{regs} {labels} {code:?}");
    if !eligible {
        assert_eq!((regs, labels), (FIRST_FREE, 1));
        return;
    }
    for n in [0, 1, 63, 64, 65, 127, 128, 193] {
        let mut actual = vec![0; regs];
        actual[..LIMIT].copy_from_slice(&[u64::MAX - n, 0x8000000000000001, n + 7, 37, n]);
        let mut expected = actual.clone();
        let finished = run(&code, &mut actual);
        assert_eq!(finished, n >= 64 && n % 64 == 0);
        assert_eq!(actual[COUNT], n % 64);
        for _ in 0..actual[COUNT] {
            run(body, &mut actual);
        }
        for _ in 0..n {
            run(body, &mut expected);
        }
        assert_eq!(
            &actual[..COUNT],
            &expected[..COUNT],
            "body={body:?} count={n}"
        );
    }
}

fn main() {
    check(&[], false);
    check(&[Copy(5, Reg(0))], false);
    check(&[Copy(0, Reg(5)), Copy(5, Imm(1))], false);
    check(&[Bin(0, Mul, Reg(1), Reg(1))], false);
    check(&[Bin(0, Add, Reg(1), Reg(2)), Copy(3, Reg(0))], false);
    for effect in [
        Load(0, Reg(1), Reg(2)),
        Store(Reg(0), Imm(0), Reg(1)),
        Guard(Eq, Reg(1), Imm(0), "division by zero".into()),
        Bin(0, Div, Reg(0), Imm(2)),
        Bin(0, Xor, Reg(0), Imm(1)),
        Call(None, "print".into(), vec![Reg(0)]),
    ] {
        check(&[Bin(0, Add, Reg(0), Imm(1)), effect], false);
    }
    // A pure offset, identity and simultaneous rotation need different copies.
    check(&[Copy(1, Imm(u64::MAX))], true);
    check(&[Copy(1, Reg(1))], true);
    check(
        &[
            Copy(5, Reg(2)),
            Copy(2, Reg(1)),
            Copy(1, Reg(0)),
            Copy(0, Reg(5)),
        ],
        true,
    );
    check(
        &[
            Bin(2, Sub, Imm(0), Reg(0)),
            Bin(1, Mul, Reg(2), Imm(u64::MAX)),
        ],
        true,
    );
    check(&[Bin(1, Mul, Imm(1 << 63), Imm(2))], true);
    check(
        &[Bin(1, Mul, Imm(3), Reg(1)), Bin(1, Add, Reg(1), Reg(1))],
        true,
    );

    // Reassign temporaries and state in the same body, including both sides
    // of the 20-instruction budget. All sources have an earlier definition.
    let mut seed = 0x54f048b1ac8du64;
    let mut draw = || {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        seed
    };
    for width in 1..=3 {
        for size in 1..=21 {
            for _ in 0..5 {
                let mut known = (0..width).collect::<Vec<_>>();
                let mut body = Vec::new();
                for i in 0..size {
                    let d = if i + 1 == size || draw() & 1 == 0 {
                        draw() as usize % width
                    } else {
                        LIMIT + draw() as usize % (FIRST_FREE - LIMIT)
                    };
                    let a = Reg(known[draw() as usize % known.len()]);
                    let b = Reg(known[draw() as usize % known.len()]);
                    let k = Imm(draw());
                    body.push(match draw() % 8 {
                        0 => Copy(d, a),
                        1 => Bin(d, Add, a, b),
                        2 => Bin(d, Sub, a, b),
                        3 => Bin(d, Mul, a, k),
                        4 => Bin(d, Mul, k, b),
                        5 => Bin(d, Sub, k, a),
                        6 => Bin(d, Add, k, a),
                        _ => Bin(d, Add, a, k),
                    });
                    known.push(d);
                }
                check(&body, size <= 20);
            }
        }
    }
}
