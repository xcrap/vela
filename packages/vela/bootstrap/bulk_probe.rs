// The same probe is built with the seed's slice matching and with Vela's
// five-word IR parser. Compare the selected helper, all operands and faults.
use super::*;
use std::collections::{BTreeMap, BTreeSet};

#[cfg(vela_bootstrap)]
#[path = "../src/opt/bulk_stage.rs"]
mod bulk_stage;
#[cfg(vela_bootstrap)]
use bulk_stage::{buffer_sum, byte_span, progression};
#[cfg(not(vela_bootstrap))]
#[path = "../src/opt/bytes.rs"]
mod bytes;
#[cfg(not(vela_bootstrap))]
use bytes::{byte_span, progression};
#[cfg(not(vela_bootstrap))]
#[path = "../src/opt/collections.rs"]
mod collections;
#[cfg(not(vela_bootstrap))]
use collections::buffer_sum;
#[path = "../src/opt/word_loops.rs"]
mod word_loops;

const INDEX: R = 5;

fn variants(ops: &[Inst], mut check: impl FnMut(&[Inst]) -> bool) {
    assert!(check(ops), "missing rewrite {ops:?}");
    for i in 0..ops.len() {
        let mut changed = ops.to_vec();
        changed.remove(i);
        check(&changed);
        for bad in [
            Mark(0),
            Guard(Gt, Reg(INDEX), Reg(1), "wrong guard".into()),
            LoadWord(6, Reg(0), Imm(INDEX as u64)),
            Load(6, Reg(0), Reg(2)),
            Bin(7, Add, Imm(7), Reg(6)),
            Bin(4, Mul, Reg(4), Imm(1)),
            StoreWord(Reg(0), Reg(INDEX), Imm(8)),
            Popcount(3, Reg(6)),
        ] {
            let mut changed = ops.to_vec();
            changed[i] = bad;
            check(&changed);
        }
    }
}

pub(super) fn run() {
    let i = Reg(INDEX);
    let bounds = |length| Guard(Ge, i, length, Fault::new("bounds", 123));
    for base in [Reg(0), Imm(0), Imm(u64::MAX)] {
        for len in [Reg(1), Imm(1), Imm(u64::MAX)] {
            for op in [Load(6, base, i), LoadWord(6, base, i)] {
                for iter in [None, Some(base)] {
                    for bits in [false, true] {
                        if bits && matches!(op, Load(..)) {
                            continue;
                        }
                        for reverse in [false, true] {
                            let mut body = Vec::new();
                            if iter.is_none() {
                                body.push(bounds(len));
                            }
                            body.push(op.clone());
                            if bits {
                                body.push(Popcount(7, Reg(6)));
                            }
                            let value = Reg(if bits { 7 } else { 6 });
                            let (a, b) = if reverse {
                                (value, Reg(2))
                            } else {
                                (Reg(2), value)
                            };
                            body.push(Bin(2, Add, a, b));
                            variants(&body, |ops| {
                                let result = buffer_sum(ops, INDEX, len, iter);
                                println!("sum {result:?}");
                                result.is_some()
                            });
                            assert!(buffer_sum(&body, INDEX, len, Some(Reg(4))).is_none());
                        }
                    }
                }
            }
            let body = [bounds(len), Load(6, base, i), Bin(2, Add, Reg(2), Reg(6))];
            variants(&body, |ops| {
                let plan = byte_span(ops, INDEX, Imm(2), Reg(4));
                println!("span {plan:?}");
                plan.is_some()
            });
            assert!(byte_span(&body, INDEX, Reg(2), len).is_none());
            assert!(byte_span(&body, INDEX, Imm(0), Reg(2)).is_none());
        }
        let mut body = [
            Bin(6, Mul, Reg(1), Imm(u64::MAX)),
            Bin(1, Add, Reg(6), Imm(3)),
            Bin(7, Shr, Reg(1), Imm(24)),
            Bin(8, And, Reg(7), Imm(255)),
            Store(base, i, Reg(8)),
        ];
        variants(&body, |ops| {
            let plan = progression(ops, INDEX, base, Reg(3));
            println!("progression {plan:?}");
            plan.is_some()
        });
        body[2] = Bin(7, Shr, Reg(1), Imm(25));
        assert!(progression(&body, INDEX, base, Reg(3)).is_none());
        body[2] = Bin(7, Shr, Reg(1), Imm(0));
        body[3] = Bin(8, And, Reg(7), Imm(256));
        assert!(progression(&body, INDEX, base, Reg(3)).is_none());
    }
    for op in [And, Or, Xor, Add, Sub] {
        let body = [
            bounds(Reg(0)),
            bounds(Reg(1)),
            LoadWord(6, Reg(2), i),
            bounds(Reg(3)),
            LoadWord(7, Reg(4), i),
            Bin(8, op, Reg(6), Reg(7)),
            StoreWord(Reg(2), i, Reg(8)),
        ];
        variants(&body, |ops| {
            let plan = word_loops::word_zip(ops, INDEX, Reg(0), 9, 10);
            println!("zip {plan:?}");
            plan.is_some()
        });
    }
}
