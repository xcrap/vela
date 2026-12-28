// The context needed to edit one file: its declarations and their callers, and
// what its direct imports offer. Everything left out is counted and named.
use super::select::{problem, unknown};
use super::text::{self, clean};
use super::{checked, graph, importers, names, public, report, signature, Edges, Names};
use crate::ast::{Param, Pos, Ty};
use crate::project::Project;
use crate::quote;
use std::collections::BTreeMap;
use std::path::Path;

// A module's unused signatures appear in full up to this many bytes. Above it
// only their names do.
const SHORT: usize = 1200;
const NAMES: usize = 400;
const DECLARATIONS: usize = 400;
const CALLERS: usize = 24;

struct Decl<'a> {
    pos: Pos,
    members: &'a [Param],
    ret: Option<&'a Ty>,
    external: bool,
    module: usize,
}

pub struct View<'a> {
    project: &'a Project,
    graph: BTreeMap<String, Edges>,
    decls: BTreeMap<&'a str, Decl<'a>>,
}

#[derive(Clone, PartialEq, Eq, PartialOrd, Ord)]
pub struct Caller {
    file: String,
    line: usize,
    name: String,
}

// One rendered declaration. The line is absent for compiler operations.
struct Item {
    key: String,
    signature: String,
    line: Option<usize>,
    comment: Option<String>,
    callers: Vec<Caller>,
    more_callers: usize,
}

#[derive(Default)]
struct Section {
    title: &'static str,
    module: String,
    file: String,
    items: Vec<Item>,
    // Public names whose signatures were left out, and all other counts.
    names: public::Groups,
    more: usize,
    internal: Names,
}

impl<'a> View<'a> {
    pub fn new(project: &'a Project, functions: &[crate::ir::Function]) -> Self {
        let module = |pos| project.modules.partition_point(|m| m.start <= pos) - 1;
        let mut decls = BTreeMap::new();
        for r in &project.records {
            decls.insert(r.name.as_str(), Decl { pos: r.pos, members: &r.fields, ret: None, external: false, module: module(r.pos) });
        }
        for f in &project.funcs {
            decls.insert(f.name.as_str(), Decl { pos: f.pos, members: &f.params, ret: Some(&f.ret), external: f.external, module: module(f.pos) });
        }
        for (pos, name) in names::declarations(project) {
            decls.insert(name.as_str(), Decl { pos, members: &[], ret: None, external: false, module: module(pos) });
        }
        Self { project, graph: graph(project, functions), decls }
    }

    pub fn prefix(&self, module: usize) -> String {
        if module == 0 { String::new() } else { format!("{}.", self.project.modules[module].name) }
    }

    fn line(&self, pos: Pos) -> usize {
        let (_, source, offset) = self.project.location(pos);
        crate::position::diagnostic(source, offset).0
    }

