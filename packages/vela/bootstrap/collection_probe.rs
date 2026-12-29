// Compare complete emitted calls and preallocation plans between the
// independent seed and Vela. Reject partial matches, including extra effects.
use super::*;
#[cfg(vela_bootstrap)]
#[path = "../src/opt/collection_stage.rs"]
mod collection_stage;
#[cfg(vela_bootstrap)]
use collection_stage::{index_range, vector_range, word_sum};
#[cfg(not(vela_bootstrap))]
#[path = "../src/opt/dictionaries.rs"]
mod dictionaries;
#[cfg(not(vela_bootstrap))]
use dictionaries::{index_range, word_sum};
#[path = "../src/opt/vectors.rs"]
mod vectors;
#[cfg(not(vela_bootstrap))]
use vectors::vector_range;

const INDEX: R = 5;

fn check(ops: &[Inst], start: Val, stop: Val) -> bool {
    let calls = [
        word_sum(ops, INDEX, start, stop),
        index_range(ops, INDEX, start, stop),
        vector_range(ops, INDEX, start, stop),
    ];
    let mut body = ops.to_vec();
    let mut before = vec![];
    let mut regs = 20;
    vectors::reserve_append(&mut before, &mut body, INDEX, stop, &mut regs);
    if before.is_empty() {
        assert_eq!(regs, 20);
        println!("range {calls:?} scalar");
    } else {
        assert_eq!(regs, 21);
        println!("range {calls:?} {before:?} {body:?}");
    }
    calls.iter().any(Option::is_some)
}

fn variants(ops: &[Inst]) {
    assert!(check(ops, Imm(0), Reg(1)), "{ops:?}");
    for pos in 0..ops.len() {
        let mut changed = ops.to_vec();
        changed.remove(pos);
        check(&changed, Reg(2), Imm(7));
        for replacement in [
            Mark(1),
            Copy(6, Reg(5)),
            Guard(Gt, Reg(8), Imm(255), "wrong input".into()),
            Guard(Ge, Reg(8), Imm(255), "wrong predicate".into()),
            Push(Reg(0), Imm(5), 1),
            Push(Reg(0), Reg(5), 8),
            Bin(7, Add, Imm(5), Reg(6)),
            Bin(4, Mul, Reg(5), Imm(1)),
            Bin(7, Shr, Reg(5), Imm(8)),
            Bin(7, Div, Reg(5), Imm(8)),
            Bin(8, And, Reg(6), Imm(256)),
            Store(Reg(2), Reg(5), Imm(9)),
            Call(None, "vx_dict_key".into(), vec![Reg(0), Reg(5)]),
            Call(Some(6), "vx_word_get".into(), vec![Reg(0), Imm(5)]),
            Call(None, "vx_release".into(), vec![Reg(7), Reg(7)]),
        ] {
            let mut changed = ops.to_vec();
            changed[pos] = replacement;
            check(&changed, Reg(1), Imm(7));
        }
    }
}

pub(super) fn run() {
    let i = Reg(INDEX);
    for ptr in [Reg(0), Imm(0), Imm(u64::MAX)] {
        variants(&[Push(ptr, i, 8)]);
        for stride in [1, 8] {
            for mask in [0, 1, 128, 255, 256, u64::MAX] {
                let body = [Bin(6, And, i, Imm(mask)), Push(ptr, Reg(6), stride)];
                if stride == 8 || mask <= 255 {
                    variants(&body);
                } else {
                    assert!(!check(&body, Imm(0), Reg(1)));
                }
            }
            for (a, b) in [(Reg(6), Reg(2)), (Reg(2), Reg(6))] {
                variants(&[Pop(6, ptr, stride, "empty".into()), Bin(2, Add, a, b)]);
            }
        }
        for scale in [Reg(1), Imm(5), Imm(u64::MAX)] {
            for seed in [Reg(2), Imm(7)] {
                variants(&[
                    Bin(6, Mul, i, scale),
                    Bin(7, Xor, seed, Reg(6)),
                    Push(ptr, Reg(7), 8),
                ]);
            }
        }
        for (a, b) in [(Reg(6), Reg(2)), (Reg(2), Reg(6))] {
            let body = [
                Call(Some(6), "vx_word_get".into(), vec![ptr, i]),
                Bin(2, Add, a, b),
            ];
            variants(&body);
            assert!(!check(&body, Reg(2), Imm(17)));
            assert!(!check(&body, Imm(0), Reg(2)));
        }
        for mask in [0, 15, 127, 254, 255, 256, u64::MAX] {
            for bias in [0, 1, 128, 240, 255, u64::MAX] {
                for seed in [Imm(8), Reg(2), Reg(5)] {
                    for (lhs, rhs) in [(Imm(bias), Reg(7)), (Reg(7), Imm(bias))] {
                        let body = [
                            Bin(6, Add, seed, i),
                            Bin(7, And, Reg(6), Imm(mask)),
                            Bin(8, Add, lhs, rhs),
                            Guard(Gt, Reg(8), Imm(255), "range".into()),
                            Push(ptr, Reg(8), 1),
                        ];
                        assert_eq!(
                            check(&body, Imm(0), Reg(1)),
                            seed != i && mask <= 255 && bias <= 255 - mask
                        );
                    }
                }
            }
        }
    }
    variants(&[
        Bin(6, Add, Reg(1), i),
        Bin(7, And, Reg(6), Imm(127)),
        Bin(8, Add, Reg(7), Imm(128)),
        Guard(Gt, Reg(8), Imm(255), "bounds".into()),
        Push(Reg(0), Reg(8), 1),
    ]);
    variants(&[
        Call(Some(6), "vx_dict_key".into(), vec![Reg(1), i]),
        Copy(7, Reg(6)),
        Call(None, "vx_dict_set".into(), vec![Reg(2), Reg(7), i]),
        Call(None, "vx_release".into(), vec![Reg(7)]),
    ]);
    for n in [0, 1, 7, 128, 1024] {
        let mut body = vec![Bin(7, Xor, Reg(6), Imm(0)); n];
        body.push(Push(Reg(1), Reg(7), 8));
        check(&body, Imm(0), Reg(2));
        body.insert(n / 2, Bin(9, Rem, i, Reg(2)));
        assert!(!check(&body, Imm(0), Reg(2)));
    }
}
