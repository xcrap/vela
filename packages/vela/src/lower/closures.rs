// A scoped callback occupies two words: entry point and borrowed environment.
// The trailing hidden argument leaves the ordinary named-function ABI intact.
use super::*;

impl Ctx<'_> {
    pub(super) fn scoped_ref(
        &mut self,
        e: &Expr,
        inputs: &[(bool, Ty)],
        output: &Ty,
    ) -> Res<[Val; 2]> {
        if let E::Var(name) = &e.1 {
            if let Some(Binding::Scalar(ty @ Ty::Scoped(..), r, _)) = self.vars.get(name) {
                let expected = Ty::Scoped(inputs.to_vec(), Box::new(output.clone()));
                expect(e.0, expected, ty.clone())?;
                return Ok([Reg(*r), Reg(*r + 1)]);
            }
        }
        let E::Closure(c) = &e.1 else {
            return Ok([self.function_ref(e, inputs, output)?, Imm(0)]);
        };
        if c.params.len() != inputs.len() {
            return err(
                e.0,
                "arity",
                format!("closure expects {} parameters", inputs.len()),
            );
        }
        let mut names = HashSet::new();
        let mut params = Vec::new();
        for ((pos, marker, name), (mutable, ty)) in c.params.iter().zip(inputs) {
            if marker != mutable {
                let action = if *mutable { "add" } else { "remove" };
                return err(*pos, "borrow_mode", format!("{action} mut for '{name}'"));
            }
            if !names.insert(name) {
                return err(
                    *pos,
                    "duplicate",
                    format!("duplicate closure parameter '{name}'"),
                );
            }
            params.push(Param {
                pos: *pos,
                mutable: *mutable,
                name: name.clone(),
                ty: ty.clone(),
            });
        }

        // Every source local remains live throughout this call, including on
        // recursive calls. The closure has no way to mutate the outer binding.
        let mut inner = Ctx::new(self.sigs, self.records, self.names, output.clone(), false, self.optimize);
        inner.prefix = self.prefix.clone();
        inner.imports = self.imports.clone();
        inner.recovery = self.recovery.clone();
        let slot = inner.parameters(&params);
        let mut environment = Imm(0);
        if !c.captures.is_empty() {
            let start = self.storage.next_multiple_of(8);
            if c.captures.len() > (16384 - start) / 8 {
                return err(e.0, "buffer_limit", "closure exceeds local stack storage");
            }
            self.storage = start + 8 * c.captures.len();
            let ptr = self.reg();
            self.code.push(Address(ptr, start));
            environment = Reg(ptr);
            let env = inner.reg();
            inner.code.push(Arg(env, slot));
            for (i, (pos, name)) in c.captures.iter().enumerate() {
                if !names.insert(name) {
                    return err(
                        *pos,
                        "duplicate",
                        format!("duplicate closure binding '{name}'"),
                    );
                }
                let Binding::Scalar(
                    ty @ (Ty::Str | Ty::U64 | Ty::I64 | Ty::F64 | Ty::Bool | Ty::Enum(_)),
                    source,
                    _,
                ) = self.lookup(*pos, name)?
                else {
                    return err(
                        *pos,
                        "capture_type",
                        "capture text, numbers, booleans or enums only",
                    );
                };
                let index = Imm(i as u64);
                self.code.push(StoreWord(environment, index, Reg(source)));
                let r = inner.reg();
                inner.code.push(LoadWord(r, Reg(env), index));
                inner
                    .vars
                    .insert(name.clone(), Binding::Scalar(ty, r, false));
            }
        }
        let target = format!("vx_closure.{}", e.0);
        let function = inner.finish_function(&target, e.0, &c.body)?;
        self.closures.push(function);
        let r = self.reg();
        self.code.push(FunctionAddress(r, target));
        Ok([Reg(r), environment])
    }
}
