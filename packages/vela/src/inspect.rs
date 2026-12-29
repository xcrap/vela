// Build an index from the same resolved declarations the compiler checked.
// The graph is syntactic, before inlining, constant folding or dead-code removal.
use crate::ast::{Block, Expr, Param, Ty, E, S};
use crate::project::Project;
use crate::quote;
use std::collections::{BTreeMap, BTreeSet};

#[path = "names/index.rs"]
mod names;
pub mod brief;
mod importers;
pub mod public;
pub mod select;
pub mod text;

type Names = BTreeSet<String>;

#[derive(Default)]
struct Edges {
    calls: Names,
    types: Names,
    constants: Names,
    builtins: Names,
    callers: Names,
    used_by: Names,
}

impl Edges {
    fn note_type(&mut self, ty: &Ty) {
        match ty {
            Ty::Struct(name) | Ty::Enum(name) => {
                self.types.insert(name.clone());
            }
            Ty::Checked(value) => self.note_type(value),
            Ty::Callback(inputs, output) | Ty::Scoped(inputs, output) => {
                for (_, ty) in inputs {
                    self.note_type(ty);
                }
                self.note_type(output);
            }
            _ => {}
        }
    }

    fn expr(&mut self, expr: Expr) {
        match expr.node() {
            E::Closure(closure) => self.block(closure.body()),
            E::Call(name, args) => {
                self.calls.insert(name.to_owned());
                if let Some(output) = crate::lower::builtin_type(name) {
                    self.note_type(&output);
                }
                for (_, e) in args.iter() {
                    self.expr(e);
                }
            }
            E::Array(items) => {
                for (_, e) in items.iter() {
                    self.expr(e);
                }
            }
            E::Index(_, e) | E::Unary(_, e) => self.expr(e),
            E::Binary(_, a, b) => {
                self.expr(a);
                self.expr(b);
            }
            E::Num(_)
            | E::Float(_)
            | E::Bool(_)
            | E::Str(_)
            | E::Case(..)
            | E::Var(_)
            | E::Len(_)
            | E::Field(_, _) => {}
        }
    }

    fn block(&mut self, stmts: Block) {
        for stmt in stmts.iter() {
            match stmt.node() {
                S::Eval(e) | S::Assign(_, e) | S::SetField(_, _, e) | S::Return(Some(e)) => {
                    self.expr(e)
                }
                S::SetIndex(_, i, e) => {
                    self.expr(i);
                    self.expr(e);
                }
                S::Constant(..) | S::ReturnMove(_) | S::Return(None) | S::Move(_, _) | S::Break | S::Continue => {}
                S::Match(subject, arms) => {
                    self.expr(subject);
                    self.types.extend(arms.noted_enum());
                    for arm in arms.iter() {
                        self.block(arm.body());
                    }
                }
                S::If(test, yes, no) => {
                    self.expr(test);
                    self.block(yes);
                    self.block(no);
                }
                S::While(test, body) => {
                    self.expr(test);
                    self.block(body);
                }
                S::Range(_, from, to, body) => {
                    self.expr(from);
                    self.expr(to);
                    self.block(body);
                }
                S::Each(_, _, _, body) => self.block(body),
            }
        }
    }
}

