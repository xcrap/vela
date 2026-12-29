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
        assert!(steps <= 68 * code.len());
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
            Bin(d, And, x, y) => words[d] = value(x) & value(y),
            Bin(d, Or, x, y) => words[d] = value(x) | value(y),
            Bin(d, Xor, x, y) => words[d] = value(x) ^ value(y),
            Bin(d, Shr, x, y) => words[d] = value(x) >> value(y),
            Select(d, Lt, x, y, a, b) => words[d] = value(if value(x) < value(y) { a } else { b }),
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

fn check_induction(body: &[Inst], eligible: bool) {
    for bound in [None, Some(Reg(3))] {
        let (mut regs, mut labels) = (FIRST_FREE, 1);
        let mut code = vec![];
        loops::unroll_induction(
            &mut code,
            body,
            COUNT,
            bound,
            LIMIT,
            &mut regs,
            &mut labels,
            0,
        );
        println!("{regs} {labels} {code:?}");
        assert_eq!(!code.is_empty(), eligible, "{body:?}");
        if !eligible {
            assert_eq!((regs, labels), (FIRST_FREE, 1));
            continue;
        }
        let Bin(_, Mul, _, Imm(k)) = body[0] else {
            panic!()
        };
        let Bin(_, Add, _, Imm(b)) = body[1] else {
            panic!()
        };
        let mut lanes = 0;
        let mut expected = u64::MAX - 2;
        let mut words = vec![0; regs];
        for inst in code {
            match inst {
                Copy(r, Imm(n)) => words[r] = n,
                Madd(0, _, Reg(scale), Reg(offset)) => {
                    expected = expected.wrapping_mul(k).wrapping_add(b);
                    assert_eq!(
                        (u64::MAX - 2)
                            .wrapping_mul(words[scale])
                            .wrapping_add(words[offset]),
                        expected
                    );
                    lanes += 1;
                }
                _ => {}
            }
        }
        assert_eq!(lanes, if bound.is_some() { 2 } else { 4 });
    }
}

fn check_memory() {
    let store = Store(Reg(1), Reg(2), Reg(0));
    for (k, b) in [
        (0, 0),
        (1, 5),
        (u64::MAX - 1, 1 << 63),
        (6364136223846793005, 1),
    ] {
        let mut body = vec![Bin(5, Mul, Reg(0), Imm(k)), Bin(0, Add, Reg(5), Imm(b))];
        check_induction(&body, false);
        body.push(store.clone());
        check_induction(&body, true);
        for effect in [
            Copy(5, Imm(0)),
            Copy(6, Reg(5)),
            Load(0, Reg(2), Imm(0)),
            LoadWord(COUNT, Reg(1), Reg(2)),
            StoreWord(Reg(1), Reg(2), Reg(5)),
            Store(Reg(5), Imm(5), Imm(5)),
            Guard(Eq, Imm(0), Reg(5), "stop".into()),
            Mark(1),
            Branch(Eq, Reg(0), Imm(0), 1),
            Call(None, "print".into(), vec![]),
        ] {
            body.push(effect);
            check_induction(&body, false);
            body.pop();
        }
        body.extend([
            Guard(Ge, Reg(2), Imm(5), "stop".into()),
            Load(6, Reg(1), Reg(2)),
            LoadWord(7, Reg(1), Imm(5)),
            StoreWord(Reg(1), Reg(2), Imm(5)),
        ]);
        body.resize(26, Copy(6, Imm(5)));
        check_induction(&body, true);
        body.push(store.clone());
        check_induction(&body, false);
    }

    for base in [Imm(0), Reg(0), Reg(1)] {
        for len in [Imm(0), Reg(0), Reg(2)] {
            for op in [Eq, Ne, Gt] {
                for mask in [None, Some(0), Some(127), Some(255), Some(256)] {
                    for target in [0, 255, 256, u64::MAX] {
                        let mut body = vec![Load(5, base, Reg(COUNT))];
                        if let Some(k) = mask {
                            body.push(Bin(6, And, Reg(5), Imm(k)));
                        }
                        let src = if mask.is_some() { 6 } else { 5 };
                        body.extend([
                            Branch(op, Reg(src), Imm(target), 1),
                            Bin(0, Add, Reg(0), Imm(1)),
                            Mark(1),
                        ]);
                        let plan = loops::byte_count(&body, COUNT, base, len);
                        println!("{plan:?}");
                        let eligible = !matches!(op, Gt)
                            && target <= 255
                            && mask.unwrap_or(255) <= 255
                            && base != Reg(0)
                            && len != Reg(0);
                        assert_eq!(plan.is_some(), eligible);
                        if let Some(inst) = plan {
                            let CountBytes(0, a, n, m, t, equal) = inst else {
                                panic!()
                            };
                            assert_eq!(
                                (a, n, m, t, equal),
                                (
                                    base,
                                    len,
                                    mask.unwrap_or(255) as u8,
                                    target as u8,
                                    matches!(op, Ne)
                                )
                            );
                            *body.last_mut().unwrap() = Mark(2);
                            assert!(loops::byte_count(&body, COUNT, base, len).is_none());
                        }
                    }
                }
            }
        }
    }
}

