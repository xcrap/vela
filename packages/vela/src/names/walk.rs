// Resolve the names in one declaration and collect what replaces them. A
// constant or enum cannot share its name with a local of the same module, so
// only a module name can be hidden.
use super::*;
use std::collections::BTreeMap;

pub(super) struct Walker<'a> {
    names: &'a Names,
    tables: &'a [Table],
    table: &'a Table,
    // Locals in scope that hide an imported module.
    hidden: Vec<String>,
    // String constants indexed or iterated by name in the current body.
    texts: BTreeMap<String, Rc<str>>,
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

    pub(super) fn body(&mut self, p: Pos, id: Id, body: Block, edits: &mut Edits) -> Res<()> {
        self.block(body, edits)?;
        for (name, text) in std::mem::take(&mut self.texts) {
            edits.text(p, id, name, text);
        }
        Ok(())
    }

    fn member(&mut self, p: Pos, base: &str, member: &str) -> Res<Option<Literal>> {
        match self.visible(base) {
            Some((Item::Enum, key)) if member == "len" => {
                return Ok(Some(Literal::Number(self.names.enums[&key].cases.len() as u64)));
            }
            Some((Item::Enum, key)) => {
                let n = self.names.case(p, &key, member)?;
                return Ok(Some(Literal::Case(key, n, member.into())));
            }
            Some((Item::Const(Literal::Text(text)), _)) if member == "len" => {
                return Ok(Some(Literal::Number(text.len() as u64)));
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
            Some((Item::Const(value), _)) => Ok(Some(value.clone())),
            Some((Item::Enum, key)) => self.bare_enum(p, &name, &key),
            None => Ok(None),
        }
    }

    fn closure(&mut self, p: Pos, closure: Closure, edits: &mut Edits) -> Res<()> {
        let hidden = std::mem::take(&mut self.hidden);
        let texts = std::mem::take(&mut self.texts);
        for (pos, name) in closure.captures() {
            if let Some(Item::Const(_)) = self.table.items.get(name) {
                return err(pos, "capture_type", format!("'{name}' is a constant, use it without a capture"));
            }
            self.declare(pos, name)?;
        }
        for (pos, _, name) in closure.params() {
            self.declare(pos, name)?;
        }
        self.body(p, closure.body_id(), closure.body(), edits)?;
        self.hidden = hidden;
        self.texts = texts;
        Ok(())
    }

    pub(super) fn expr(&mut self, e: Expr, edits: &mut Edits) -> Res<()> {
        let p = e.pos();
        let resolved = match e.node() {
            E::Var(name) => match self.visible(name) {
                Some((Item::Const(value), _)) => Some(value.clone()),
                Some((Item::Enum, key)) => return self.bare_enum(p, name, &key),
                None => None,
            },
            E::Len(base) => self.member(p, base, "len")?,
            E::Field(base, member) => self.member(p, base, member)?,
            E::Index(name, index) => {
                self.expr(index, edits)?;
                self.text(p, name)?;
                None
            }
            E::Call(name, args) => {
                for (_, arg) in args.iter() {
                    self.expr(arg, edits)?;
                }
                if let Some((Item::Const(_), _)) = self.visible(name) {
                    return err(p, "unknown_function", format!("'{name}' is a constant, not a function"));
                }
                None
            }
            E::Closure(closure) => {
                self.closure(p, closure, edits)?;
                None
            }
            E::Array(items) => {
                for (_, item) in items.iter() {
                    self.expr(item, edits)?;
                }
                None
            }
            E::Unary(_, a) => {
                self.expr(a, edits)?;
                None
            }
            E::Binary(_, a, b) => {
                self.expr(a, edits)?;
                self.expr(b, edits)?;
                None
            }
            E::Num(_) | E::Float(_) | E::Bool(_) | E::Str(_) | E::Case(..) => None,
        };
        if let Some(value) = resolved {
            edits.value(e.id, value);
        }
        Ok(())
    }

    fn block(&mut self, stmts: Block, edits: &mut Edits) -> Res<()> {
        let outer = self.hidden.len();
        for stmt in stmts.iter() {
            self.stmt(stmt, edits)?;
        }
        self.hidden.truncate(outer);
        Ok(())
    }

    fn stmt(&mut self, stmt: Stmt, edits: &mut Edits) -> Res<()> {
        let p = stmt.pos();
        match stmt.node() {
            S::Assign(name, e) => {
                self.expr(e, edits)?;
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
                self.expr(index, edits)?;
                self.expr(e, edits)
            }
            S::SetField(base, member, e) => {
                self.writable(p, base)?;
                let name = format!("{base}.{member}");
                if self.visible(base).is_some() || self.visible(&name).is_some() {
                    return err(p, "read_only", format!("'{name}' is a constant and cannot change"));
                }
                self.expr(e, edits)
            }
            S::Eval(e) | S::Return(Some(e)) => self.expr(e, edits),
            S::If(test, yes, no) => {
                self.expr(test, edits)?;
                self.block(yes, edits)?;
                self.block(no, edits)
            }
            S::While(test, body) => {
                self.expr(test, edits)?;
                self.block(body, edits)
            }
            S::Range(name, from, to, body) => {
                self.expr(from, edits)?;
                self.expr(to, edits)?;
                self.iteration(p, name, body, edits)
            }
            S::Each(name, _, source, body) => {
                self.text(p, source)?;
                self.iteration(p, name, body, edits)
            }
            S::Match(subject, arms) => {
                self.expr(subject, edits)?;
                for arm in arms.iter() {
                    self.block(arm.body(), edits)?;
                }
                Ok(())
            }
            S::Return(None) | S::Constant(..) | S::Break | S::Continue => Ok(()),
        }
    }

    fn iteration(&mut self, p: Pos, name: &str, body: Block, edits: &mut Edits) -> Res<()> {
        let outer = self.hidden.len();
        self.declare(p, name)?;
        self.block(body, edits)?;
        self.hidden.truncate(outer);
        Ok(())
    }
}
