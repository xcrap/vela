use super::*;

#[cfg(vela_bootstrap)]
#[path = "callback_stage.rs"]
mod stage;

#[cfg(vela_bootstrap)]
pub(super) use stage::validate;

#[cfg(not(vela_bootstrap))]
pub(super) fn validate(
    function: &Func,
    p: &Param,
    inputs: &[(bool, Ty)],
    output: &Ty,
    records: &Records,
) -> Res<()> {
    let local = match function.name.rsplit_once('.') {
        Some((module, _)) => format!("{module}.{}", p.name),
        None => p.name.clone(),
    };
    if is_builtin(&p.name) || p.name == "main" || records.contains_key(local.as_str()) {
        return err(
            p.pos,
            "reserved",
            "choose a callback name that does not shadow a built-in or type",
        );
    }
    let mut words = usize::from(matches!(p.ty, Ty::Scoped(..)));
    for (mutable, ty) in inputs {
        valid_type(p.pos, ty, records)?;
        if *mutable && !ty.collection() {
            return err(p.pos, "parameter", "use mut only for borrowed collections");
        }
        words += width(ty, records);
        if words > MAX_ARG_WORDS {
            return err(
                p.pos,
                "parameter_limit",
                format!("callback exceeds {MAX_ARG_WORDS} machine words"),
            );
        }
    }
    valid_type(p.pos, output, records)?;
    if output.collection() && !matches!(output, Ty::Bytes | Ty::Words) {
        return err(
            p.pos,
            "buffer_escape",
            "a callback cannot return a borrowed collection",
        );
    }
    Ok(())
}

impl Ctx<'_> {
    // Named Vela functions have static lifetime and no captured state.
    // Forwarding a callback reuses its checked address without a wrapper.
    pub(super) fn function_ref(
        &mut self,
        e: &Expr,
        inputs: &[(bool, Ty)],
        output: &Ty,
    ) -> Res<Val> {
        let expected = Ty::Callback(inputs.to_vec(), Box::new(output.clone()));
        if matches!(&e.1, E::Closure(_))
            || matches!(&e.1, E::Var(id) if matches!(self.vars.get(id), Some(Binding::Scalar(Ty::Scoped(..), ..))))
        {
            return err(
                e.0,
                "closure_escape",
                "a scoped closure cannot outlive this call, pass a named function",
            );
        }
        let target = match &e.1 {
            E::Var(name) if self.vars.contains_key(name) => {
                if let Binding::Scalar(ty @ Ty::Callback(..), r, _) = self.lookup(e.0, name)? {
                    expect(e.0, expected, ty)?;
                    return Ok(Reg(r));
                }
                return err(
                    e.0,
                    "callback_type",
                    format!("expected {expected}, found local '{name}'"),
                );
            }
            E::Var(name) => format!("{}{name}", self.prefix),
            E::Field(module, name) if self.imports.contains(module) => format!("{module}.{name}"),
            E::Len(module) if self.imports.contains(module) => format!("{module}.len"),
            E::Field(module, name) if module.contains('.') => {
                self.base(e.0, module, name)?;
                unreachable!("a nested name has no binding")
            }
            E::Field(module, _) => {
                return err(
                    e.0,
                    "unknown_module",
                    format!("add 'import {module}' to pass a function from that module"),
                )
            }
            _ => {
                return err(
                    e.0,
                    "callback_type",
                    format!("pass a named {expected} function"),
                )
            }
        };
        let Some(&function) = self.sigs.get(target.as_str()) else {
            return err(
                e.0,
                "unknown_function",
                format!("undefined function '{target}'"),
            );
        };
        if target == "main" || function.external {
            return err(
                e.0,
                "callback_target",
                "pass a Vela function other than main",
            );
        }
        let params = function
            .params
            .iter()
            .map(|p| (p.mutable, p.ty.clone()))
            .collect();
        let actual = Ty::Callback(params, Box::new(function.ret.clone()));
        expect(e.0, expected, actual)?;
        let r = self.reg();
        self.code.push(FunctionAddress(r, target));
        Ok(Reg(r))
    }

    // Reuse ordinary call validation, including exclusive borrow rules and
    // ownership of returned strings, records and checked payloads.
    pub(super) fn callback_signature(
        &self,
        name: &str,
        pos: Pos,
    ) -> Option<(Val, Func, Option<Val>)> {
        let local = name.strip_prefix(&self.prefix)?;
        let (inputs, output, r, environment) = match self.vars.get(local)? {
            Binding::Scalar(Ty::Callback(inputs, output), r, _) => (inputs, output, r, None),
            Binding::Scalar(Ty::Scoped(inputs, output), r, _) => {
                (inputs, output, r, Some(Reg(r + 1)))
            }
            _ => return None,
        };
        let params = inputs
            .iter()
            .enumerate()
            .map(|(i, (mutable, ty))| Param {
                pos,
                name: format!("#{}", i + 1),
                mutable: *mutable,
                ty: ty.clone(),
            })
            .collect();
        Some((
            Reg(*r),
            Func {
                external: false,
                imports: Default::default(),
                pos,
                name: name.into(),
                params,
                ret: *output.clone(),
                body: Vec::new(),
            },
            environment,
        ))
    }
}
