// Independent seed oracle. Only stage compilers read raw tree and scope words.
use super::*;

pub(super) fn plan(ctx: &Ctx, params: &[Param], args: Args, out: &mut [u64]) -> Option<usize> {
    if params.len() != args.len() {
        return None;
    }
    let mut loans = HashMap::new();
    let mut words = 0;
    for ((param, (write, e)), slot) in params.iter().zip(args.iter()).zip(out) {
        words += layout::of(&param.ty, ctx.records).words;
        let action = if param.mutable != write {
            if write {
                b'-'
            } else {
                b'+'
            }
        } else {
            match &param.ty {
                Ty::Callback(..) => b'C',
                Ty::Scoped(..) => b'c',
                ty if ty.collection() => loan(ctx, ty, e, write, &mut loans),
                _ => b'V',
            }
        };
        *slot = action.into();
    }
    Some(words)
}

fn loan<'t>(
    ctx: &Ctx,
    ty: &Ty,
    e: Expr<'t>,
    write: bool,
    loans: &mut HashMap<&'t str, bool>,
) -> u8 {
    let var = match e.node() {
        E::Field(..) if *ty == Ty::Bytes => return b'L',
        E::Call(_, args) if *ty == Ty::Bytes => {
            if let Some((_, source)) = args.first() {
                if let E::Var(name) = source.node() {
                    if loans.insert(name, false) == Some(true) {
                        return b'w';
                    }
                }
            }
            return b'W';
        }
        E::Index(var, _) if matches!(ty, Ty::Vector | Ty::ByteVector) => {
            return if loans
                .insert(var, write)
                .is_some_and(|earlier| earlier || write)
            {
                b'x'
            } else {
                b'R'
            };
        }
        E::Var(var) => var,
        _ => return b's',
    };
    let binding = ctx.vars.get(var);
    if *ty == Ty::Bytes && matches!(binding, Some(Binding::Scalar(Ty::Blob, ..))) {
        return b'L';
    }
    if loans
        .insert(var, write)
        .is_some_and(|earlier| earlier || write)
    {
        return b'x';
    }
    let allowed = match binding {
        Some(Binding::Reactor(_, w)) if *ty == Ty::Reactor => *w,
        Some(Binding::Socket(_, w)) if *ty == Ty::Socket => *w,
        Some(Binding::WordMap(_, w)) if *ty == Ty::WordMap => *w,
        Some(Binding::Dict(_, w)) if *ty == Ty::Dict => *w,
        Some(
            Binding::Rows(actual, _, w)
            | Binding::Vector(actual, _, w)
            | Binding::Buffer(actual, _, _, w),
        ) => {
            if actual != ty {
                return b't';
            }
            *w
        }
        _ => return b'n',
    };
    if write && !allowed {
        b'r'
    } else if matches!(binding, Some(Binding::Buffer(..))) {
        b'B'
    } else {
        b'H'
    }
}