fn check_cycle(body: &[Inst], bits: Option<u32>) {
    let (mut regs, mut labels) = (FIRST_FREE, 1);
    let mut code = vec![];
    let rewrite = loops::sum_cycles(&mut code, body, COUNT, Reg(3), &mut regs, &mut labels, 0);
    assert_eq!(rewrite, bits.is_some(), "{body:?}");
    println!("{regs} {labels} {code:?}");
    let Some(bits) = bits else {
        assert_eq!((regs, labels), (FIRST_FREE, 1));
        assert!(code.is_empty());
        return;
    };
    assert!(matches!(code[1], Bin(_, Shr, Reg(3), Imm(k)) if k == bits as u64));
    if bits > 5 {
        return;
    }
    let period = 1u64 << bits;
    for n in [0, 1, period - 1, period, period + 1, 3 * period + 2] {
        let mut actual = vec![0; regs];
        actual[..4].copy_from_slice(&[u64::MAX - 2, 5, 11, n]);
        let mut expected = actual.clone();
        run(&code, &mut actual);
        for i in 0..n {
            expected[COUNT] = i;
            run(body, &mut expected);
        }
        assert_eq!(
            &actual[..COUNT],
            &expected[..COUNT],
            "body={body:?} count={n}"
        );
    }
}

fn check_periodic() {
    let add = Bin(0, Add, Reg(0), Reg(5));
    let mask = Bin(5, And, Reg(COUNT), Imm(15));
    check_cycle(&[], None);
    check_cycle(&[add.clone()], None);
    for width in 0..=64 {
        let k = if width == 64 {
            u64::MAX
        } else {
            (1u64 << width) - 1
        };
        let expected = (width <= 20).then_some(width);
        let prep = Bin(5, And, Reg(6), Imm(k));
        for op in [Add, Sub, Mul, And, Or, Xor] {
            check_cycle(
                &[Bin(6, op, Reg(COUNT), Reg(1)), prep.clone(), add.clone()],
                expected,
            );
        }
    }
    check_cycle(
        &[
            Copy(6, Reg(COUNT)),
            Bin(5, And, Reg(6), Imm(17)),
            Bin(0, Add, Reg(5), Reg(0)),
        ],
        Some(5),
    );
    check_cycle(
        &[
            mask.clone(),
            Bin(6, And, Reg(COUNT), Imm(3)),
            Select(5, Lt, Reg(6), Imm(1), Reg(5), Reg(2)),
            add.clone(),
        ],
        Some(4),
    );
    check_cycle(
        &[mask.clone(), Bin(5, Shr, Reg(5), Imm(1)), add.clone()],
        Some(4),
    );
    for effect in [
        Copy(1, Reg(5)),
        Copy(5, Reg(0)),
        Copy(COUNT, Imm(4)),
        Copy(5, Imm(0)),
        Load(6, Reg(1), Reg(2)),
        Store(Reg(2), Reg(1), Imm(0)),
        Bin(6, Shr, Reg(COUNT), Imm(1)),
        Bin(5, Add, Reg(5), Reg(COUNT)),
        Select(5, Lt, Reg(5), Imm(2), Reg(1), Reg(0)),
        Select(5, Lt, Reg(5), Imm(2), Reg(COUNT), Reg(1)),
    ] {
        check_cycle(&[mask.clone(), effect, add.clone()], None);
    }
    check_cycle(&[mask.clone(), Bin(0, Add, Reg(5), Reg(5))], None);
    check_cycle(&[mask.clone(), Bin(0, Add, Reg(0), Imm(5))], None);
    check_cycle(&[mask, Bin(5, Add, Reg(0), Reg(5))], None);
}

mod bulk_probe;
mod collection_probe;

fn main() {
    bulk_probe::run();
    collection_probe::run();
    check_periodic();
    check_memory();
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
