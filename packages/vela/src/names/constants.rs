// The type checker evaluates each constant once, including unused ones.
// Folding, wrapping and type errors are those of the same local expression.
use super::*;

impl Literal {
    pub fn ty(&self) -> &str {
        match self {
            Self::Number(_) => "u64",
            Self::Signed(_) => "i64",
            Self::Float(_) => "f64",
            Self::Bool(_) => "bool",
            Self::Text(_) => "string",
            Self::Case(owner, ..) => owner,
        }
    }
}

impl std::fmt::Display for Literal {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Number(n) => write!(f, "{n}"),
            Self::Signed(n) => write!(f, "{n}"),
            Self::Float(x) => write!(f, "{x:?}"),
            Self::Bool(b) => write!(f, "{b}"),
            Self::Text(s) => f.write_str(&crate::quote(s)),
            Self::Case(owner, _, case) => write!(f, "{owner}.{case}"),
        }
    }
}

pub(super) fn evaluate(tables: &mut [Table], id: usize, unit: &mut Unit, names: &mut Names, start: Pos) -> Res<()> {
    for Const { pos, name, value } in std::mem::take(&mut unit.consts) {
        let mut walker = Walker::new(names, tables, &tables[id]);
        let mut edits = Edits::default();
        walker.expr(unit.tree.expr(value), &mut edits)?;
        let used = walker.used;
        edits.apply(&mut unit.tree, start)?;
        let value = unit.tree.expr(value);
        check(value, &tables[id])?;
        let literal = match value.node() {
            E::Str(s) => Literal::Text(s.into()),
            E::Case(owner, n) => {
                let case = names.enums[owner].cases[n as usize].1.clone();
                Literal::Case(owner.into(), n, case)
            }
            _ => match crate::lower::constant(value)? {
                Some((Ty::U64, bits)) => Literal::Number(bits),
                Some((Ty::I64, bits)) => Literal::Signed(bits as i64),
                Some((Ty::F64, bits)) => Literal::Float(f64::from_bits(bits)),
                Some((Ty::Bool, bits)) => Literal::Bool(bits != 0),
                _ => return unsupported(value.pos()),
            },
        };
        if !used.is_empty() {
            names.uses.insert(pos, used);
        }
        let table = &mut tables[id];
        names.consts.push(Constant {
            pos,
            name: format!("{}{name}", table.prefix),
            value: literal.clone(),
        });
        table.pending.remove(&name);
        table.items.insert(name, Item::Const(literal));
    }
    Ok(())
}

fn unsupported<T>(p: Pos) -> Res<T> {
    err(
        p,
        "constant_value",
        "a constant takes literals, other constants and arithmetic, bitwise or comparison operators",
    )
}

fn check(e: Expr, table: &Table) -> Res<()> {
    let p = e.pos();
    match e.node() {
        E::Num(_) | E::Float(_) | E::Bool(_) | E::Str(_) | E::Case(..) => Ok(()),
        E::Unary(op, a) if op.as_str() != "?" => check(a, table),
        E::Binary(op, a, b) if !matches!(op.as_str(), "&&" | "||") => {
            check(a, table)?;
            check(b, table)
        }
        E::Call("u64" | "i64" | "f64", args) => match args.exact() {
            Some([(false, arg)]) => check(arg, table),
            _ => unsupported(p),
        },
        E::Var(name) if table.pending.contains(name) => {
            err(p, "constant_value", format!("declare '{name}' above this constant"))
        }
        E::Var(name) => err(p, "constant_value", format!("'{name}' is not a constant")),
        E::Field(base, member) => {
            let (module, missing) = match base.split_once('.') {
                Some((module, name)) => (module, format!("enum '{name}'")),
                None => (base, format!("constant '{member}'")),
            };
            if table.imports.iter().any(|(name, _)| name == module) {
                return err(p, "unknown_name", format!("module '{module}' has no {missing}"));
            }
            err(p, "constant_value", format!("'{base}.{member}' is not a constant"))
        }
        _ => unsupported(p),
    }
}
