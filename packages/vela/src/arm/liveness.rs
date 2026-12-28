// Expose register operands and instruction effects as a single word stream.
// The Rust host retains IR ownership and maps arbitrary labels to positions.
use super::*;

#[repr(C)]
struct LivePlan {
    outgoing: usize,
    fp_limit: usize,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_live_intervals")]
    fn vela_live_intervals(
        events: *const usize,
        words: usize,
        live: *mut usize,
        count: usize,
        timeline: *mut usize,
        ticks: usize,
        arg_regs: usize,
    ) -> LivePlan;

    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_allocate_registers")]
    fn vela_allocate_registers(
        live: *mut usize,
        count: usize,
        timeline: *const usize,
        ticks: usize,
        ends: *mut usize,
        capacity: usize,
        fp_limit: usize,
    ) -> usize;
}

fn events(f: &Function) -> Vec<usize> {
    let mut labels = HashMap::new();
    let mut words = Vec::with_capacity(f.code.len() * 4);
    for (i, inst) in f.code.iter().enumerate() {
        // A register tag is 0 for an ordinary use or 1 for an FP use.
        // On mixed instructions visit() reports the destination first.
        let first = words.len();
        inst.visit(|r| words.push(r << 3));
        match *inst {
            Sqrt(..) | FloatPair(Pair::Sum(..) | Pair::Scale(..)) => {
                for operand in &mut words[first..] {
                    *operand |= 1;
                }
            }
            FloatBin(_, op, ..) => {
                for operand in &mut words[first + op.comparison() as usize..] {
                    *operand |= 1;
                }
            }
            Convert(_, Conversion::UnsignedToFloat | Conversion::SignedToFloat, _) => {
                words[first] |= 1;
            }
            Convert(_, Conversion::FloatToSigned | Conversion::FloatToUnsigned, Reg(_)) => {
                words[first + 1] |= 1;
            }
            _ => {}
        }
        // Every instruction ends in exactly one of these tags. A byte
        // count above 64 always needs the runtime zeroing helper.
        let effect = match *inst {
            Mark(l) => {
                labels.insert(l, i + 1);
                2
            }
            Jump(l) | Branch(_, _, _, l) => labels.get(&l).map_or(2, |start| (start << 3) | 3),
            Call(None, ref name, _) if matches!(name.as_str(), "vx_fail" | "vx_fail_owned") => 5,
            Call(_, _, ref args) | Invoke(_, _, ref args) | Indirect(_, _, ref args) => {
                (args.len() << 3) | 4
            }
            Print(..) | PrintNumber(..) | Text(_) | Push(..) => 4,
            Zero(_, n) => (n.min(65) << 3) | 6,
            FloatPair(Pair::Load(q, ..) | Pair::Scale(q, ..) | Pair::Arithmetic(q, ..)) => {
                ((q as usize) << 3) | 7
            }
            _ => 2,
        };
        words.push(effect);
    }
    words
}

pub(super) fn allocate(f: &Function) -> Result<Frame, String> {
    let words = events(f);
    let mut live = vec![0; 4 * f.regs];
    let mut timeline = vec![0; 2 * f.code.len()];
    let mut ends = vec![0; 34 + f.regs];
    // SAFETY: All arrays have separate storage and are borrowed only during
    // these calls. Each pointer is paired with its length in AArch64 words.
    let plan = unsafe {
        vela_live_intervals(
            words.as_ptr(),
            words.len(),
            live.as_mut_ptr(),
            live.len(),
            timeline.as_mut_ptr(),
            timeline.len(),
            ARG_REGS,
        )
    };
    let spills = unsafe {
        vela_allocate_registers(
            live.as_mut_ptr(),
            live.len(),
            timeline.as_ptr(),
            timeline.len(),
            ends.as_mut_ptr(),
            ends.len(),
            plan.fp_limit,
        )
    };
    let calls = plan.outgoing != 0;
    let outgoing = plan.outgoing.max(16);
    let homes = live
        .chunks_exact(4)
        .map(|interval| match interval[2] {
            0 if interval[0] == 0 => Home::Cpu(8),
            // Decode the contiguous preference order in registers.vel.
            d @ 0..=15 if d >= 32 - plan.fp_limit => Home::Fpu((d + plan.fp_limit - 16) as u8),
            x @ 16..=23 => Home::Cpu((x - 8) as u8),
            x @ 24..=33 => Home::Cpu((x - 5) as u8),
            slot if slot >= 34 && slot - 34 < spills => Home::Stack(outgoing + (slot - 34) * 8),
            _ => unreachable!("invalid Vela register home"),
        })
        .collect();
    let saved = (24..=33)
        .filter(|&i| ends[i] != 0)
        .map(|r| (r - 5) as u8)
        .collect();
    frame(f, homes, saved, spills, outgoing, calls)
}
