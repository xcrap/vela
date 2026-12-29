use super::*;

#[cfg(vela_bootstrap)]
#[path = "ownership_stage.rs"]
pub(super) mod stage;

// Structs are consecutive virtual registers. Passing a value copies its
// fields, so no reference into the callee's stack can escape on return.
impl Ctx<'_> {
    pub(super) fn is_managed(&self, t: &Ty, i: usize) -> bool {
        layout::of(t, self.records).tracked(i)
    }
    pub(super) fn field(&self, p: Pos, name: &str, field: &str) -> Res<(Ty, R, bool)> {
        let Binding::Scalar(Ty::Struct(record), r, write) = self.base(p, name, field)? else {
            return err(p, "not_struct", format!("'{name}' is not a struct"));
        };
        let fields = self.records[record.as_str()].fields;
        if let Some((i, f)) = fields.iter().enumerate().find(|(_, f)| f.name == field) {
            Ok((f.ty.clone(), r + nested::offset(fields, i, self.records), write))
        } else {
            err(
                p,
                "unknown_field",
                format!("'{record}' has no field '{field}'"),
            )
        }
    }
    pub(super) fn read_bytes(&mut self, p: Pos, name: &str) -> Res<(Val, Val)> {
        if let Binding::Scalar(Ty::Str | Ty::Blob, r, _) = self.lookup(p, name)? {
            let n = self.reg();
            self.code.push(Length(n, Reg(r)));
            Ok((Reg(r), Reg(n)))
        } else {
            self.buffer(p, name, false)
        }
    }
    pub(super) fn native(&mut self, name: &str, words: Vec<Val>) -> Val {
        let r = self.reg();
        self.code.push(Call(Some(r), name.into(), words));
        Reg(r)
    }
    pub(super) fn new_text(&mut self, name: &str, words: Vec<Val>) -> (Ty, Val) {
        let v = self.native(name, words);
        self.temps.push(v);
        (Ty::Str, v)
    }
    pub(super) fn release(&mut self, v: Val) {
        self.code.push(Call(None, "vx_release".into(), vec![v]))
    }
    #[cfg(not(vela_bootstrap))]
    pub(super) fn keep(&mut self, v: Val) {
        // Consume an existing temporary reference whenever possible.
        if let Some(i) = self.temps.iter().position(|&x| x == v) {
            self.temps.remove(i);
        } else {
            self.code.push(Call(None, "vx_retain".into(), vec![v]))
        }
    }
    #[cfg(not(vela_bootstrap))]
    pub(super) fn finish(&mut self, mark: usize) {
        while self.temps.len() > mark {
            let v = self.temps.pop().unwrap();
            self.release(v)
        }
    }
    pub(super) fn cleanup(&mut self, mark: usize) {
        self.cleanup_except(mark, None)
    }
    #[cfg(not(vela_bootstrap))]
    pub(super) fn cleanup_except(&mut self, mark: usize, transfer: Option<Val>) {
        for i in (mark..self.drops.len()).rev() {
            let drop = self.drops[i];
            if !matches!(drop, DropAction::Free(ptr) if transfer == Some(ptr)) {
                self.emit_drop(drop);
            }
        }
    }

    #[cfg(not(vela_bootstrap))]
    fn emit_drop(&mut self, drop: DropAction) {
        match drop {
            DropAction::Rows(ptr) => {
                self.code.push(Call(None, "vx_rows_free".into(), vec![ptr]))
            }
            DropAction::Strings(ptr) => {
                self.code.push(Call(None, "vx_strings_free".into(), vec![ptr]))
            }
            DropAction::Vector(ptr, stride) => {
                self.code.push(Call(None, "vx_vector_drop".into(), vec![ptr, Imm(stride)]))
            }
            DropAction::Reactor(ptr) => {
                self.code.push(Call(None, "vx_net_reactor_free".into(), vec![ptr]))
            }
            DropAction::Socket(ptr) => {
                self.code.push(Call(None, "vx_net_free".into(), vec![ptr]))
            }
            DropAction::WordMap(ptr) => {
                self.code.push(Call(None, "vx_word_free".into(), vec![ptr]))
            }
            DropAction::Dict(ptr) => {
                self.code.push(Call(None, "vx_dict_free".into(), vec![ptr]))
            }
            DropAction::Free(ptr) => self.code.push(Call(None, "free".into(), vec![ptr])),
            DropAction::Release(ptr) => self.release(ptr),
        }
    }

    pub(super) fn bind_value(&mut self, ty: &Ty, dst: R, v: Val, new: bool, fresh: R) {
        if !matches!(ty, Ty::Struct(_) | Ty::Result | Ty::Checked(_) | Ty::Str | Ty::Blob) {
            self.assign(dst, v, fresh);
            return;
        }
        let shape = layout::of(ty, self.records);
        #[cfg(vela_bootstrap)]
        self.plan_ownership(
            shape.parts(v).enumerate().map(|(i, word)| (word, shape.tracked(i))),
            dst,
            if new { b'N' } else { b'R' },
        );
        #[cfg(not(vela_bootstrap))]
        {
            // Retain every source field before releasing any destination field.
            for (i, word) in shape.parts(v).enumerate() {
                if shape.tracked(i) {
                    self.keep(word)
                }
            }
            for (i, word) in shape.parts(v).enumerate() {
                let slot = dst + i;
                if shape.tracked(i) {
                    if new {
                        self.drops.push(DropAction::Release(Reg(slot)))
                    } else {
                        self.release(Reg(slot))
                    }
                }
                if word != Reg(slot) {
                    self.code.push(Copy(slot, word))
                }
            }
        }
    }
}
