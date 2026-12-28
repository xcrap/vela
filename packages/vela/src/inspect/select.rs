// Parts of the index, for programs whose complete map is too large to use.
use super::text::{self, clean};
use super::{checked, graph, modules, report, symbols, Edges, Names};
use crate::project::Project;
use crate::quote;
use std::collections::{BTreeMap, VecDeque};

// With a byte limit, one declaration lists at most this many relations of
// each kind. The total stays visible.
const RELATIONS: usize = 400;

#[derive(Default)]
struct Options {
    module: Option<String>,
    symbol: Option<String>,
    limit: Option<usize>,
    offset: Option<usize>,
    json: bool,
}

pub fn selects(args: &[String]) -> bool {
    args.iter().any(|a| matches!(a.as_str(), "--module" | "--symbol" | "--limit" | "--offset"))
}

fn options(args: &[String]) -> Result<Options, String> {
    let mut o = Options::default();
    let mut rest = args.iter();
    while let Some(flag) = rest.next() {
        if flag == "--json" && !o.json { o.json = true; continue; }
        if !matches!(flag.as_str(), "--module" | "--symbol" | "--limit" | "--offset") {
            return Err("invalid options for 'map'. See --help".into());
        }
        let value = rest.next().ok_or_else(|| format!("{flag} needs a value"))?;
        let number = || value.parse().map_err(|_| format!("{flag} expects a number"));
        let repeated = match flag.as_str() {
            "--module" => o.module.replace(value.clone()).is_some(),
            "--symbol" => o.symbol.replace(value.clone()).is_some(),
            "--limit" => o.limit.replace(number()?).is_some(),
            _ => o.offset.replace(number()?).is_some(),
        };
        if repeated { return Err(format!("{flag} was given twice")); }
    }
    if o.symbol.is_some() && (o.module.is_some() || o.offset.is_some()) {
        return Err("--symbol selects one declaration, without --module or --offset".into());
    }
    if o.offset.is_some() && o.module.is_none() { return Err("--offset needs --module".into()); }
    if (o.limit.is_some() || o.offset.is_some()) && !o.json { return Err("--limit and --offset need --json".into()); }
    Ok(o)
}

