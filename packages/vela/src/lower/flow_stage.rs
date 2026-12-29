// The Vela stage selects the statement plan directly from the tree and the
// same scope as the expression walk. The host owns both for the entire call.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_flow")]
    fn vela_flow(mode: u64, a: u64, b: u64) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_statement")]
    fn vela_statement(
        tree: *const u64,
        tree_len: usize,
        source: *const u8,
        source_len: usize,
        names: *const u8,
        names_len: usize,
        scope: *const u64,
        scope_len: usize,
        id: u64,
        depth: usize,
    ) -> u64;
}

pub(super) fn target(s: Stmt<'_>, vars: &Scope) -> u8 {
    let (names, scope) = vars.names.words();
    // SAFETY: all four slices are live and read-only during this call.
    let code = unsafe {
        vela_statement(
            s.tree.words.as_ptr(),
            s.tree.words.len(),
            s.tree.source.as_ptr(),
            s.tree.source.len(),
            names.as_ptr(),
            names.len(),
            scope.as_ptr(),
            scope.len(),
            s.id.into(),
            vars.depth,
        )
    };
    u8::try_from(code).expect("invalid Vela statement plan")
}

pub(super) fn flow(mode: u8, a: u64, b: u64) -> u8 {
    // Vela receives scalars only and touches no host memory.
    let code = unsafe { vela_flow(mode.into(), a, b) };
    assert!(code < 128, "invalid Vela flow code");
    code as u8
}

// Same two-register ABI as ReturnPlan in bootstrap/flow.vel.
#[repr(C)]
struct ReturnPlan {
    action: u64,
    keep: u64,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_return_plan")]
    fn vela_return_plan(
        nodes: *const u64,
        len: usize,
        id: u64,
        tag: u64,
        payload: u64,
        record_words: usize,
        record_mask: u64,
    ) -> ReturnPlan;
}

impl Ctx<'_> {
    pub(super) fn typed_return(&mut self, s: Stmt<'_>) -> Res<()> {
        let (payload, base) = match &self.ret {
            Ty::Checked(ty) => (layout::tag(ty), ty.as_ref()),
            ty => (0, ty),
        };
        let (words, mask) = match base {
            Ty::Struct(name) => {
                let record = self.records[name.as_str()].layout;
                (record.words, record.managed)
            }
            _ => (0, 0),
        };
        // SAFETY: the tree remains live and read-only during this call.
        let plan = unsafe {
            vela_return_plan(
                s.tree.words.as_ptr(), s.tree.words.len(), s.id.into(),
                layout::tag(&self.ret).into(), payload.into(), words, mask,
            )
        };
        let action = plan.action as u8;
        let result = match (action, s.node()) {
            (b'M', S::ReturnMove(name)) => return self.return_buffer(s.pos(), None, Some(name)),
            (b'B', S::Return(value)) => return self.return_buffer(s.pos(), value, None),
            (b'!', S::Return(None)) => return expect(s.pos(), self.ret.clone(), Ty::Void),
            (b'N', S::Return(None)) => Return(None),
            (b'R' | b'Y', S::Return(Some(e))) => {
                let v = self.value(e, self.ret.clone())?;
                let shape = layout::Layout { words: (plan.action >> 8) as usize, managed: plan.keep };
                let mut parts = shape.parts(v);
                if action == b'R' {
                    let word = parts.next();
                    if let Some(value) = word {
                        if shape.tracked(0) { self.keep(value) }
                    }
                    Return(word)
                } else {
                    let words: Vec<_> = parts.collect();
                    for (i, &word) in words.iter().enumerate() {
                        if shape.tracked(i) { self.keep(word) }
                    }
                    Yield(words)
                }
            }
            _ => unreachable!("invalid Vela return plan"),
        };
        self.finish(0);
        self.cleanup(0);
        self.code.push(result);
        Ok(())
    }
}
