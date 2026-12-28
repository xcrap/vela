// Replace names in one declaration. A constant or enum cannot share its name
// with a local of the same module, so only a module name can be hidden.
use super::*;
use std::collections::BTreeMap;

pub(super) struct Walker<'a> {
    names: &'a Names,
    tables: &'a [Table],
    table: &'a Table,
    // Locals in scope that hide an imported module.
    hidden: Vec<String>,
    // String constants indexed or iterated by name in the current body.
    texts: BTreeMap<String, String>,
    pub(super) used: BTreeSet<String>,
}

impl<'a> Walker<'a> {
    pub(super) fn new(names: &'a Names, tables: &'a [Table], table: &'a Table) -> Self {
        Self {
            names,
            tables,
            table,
            hidden: Vec::new(),
            texts: BTreeMap::new(),
            used: BTreeSet::new(),
        }
    }

    // Resolve a name in this module, or module.name through an import.
    fn find(&self, name: &str) -> Option<(&'a Item, String)> {
        let (table, local) = match name.split_once('.') {
            None => (self.table, name),
            Some((module, local)) => {
                let (_, id) = self.table.imports.iter().find(|(import, _)| import == module)?;
                (&self.tables[*id], local)
            }
        };
        let item = table.items.get(local)?;
        Some((item, format!("{}{local}", table.prefix)))
    }

    // A local declared with a module's name keeps its fields.
    fn visible(&mut self, name: &str) -> Option<(&'a Item, String)> {
        let module = name.split_once('.').map(|(module, _)| module);
        if module.is_some_and(|m| self.hidden.iter().any(|local| local == m)) {
            return None;
        }
        let found = self.find(name)?;
        self.used.insert(found.1.clone());
        Some(found)
    }

    pub(super) fn ty(&mut self, ty: &mut Ty) {
        match ty {
            Ty::Struct(name) => {
                if let Some((Item::Enum, key)) = self.find(name) {
                    self.used.insert(key.clone());
                    *ty = Ty::Enum(key);
                }
            }
            Ty::Checked(value) => self.ty(value),
            Ty::Callback(inputs, output) | Ty::Scoped(inputs, output) => {
                for (_, ty) in inputs {
                    self.ty(ty);
                }
                self.ty(output);
            }
            _ => {}
        }
    }

    pub(super) fn declare(&mut self, p: Pos, name: &str) -> Res<()> {
        let kind = match self.table.items.get(name) {
            Some(Item::Const(_)) => "a constant",
            Some(Item::Enum) => "an enum",
            None => {
                if self.table.imports.iter().any(|(module, _)| module == name) {
                    self.hidden.push(name.into());
                }
                return Ok(());
            }
        };
        err(p, "shadow", format!("'{name}' is already {kind}, choose another name"))
    }

    fn writable(&self, p: Pos, name: &str) -> Res<()> {
        match self.table.items.get(name) {
            Some(Item::Const(_)) => err(p, "read_only", format!("'{name}' is a constant and cannot change")),
            _ => Ok(()),
        }
    }

    // Indexing and iteration read a local by name. Bind the text on entry to
    // the body, as a borrowed string parameter without ownership work.
    fn text(&mut self, p: Pos, name: &str) -> Res<()> {
        match self.visible(name) {
            Some((Item::Const(Literal::Text(text)), _)) => {
                self.texts.insert(name.into(), text.clone());
                Ok(())
            }
            Some((Item::Const(value), _)) => {
                err(p, "type_mismatch", format!("'{name}' is a {} constant, expected a string", value.ty()))
            }
            Some((Item::Enum, key)) => self.bare_enum(p, name, &key),
            None => Ok(()),
        }
    }

    fn bare_enum<T>(&self, p: Pos, name: &str, key: &str) -> Res<T> {
        let first = &self.names.enums[key].cases[0].1;
        err(p, "enum_value", format!("choose a case, such as {name}.{first}"))
    }

    pub(super) fn body(&mut self, p: Pos, body: &mut Vec<Stmt>) -> Res<()> {
        self.block(body)?;
        let texts = std::mem::take(&mut self.texts);
        body.splice(0..0, texts.into_iter().map(|(name, text)| Stmt(p, S::Constant(name, text))));
        Ok(())
    }

    fn member(&mut self, p: Pos, base: &str, member: &str) -> Res<Option<E>> {
        match self.visible(base) {
            Some((Item::Enum, key)) if member == "len" => {
                return Ok(Some(E::Num(self.names.enums[&key].cases.len() as u64)));
            }
            Some((Item::Enum, key)) => {
                let n = self.names.case(p, &key, member)?;
                return Ok(Some(E::Case(key, n)));
            }
            Some((Item::Const(Literal::Text(text)), _)) if member == "len" => {
                return Ok(Some(E::Num(text.len() as u64)));
            }
            Some((Item::Const(value), _)) => {
                return err(p, "not_struct", format!("'{base}' is a {} constant, it has no '{member}'", value.ty()));
            }
            None => {}
        }
        if base.contains('.') {
            return Ok(None);
        }
        let name = format!("{base}.{member}");
        match self.visible(&name) {
            Some((Item::Const(value), _)) => Ok(Some(value.expr(p))),
            Some((Item::Enum, key)) => self.bare_enum(p, &name, &key),
            None => Ok(None),
        }
    }

