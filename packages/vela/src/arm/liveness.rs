// Expose register operands and instruction effects as a single word stream.
// Vela resolves labels in encounter order as it computes live intervals.
use super::*;

#[repr(C)]
struct LivePlan {
    outgoing: usize,
    fp_limit: usize,
}

#[repr(C)]
struct FrameSize {
    base: usize,
    bytes: usize,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_frame")]
    fn vela_arm_frame(outgoing: usize, spills: usize, storage: usize) -> FrameSize;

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

fn events(f: &Function) -> (Vec<usize>, usize) {
    // The timeline starts with two words per instruction. Its zeroed tail
    // stores a position for each label, without a second allocation.
    let ticks = 2 * f.code.len();
    let mut size = ticks;
    let mut sparse = None;
    let mut words = Vec::with_capacity(f.code.len() * 4);
    for inst in &f.code {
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
            Mark(l) | Jump(l) | Branch(_, _, _, l) => {
                // Lowering numbers labels from zero. Remap arbitrary IR
                // labels outside this range before any arithmetic on them.
                let label = if l < f.code.len() {
                    l
                } else {
                    let labels = sparse.get_or_insert_with(HashMap::new);
                    let next = f.code.len() + labels.len();
                    *labels.entry(l).or_insert(next)
                };
                let slot = ticks + label;
                size = size.max(slot + 1);
                (slot << 3) | if matches!(inst, Mark(_)) { 2 } else { 3 }
            }
            Call(None, ref name, _) if matches!(name.as_str(), "vx_fail" | "vx_fail_owned") => 5,
            Call(_, _, ref args) | Invoke(_, _, ref args) | Indirect(_, _, ref args, ..) => {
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
    (words, size)
}

pub(super) fn allocate(f: &Function) -> Result<Frame, String> {
    let (words, size) = events(f);
    let mut live = vec![0; 4 * f.regs];
    let mut timeline = vec![0; size];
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
    // Only the instruction words are register allocation buckets.
    timeline.truncate(2 * f.code.len());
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
    // SAFETY: the layout pass accepts only word counts and returns two words.
    let FrameSize { base, bytes } = unsafe { vela_arm_frame(plan.outgoing, spills, f.storage) };
    if base > 32760 {
        return Err(format!("{} exceeds the stack spill limit", f.name));
    }
    let outgoing = base - spills * 8;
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
    Ok(Frame {
        homes,
        saved,
        base,
        bytes,
        calls: plan.outgoing != 0,
    })
}
