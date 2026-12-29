// Feed identical typed branches to the Rust and Vela implementations. Check
// the selected values separately by executing each arm as straight-line IR.
#![allow(dead_code)]
#[path = "../src/ir.rs"]
mod ir;
use ir::{Inst::*, Op::*, Val::*, *};
use std::collections::{BTreeMap, BTreeSet};
#[path = "../src/opt/branches_seed.rs"]
mod seed;
#[path = "../src/opt/branches_stage.rs"]
mod stage;

fn fresh(next: &mut usize) -> usize {
    let n = *next;
    *next += 1;
    n
}

fn evaluate(code: &[Inst], input: u64) -> [u64; 4] {
    let mut regs = [0; 48];
    regs[..4].copy_from_slice(&[input, u64::MAX, 1 << 63, 107]);
    for op in code {
        let v = |x| match x {
            Imm(k) => k,
            Reg(i) => regs[i],
        };
        let (r, value) = match *op {
            Copy(d, x) => (d, v(x)),
            Bin(d, Add, x, y) => (d, v(x).wrapping_add(v(y))),
            Bin(d, Xor, x, y) => (d, v(x) ^ v(y)),
            Select(d, Ne, x, y, a, b) => (d, if v(x) != v(y) { v(a) } else { v(b) }),
            _ => panic!("unexpected instruction {op:?}"),
        };
        regs[r] = value;
    }
    regs[..4].try_into().unwrap()
}

fn run(first: &[Inst], second: &[Inst], eligible: bool) {
    let mut a = vec![Branch(Eq, Reg(0), Imm(0), 9)];
    a.extend_from_slice(first);
    a.push(Jump(10));
    let split = a.len();
    a.push(Mark(9));
    a.extend_from_slice(second);
    let mut b = a.clone();
    let (mut n, mut m) = (8, 8);
    assert_eq!(seed::select_diamond(&mut a, 0, split, 4, &mut n), eligible);
    assert_eq!(stage::select_diamond(&mut b, 0, split, 4, &mut m), eligible);
    assert_eq!(n, m);
    assert_eq!(format!("{a:?}"), format!("{b:?}"));
    if eligible {
        for input in [0, 1, u64::MAX] {
            let arm = if input == 0 { second } else { first };
            assert_eq!(evaluate(&b, input), evaluate(arm, input));
        }
    }
}

fn main() {
    check_merges();
    check_scales();
    let steps = [
        Copy(1, Reg(0)),
        Copy(0, Reg(3)),
        Copy(0, Imm(u64::MAX)),
        Bin(0, Add, Reg(0), Imm(1)),
        Bin(1, Xor, Reg(3), Reg(0)),
        Copy(3, Reg(1)),
        Copy(2, Imm(1 << 63)),
    ];
    let mut tested = 0;
    for n in 0..=16 {
        for split in 0..=n {
            for start in 0..steps.len() {
                let both: Vec<_> = steps.iter().cycle().skip(start).take(n).cloned().collect();
                run(&both[..split], &both[split..], n <= 15);
                tested += 1;
            }
        }
    }
    let tmp = [
        Bin(5, Add, Reg(1), Reg(2)),
        Copy(1, Reg(5)),
        Copy(3, Reg(1)),
    ];
    run(&tmp, &steps, true);
    for effect in [
        Guard(Eq, Reg(2), Imm(0), "division by zero".into()),
        Call(None, "print".into(), vec![]),
        Load(4, Reg(1), Reg(0)),
        Store(Reg(3), Reg(1), Imm(0)),
        FloatBin(1, Add, Reg(1), Reg(1)),
    ] {
        run(std::slice::from_ref(&effect), &steps, false);
        run(&tmp, &[effect], false);
        tested += 2;
    }
    println!(
        "Branch selection matched {} rewrites and fallbacks",
        tested + 1
    );
}

// Compare the decisions before the shared IR emitter sees either plan.
// Cover registers that alias operands, arbitrary literal bits, effects,
// extra uses, live writes and mismatched branch destinations.
#[path = "../src/opt/peepholes_seed.rs"]
mod seed_merges;
#[path = "../src/opt/peepholes_stage.rs"]
mod stage_merges;