    // Declarations of one module in source order.
    fn members(&self, module: usize) -> Vec<&'a str> {
        let mut names: Vec<_> = self.decls.iter().filter(|(_, d)| d.module == module).map(|(k, d)| (d.pos, *k)).collect();
        names.sort_unstable();
        names.into_iter().map(|(_, k)| k).collect()
    }

    // The declaration as code in the home module would name it.
    fn item(&self, key: &str, home: usize) -> Item {
        let d = &self.decls[key];
        let (_, source, offset) = self.project.location(d.pos);
        let mut name = key.to_string();
        if d.module == 0 && home != 0 { name.insert_str(0, &format!("{}.", self.project.modules[0].name)); }
        let text = match names::describe(self.project, key) {
            Some(named) => named.signature.replacen(key, &name, 1),
            None => signature(self.project, &name, d.members, d.ret, d.external),
        };
        Item {
            key: key.into(),
            signature: clean(&unqualified(&text, &self.prefix(home)), text::SIGNATURE),
            line: Some(self.line(d.pos)),
            comment: public::comment(source, offset),
            callers: Vec::new(),
            more_callers: 0,
        }
    }

    // Callers and type users of a declaration, each at its own location. Those
    // in one module can be left out.
    pub fn callers(&self, key: &str, except: Option<usize>) -> Vec<Caller> {
        let Some(edges) = self.graph.get(key) else { return Vec::new() };
        let mut users: Vec<_> = edges.callers.union(&edges.used_by)
            .filter_map(|name| Some((name, self.decls.get(name.as_str())?)))
            .filter(|(_, d)| Some(d.module) != except)
            .map(|(name, d)| Caller {
                file: shown(&self.project.modules[d.module].path),
                line: self.line(d.pos),
                name: clean(name.strip_prefix(&self.prefix(d.module)).unwrap_or(name), text::NAME),
            })
            .collect();
        users.sort();
        users
    }

    // Records and enums that a signature names.
    fn types(&self, key: &str) -> Names {
        let mut edges = Edges::default();
        match self.decls.get(key) {
            Some(Decl { ret: None, .. }) => return self.graph[key].types.clone(),
            Some(d) => {
                for p in d.members { edges.note_type(&p.ty); }
                edges.note_type(d.ret.unwrap());
            }
            None => if let Some(output) = crate::lower::builtin_type(key) { edges.note_type(&output) },
        }
        edges.types
    }

    // The names and every type they lead to. Using a value takes the fields
    // of its record, and a field can be an enum with cases of its own.
    fn reach(&self, names: impl IntoIterator<Item = String>) -> Names {
        let mut found: Names = names.into_iter().collect();
        let mut todo: Vec<String> = found.iter().cloned().collect();
        while let Some(name) = todo.pop() {
            for ty in self.types(&name) {
                if found.insert(ty.clone()) { todo.push(ty); }
            }
        }
        found
    }

    // Types that the listed signatures lead to and no section shows. One that
    // its module counts as internal is no longer left out.
    fn far(&self, sections: &mut Vec<Section>, home: usize) {
        let shown: Names = sections.iter().flat_map(|s| &s.items).map(|item| item.key.clone()).collect();
        let missing = self.reach(shown.iter().cloned()).into_iter().filter(|name| !shown.contains(name));
        let mut far = Section { title: "types", ..Section::default() };
        for name in missing {
            if self.decls.get(name.as_str()).is_none_or(|d| d.module == home) { continue; }
            for s in sections.iter_mut() { s.internal.remove(&name); }
            // The section's name says nothing about the file of each line.
            far.items.push(Item { line: None, ..self.item(&name, home) });
        }
        if !far.items.is_empty() { sections.push(far); }
    }

    fn uses(&self, key: &str) -> Names {
        let e = &self.graph[key];
        e.calls.iter().chain(&e.types).chain(&e.constants).chain(&e.builtins).filter(|n| *n != key).cloned().collect()
    }
}

// Drop a module's own prefix from every name in a signature.
fn unqualified(text: &str, prefix: &str) -> String {
    if prefix.is_empty() { return text.into(); }
    let mut parts = text.split(prefix);
    let mut out = parts.next().unwrap().to_string();
    for part in parts {
        if out.ends_with(|c: char| c.is_alphanumeric() || matches!(c, '_' | '.')) { out += prefix; }
        out += part;
    }
    out
}

fn native(n: public::Native) -> Item {
    Item {
        key: n.name.into(),
        signature: format!("fn {}", n.signature),
        line: None,
        comment: n.comment.map(String::from),
        callers: Vec::new(),
        more_callers: 0,
    }
}

// Paths relative to the working directory are shorter and can be reused in
// the next command. Embedded modules keep their virtual names.
pub fn shown(path: &str) -> String {
    let relative = || {
        if path.starts_with("@std/") { return None; }
        let here = std::env::current_dir().and_then(std::fs::canonicalize).ok()?;
        let full = std::fs::canonicalize(path).ok()?;
        Some(full.strip_prefix(here).ok()?.display().to_string())
    };
    relative().unwrap_or_else(|| path.into())
}

// A path as one shell word, for the commands that a brief suggests.
fn argument(path: &str) -> String {
    let plain = |c: char| c.is_alphanumeric() || matches!(c, '/' | '.' | '_' | '-' | '@');
    if path.chars().all(plain) { path.into() } else { format!("'{}'", path.replace('\'', "'\\''")) }
}