pub fn command(args: &[String]) -> Result<u8, String> {
    let file = args.first().filter(|s| !s.starts_with("--")).ok_or("expected an input path")?;
    let o = options(&args[1..])?;
    let (project, functions) = match checked(file) {
        Ok(program) => program,
        Err((project, error)) => return Ok(report(&project, file, error, o.json)),
    };
    let mut graph = graph(&project, &functions);
    let owner: BTreeMap<String, usize> = graph.keys().map(|key| (key.clone(), owner(&project, key))).collect();
    if let Some(name) = &o.symbol {
        if !graph.contains_key(name) {
            return Ok(unknown("unknown_symbol", "symbol", name, graph.keys().map(String::as_str), o.json));
        }
        let mut impact = dependents(&graph, name);
        let total = impact.len();
        if o.limit.is_some() { impact.truncate(RELATIONS); }
        let trimmed = o.limit.and_then(|_| trim(graph.get_mut(name).unwrap()));
        let found = symbols(&project, &graph, o.json, &|key| key == name);
        if !o.json {
            if total > 0 { println!("  impact {}", super::listed(&impact)); }
            return Ok(0);
        }
        let quoted: Vec<_> = impact.iter().map(|s| quote(s)).collect();
        let more = if impact.len() < total { format!(r#","impact_total":{total}"#) } else { String::new() };
        println!(r#"{{"ok":true,"symbol":{},"impact":[{}]{more}}}"#, extend(&found[0].1, trimmed.as_ref()), quoted.join(","));
        return Ok(0);
    }
    if let Some(name) = &o.module {
        let Some(i) = project.modules.iter().position(|m| m.name == *name) else {
            let names = project.modules.iter().map(|m| m.name.as_str());
            return Ok(unknown("unknown_module", "module", name, names, o.json));
        };
        let mut trimmed = BTreeMap::new();
        if o.limit.is_some() {
            for (key, edges) in graph.iter_mut().filter(|(key, _)| owner[key.as_str()] == i) {
                if let Some(note) = trim(edges) { trimmed.insert(key.clone(), note); }
            }
        }
        // Items keep source order, which makes an offset stable.
        let items = symbols(&project, &graph, o.json, &|key| owner[key] == i);
        if !o.json { return Ok(0); }
        let start = o.offset.unwrap_or(0).min(items.len());
        let mut size = 0;
        let mut page = Vec::new();
        for (key, item) in &items[start..] {
            let item = extend(item, trimmed.get(key));
            size += item.len() + 1;
            // Always return one item, so that a caller can make progress.
            if o.limit.is_some_and(|limit| size > limit) && !page.is_empty() { break; }
            page.push(item);
        }
        let stop = start + page.len();
        let next = if stop < items.len() { format!(r#","next":{stop}"#) } else { String::new() };
        println!(
            r#"{{"ok":true,"modules":[{}],"symbols":[{}],"total":{}{next}}}"#,
            modules(&project, true)[i], page.join(","), items.len()
        );
        return Ok(0);
    }
    // Without a module, add whole modules while they fit: the entry, other
    // project files, then bundled ones that the entry imports. Stop at the
    // first that does not fit, so the result is a predictable prefix.
    let mut count = vec![0; project.modules.len()];
    for &i in owner.values() { count[i] += 1; }
    let direct = &project.modules[0].imports;
    let mut order: Vec<usize> = (0..count.len()).collect();
    order.sort_by_key(|&i| {
        let m = &project.modules[i];
        (i != 0, m.path.starts_with("@std/"), !direct.contains(&m.name), i)
    });
    let listed = modules(&project, true);
    let limit = o.limit.unwrap_or(usize::MAX);
    let mut size: usize = 0;
    let (mut files, mut items, mut omitted) = (Vec::new(), Vec::new(), Vec::new());
    for i in order {
        if omitted.is_empty() {
            let part = symbols(&project, &graph, true, &|key| owner[key] == i);
            let bytes = listed[i].len() + 1 + part.iter().map(|(_, item)| item.len() + 1).sum::<usize>();
            if size.saturating_add(bytes) <= limit {
                size += bytes;
                files.push(listed[i].clone());
                items.extend(part.into_iter().map(|(_, item)| item));
                continue;
            }
        }
        omitted.push(format!(r#"{{"module":{},"symbols":{}}}"#, quote(&project.modules[i].name), count[i]));
    }
    let omitted = if omitted.is_empty() { String::new() } else { format!(r#","omitted":[{}]"#, omitted.join(",")) };
    println!(r#"{{"ok":true,"modules":[{}],"symbols":[{}]{omitted}}}"#, files.join(","), items.join(","));
    Ok(0)
}

// The module that declares a name. Only the entry's names have no prefix.
fn owner(project: &Project, key: &str) -> usize {
    let module = key.rsplit_once('.').map(|(module, _)| module);
    module.and_then(|name| project.modules.iter().skip(1).position(|m| m.name == name)).map_or(0, |i| i + 1)
}

// Everything that could be affected by changing a declaration. The visited
// set also handles recursion and several paths to one caller.
fn dependents(graph: &BTreeMap<String, Edges>, name: &str) -> Vec<String> {
    let mut visited = Names::from([name.to_string()]);
    let mut todo = VecDeque::from([name]);
    while let Some(current) = todo.pop_front() {
        for user in graph[current].callers.union(&graph[current].used_by) {
            if visited.insert(user.clone()) { todo.push_back(user); }
        }
    }
    visited.remove(name);
    visited.into_iter().collect()
}

fn trim(edges: &mut Edges) -> Option<String> {
    let mut notes = Vec::new();
    for (title, names) in [
        ("calls", &mut edges.calls),
        ("callers", &mut edges.callers),
        ("builtins", &mut edges.builtins),
        ("types", &mut edges.types),
        ("constants", &mut edges.constants),
        ("used_by", &mut edges.used_by),
    ] {
        let total = names.len();
        if let Some(first) = names.iter().nth(RELATIONS).cloned() {
            names.split_off(&first);
            notes.push(format!(r#""{title}":{total}"#));
        }
    }
    (!notes.is_empty()).then(|| format!(r#""totals":{{{}}}"#, notes.join(",")))
}

fn extend(item: &str, note: Option<&String>) -> String {
    match note {
        Some(note) => format!("{},{note}}}", item.strip_suffix('}').unwrap()),
        None => item.into(),
    }
}

// Report a name that is not in the index, with the closest ones that are.
pub(super) fn unknown<'a>(code: &str, kind: &str, name: &str, known: impl Iterator<Item = &'a str>, json: bool) -> u8 {
    let last = |text: &'a str| text.rsplit('.').next().unwrap();
    let wanted = name.rsplit('.').next().unwrap();
    let mut close: Vec<_> = known
        .filter_map(|k| {
            // The right name with a missing or wrong module is the best guess.
            let near = if last(k) == wanted { 0 } else { distance(k, name).min(1 + distance(last(k), wanted)) };
            (near <= 1 + wanted.len() / 4).then_some((near, k.len(), k))
        })
        .collect();
    close.sort_unstable();
    close.truncate(3);
    let close: Vec<_> = close.into_iter().map(|(_, _, k)| k).collect();
    problem(code, &format!("no {kind} '{}' in this program", clean(name, text::NAME)), &close, json)
}

pub(super) fn problem(code: &str, message: &str, close: &[&str], json: bool) -> u8 {
    if json {
        let names = close.iter().map(|k| quote(k)).collect::<Vec<_>>().join(",");
        println!(r#"{{"ok":false,"code":"{code}","message":{},"suggestions":[{names}]}}"#, quote(message));
    } else {
        eprintln!("vela: {}", clean(message, text::PATH));
        if !close.is_empty() { eprintln!("  close names: {}", clean(&close.join(", "), text::PATH)); }
    }
    1
}

fn distance(a: &str, b: &str) -> usize {
    let b = b.as_bytes();
    let mut row: Vec<usize> = (0..=b.len()).collect();
    for (i, x) in a.bytes().enumerate() {
        let mut corner = std::mem::replace(&mut row[0], i + 1);
        for (j, y) in b.iter().enumerate() {
            let next = (corner + usize::from(x != *y)).min(row[j] + 1).min(row[j + 1] + 1);
            corner = std::mem::replace(&mut row[j + 1], next);
        }
    }
    row[b.len()]
}
