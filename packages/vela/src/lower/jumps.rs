// break and continue. Each loop pushes an Exit before lowering its body. A
// jump first releases everything declared since the body began, so each exit
// path cleans up like the end of the block it leaves. Labels are allocated on
// first use, which leaves loops without these statements unchanged.
use super::*;

#[derive(Default)]
pub(super) struct Exit {
    // Where break goes, and where continue starts the next step.
    pub(super) out: Option<Label>,
    pub(super) next: Option<Label>,
    // The drops of the enclosing blocks that outlive the loop.
    drops: usize,
}

impl Exit {
    // Whether the body left through a jump of its own. Such a loop keeps
    // its ordinary shape because no rewrite can move these jumps.
    pub(super) fn used(&self) -> bool {
        self.out.is_some() || self.next.is_some()
    }
}

impl Ctx<'_> {
    // A while loop already has both labels.
    pub(super) fn enter_exit(&mut self, labels: Option<(Label, Label)>) {
        let drops = self.drops.len();
        let (out, next) = labels.map_or((None, None), |(out, next)| (Some(out), Some(next)));
        self.exits.push(Exit { out, next, drops });
    }

    pub(super) fn leave_exit(&mut self) -> Exit {
        self.exits.pop().expect("loop exit")
    }

    pub(super) fn jump(&mut self, p: Pos, leave: bool) -> Res<bool> {
        let word = if leave { "break" } else { "continue" };
        let Some(depth) = self.exits.len().checked_sub(1) else {
            return err(p, "outside_loop", format!("'{word}' must be inside a for or while loop"));
        };
        let fresh = self.labels;
        let exit = &mut self.exits[depth];
        let slot = if leave { &mut exit.out } else { &mut exit.next };
        let target = *slot.get_or_insert(fresh);
        let mark = exit.drops;
        if target == fresh {
            self.labels += 1;
        }
        self.finish(0);
        self.cleanup(mark);
        self.code.push(Jump(target));
        Ok(true)
    }
}