    fn closure(&mut self, p: Pos, closure: &mut Closure) -> Res<()> {
        let hidden = std::mem::take(&mut self.hidden);
        let texts = std::mem::take(&mut self.texts);
        for (pos, name) in &closure.captures {
            if let Some(Item::Const(_)) = self.table.items.get(name) {
                return err(*pos, "capture_type", format!("'{name}' is a constant, use it without a capture"));
            }
            self.declare(*pos, name)?;
        }
        for (pos, _, name) in &closure.params {
            self.declare(*pos, name)?;
        }
        self.body(p, &mut closure.body)?;
        self.hidden = hidden;
        self.texts = texts;
        Ok(())
    }

    pub(super) fn expr(&mut self, Expr(p, e): &mut Expr) -> Res<()> {
        let p = *p;
        let resolved = match e {
            E::Var(name) => match self.visible(name) {
                Some((Item::Const(value), _)) => Some(value.expr(p)),
                Some((Item::Enum, key)) => return self.bare_enum(p, name, &key),
                None => None,
            },
            E::Len(base) => self.member(p, base, "len")?,
            E::Field(base, member) => self.member(p, base, member)?,
            E::Index(name, index) => {
                self.expr(index)?;
                self.text(p, name)?;
                None
            }
            E::Call(name, args) => {
                for (_, arg) in args {
                    self.expr(arg)?;
                }
                if let Some((Item::Const(_), _)) = self.visible(name) {
                    return err(p, "unknown_function", format!("'{name}' is a constant, not a function"));
                }
                None
            }
            E::Closure(closure) => {
                self.closure(p, closure)?;
                None
            }
            E::Array(items) => {
                for item in items {
                    self.expr(item)?;
                }
                None
            }
            E::Unary(_, a) => {
                self.expr(a)?;
                None
            }
            E::Binary(_, a, b) => {
                self.expr(a)?;
                self.expr(b)?;
                None
            }
            E::Num(_) | E::Float(_) | E::Bool(_) | E::Str(_) | E::Case(..) => None,
        };
        if let Some(value) = resolved {
            *e = value;
        }
        Ok(())
    }

    fn block(&mut self, stmts: &mut [Stmt]) -> Res<()> {
        let outer = self.hidden.len();
        for Stmt(p, s) in stmts {
            self.stmt(*p, s)?;
        }
        self.hidden.truncate(outer);
        Ok(())
    }

    fn stmt(&mut self, p: Pos, s: &mut S) -> Res<()> {
        match s {
            S::Assign(name, e) => {
                self.expr(e)?;
                self.writable(p, name)?;
                self.declare(p, name)
            }
            S::Move(target, source) => {
                self.writable(p, source)?;
                self.declare(p, target)
            }
            S::ReturnMove(name) => self.writable(p, name),
            S::SetIndex(name, index, e) => {
                self.writable(p, name)?;
                self.expr(index)?;
                self.expr(e)
            }
            S::SetField(base, member, e) => {
                self.writable(p, base)?;
                let name = format!("{base}.{member}");
                if self.visible(base).is_some() || self.visible(&name).is_some() {
                    return err(p, "read_only", format!("'{name}' is a constant and cannot change"));
                }
                self.expr(e)
            }
            S::Eval(e) | S::Return(Some(e)) => self.expr(e),
            S::If(test, yes, no) => {
                self.expr(test)?;
                self.block(yes)?;
                self.block(no)
            }
            S::While(test, body) => {
                self.expr(test)?;
                self.block(body)
            }
            S::Range(name, from, to, body) => {
                self.expr(from)?;
                self.expr(to)?;
                self.iteration(p, name, body)
            }
            S::Each(name, _, source, body) => {
                self.text(p, source)?;
                self.iteration(p, name, body)
            }
            S::Match(subject, arms, _) => {
                self.expr(subject)?;
                for arm in arms {
                    self.block(&mut arm.body)?;
                }
                Ok(())
            }
            S::Return(None) | S::Constant(..) => Ok(()),
        }
    }

    fn iteration(&mut self, p: Pos, name: &str, body: &mut [Stmt]) -> Res<()> {
        let outer = self.hidden.len();
        self.declare(p, name)?;
        self.block(body)?;
        self.hidden.truncate(outer);
        Ok(())
    }
}
