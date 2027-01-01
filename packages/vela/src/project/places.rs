// Source files and offsets within them, for error recovery.
use super::*;

pub fn bundled(name: &str) -> bool {
    matches!(name, "fs" | "flate" | "regex" | "batch" | "net" | "http" | "sqlite" | "json" | "ui" | "builder" | "modelcheck" | "taskgroup" | "scan" | "hex" | "linuxsys")
}

impl Project {
    // Every file outside the compiler: its path, displayed name and text.
    pub fn sources(&self) -> impl Iterator<Item = (PathBuf, &str, &str)> {
        self.modules
            .iter()
            .filter_map(|m| Some((m.file.clone()?, m.path.as_str(), &*m.source)))
    }

    // Its first offset in the import graph and its length.
    pub fn spans(&self) -> impl Iterator<Item = (&Path, Pos, usize)> {
        self.modules
            .iter()
            .filter_map(|m| Some((m.file.as_deref()?, m.start, m.source.len())))
    }

    pub fn place(&self, pos: Pos) -> Option<(&Path, Pos)> {
        let i = self.modules.partition_point(|m| m.start <= pos);
        let module = &self.modules[i.checked_sub(1)?];
        Some((module.file.as_deref()?, (pos - module.start).min(module.source.len())))
    }

    // Names that an import could mean: siblings, packages and built-ins.
    pub fn importable(&self) -> Vec<String> {
        let mut names: Vec<String> = ["fs", "flate", "regex", "batch", "net", "http", "sqlite", "json", "ui", "builder", "modelcheck", "taskgroup", "scan", "hex"].map(String::from).into();
        let Some(root) = self.modules.first().and_then(|m| m.file.as_deref()?.parent()) else { return names };
        let entry = self.modules[0].file.as_deref();
        for item in std::fs::read_dir(root).into_iter().flatten().flatten() {
            let path = item.path();
            if path.extension().is_some_and(|s| s == "vel") && Some(path.as_path()) != entry {
                names.extend(path.file_stem().and_then(|s| s.to_str()).map(String::from));
            }
        }
        for item in std::fs::read_dir(root.join("packages")).into_iter().flatten().flatten() {
            names.extend(item.file_name().to_str().filter(|n| self.can_import(n)).map(String::from));
        }
        names
    }

    // Whether import name would find a module for this project.
    pub fn can_import(&self, name: &str) -> bool {
        let root = self.modules.first().and_then(|m| m.file.as_deref()?.parent());
        bundled(name) && name != "linuxsys"
            || root.is_some_and(|root| {
                root.join(format!("{name}.vel")).is_file()
                    || root.join("packages").join(name).join(format!("{name}.vel")).is_file()
            })
    }
}
