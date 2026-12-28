// Project map entries for constants and enums. Their uses were recorded
// before name resolution replaced them with literals.
use super::{Edges, Project};
use crate::ast::Pos;
use crate::names::Literal;
use crate::quote;
use std::collections::BTreeMap;

pub(super) struct Entry {
    pub kind: &'static str,
    pub signature: String,
    pub members: String,
}

pub(super) fn declarations(project: &Project) -> impl Iterator<Item = (Pos, &String)> {
    let names = &project.names;
    names.consts.iter().map(|c| (c.pos, &c.name)).chain(names.enums.values().map(|e| (e.pos, &e.name)))
}

pub(super) fn describe(project: &Project, key: &str) -> Option<Entry> {
    if let Some(item) = project.names.enums.get(key) {
        let cases: Vec<_> = item.cases.iter().map(|(_, name)| name.as_str()).collect();
        let quoted: Vec<_> = cases.iter().map(|name| quote(name)).collect();
        return Some(Entry {
            kind: "enum",
            signature: format!("enum {key} {{ {} }}", cases.join(", ")),
            members: format!(r#""cases":[{}]"#, quoted.join(",")),
        });
    }
    let constant = project.names.consts.iter().find(|c| c.name == key)?;
    let value = match &constant.value {
        Literal::Text(value) => super::text::literal(value),
        value => value.to_string(),
    };
    // A plain number would read as a u64, which does not mix with an i64. A
    // negative one can only be an i64.
    let typed = match &constant.value {
        Literal::Signed(0..) => format!("i64({value})"),
        _ => value.clone(),
    };
    Some(Entry {
        kind: "const",
        signature: format!("const {key} = {typed}"),
        members: format!(r#""type":{},"value":{}"#, quote(constant.value.ty()), quote(&value)),
    })
}

pub(super) fn uses(project: &Project, index: &mut BTreeMap<String, Edges>) {
    let names = &project.names;
    if names.is_empty() {
        return;
    }
    for (_, name) in declarations(project) {
        index.insert(name.clone(), Edges::default());
    }
    let functions = project.funcs.iter().map(|f| (f.pos, &f.name));
    let records = project.records.iter().map(|r| (r.pos, &r.name));
    for (pos, name) in functions.chain(records).chain(declarations(project)) {
        let Some(edges) = index.get_mut(name) else { continue };
        for used in names.uses.get(&pos).into_iter().flatten() {
            if names.enums.contains_key(used) {
                edges.types.insert(used.clone());
            } else {
                edges.constants.insert(used.clone());
            }
        }
    }
}
