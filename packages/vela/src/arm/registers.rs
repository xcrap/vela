use super::*;
use std::collections::HashMap;

#[cfg(vela_bootstrap)]
#[path = "liveness.rs"]
mod liveness;

#[cfg(vela_bootstrap)]
pub(super) fn allocate(f: &Function) -> Result<Frame, String> {
    liveness::allocate(f)
}

// Linear scan over conservative live intervals. A back edge keeps every
// incoming live value in place through the end of the loop, including nests.
#[cfg(not(vela_bootstrap))]
pub(super) fn allocate(f: &Function) -> Result<Frame, String> {
    let mut live = vec![(usize::MAX, 0); f.regs];
    let mut floating = vec![false; f.regs];
    let mut labels = HashMap::new();
    let mut calls = false;
    let mut fp_limit = 32;
    // Keep outgoing arguments below spills and local storage. The existing
    // 16-byte minimum also holds the stack argument for variadic printf.
    let mut outgoing = 16;
    let mut call_sites = Vec::new();
    for (i, inst) in f.code.iter().enumerate() {
        inst.visit(|r| {
            live[r].0 = live[r].0.min(i);
            live[r].1 = i;
        });
        // The paired emitter usually uses only v2..v7. Additional paired
        // values grow down from v31. Never overlap those with scalar homes.
        if let FloatPair(Pair::Load(q, ..) | Pair::Scale(q, ..) | Pair::Arithmetic(q, ..)) = *inst {
            if q >= 16 {
                fp_limit = fp_limit.min(q as usize);
            }
        }
        match *inst {
            FloatPair(Pair::Sum(dst, _) | Pair::Scale(_, _, Reg(dst), _)) => {
                floating[dst] = true;
            }
            Sqrt(dst, src) => {
                floating[dst] = true;
                if let Reg(r) = src {
                    floating[r] = true;
                }
            }
            FloatBin(dst, op, a, b) => {
                if !op.comparison() {
                    floating[dst] = true;
                }
                for v in [a, b] {
                    if let Reg(r) = v {
                        floating[r] = true;
                    }
                }
            }
            Convert(dst, Conversion::UnsignedToFloat | Conversion::SignedToFloat, _) => {
                floating[dst] = true;
            }
            Convert(_, Conversion::FloatToSigned | Conversion::FloatToUnsigned, Reg(src)) => {
                floating[src] = true;
            }
            Mark(l) => {
                labels.insert(l, i);
            }
            Jump(l) | Branch(_, _, _, l) => {
                if let Some(&start) = labels.get(&l) {
                    for (a, b) in &mut live {
                        if *a < start && *b >= start {
                            *b = i
                        }
                    }
                }
            }
            // Failure helpers terminate the process. Live registers need not survive.
            Call(None, ref name, _) if matches!(name.as_str(), "vx_fail" | "vx_fail_owned") => {
                calls = true;
            }
            Zero(_, n) if n <= 64 && n % 8 == 0 => {}
            Print(..) | PrintNumber(..) | Text(_) | Call(..) | Invoke(..) | Indirect(..)
            | Zero(..) | Push(..) => {
                if let Call(_, _, args) | Invoke(_, _, args) | Indirect(_, _, args, ..) = inst {
                    outgoing = outgoing.max(8 * args.len().saturating_sub(ARG_REGS));
                }
                calls = true;
                call_sites.push(i)
            }
            _ => {}
        }
    }
    let mut order: Vec<_> = (0..f.regs).filter(|&i| live[i].0 != usize::MAX).collect();
    order.sort_by_key(|&i| live[i].0);
    let (homes, saved, spills) = assign(&order, &live, &floating, &call_sites, fp_limit, outgoing);
    frame(f, homes, saved, spills, outgoing, calls)
}

#[cfg(not(vela_bootstrap))]
fn frame(
    f: &Function,
    homes: Vec<Home>,
    saved: Vec<u8>,
    spills: usize,
    outgoing: usize,
    calls: bool,
) -> Result<Frame, String> {
    let base = if calls || spills != 0 {
        outgoing + spills * 8
    } else {
        0
    };
    if base > 32760 {
        return Err(format!("{} exceeds the stack spill limit", f.name));
    }
    Ok(Frame {
        homes,
        saved,
        bytes: (base + f.storage).next_multiple_of(16),
        base,
        calls,
    })
}

#[cfg(not(vela_bootstrap))]
fn assign(
    order: &[usize],
    live: &[(usize, usize)],
    floating: &[bool],
    call_sites: &[usize],
    fp_limit: usize,
    outgoing: usize,
) -> (Vec<Home>, Vec<u8>, usize) {
    let mut homes = vec![Home::Cpu(8); live.len()];
    let mut ends = [None; 29];
    let mut fp_ends = [None; 16];
    let mut slots: Vec<usize> = Vec::new();
    for &r in order {
        let (start, end) = live[r];
        // Intervals entirely between calls can also use volatile registers.
        // Include both endpoints to keep call operands and results conservative.
        let across_call = call_sites
            .get(call_sites.partition_point(|&i| i < start))
            .is_some_and(|&i| i <= end);
        // Allocate d16..d31 for binary64 values that cannot cross a call.
        // Fall back to the normal word allocator when no volatile FP home
        // is available. The emitter preserves all bits on transfers.
        if floating[r] && !across_call {
            if let Some(index) = fp_ends[..fp_limit - 16]
                .iter()
                .position(|v| v.is_none_or(|x| x < start))
            {
                fp_ends[index] = Some(end);
                homes[r] = Home::Fpu(16 + index as u8);
                continue;
            }
        }
        if let Some(reg) = (8..=15)
            .filter(|_| !across_call)
            .chain(19..=28)
            .find(|&i| ends[i].is_none_or(|x| x < start))
        {
            ends[reg] = Some(end);
            homes[r] = Home::Cpu(reg as u8);
        } else {
            let slot = slots.iter().position(|&x| x < start).unwrap_or(slots.len());
            if slot == slots.len() {
                slots.push(end)
            } else {
                slots[slot] = end
            }
            homes[r] = Home::Stack(outgoing + slot * 8);
        }
    }
    let saved = (19..=28)
        .filter(|&i| ends[i].is_some())
        .map(|r| r as u8)
        .collect();
    (homes, saved, slots.len())
}

#[test]
fn scalar_homes_avoid_live_vector_pairs() {
    // All sixteen scalar values stay live across a packed operation.
    let mut code = vec![Arg(0, 0)];
    for r in 1..=16 {
        code.push(Sqrt(r, Imm(0)));
    }
    code.extend([
        FloatPair(Pair::Load(31, 0, 0)),
        FloatPair(Pair::Store(0, 2, 31)),
        Yield((1..=16).map(Reg).collect()),
    ]);
    let frame = allocate(&Function {
        name: "pressure".to_string(),
        code,
        regs: 17,
        storage: 0,
    })
    .unwrap();
    assert!(frame.homes.iter().all(|h| !matches!(h, Home::Fpu(31))));
    assert_eq!(
        frame
            .homes
            .iter()
            .filter(|h| matches!(h, Home::Fpu(_)))
            .count(),
        15
    );
}
