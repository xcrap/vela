"""Compare the seed and rebuilt overwrite planners on the same typed loops."""
from pathlib import Path
import subprocess


PROBE = r"""
#![allow(dead_code, unused_imports)]
#[path = "SRC/ir.rs"] mod ir;
#[path = "SRC/opt/collections.rs"] mod collections;
#[cfg(vela_bootstrap)]
#[path = "SRC/opt/loops.rs"] mod loops;
use ir::{Inst::*, Op::*, Val::*, *};
use std::collections::{BTreeMap, HashMap};

fn fresh(next: &mut usize) -> usize {
    let n = *next;
    *next += 1;
    n
}

fn main() {
    let stores = [
        StoreWord(Reg(0), Reg(5), Reg(4)), Store(Reg(0), Reg(5), Imm(42)),
        Store(Reg(4), Reg(5), Imm(1)), StoreWord(Reg(0), Reg(4), Imm(9)),
        StoreWord(Reg(0), Imm(5), Reg(5)), LoadWord(6, Reg(0), Reg(5)),
    ];
    let guard = |op, slot, len| Guard(op, slot, len, "array index out of bounds".into());
    let check = guard(Ge, Reg(5), Reg(1));
    let masked = Bin(5, And, Reg(4), Imm(7));
    let run = |body: &[Inst], store: &Inst, size: u64| {
        let sizes = HashMap::from([(1, (0, size)), (2, (3, size))]);
        let mut ops = body.to_vec();
        ops.push(store.clone());
        let plan = collections::overwrite_period(&ops, 4, &sizes);
        println!("{}", plan.unwrap_or(0));
        plan
    };

    for mask in [0, 1, 2, 5, 7, 8, 255, 4095, 1<<31, 1<<32, 1<<62, (1<<63)-1, 1<<63, u64::MAX] {
        let right = Bin(5, And, Reg(4), Imm(mask));
        let left = Bin(5, And, Imm(mask), Reg(4));
        for store in &stores {
            for size in [0, mask, mask.wrapping_add(1), u64::MAX] {
                for op in [&left, &right] {
                    run(&[op.clone(), check.clone()], store, size);
                    run(&[op.clone()], store, size);
                }
            }
        }
        // Verify the shortened prefix independently on non-power-of-two
        // masks, starts near wraparound and counts on both sides of a cycle.
        if mask <= 255 {
            let period = run(&[right.clone(), check.clone()], &stores[0], 256).unwrap();
            assert!(period.is_power_of_two() && period > mask && period <= 256);
            for start in [0, 11, u64::MAX - 1024] {
                for n in [0, 1, period - 1, period, period + 1, 3 * period + 1] {
                    let write = |first| {
                        let mut data = [u64::MAX; 256];
                        for i in first..start+n {
                            data[(i & mask) as usize] = i;
                        }
                        data
                    };
                    assert_eq!(write(start), write(start + n.saturating_sub(period)));
                }
            }
        }
    }

    for candidate in [
        guard(Ge, Imm(5), Reg(1)), guard(Ge, Reg(5), Imm(1)),
        guard(Gt, Reg(5), Reg(1)), guard(Ge, Reg(5), Reg(2)),
        guard(Ge, Reg(5), Reg(3)), guard(Ge, Reg(6), Reg(1)),
        check.clone(), Copy(5, Imm(3)), Copy(6, Reg(4)), Copy(1, Reg(6)),
        Load(6, Reg(0), Reg(5)), stores[0].clone(), Mark(0), Popcount(6, Reg(4)),
        Bin(5, And, Reg(4), Reg(3)), Bin(5, And, Imm(255), Imm(7)),
    ] {
        run(&[masked.clone(), candidate.clone(), check.clone()], &stores[0], 8);
        run(&[candidate, masked.clone(), check.clone()], &stores[0], 8);
    }
    for op in [Add, Sub, Mul, And, Or, Xor, Rem, Div, Shl, Shr, Eq, Ge] {
        for dest in [0, 4, 5, 6] {
            let inst = Bin(dest, op, Reg(4), Imm(7));
            run(&[masked.clone(), inst.clone(), check.clone()], &stores[1], 8);
            run(&[inst, masked.clone(), check.clone()], &stores[1], 8);
        }
    }
    let mut long = vec![Copy(6, Reg(4)); 8192];
    long.extend([masked, check]);
    assert_eq!(run(&long, &stores[0], 8), Some(8));
}
"""


def check(folder, assembly):
    src = Path(__file__).resolve().parents[1] / "src"
    probe = folder / "period_probe.rs"
    probe.write_text(PROBE.replace("SRC", src.as_posix().replace("\\", "\\\\").replace('"', '\\"')))

    def evaluate(label, *args):
        executable = (folder / label).resolve()
        subprocess.run(["rustc", "--edition=2021", probe, "-o", executable, *args], check=True)
        return subprocess.check_output([executable]).splitlines()

    expected = evaluate("seed-overwrite")
    actual = evaluate("stage-overwrite", "--cfg", "vela_bootstrap",
                      "-C", f"link-arg={assembly.with_suffix('.o')}")
    if not expected or len(actual) != len(expected):
        raise ValueError("incomplete overwrite plan comparison")
    for pos, (seed, stage) in enumerate(zip(expected, actual), 1):
        if seed != stage:
            raise ValueError(f"overwrite period {pos}: seed {seed}, stage {stage}")
    print(f"Overwrite periods matched {len(expected):,} typed loops")