fn graph(project: &Project, functions: &[crate::ir::Function]) -> BTreeMap<String, Edges> {
    let mut index = BTreeMap::new();
    for record in &project.records {
        let mut edges = Edges::default();
        for field in &record.fields {
            edges.note_type(&field.ty);
        }
        index.insert(record.name.clone(), edges);
    }
    let closures: BTreeMap<_, _> = functions.iter()
        .filter_map(|f| {
            // FunctionAddress carries the source name even when ELF
            // puts the definition in the vx_user namespace.
            let name = f.name.strip_prefix("vx_user.").unwrap_or(&f.name);
            name.starts_with("vx_closure.").then_some((name, f))
        })
        .collect();
    let mut lowered = functions.iter();
    for f in &project.funcs {
        let mut edges = Edges::default();
        for param in &f.params {
            edges.note_type(&param.ty);
        }
        edges.note_type(&f.ret);
        edges.block(f.body());
        if !f.external {
            // Callback parameters are indirect calls. Record each checked
            // reference where it is supplied, even across module boundaries.
            for param in &f.params {
                if matches!(param.ty, Ty::Callback(..) | Ty::Scoped(..)) {
                    let prefix = f.name.rsplit_once('.').map_or("", |(m, _)| m);
                    let name = if prefix.is_empty() {
                        param.name.clone()
                    } else {
                        format!("{prefix}.{}", param.name)
                    };
                    edges.calls.remove(&name);
                }
            }
            for op in &lowered.next().unwrap().code {
                if let crate::ir::Inst::FunctionAddress(_, name) = op {
                    if let Some(inner) = closures.get(name.as_str()) {
                        // A closure belongs to the containing declaration.
                        // Include any named callbacks referenced inside it.
                        for op in &inner.code {
                            if let crate::ir::Inst::FunctionAddress(_, target) = op {
                                edges.calls.insert(target.clone());
                            }
                        }
                    } else {
                        edges.calls.insert(name.clone());
                    }
                }
            }
        }
        index.insert(f.name.clone(), edges);
    }
    names::uses(project, &mut index);
    // A checked call with no project declaration belongs to a compiler builtin.
    for name in index.keys().cloned().collect::<Vec<_>>() {
        for callee in index[&name].calls.clone() {
            if let Some(target) = index.get_mut(&callee) {
                target.callers.insert(name.clone());
            } else {
                let owner = index.get_mut(&name).unwrap();
                owner.calls.remove(&callee);
                owner.builtins.insert(callee);
            }
        }
        for ty in index[&name].types.union(&index[&name].constants).cloned().collect::<Vec<_>>() {
            if let Some(target) = index.get_mut(&ty) {
                target.used_by.insert(name.clone());
            }
        }
    }
    index
}

// The declaration as an importing file would write it. A missing result
// type marks a struct, whose members are its fields.
fn signature(project: &Project, name: &str, members: &[Param], ret: Option<&Ty>, external: bool) -> String {
    let members = members
        .iter()
        .map(|p| {
            let mode = if p.mutable { "mut " } else { "" };
            format!("{mode}{}: {}", p.name, ty_name(project, &p.ty))
        })
        .collect::<Vec<_>>()
        .join(", ");
    let prefix = if external { "extern " } else { "" };
    match ret {
        Some(Ty::Void) => format!("{prefix}fn {name}({members})"),
        Some(ty) => format!("{prefix}fn {name}({members}) -> {}", ty_name(project, ty)),
        None => format!("struct {name} {{ {members} }}"),
    }
}

fn ty_name(project: &Project, ty: &Ty) -> String {
    match ty {
        Ty::Struct(name) => project.display_name(name),
        Ty::Checked(value) => format!("Result<{}>", ty_name(project, value)),
        _ => ty.to_string(),
    }
}

type Checked = (Project, Vec<crate::ir::Function>);

// Load and check an entry for inspection. Failures keep the project, whose
// sources locate the diagnostic.
fn checked(file: &str) -> Result<Checked, (Project, crate::ast::Error)> {
    let mut project = Project::new();
    let result = project.load(file).and_then(|_| {
        crate::lower::lower(&project.funcs, &project.records, &project.names, false, false, false)
    });
    match result {
        Ok(functions) => Ok((project, functions)),
        Err(error) => Err((project, error)),
    }
}

// The same report as vela check, with every independent error.
fn report(project: &Project, entry: &str, error: crate::ast::Error, json: bool) -> u8 {
    let options = crate::recover::Options { executable: false, trusted: false };
    crate::report::failure(project, entry, error, options, json);
    1
}

pub fn map(project: &Project, functions: &[crate::ir::Function], json: bool) {
    let graph = graph(project, functions);
    let modules = modules(project, json);
    let symbols = symbols(project, &graph, json, &|_| true);
    if json {
        println!(
            r#"{{"ok":true,"modules":[{}],"symbols":[{}]}}"#,
            modules.join(","),
            symbols.into_iter().map(|(_, item)| item).collect::<Vec<_>>().join(",")
        );
    }
}

// Names for the terminal. JSON keeps each one whole, for use in a request.
fn listed<'a>(names: impl IntoIterator<Item = &'a String>) -> String {
    names.into_iter().map(|name| text::clean(name, text::NAME)).collect::<Vec<_>>().join(", ")
}