pub fn same_file(module: &str, file: &Path) -> bool {
    !module.starts_with("@std/") && std::fs::canonicalize(module).is_ok_and(|p| p == file)
}

struct Options {
    file: String,
    entry: Option<String>,
    module: Option<String>,
    symbol: Option<String>,
    json: bool,
}

fn options(args: &[String]) -> Result<Options, String> {
    let file = args.first().filter(|s| !s.starts_with("--")).ok_or("expected an input path")?;
    let mut o = Options { file: file.clone(), entry: None, module: None, symbol: None, json: false };
    let mut rest = args[1..].iter();
    while let Some(flag) = rest.next() {
        let slot = match flag.as_str() {
            "--json" if !o.json => { o.json = true; continue; }
            "--entry" => &mut o.entry,
            "--module" => &mut o.module,
            "--symbol" => &mut o.symbol,
            _ => return Err("invalid options for 'brief'. See --help".into()),
        };
        let value = rest.next().ok_or_else(|| format!("{flag} needs a value"))?;
        if slot.replace(value.clone()).is_some() { return Err(format!("{flag} was given twice")); }
    }
    if o.module.is_some() && o.symbol.is_some() {
        return Err("use either --module or --symbol".into());
    }
    Ok(o)
}

pub fn command(args: &[String]) -> Result<u8, String> {
    let o = options(args)?;
    let root = o.entry.as_ref().unwrap_or(&o.file);
    let (project, functions) = match checked(root) {
        Ok(program) => program,
        Err((project, error)) => return Ok(report(&project, root, error, o.json)),
    };
    let file = std::fs::canonicalize(&o.file).map_err(|e| format!("{}: {e}", o.file))?;
    let Some(home) = project.modules.iter().position(|m| same_file(&m.path, &file)) else {
        return Ok(problem("not_imported", &format!("{root} does not import {}", o.file), &[], o.json));
    };
    let view = View::new(&project, &functions);
    if let Some(name) = &o.symbol { return Ok(symbol(&view, home, name, &o)); }
    if let Some(name) = &o.module { return Ok(module(&view, home, name, &o)); }
    overview(&view, home, &o).print(o.json);
    Ok(0)
}

struct Brief {
    file: String,
    sections: Vec<Section>,
    // Importers whose calls are unknown.
    unchecked: Vec<importers::Unchecked>,
    unread: usize,
    hints: Vec<String>,
}

impl Brief {
    fn new(file: &str) -> Self {
        Self { file: shown(file), sections: Vec::new(), unchecked: Vec::new(), unread: 0, hints: Vec::new() }
    }

    fn print(&self, json: bool) {
        if json { println!("{}", self.json()) } else { print!("{}", self.text()) }
    }

    // Everything that uses the declarations of one module. The index starts
    // at the inspected file, so programs above it are read separately unless
    // the caller chose one with --entry. Nobody edits a bundled module, so
    // only this program's uses of it matter.
    fn callers(&mut self, view: &View, module: usize, keys: &[&str], o: &Options) -> BTreeMap<String, Vec<Caller>> {
        let own = view.prefix(module).len();
        let mut all: BTreeMap<_, _> = keys.iter().map(|k| (k.to_string(), view.callers(k, None))).collect();
        let path = &view.project.modules[module].path;
        let file = std::fs::canonicalize(path).ok().filter(|_| o.entry.is_none() && !path.starts_with("@std/"));
        if let Some(file) = file {
            let names: Vec<_> = keys.iter().map(|k| &k[own..]).collect();
            let above = importers::read(&file, &names);
            for key in keys {
                all.get_mut(*key).unwrap().extend(above.callers.get(&key[own..]).into_iter().flatten().cloned());
            }
            (self.unchecked, self.unread) = (above.unchecked, above.unread);
        }
        for list in all.values_mut() {
            list.sort();
            list.dedup();
        }
        all
    }
}

impl Item {
    fn used_by(mut self, mut callers: Vec<Caller>, limit: usize) -> Self {
        self.more_callers = callers.len().saturating_sub(limit);
        callers.truncate(limit);
        self.callers = callers;
        self
    }
}

