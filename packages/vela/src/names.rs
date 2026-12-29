// Constants and enum cases become literals before type checking, so later
// passes see the same tree as if the values had been written out. Programs
// without either declaration skip this pass.
use crate::ast::*;
use crate::parse::Unit;
use crate::project::Module;
use std::collections::{BTreeSet, HashMap, HashSet};
use std::rc::Rc;

mod constants;
mod edits;
mod walk;
use edits::Edits;
use walk::Walker;

#[derive(Default)]
pub struct Names {
    pub consts: Vec<Constant>,
    // Keyed by the name the type checker uses, such as ownership.Loan.
    pub enums: HashMap<String, Enum>,
    // Constants and enums named by each declaration, keyed by its position.
    pub uses: HashMap<Pos, BTreeSet<String>>,
}

pub struct Constant {
    pub pos: Pos,
    pub name: String,
    pub value: Literal,
}

#[derive(Clone)]
pub enum Literal {
    Number(u64),
    Signed(i64),
    Float(f64),
    Bool(bool),
    Text(Rc<str>),
    // The qualified enum, its number and the spelling of the case.
    Case(String, u64, String),
}

enum Item {
    Const(Literal),
    Enum,
}

struct Table {
    prefix: String,
    imports: Vec<(String, usize)>,
    items: HashMap<String, Item>,
    // Constants without a value yet. Naming one is an ordering mistake.
    pending: HashSet<String>,
}

pub fn list(names: &[&str]) -> String {
    match names {
        [] => String::new(),
        [only] => only.to_string(),
        [rest @ .., last] => format!("{} and {last}", rest.join(", ")),
    }
}

impl Names {
    pub fn is_empty(&self) -> bool {
        self.consts.is_empty() && self.enums.is_empty()
    }

    pub fn case(&self, p: Pos, owner: &str, case: &str) -> Res<u64> {
        let cases = &self.enums[owner].cases;
        if let Some(n) = cases.iter().position(|(_, name)| name == case) {
            return Ok(n as u64);
        }
        if case == "_" {
            return err(p, "unknown_case", "use else for the remaining cases");
        }
        let known: Vec<_> = cases.iter().map(|(_, name)| name.as_str()).collect();
        err(p, "unknown_case", format!("'{owner}' has no case '{case}', it has {}", list(&known)))
    }
}

impl Table {
    fn active(&self, tables: &[Table]) -> bool {
        !self.items.is_empty() || self.imports.iter().any(|(_, id)| !tables[*id].items.is_empty())
    }
}

pub fn resolve(modules: &[Module], units: &mut [Unit]) -> Res<Names> {
    let mut names = Names::default();
    if units.iter().all(|u| u.consts.is_empty() && u.enums.is_empty()) {
        return Ok(names);
    }
    // An entry can share its name with a built-in module. Nothing imports it.
    let ids: HashMap<_, _> =
        modules.iter().enumerate().skip(1).map(|(id, m)| (m.name.as_str(), id)).collect();
    let mut tables = Vec::with_capacity(units.len());
    for (id, unit) in units.iter_mut().enumerate() {
        let module = &modules[id];
        let imports = module.imports.iter()
            .map(|name| (name.clone(), ids[module.dependency(name).as_ref()]))
            .collect();
        let prefix = if id == 0 { String::new() } else { format!("{}.", module.name) };
        let mut table = Table { prefix, imports, items: HashMap::new(), pending: HashSet::new() };
        declare(&mut table, unit, &mut names)?;
        tables.push(table);
    }
    let mut order = Vec::with_capacity(tables.len());
    dependencies(&tables, 0, &mut vec![false; tables.len()], &mut order);
    for id in order {
        constants::evaluate(&mut tables, id, &mut units[id], &mut names, modules[id].start)?;
    }
    for ((table, unit), module) in tables.iter().zip(units).zip(modules) {
        if table.active(&tables) {
            declarations(&tables, table, unit, &mut names, module.start)?;
        }
    }
    Ok(names)
}

// Imports are acyclic and at most 64 deep.
fn dependencies(tables: &[Table], id: usize, seen: &mut [bool], order: &mut Vec<usize>) {
    if std::mem::replace(&mut seen[id], true) {
        return;
    }
    for (_, import) in &tables[id].imports {
        dependencies(tables, *import, seen, order);
    }
    order.push(id);
}

fn declare(table: &mut Table, unit: &mut Unit, names: &mut Names) -> Res<()> {
    let mut seen: HashMap<&str, Pos> = unit.funcs.iter().map(|f| (f.name.as_str(), f.pos))
        .chain(unit.records.iter().map(|r| (r.name.as_str(), r.pos)))
        .collect();
    let mut added: Vec<_> = unit.consts.iter().map(|c| (c.pos, c.name.as_str()))
        .chain(unit.enums.iter().map(|e| (e.pos, e.name.as_str())))
        .collect();
    added.sort_unstable();
    for (pos, name) in added {
        if crate::lower::is_builtin(name) || matches!(name, "Socket" | "Reactor") {
            return err(pos, "reserved", format!("'{name}' is a built-in function"));
        }
        let imported = table.imports.iter().any(|(module, _)| module == name);
        let other = if imported { Some(pos) } else { seen.insert(name, pos) };
        if let Some(other) = other {
            return err(pos.max(other), "duplicate", format!("'{name}' is already declared"));
        }
    }
    table.pending = unit.consts.iter().map(|c| c.name.clone()).collect();
    for item in std::mem::take(&mut unit.enums) {
        if item.cases.is_empty() || item.cases.len() > 256 {
            return err(item.pos, "enum_cases", "an enum needs between 1 and 256 cases");
        }
        let mut cases = HashSet::new();
        for (pos, case) in &item.cases {
            if !cases.insert(case) {
                return err(*pos, "duplicate_case", format!("duplicate case '{case}'"));
            }
        }
        table.items.insert(item.name.clone(), Item::Enum);
        let name = format!("{}{}", table.prefix, item.name);
        names.enums.insert(name.clone(), Enum { name, ..item });
    }
    Ok(())
}

fn declarations(tables: &[Table], table: &Table, unit: &mut Unit, names: &mut Names, start: Pos) -> Res<()> {
    let mut uses = Vec::new();
    let mut edits = Edits::default();
    for record in &mut unit.records {
        let mut walker = Walker::new(names, tables, table);
        for field in &mut record.fields {
            walker.ty(&mut field.ty);
        }
        uses.push((record.pos, walker.used));
    }
    for f in &mut unit.funcs {
        let mut walker = Walker::new(names, tables, table);
        for param in &mut f.params {
            walker.declare(param.pos, &param.name)?;
            walker.ty(&mut param.ty);
        }
        walker.ty(&mut f.ret);
        // An external function has no body and no string constants to bind.
        walker.body(f.pos, f.body, Block::new(&unit.tree, f.body), &mut edits)?;
        uses.push((f.pos, walker.used));
    }
    edits.apply(&mut unit.tree, start)?;
    names.uses.extend(uses.into_iter().filter(|(_, used)| !used.is_empty()));
    Ok(())
}
