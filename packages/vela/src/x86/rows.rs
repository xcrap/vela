//! Interchange repeated traversals of independent rows with SIMD tiles.
//! A tile stays in registers across the inner repetition. Decline any body
//! with a possible trap, unknown data flow or nonlocal branch.
use super::*;
use std::collections::BTreeSet;

#[derive(Default)]
struct Plan {
    locals: BTreeSet<R>,
    predicates: BTreeSet<R>,
    prefix: String,
    updates: String,
    stores: String,
}

impl Plan {
    fn operand(&self, v: Val) -> Option<String> {
        match v {
            Reg(r) => self.locals.contains(&r).then(|| format!("v{r}")),
            Imm(k) => Some(format!("((Row){{0}} + {k}UL)")),
        }
    }

    fn build(cursor: R, fields: u64, body: &[Inst]) -> Option<Self> {
        let mut plan = Plan::default();
        let mut loaded = BTreeSet::new();
        let mut stored = BTreeSet::new();
        let mut skip = None;
        let mut quiet_bits = 63;
        for inst in body {
            if !stored.is_empty() && !matches!(inst, StoreWord(..)) {
                return None;
            }
            let (dst, expr) = match *inst {
                LoadWord(d, Reg(p), Imm(k)) if p == cursor && k < fields && skip.is_none() => {
                    loaded.insert(k);
                    (d, format!("field{k}"))
                }
                StoreWord(Reg(p), Imm(k), v) if p == cursor && k < fields && skip.is_none() => {
                    let src = plan.operand(v)?;
                    stored.insert(k);
                    writeln!(plan.stores, "field{k}={src};").ok()?;
                    continue;
                }
                Bin(d, op @ (Add | Sub | Xor | And | Or), a, b) => {
                    let a = plan.operand(a)?;
                    let b = plan.operand(b)?;
                    (d, format!("{a} {} {b}", operator(op)))
                }
                Copy(d, v) => (d, plan.operand(v)?),
                Branch(op, Reg(r), Imm(k), label) if skip.is_none() && op.comparison() => {
                    let x = plan.operand(Reg(r))?;
                    let y = plan.operand(Imm(k))?;
                    let ty = match op {
                        SLt | SLe | SGt | SGe => "SignedRow",
                        _ => "Row",
                    };
                    let compare = operator(op);
                    writeln!(plan.updates, "skip=(Row)(({ty}){x} {compare} ({ty}){y});").ok()?;
                    skip = Some(label);
                    plan.predicates.insert(r);
                    quiet_bits = quiet_bits.min(match (op, k) {
                        (SGe, 0) => 63,
                        (Lt, n) if n.is_power_of_two() => n.trailing_zeros(),
                        (Le, n) if n.wrapping_add(1).is_power_of_two() => {
                            n.wrapping_add(1).trailing_zeros()
                        }
                        _ => 0,
                    });
                    continue;
                }
                Mark(label) if skip == Some(label) => {
                    skip = None;
                    continue;
                }
                _ => return None,
            };
            if skip.is_some() {
                // Inactive lanes retain their previous value. The comparison
                // mask is captured once, even if the body changes its operands.
                if !plan.locals.contains(&dst) {
                    return None;
                }
                writeln!(plan.updates, "v{dst}=(skip & v{dst}) | (~skip & ({expr}));").ok()?;
            } else {
                let decl = if plan.locals.insert(dst) { "Row " } else { "" };
                if plan.updates.is_empty() {
                    writeln!(plan.prefix, "{decl}v{dst}={expr};").ok()?;
                } else {
                    // An intervening unconditional update forbids skipping
                    // the whole group of branches in one test.
                    quiet_bits = 0;
                    writeln!(plan.updates, "{decl}v{dst}={expr};").ok()?;
                }
            }
        }
        if skip.is_some() || loaded.len() != fields as usize || loaded != stored {
            return None;
        }
        // Every conditional skips its body when the tested unsigned words
        // fit in this many low bits. If they all fit initially, no branch
        // changes any operand, so the entire sequence is a no-op.
        if quiet_bits > 0 && plan.predicates.len() >= 2 {
            let any = plan
                .predicates
                .iter()
                .map(|r| format!("v{r}"))
                .collect::<Vec<_>>()
                .join("|");
            let mask = u64::MAX << quiet_bits;
            writeln!(
                plan.prefix,
                "if (__builtin_expect(row_any({any}, {mask}UL),0)) {{"
            )
            .ok()?;
            plan.updates.push_str("}\n");
        }
        Some(plan)
    }
}

pub(super) fn declarations(out: &mut String) {
    out.push_str(
        r#"
#if defined(__AVX2__)
#include <immintrin.h>
#ifdef __AVX512F__
enum { LANES = 8 };
#else
enum { LANES = 4 };
#endif
typedef W Row __attribute__((vector_size(LANES * sizeof(W))));
typedef S SignedRow __attribute__((vector_size(LANES * sizeof(S))));
static inline int row_any(Row values, W bits) {
    Row mask = (Row){0} + bits;
#ifdef __AVX512F__
    return _mm512_test_epi64_mask((__m512i)values, (__m512i)mask) != 0;
#else
    return !_mm256_testz_si256((__m256i)values, (__m256i)mask);
#endif
}
#endif
"#,
    );
}

pub(super) fn sweep(out: &mut String, inst: &Inst) -> Option<()> {
    let SweepRows {
        base,
        len,
        rows,
        steps,
        fields,
        cursor,
        ref body,
        end,
    } = *inst
    else {
        return None;
    };
    let plan = Plan::build(cursor, fields, body)?;
    // The preflight uses division so a wrapped rows * fields cannot pass.
    // The original checked loops still handle partial tiles and short input.
    let (ptr, n, len, steps) = (val(base), val(rows), val(len), val(steps));
    writeln!(out, "#ifdef __AVX2__").ok()?;
    writeln!(out, "if ({n} % LANES == 0 && {n} <= {len}/{fields}) {{").ok()?;
    writeln!(out, "W p={ptr};").ok()?;
    writeln!(out, "for (W remaining={n}; remaining; remaining-=LANES) {{").ok()?;
    for k in 0..fields {
        writeln!(out, "Row field{k};").ok()?;
    }
    writeln!(out, "for (W i=0; i<LANES; ++i) {{").ok()?;
    for k in 0..fields {
        writeln!(out, "field{k}[i]=load(p+8*(i*{fields}+{k}));").ok()?;
    }
    writeln!(out, "}}").ok()?;
    writeln!(out, "for (W repeat={steps}; repeat; --repeat) {{ Row skip;").ok()?;
    out.push_str(&plan.prefix);
    out.push_str(&plan.updates);
    out.push_str(&plan.stores);
    writeln!(out, "}}").ok()?;
    writeln!(out, "for (W i=0; i<LANES; ++i) {{").ok()?;
    for k in 0..fields {
        writeln!(out, "store(p+8*(i*{fields}+{k}), field{k}[i]);").ok()?;
    }
    writeln!(out, "}} p+=8*LANES*{fields}; }} goto L{end}; }}").ok()?;
    writeln!(out, "#endif").ok()?;
    Some(())
}