fn overview(view: &View, home: usize, o: &Options) -> Brief {
    let project = view.project;
    let mut brief = Brief::new(&project.modules[home].path);
    let members = view.members(home);
    let mut callers = brief.callers(view, home, &members, o);
    let mut own = Section { title: "declarations", file: brief.file.clone(), ..Section::default() };
    let mut used = Names::new();
    for key in &members {
        used.extend(view.uses(key));
        if own.items.len() == DECLARATIONS { own.more += 1; continue; }
        own.items.push(view.item(key, home).used_by(callers.remove(*key).unwrap(), CALLERS));
    }
    brief.sections.push(own);
    let used = view.reach(used);
    for i in project.modules[home].imports.iter().filter_map(|name| find(project, home, name)) {
        let (here, offered) = offer(view, home, i, &used, false);
        if !here.items.is_empty() { brief.sections.push(here); }
        brief.sections.push(offered);
    }
    // Types can come from a module that this file does not import.
    view.far(&mut brief.sections, home);
    brief.sections.retain(|s| s.title != "available" || !s.items.is_empty() || !s.names.is_empty() || !s.internal.is_empty());
    let file = argument(&o.file);
    let entry = o.entry.as_ref().map(|e| format!(" --entry {}", argument(e))).unwrap_or_default();
    if let Some(s) = brief.sections.iter().find(|s| !s.names.is_empty()) {
        brief.hints.push(format!("vela brief {file}{entry} --module {}  (signatures of its public names)", s.module));
    }
    if brief.sections.iter().any(|s| !s.names.is_empty() || !s.internal.is_empty()) {
        brief.hints.push(format!("vela brief {file}{entry} --symbol NAME  (one declaration, what it uses and who calls it)"));
    }
    brief
}

// The bundled HTTP package resolves its own imports below its name.
fn find(project: &Project, from: usize, name: &str) -> Option<usize> {
    let nested = format!("http.{name}");
    let inside = project.modules[from].path.starts_with("@std/http");
    project.modules.iter().position(|m| m.name == name || (inside && m.name == nested))
}

// Split a module's public declarations into those in the used set and the
// rest. A module that lists its public names keeps everything else internal,
// except for records that its public signatures mention.
fn offer(view: &View, home: usize, i: usize, used: &Names, full: bool) -> (Section, Section) {
    let module = &view.project.modules[i];
    // A module can itself be the entry, where its own names are unqualified.
    let own = view.prefix(i);
    let section = |title| Section { title, module: module.name.clone(), file: shown(&module.path), ..Section::default() };
    let (mut here, mut rest) = (section("used"), section("available"));
    let groups = public::groups(&module.source);
    let mut label: BTreeMap<&str, usize> = BTreeMap::new();
    for (n, (_, names)) in groups.iter().enumerate() {
        for name in names { label.entry(name.as_str()).or_insert(n); }
    }
    let members = view.members(i);
    let implied = view.reach(members.iter().filter(|k| label.contains_key(&k[own.len()..])).map(|k| k.to_string()));
    let mut others: Vec<(usize, String, Item)> = Vec::new();
    for key in members {
        let name = &key[own.len()..];
        let group = label.get(name).copied();
        let item = || view.item(key, home);
        if used.contains(key) {
            here.items.push(item());
        } else if groups.is_empty() || group.is_some() || implied.contains(key) {
            others.push((group.unwrap_or(groups.len()), name.into(), item()));
        } else {
            rest.internal.insert(key.into());
        }
    }
    for n in public::natives(&module.name) {
        let name = n.name[module.name.len() + 1..].to_string();
        if used.contains(n.name) { here.items.push(native(n)) } else { others.push((groups.len(), name, native(n))) }
    }
    others.sort_by_key(|(group, ..)| *group);
    let size: usize = others.iter().map(|(_, _, item)| item.signature.len() + 1).sum();
    for (group, name, item) in others {
        if full || size <= SHORT {
            if rest.items.len() < DECLARATIONS { rest.items.push(item) } else { rest.more += 1 }
            continue;
        }
        if rest.names.iter().map(|(_, n)| n.len()).sum::<usize>() == NAMES { rest.more += 1; continue; }
        let title = groups.get(group).map_or("", |(title, _)| title);
        let title = if title.is_empty() { "names".into() } else { clean(title, text::NAME) };
        let name = clean(&name, text::NAME);
        match rest.names.iter_mut().find(|(known, _)| *known == title) {
            Some((_, names)) => names.push(name),
            None => rest.names.push((title, vec![name])),
        }
    }
    (here, rest)
}