fn modules(project: &Project, json: bool) -> Vec<String> {
    let mut modules = Vec::new();
    for m in &project.modules {
        if json {
            let imports = m
                .imports
                .iter()
                .map(|s| quote(s))
                .collect::<Vec<_>>()
                .join(",");
            modules.push(format!(
                r#"{{"name":{},"file":{},"imports":[{}]}}"#,
                quote(&m.name),
                quote(&m.path),
                imports
            ));
        } else {
            println!("{}  {}", text::clean(&m.name, text::NAME), text::clean(&m.path, text::PATH));
            if !m.imports.is_empty() {
                println!("  imports {}", listed(&m.imports));
            }
        }
    }
    modules
}

// Render the wanted declarations in source order. JSON items come back with
// their names, and text goes straight to standard output.
fn symbols(project: &Project, graph: &BTreeMap<String, Edges>, json: bool, wanted: &dyn Fn(&str) -> bool) -> Vec<(String, String)> {
    let mut lines = BTreeMap::<_, crate::position::Lines>::new();
    let mut symbols = Vec::new();
    let records = project
        .records
        .iter()
        .map(|r| (r.pos, &r.name, &r.fields, None));
    let externs: Names = project
        .funcs
        .iter()
        .filter(|f| f.external)
        .map(|f| f.name.clone())
        .collect();
    let functions = project
        .funcs
        .iter()
        .map(|f| (f.pos, &f.name, &f.params, Some(&f.ret)));
    let none = Vec::new();
    let named = names::declarations(project).map(|(pos, name)| (pos, name, &none, None));
    let mut declarations: Vec<_> = records.chain(functions).chain(named).filter(|d| wanted(d.1)).collect();
    declarations.sort_by_key(|d| d.0);
    for (pos, key, members, ret) in declarations {
        let (file, source, offset) = project.location(pos);
        // The entry file may have the same display path as an embedded
        // module. The module base identifies its source unambiguously.
        let (line, column) = lines.entry(pos - offset).or_default().at(source, offset);
        let name = project.display_name(key);
        let (kind, member_key) = if ret.is_some() { ("function", "parameters") } else { ("struct", "fields") };
        let named = names::describe(project, key);
        let (kind, signature) = match &named {
            Some(named) => (named.kind, named.signature.clone()),
            None => (kind, signature(project, &name, members, ret, externs.contains(key))),
        };
        let signature = text::clean(&signature, text::SIGNATURE);
        let edges = &graph[key];
        if !json {
            println!("{}:{line}:{column}  {signature}", text::clean(file, text::PATH));
            for (title, items) in [
                ("calls", &edges.calls),
                ("called by", &edges.callers),
                ("uses types", &edges.types),
                ("uses constants", &edges.constants),
                ("used by", &edges.used_by),
            ] {
                if !items.is_empty() {
                    println!("  {title} {}", listed(items));
                }
            }
            continue;
        }
        let params = members
            .iter()
            .map(|p| {
                let mode = if ret.is_some() {
                    format!(r#","mutable":{}"#, p.mutable)
                } else {
                    String::new()
                };
                format!(
                    r#"{{"name":{},"type":{}{mode}}}"#,
                    quote(&p.name),
                    quote(&ty_name(project, &p.ty))
                )
            })
            .collect::<Vec<_>>()
            .join(",");
        let result = ret
            .map(|ty| format!(r#","returns":{}"#, quote(&ty_name(project, ty))))
            .unwrap_or_default();
        let names = |items: &Names| {
            items
                .iter()
                .map(|s| quote(&project.display_name(s)))
                .collect::<Vec<_>>()
                .join(",")
        };
        let members = match named {
            Some(named) => named.members,
            None => format!(r#""{member_key}":[{params}]{result}"#),
        };
        let declaration = format!(
            r#""name":{},"kind":"{kind}","file":{},"line":{line},"column":{column},"signature":{},{members}"#,
            quote(&name),
            quote(file),
            quote(&signature)
        );
        let relations = format!(
            r#""calls":[{}],"callers":[{}],"builtins":[{}],"types":[{}],"constants":[{}],"used_by":[{}]"#,
            names(&edges.calls),
            names(&edges.callers),
            names(&edges.builtins),
            names(&edges.types),
            names(&edges.constants),
            names(&edges.used_by)
        );
        symbols.push((key.clone(), format!("{{{declaration},{relations}}}")));
    }
    symbols
}
