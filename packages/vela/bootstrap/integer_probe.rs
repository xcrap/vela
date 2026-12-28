// Build twice to exercise the actual integer and comparison rules used by the compiler.
#[allow(dead_code)]
#[path = "../src/ir.rs"]
mod ir;
use ir::Op::*;
use std::io::{self, Write};
use std::panic;

fn inverse(op: ir::Op) -> Option<ir::Op> {
    if op.comparison() {
        return Some(op.invert());
    }
    // Both implementations must reject inversion of non-predicates.
    let hook = panic::take_hook();
    panic::set_hook(Box::new(|_| {}));
    let result = panic::catch_unwind(|| op.invert());
    panic::set_hook(hook);
    assert!(result.is_err(), "unexpected inverse for {op:?}");
    None
}

fn main() -> io::Result<()> {
    let edge = [
        0,
        1,
        2,
        3,
        7,
        31,
        32,
        63,
        64,
        65,
        127,
        128,
        255,
        256,
        1 << 32,
        i64::MAX as u64,
        1 << 63,
        (1 << 63) + 1,
        u64::MAX - 1,
        u64::MAX,
    ];
    let mut out = io::BufWriter::new(io::stdout().lock());
    for (_tag, op) in [
        Add, Sub, Mul, Div, Rem, SDiv, SRem, Shl, Shr, AShr, And, Or, Xor, Eq, Ne, Lt, Le, Gt, Ge,
        SLt, SLe, SGt, SGe,
    ]
    .into_iter()
    .enumerate()
    {
        #[cfg(vela_bootstrap)]
        {
            assert_eq!(op.bootstrap_tag(), _tag as u64);
            assert_eq!(ir::Op::from_bootstrap_tag(_tag as u64), op);
        }
        let reverse = op.reverse();
        assert_eq!(reverse.reverse(), op);
        let inverse = inverse(op);
        writeln!(
            out,
            "rule {op:?} {} {reverse:?} {inverse:?}",
            op.comparison()
        )?;
        for a in edge {
            for b in edge {
                // Source diagnostics handle these four cases before folding.
                if b == 0 && matches!(op, Div | Rem | SDiv | SRem) {
                    continue;
                }
                let folded = op.fold(a, b);
                if let Some(inverse) = inverse {
                    assert_eq!(inverse.fold(a, b), folded ^ 1);
                    assert_eq!(reverse.fold(b, a), folded);
                }
                writeln!(out, "{op:?} {a} {b} {folded}")?;
            }
        }
    }
    out.flush()
}
