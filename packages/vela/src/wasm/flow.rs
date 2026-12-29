// A forward IR branch exits a Wasm block. A back edge continues a Wasm
// loop. Recover the nesting from their endpoints, without a dispatch loop.
use crate::ir::{Inst, Label};
use std::collections::BTreeMap;

struct Region {
    label: Label,
    start: usize,
    end: usize,
    back: bool,
}

#[derive(Default)]
pub(super) struct Boundary {
    pub close: usize,
    pub open: Vec<(Label, bool)>,
}

pub(super) fn plan(code: &[Inst]) -> Result<Vec<Boundary>, &'static str> {
    let mut marks = BTreeMap::new();
    for (at, op) in code.iter().enumerate() {
        if let Inst::Mark(label) = *op {
            marks.insert(label, at);
        }
    }
    let mut regions = BTreeMap::new();
    for (at, op) in code.iter().enumerate() {
        let (Inst::Jump(label) | Inst::Branch(_, _, _, label)) = *op else {
            continue;
        };
        let target = *marks.get(&label).ok_or("missing branch target")?;
        let back = target < at;
        let region = regions.entry(label).or_insert(Region {
            label,
            start: target.min(at),
            end: if back { at + 1 } else { target },
            back,
        });
        if region.back != back {
            return Err("loop entry also used as a forward branch target");
        }
        if back {
            region.end = at + 1;
        }
    }

    // In 'if ... else', the jump over the else arm originates inside the
    // first block. Open the outer block early enough to enclose that block
    // too. For a while loop the exit encloses the backward edge at its end.
    let mut ordered: Vec<_> = regions.into_values().collect();
    ordered.sort_by_key(|r| (r.end, !r.back));
    let mut boundaries: Vec<_> = (0..=code.len()).map(|_| Boundary::default()).collect();
    let mut previous: Vec<(usize, usize)> = Vec::new();
    for r in ordered {
        let mut start = r.start;
        while previous.last().is_some_and(|&(_, end)| end > start) {
            start = start.min(previous.pop().unwrap().0);
        }
        if r.back && start != r.start {
            return Err("branch into the middle of a loop");
        }
        previous.push((start, r.end));
        boundaries[start].open.push((r.label, r.back));
        boundaries[r.end].close += 1;
    }
    Ok(boundaries)
}
