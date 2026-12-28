// Build an index from the same resolved declarations the compiler checked.
// The graph is syntactic, before inlining, constant folding or dead-code removal.
use crate::ast::{Expr, Param, Stmt, Ty, E, S};
use crate::project::Project;
use crate::quote;
use std::collections::{BTreeMap, BTreeSet};

type Names = BTreeSet<String>;

#[derive(Default)]
struct Edges {
    calls: Names,
    types: Names,
    builtins: Names,
    callers: Names,
    used_by: Names,
}

impl Edges {
    fn note_type(&mut self, ty: &Ty) {
        match ty {
            Ty::Struct(name) => {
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

    fn expr(&mut self, Expr(_, expr): &Expr) {
        match expr {
            E::Closure(closure) => self.block(&closure.body),
            E::Call(name, args) => {
                self.calls.insert(name.clone());
                if let Some(output) = crate::lower::builtin_type(name) {
                    self.note_type(&output);
                }
                for (_, e) in args {
                    self.expr(e);
                }
            }
            E::Array(items) => {
                for e in items {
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
            | E::Var(_)
            | E::Len(_)
            | E::Field(_, _) => {}
        }
    }

    fn block(&mut self, stmts: &[Stmt]) {
        for Stmt(_, stmt) in stmts {
            match stmt {
                S::Eval(e) | S::Assign(_, e) | S::SetField(_, _, e) | S::Return(Some(e)) => {
                    self.expr(e)
                }
                S::SetIndex(_, i, e) => {
                    self.expr(i);
                    self.expr(e);
                }
                S::ReturnMove(_) | S::Return(None) | S::Move(_, _) => {}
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
        .filter(|f| f.name.starts_with("vx_closure."))
        .map(|f| (&f.name, f))
        .collect();
    let mut lowered = functions.iter();
    for f in &project.funcs {
        let mut edges = Edges::default();
        for param in &f.params {
            edges.note_type(&param.ty);
        }
        edges.note_type(&f.ret);
        edges.block(&f.body);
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
                    if let Some(inner) = closures.get(name) {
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
        for ty in index[&name].types.clone() {
            if let Some(target) = index.get_mut(&ty) {
                target.used_by.insert(name.clone());
            }
        }
    }
    index
}

fn ty_name(project: &Project, ty: &Ty) -> String {
    match ty {
        Ty::Struct(name) => project.display_name(name),
        Ty::Checked(value) => format!("Result<{}>", ty_name(project, value)),
        _ => ty.to_string(),
    }
}

pub fn map(project: &Project, functions: &[crate::ir::Function], json: bool) {
    let graph = graph(project, functions);
    let mut lines = BTreeMap::new();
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
            println!("{}  {}", m.name, m.path);
            if !m.imports.is_empty() {
                println!("  imports {}", m.imports.join(", "));
            }
        }
    }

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
    let mut declarations: Vec<_> = records.chain(functions).collect();
    declarations.sort_by_key(|d| d.0);
    for (pos, key, members, ret) in declarations {
        let (file, source, offset) = project.location(pos);
        let starts: &Vec<usize> = lines.entry(file).or_insert_with(|| {
            std::iter::once(0)
                .chain(source.match_indices('\n').map(|(i, _)| i + 1))
                .collect()
        });
        let line = starts.partition_point(|&i| i <= offset);
        let column = source[starts[line - 1]..offset].chars().count() + 1;
        let name = project.display_name(key);
        let params = members
            .iter()
            .map(|p: &Param| {
                let mode = if p.mutable { "mut " } else { "" };
                format!("{mode}{}: {}", p.name, ty_name(project, &p.ty))
            })
            .collect::<Vec<_>>()
            .join(", ");
        let (kind, member_key, signature) = match ret {
            Some(ty) => {
                let prefix = if externs.contains(key) { "extern " } else { "" };
                let suffix = if *ty == Ty::Void {
                    String::new()
                } else {
                    format!(" -> {}", ty_name(project, ty))
                };
                (
                    "function",
                    "parameters",
                    format!("{prefix}fn {name}({params}){suffix}"),
                )
            }
            None => ("struct", "fields", format!("struct {name} {{ {params} }}")),
        };
        let edges = &graph[key];
        if !json {
            println!("{file}:{line}:{column}  {signature}");
            for (title, items) in [
                ("calls", &edges.calls),
                ("called by", &edges.callers),
                ("uses types", &edges.types),
                ("used by", &edges.used_by),
            ] {
                if !items.is_empty() {
                    let names = items
                        .iter()
                        .map(|s| project.display_name(s))
                        .collect::<Vec<_>>();
                    println!("  {title} {}", names.join(", "));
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
        let declaration = format!(
            r#""name":{},"kind":"{kind}","file":{},"line":{line},"column":{column},"signature":{},"{member_key}":[{params}]{result}"#,
            quote(&name),
            quote(file),
            quote(&signature)
        );
        let relations = format!(
            r#""calls":[{}],"callers":[{}],"builtins":[{}],"types":[{}],"used_by":[{}]"#,
            names(&edges.calls),
            names(&edges.callers),
            names(&edges.builtins),
            names(&edges.types),
            names(&edges.used_by)
        );
        symbols.push(format!("{{{declaration},{relations}}}"));
    }
    if json {
        println!(
            r#"{{"ok":true,"modules":[{}],"symbols":[{}]}}"#,
            modules.join(","),
            symbols.join(",")
        );
    }
}
