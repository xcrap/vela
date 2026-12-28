// The type checker evaluates each constant once, including unused ones.
// Folding, wrapping and type errors are those of the same local expression.
use super::*;

impl Literal {
    pub(super) fn expr(&self, p: Pos) -> E {
        let negate = |value| E::Unary("-".into(), Box::new(Expr(p, value)));
        match self {
            Self::Number(n) => E::Num(*n),
            Self::Signed(n) if *n < 0 => negate(E::Num(n.unsigned_abs())),
            // A plain literal would be a u64 wherever no type is expected.
            Self::Signed(n) => negate(negate(E::Num(n.unsigned_abs()))),
            Self::Float(x) => E::Float(*x),
            Self::Bool(b) => E::Bool(*b),
            Self::Text(s) => E::Str(s.clone()),
            Self::Case(owner, n, _) => E::Case(owner.clone(), *n),
        }
    }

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

pub(super) fn evaluate(tables: &mut [Table], id: usize, unit: &mut Unit, names: &mut Names) -> Res<()> {
    for Const { pos, name, mut value } in std::mem::take(&mut unit.consts) {
        let mut walker = Walker::new(names, tables, &tables[id]);
        walker.expr(&mut value)?;
        check(&value, &tables[id])?;
        let used = walker.used;
        let literal = match value.1 {
            E::Str(s) => Literal::Text(s),
            E::Case(owner, n) => {
                let case = names.enums[&owner].cases[n as usize].1.clone();
                Literal::Case(owner, n, case)
            }
            _ => match crate::lower::constant(&value)? {
                Some((Ty::U64, bits)) => Literal::Number(bits),
                Some((Ty::I64, bits)) => Literal::Signed(bits as i64),
                Some((Ty::F64, bits)) => Literal::Float(f64::from_bits(bits)),
                Some((Ty::Bool, bits)) => Literal::Bool(bits != 0),
                _ => return unsupported(value.0),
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

fn check(Expr(p, value): &Expr, table: &Table) -> Res<()> {
    match value {
        E::Num(_) | E::Float(_) | E::Bool(_) | E::Str(_) | E::Case(..) => Ok(()),
        E::Unary(op, a) if op != "?" => check(a, table),
        E::Binary(op, a, b) if op != "&&" && op != "||" => {
            check(a, table)?;
            check(b, table)
        }
        E::Call(name, args) if matches!(name.as_str(), "u64" | "i64" | "f64") => match args.as_slice() {
            [(false, arg)] => check(arg, table),
            _ => unsupported(*p),
        },
        E::Var(name) if table.pending.contains(name) => {
            err(*p, "constant_value", format!("declare '{name}' above this constant"))
        }
        E::Var(name) => err(*p, "constant_value", format!("'{name}' is not a constant")),
        E::Field(base, member) => {
            let (module, missing) = match base.split_once('.') {
                Some((module, name)) => (module, format!("enum '{name}'")),
                None => (base.as_str(), format!("constant '{member}'")),
            };
            if table.imports.iter().any(|(name, _)| name == module) {
                return err(*p, "unknown_name", format!("module '{module}' has no {missing}"));
            }
            err(*p, "constant_value", format!("'{base}.{member}' is not a constant"))
        }
        _ => unsupported(*p),
    }
}
