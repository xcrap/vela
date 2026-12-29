// The Vela stage selects the statement plan directly from the tree and the
// same scope as the expression walk. The host owns both for the entire call.
use super::*;

#[repr(C)]
struct FieldWrite {
    action: u64,
    ty: u64,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_field_write")]
    fn vela_field_write(
        fields: *const u64, fields_len: usize,
        labels: *const u8, labels_len: usize,
        inner: *const u8, inner_len: usize,
        member: *const u8, member_len: usize,
        bound: u64, writable: u64,
    ) -> FieldWrite;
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
    pub(super) fn field_destination(&self, p: Pos, name: &str, field: &str) -> Res<(Ty, R)> {
        let (root, inner) = name.split_once('.').unwrap_or((name, ""));
        // Only resolve the root here. Imports and unavailable bindings have
        // their own diagnostics, before either member of a nested write.
        let base = if self.vars.contains_key(root) {
            self.lookup(p, root)?
        } else {
            self.base(p, name, field)?
        };
        let names = &self.vars.names;
        let (bound, r, write) = match base {
            Binding::Scalar(ty, r, write) => (names.word(&ty), r, write),
            _ => (0, 0, false),
        };
        let (fields, labels) = names.catalog.field_table();
        // SAFETY: the four slices stay live and read-only during this call.
        let plan = unsafe {
            vela_field_write(
                fields.as_ptr(), fields.len(), labels.as_ptr(), labels.len(),
                inner.as_ptr(), inner.len(), field.as_ptr(), field.len(), bound, write.into(),
            )
        };
        match u8::try_from(plan.action).expect("invalid Vela field plan") {
            offset @ 0..=7 => Ok((names.catalog.ty(plan.ty), r + usize::from(offset))),
            b'N' => err(p, "not_struct", format!("'{name}' is not a struct")),
            b'H' => err(
                p, "nested_field", format!("assign '{name}' to a local before using its '{field}'"),
            ),
            b'G' | b'F' => {
                let member = if plan.action == u64::from(b'G') { inner } else { field };
                let record = names.catalog.ty(plan.ty);
                err(p, "unknown_field", format!("'{record}' has no field '{member}'"))
            }
            b'R' => err(p, "read_only", "struct parameters are read-only, assign a local copy first"),
            _ => unreachable!("invalid Vela field write"),
        }
    }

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
