// Who calls into one file. An index starts at its entry and never includes
// the programs above it, so this reads the files that import the one in
// question. A file that cannot be read or checked is reported, never skipped.
use super::brief::{same_file, shown, Caller, View};
use super::checked;
use std::collections::{BTreeMap, HashSet};
use std::path::{Path, PathBuf};

// Programs to check for one brief.
const PROGRAMS: usize = 32;

#[derive(Default)]
pub struct Above {
    // Keyed by the declaration's own name, without a module prefix.
    pub callers: BTreeMap<String, Vec<Caller>>,
    pub unchecked: Vec<Unchecked>,
    pub unread: usize,
}

// An importer that does not check, with the place of the first error.
pub struct Unchecked {
    pub importer: String,
    pub file: String,
    pub line: usize,
    pub code: &'static str,
}

struct Source {
    name: String,
    path: PathBuf,
    package: bool,
    // Unknown when the file cannot be read.
    imports: Option<Vec<String>>,
}

impl Source {
    fn may_import(&self, name: &str) -> bool {
        self.imports.as_ref().is_none_or(|names| names.iter().any(|n| n == name))
    }
}

pub fn read(file: &Path, names: &[&str]) -> Above {
    let mut above = Above::default();
    let mut loaded = HashSet::new();
    let mut left = PROGRAMS;
    for (importer, entries) in find(file) {
        // A package is usually part of a program that was already checked.
        if loaded.contains(&importer) { continue; }
        let mut failure = None;
        for entry in entries {
            if left == 0 { break; }
            left -= 1;
            match checked(&entry.display().to_string()) {
                Ok((project, functions)) => {
                    loaded.extend(project.sources().map(|(path, ..)| path));
                    let Some(i) = project.modules.iter().position(|m| same_file(&m.path, file)) else { continue };
                    let view = View::new(&project, &functions);
                    for name in names {
                        // The file's own calls are in its own index.
                        let found = view.callers(&format!("{}{name}", view.prefix(i)), Some(i));
                        if !found.is_empty() { above.callers.entry(name.to_string()).or_default().extend(found); }
                    }
                    if loaded.contains(&importer) { break; }
                }
                Err((project, error)) => {
                    let (at, source, offset) = project.location(error.pos);
                    let line = crate::position::diagnostic(source, offset).0;
                    failure.get_or_insert((shown(at), line, error.code));
                }
            }
        }
        if loaded.contains(&importer) { continue; }
        match failure {
            Some((file, line, code)) => {
                let importer = shown(&importer.display().to_string());
                above.unchecked.push(Unchecked { importer, file, line, code });
            }
            None => above.unread += 1,
        }
    }
    for list in above.callers.values_mut() {
        list.sort();
        list.dedup();
    }
    above
}

// Every file that names this one in an import, with the programs to check for
// its calls. A package finds its own imports only from a program that uses it.
fn find(file: &Path) -> Vec<(PathBuf, Vec<PathBuf>)> {
    let (Some(name), Some(dir)) = (file.file_stem().and_then(|s| s.to_str()), file.parent()) else { return Vec::new() };
    let mut roots = vec![dir];
    // Look above the file only inside the working directory, which is the
    // configured root for an agent.
    let inside = |d: &&Path| std::env::current_dir().and_then(std::fs::canonicalize).is_ok_and(|here| d.starts_with(here));
    if let Some(packages) = dir.parent().filter(|p| dir.ends_with(name) && p.ends_with("packages")) {
        roots.extend(packages.parent().filter(inside));
    }
    let mut found = Vec::new();
    for root in roots {
        let all = sources(root);
        for source in all.iter().filter(|s| s.path != file && s.may_import(name)) {
            let mut entries = programs(&all, source);
            if entries.is_empty() { entries.push(source.path.clone()); }
            found.push((source.package, source.path.clone(), entries));
        }
    }
    // Checking the plain files first covers most packages.
    found.sort();
    found.into_iter().map(|(_, path, entries)| (path, entries)).collect()
}

// The files beside packages/ that reach a source, directly or through others.
fn programs(all: &[Source], source: &Source) -> Vec<PathBuf> {
    if !source.package { return vec![source.path.clone()]; }
    let mut seen = HashSet::from([source.name.as_str()]);
    let mut todo = vec![source.name.as_str()];
    let mut entries = Vec::new();
    while let Some(name) = todo.pop() {
        for user in all.iter().filter(|s| s.may_import(name)) {
            if !seen.insert(&user.name) { continue; }
            if !user.package { entries.push(user.path.clone()); }
            todo.push(&user.name);
        }
    }
    entries.sort();
    entries
}

// The modules an import can name from one directory. As in the compiler, a
// file beside packages/ hides a package with the same name.
fn sources(root: &Path) -> Vec<Source> {
    let list = |dir: PathBuf| std::fs::read_dir(dir).into_iter().flatten().flatten();
    let mut all: Vec<Source> = Vec::new();
    // DirEntry::file_type does not follow links out of the project.
    for entry in list(root.into()).filter(|e| e.file_type().is_ok_and(|t| t.is_file())) {
        let path = entry.path();
        if path.extension().is_some_and(|e| e == "vel") { all.push(source(path, false)); }
    }
    for entry in list(root.join("packages")).filter(|e| e.file_type().is_ok_and(|t| t.is_dir())) {
        let name = entry.file_name().to_string_lossy().into_owned();
        let path = entry.path().join(format!("{name}.vel"));
        let plain = std::fs::symlink_metadata(&path).is_ok_and(|m| m.is_file());
        if plain && std::fs::symlink_metadata(root.join(format!("{name}.vel"))).is_err() { all.push(source(path, true)); }
    }
    all
}

fn source(path: PathBuf, package: bool) -> Source {
    let name = path.file_stem().unwrap_or_default().to_string_lossy().into_owned();
    let imports = std::fs::read(&path).ok().map(|bytes| imports(&String::from_utf8_lossy(&bytes)));
    Source { name, path, package, imports }
}

// Accept more than the parser does. A file with a mistake above or in its
// imports then counts as an importer that does not check.
fn imports(source: &str) -> Vec<String> {
    let mut names = Vec::new();
    let mut open = false;
    for line in source.lines() {
        let code = line.split("//").next().unwrap();
        let mut words = code.split(|c: char| !c.is_alphanumeric() && c != '_').filter(|w| !w.is_empty());
        while open || words.next() == Some("import") {
            let name = words.next();
            names.extend(name.map(String::from));
            open = name.is_none();
            if open { break; }
        }
    }
    names
}

#[cfg(test)]
mod tests {
    use super::imports;

    #[test]
    fn import_lines() {
        for (source, want) in [
            ("import a\nimport b // import c\n// import d\nfn main() {}\n", vec!["a", "b"]),
            ("\u{feff}import a\r\nimport b;\r\n", vec!["a", "b"]),
            ("import a import b\nimport\nc\n", vec!["a", "b", "c"]),
            ("fn main() { print(\"import a\") }\n    print(\"x\") import b\n", vec![]),
            ("let x = 1\n  import late\n", vec!["late"]),
        ] {
            assert_eq!(imports(source), want, "{source:?}");
        }
    }
}