fn module(view: &View, home: usize, name: &str, o: &Options) -> u8 {
    let Some(i) = view.project.modules.iter().position(|m| m.name == name) else {
        let names = view.project.modules.iter().map(|m| m.name.as_str());
        return unknown("unknown_module", "module", name, names, o.json);
    };
    let (_, all) = offer(view, home, i, &Names::new(), true);
    let mut brief = Brief::new(&o.file);
    brief.sections.push(all);
    view.far(&mut brief.sections, home);
    if brief.sections.iter().any(|s| !s.internal.is_empty()) {
        brief.hints.push(format!("vela map {} --module {name}  (every declaration, including internal ones)", argument(o.entry.as_ref().unwrap_or(&o.file))));
    }
    brief.print(o.json);
    0
}

fn symbol(view: &View, home: usize, name: &str, o: &Options) -> u8 {
    let own = format!("{}{name}", view.prefix(home));
    let section = |title| Section { title, ..Section::default() };
    let mut target = section("symbol");
    let mut uses = section("uses");
    let mut brief = Brief::new(&o.file);
    let key = [own.as_str(), name].into_iter().find(|k| view.decls.contains_key(k));
    if let Some(key) = key {
        let i = view.decls[key].module;
        target.file = shown(&view.project.modules[i].path);
        let callers = brief.callers(view, i, &[key], o).remove(key).unwrap();
        target.items.push(view.item(key, home).used_by(callers, DECLARATIONS));
        let mut names = view.reach(view.uses(key));
        names.remove(key);
        for n in names {
            if view.decls.contains_key(n.as_str()) {
                uses.items.push(view.item(&n, home));
            } else if let Some(n) = operation(&n) {
                uses.items.push(native(n));
            }
        }
    } else if let Some(n) = operation(name) {
        target.items.push(native(n));
    } else {
        let prefix = view.prefix(home);
        let known = view.decls.keys().map(|k| k.strip_prefix(prefix.as_str()).unwrap_or(k));
        return unknown("unknown_symbol", "symbol", name, known, o.json);
    }
    brief.sections.push(target);
    if !uses.items.is_empty() { brief.sections.push(uses); }
    brief.print(o.json);
    0
}

fn operation(name: &str) -> Option<public::Native> {
    public::natives(name.split_once('.')?.0).find(|n| n.name == name)
}

impl Brief {
    // Paths keep any odd characters in JSON, where quoting makes them safe.
    fn text(&self) -> String {
        let path = |file: &str| clean(file, text::PATH);
        let mut out = String::new();
        for s in &self.sections {
            if !out.is_empty() { out.push('\n'); }
            let title = match s.title {
                "used" => format!("{} ({}), used by this file", clean(&s.module, text::NAME), path(&s.file)),
                "available" => format!("{} ({}), also available", clean(&s.module, text::NAME), path(&s.file)),
                "types" => "types reached through signatures".into(),
                "uses" => "uses".into(),
                _ => path(&s.file),
            };
            out += &format!("# {title}\n");
            for item in &s.items {
                out += &item.signature;
                let line = item.line.filter(|_| !s.file.starts_with("@std/") && !s.file.is_empty());
                let line = line.map(|n| format!("line {n}"));
                let notes: Vec<_> = line.into_iter().chain(item.comment.clone()).collect();
                if !notes.is_empty() { out += &format!("  // {}", notes.join(". ")); }
                out.push('\n');
                if !item.callers.is_empty() {
                    let names: Vec<_> = item.callers.iter().map(|c| {
                        if c.file == s.file { c.name.clone() } else { format!("{} ({}:{})", c.name, path(&c.file), c.line) }
                    }).collect();
                    let more = if item.more_callers > 0 { format!(" and {} more", item.more_callers) } else { String::new() };
                    out += &format!("  used by {}{more}\n", names.join(", "));
                }
            }
            for (label, names) in &s.names {
                out += &format!("{label}: {}\n", names.join(", "));
            }
            if s.more > 0 { out += &format!("{} more declarations left out\n", s.more); }
            if !s.internal.is_empty() { out += &format!("{} internal declarations left out\n", s.internal.len()); }
        }
        for u in &self.unchecked {
            let place = format!("{}:{}", path(&u.file), u.line);
            let (name, cause) = if u.importer == u.file { (place, String::new()) } else { (path(&u.importer), format!(" at {place}")) };
            out += &format!("\n{name} does not check [{}]{cause}, so its calls are missing\n", u.code);
        }
        if self.unread > 0 { out += &format!("\n{} more importers were not read. Choose one with --entry\n", self.unread); }
        if !self.hints.is_empty() {
            out += "\n# more\n";
            for hint in &self.hints { out += &format!("{}\n", clean(hint, usize::MAX)); }
        }
        out
    }