fn check_merges() {
    let values = [
        Reg(0),
        Reg(1),
        Reg(2),
        Imm(0),
        Imm(1),
        Imm(2),
        Imm(3),
        Imm(4),
        Imm(5),
        Imm(1 << 63),
        Imm((1 << 63) + 1),
        Imm(u64::MAX),
    ];
    let mut cases = 0;
    let mut merged = BTreeSet::new();
    for x in values {
        for y in values {
            for z in values {
                for first in [
                    Bin(1, Mul, x, z),
                    Bin(1, Add, x, z),
                    Bin(1, Sub, x, z),
                    Select(1, Lt, x, y, z, x),
                    SelectInc(1, Ne, x, y, x, z),
                    LoadWord(1, x, z),
                ] {
                    for second in [
                        Bin(0, Add, x, y),
                        Select(0, Ge, z, x, x, y),
                        Copy(0, y),
                        Store(x, y, z),
                    ] {
                        for mentions in [2, 3] {
                            let counts = [0, mentions, 0];
                            let action = seed_merges::pair(&first, &second, &counts);
                            assert_eq!(
                                action,
                                stage_merges::pair(&first, &second, &counts),
                                "{first:?} then {second:?} ({mentions} mentions)"
                            );
                            merged.insert(action);
                            cases += 1;
                        }
                    }
                }
                for inc in [
                    Bin(1, Add, Reg(1), Imm(1)),
                    Bin(1, Add, x, z),
                    Bin(1, Sub, x, z),
                ] {
                    for copy in [
                        None,
                        Some(Copy(2, z)),
                        Some(Copy(1, z)),
                        Some(Store(x, y, z)),
                    ] {
                        let mut code = vec![Branch(Ne, x, y, 4)];
                        code.extend(copy);
                        code.push(inc.clone());
                        for end in [4, 5] {
                            assert_eq!(
                                seed_merges::counter(&code, end),
                                stage_merges::counter(&code, end),
                                "{code:?} ending at {end}"
                            );
                            cases += 1;
                        }
                    }
                }
            }
        }
    }
    assert_eq!(merged, BTreeSet::from([0, b'C', b'F', b'L', b'R', b'T']));
    let mut accepted = 0;
    for tag in 0..=22 {
        for inner in 0..=22 {
            for prefix in [
                vec![],
                vec![Bin(4, Op::from_bootstrap_tag(inner), Reg(0), Imm(7))],
                vec![Bin(1, Or, Reg(2), Reg(3))],
                vec![Load(4, Reg(0), Reg(1))],
                vec![Bin(4, Add, Reg(0), Reg(1)); 3],
                vec![Bin(4, Add, Reg(0), Reg(1)); 4],
            ] {
                for factor in [Reg(0), Reg(5), Imm(u64::MAX)] {
                    let mut code = vec![Branch(Eq, Reg(2), Imm(0), 9)];
                    code.extend_from_slice(&prefix);
                    code.push(Bin(5, Op::from_bootstrap_tag(tag), Reg(1), Reg(4)));
                    code.push(Bin(1, Mul, Reg(5), factor));
                    for end in [9, 10] {
                        code.push(Mark(end));
                        let expected = seed_merges::masked(&code, 4);
                        assert_eq!(expected, stage_merges::masked(&code, 4), "{code:?}");
                        accepted += usize::from(expected);
                        code.pop();
                        cases += 1;
                    }
                }
            }
        }
    }
    assert_eq!(accepted, 4 * (23 * 2 + 19) * 2);
    println!("Peephole plans matched {cases} pairs, counter updates and masked reductions");
}

// Derive the guard independently by counting the normal exponents that
// remain normal after the multiplication, including the two endpoints.
fn check_scales() {
    let mut cases = 0;
    for scale in 0u64..=2047 {
        let shift = scale as i32 - 1023;
        let mut valid = (1..=2046).filter(|e| (1..=2046).contains(&(e + shift)));
        let first = valid.next().unwrap();
        let width = 1 + valid.count();
        for bits in [scale << 52, (scale << 52) | 1, (scale << 52) | (1 << 63)] {
            for mentions in [1, 2, 3] {
                for (left, right) in [(0, 1), (1, 0), (1, 2), (0, 0)] {
                    for (a, b) in [(Reg(3), Imm(bits)), (Imm(bits), Reg(3))] {
                        let ops = [FloatBin(0, Mul, a, b), FloatBin(4, Add, Reg(left), Reg(right))];
                        let plan = ScaledAdd::from_pair(&ops, &[mentions, 0, 0, 0, 0]);
                        let eligible = (1..2047).contains(&scale) && bits == scale << 52
                            && mentions == 2 && left + right == 1;
                        assert_eq!(plan.is_some(), eligible, "{ops:?}, {mentions} mentions");
                        if let Some(p) = plan {
                            assert_eq!((p.x, p.addend, p.dst, p.bits), (3, 1, 4, bits));
                            assert_eq!((p.low, p.width), (first as u64, width as u64));
                            assert_eq!(p.integer_difference, shift < 0 && shift - 53 >= -1022);
                        }
                        cases += 1;
                    }
                }
            }
        }
    }
    println!("Scale-add guards matched {cases} typed instruction pairs");
}