    fn json(&self) -> String {
        let sections: Vec<_> = self.sections.iter().map(Section::json).collect();
        let mut out = format!(r#"{{"ok":true,"file":{},"sections":[{}]"#, quote(&self.file), sections.join(","));
        if !self.unchecked.is_empty() {
            let items: Vec<_> = self.unchecked.iter()
                .map(|u| {
                    let importer = if u.importer == u.file { String::new() } else { format!(r#""importer":{},"#, quote(&u.importer)) };
                    format!(r#"{{{importer}"file":{},"line":{},"code":{}}}"#, quote(&u.file), u.line, quote(u.code))
                })
                .collect();
            out += &format!(r#","unchecked":[{}]"#, items.join(","));
        }
        if self.unread > 0 { out += &format!(r#","unread_importers":{}"#, self.unread); }
        if !self.hints.is_empty() { out += &format!(r#","more":[{}]"#, strings(&self.hints)); }
        out.push('}');
        out
    }
}

fn strings(items: &[String]) -> String {
    items.iter().map(|s| quote(s)).collect::<Vec<_>>().join(",")
}

impl Section {
    fn json(&self) -> String {
        let mut out = format!(r#"{{"kind":"{}""#, self.title);
        if !self.module.is_empty() { out += &format!(r#","module":{}"#, quote(&self.module)); }
        if !self.file.is_empty() { out += &format!(r#","file":{}"#, quote(&self.file)); }
        if !self.items.is_empty() {
            let items: Vec<_> = self.items.iter().map(|item| item.json(&self.file)).collect();
            out += &format!(r#","declarations":[{}]"#, items.join(","));
        }
        if !self.names.is_empty() {
            let names: Vec<_> = self.names.iter()
                .map(|(label, names)| format!("{}:{}", quote(label), quote(&names.join(" "))))
                .collect();
            out += &format!(r#","names":{{{}}}"#, names.join(","));
        }
        if self.more > 0 { out += &format!(r#","left_out":{}"#, self.more); }
        if !self.internal.is_empty() { out += &format!(r#","internal":{}"#, self.internal.len()); }
        out.push('}');
        out
    }
}

impl Item {
    fn json(&self, file: &str) -> String {
        let mut out = format!(r#"{{"signature":{}"#, quote(&self.signature));
        if let Some(line) = self.line.filter(|_| !file.is_empty() && !file.starts_with("@std/")) {
            out += &format!(r#","line":{line}"#);
        }
        if let Some(text) = &self.comment { out += &format!(r#","comment":{}"#, quote(text)); }
        if !self.callers.is_empty() {
            let callers: Vec<_> = self.callers.iter()
                .map(|c| format!(r#"{{"name":{},"file":{},"line":{}}}"#, quote(&c.name), quote(&c.file), c.line))
                .collect();
            out += &format!(r#","used_by":[{}]"#, callers.join(","));
        }
        if self.more_callers > 0 { out += &format!(r#","more_users":{}"#, self.more_callers); }
        out.push('}');
        out
    }
}
