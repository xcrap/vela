// Imports resolve to a sibling file or a project-local package entry.
// Keep source text so every diagnostic can be mapped to its original file.
use crate::ast::*;
use crate::parse;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug)]
pub struct Module {
    pub name: String,
    pub path: String,
    pub imports: Vec<String>,
    source: String,
    start: Pos,
}

#[derive(Default)]
pub struct Project {
    pub funcs: Vec<Func>,
    pub records: Vec<Record>,
    pub modules: Vec<Module>,
    entry: String,
}

impl Project {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn load(&mut self, file: &str) -> Res<()> {
        *self = Self {
            entry: file.into(),
            ..Self::default()
        };
        let path = Path::new(file);
        let canonical = fs::canonicalize(path).map_err(|e| Error {
            pos: 0,
            code: "io",
            message: format!("{file}: {e}"),
        })?;
        let root = canonical.parent().unwrap_or(&canonical).to_path_buf();
        let name = path.file_stem().and_then(|s| s.to_str()).unwrap_or("entry");
        let mut loader = Loader {
            root,
            seen: HashMap::new(),
            chain: Vec::new(),
            units: Vec::new(),
        };
        loader.visit(self, canonical, name, 0)?;

        // Preserve preorder so the entry module appears first in project maps.
        for (index, mut unit) in loader.units.into_iter().enumerate() {
            let module = &self.modules[index];
            let scope = Scope {
                prefix: if index == 0 {
                    String::new()
                } else {
                    format!("{}.", module.name)
                },
                imports: &module.imports,
            };
            for record in &mut unit.records {
                scope.declare(record.pos, &mut record.name)?;
                for field in &mut record.fields {
                    scope.ty(field.pos, &mut field.ty)?;
                }
            }
            let imports: std::rc::Rc<[String]> = module.imports.clone().into();
            for function in &mut unit.funcs {
                function.imports = imports.clone();
                scope.declare(function.pos, &mut function.name)?;
                for param in &mut function.params {
                    scope.ty(param.pos, &mut param.ty)?;
                }
                scope.ty(function.pos, &mut function.ret)?;
                scope.block(&mut function.body)?;
            }
            self.funcs.extend(unit.funcs);
            self.records.extend(unit.records);
        }
        Ok(())
    }

    pub fn location(&self, pos: Pos) -> (&str, &str, usize) {
        let i = self.modules.partition_point(|m| m.start <= pos);
        if i == 0 {
            return (&self.entry, "", 0);
        }
        let module = &self.modules[i - 1];
        (
            &module.path,
            &module.source,
            (pos - module.start).min(module.source.len()),
        )
    }

    // The target assembler accepts a period, which no source identifier can
    // contain. Machine symbols and human-readable names therefore coincide.
    pub fn display_name(&self, symbol: &str) -> String {
        symbol.to_owned()
    }
}

struct Loader {
    root: PathBuf,
    seen: HashMap<PathBuf, usize>,
    chain: Vec<usize>,
    units: Vec<parse::Unit>,
}
impl Loader {
    fn visit(&mut self, project: &mut Project, path: PathBuf, name: &str, pos: Pos) -> Res<()> {
        if let Some(&id) = self.seen.get(&path) {
            if let Some(i) = self.chain.iter().position(|&n| n == id) {
                let mut names: Vec<_> = self.chain[i..]
                    .iter()
                    .map(|&n| project.modules[n].name.as_str())
                    .collect();
                names.push(name);
                return err(
                    pos,
                    "import_cycle",
                    format!("cyclic import: {}", names.join(" -> ")),
                );
            }
            if project.modules[id].name != name {
                return err(
                    pos,
                    "module_alias",
                    format!(
                        "'{name}' already imported as '{}'",
                        project.modules[id].name
                    ),
                );
            }
            return Ok(());
        }
        if self.chain.len() >= 64 {
            return err(pos, "import_depth", "import chain exceeds 64 files");
        }
        let id = project.modules.len();
        // Built-in packages are embedded at compiler build time. They never
        // let check/map read files outside the selected project.
        let embedded = match path.to_str() {
            Some("@std/json.vel") => Some(include_str!("../../vela-json/src/json.vel")),
            Some("@std/scan.vel") => Some(include_str!("runtime/scan.vel")),
            Some("@std/ui.vel") => Some(include_str!("../../vela-ui/src/ui.vel")),
            Some("@std/net.vel") => Some(include_str!("runtime/net.vel")),
            Some("@std/linuxsys.vel") => Some(concat!(
                include_str!("runtime/linuxsys.vel"), "\n",
                include_str!("runtime/zero.vel"), "\n",
                include_str!("runtime/memory.vel"),
            )),
            Some("@std/http.vel") => Some(concat!(
                include_str!("../../vela-http/src/http.vel"), "\n",
                include_str!("../../vela-http/src/base64.vel"), "\n",
                include_str!("../../vela-http/src/preview.vel"), "\n",
                include_str!("../../vela-http/src/direct.vel"), "\n",
                include_str!("../../vela-http/src/multipart.vel"), "\n",
                include_str!("../../vela-http/src/client.vel"), "\n",
                include_str!("../../vela-http/src/server.vel"), "\n",
                include_str!("../../vela-http/src/streams.vel"), "\n",
                include_str!("../../vela-http/src/concurrent.vel"), "\n",
                include_str!("../../vela-http/src/content.vel"), "\n",
                include_str!("../../vela-http/src/encoding.vel"), "\n",
                include_str!("../../vela-http/src/fields.vel"), "\n",
                include_str!("../../vela-http/src/websocket.vel"),
            )),
            Some("@std/sqlite.vel" | "@std/hex.vel") => Some(""),
            _ => None,
        };
        if embedded.is_none() && !path.is_file() {
            return err(
                pos,
                "io",
                format!("'{}' is not a regular file", path.display()),
            );
        }
        let source = if let Some(text) = embedded {
            text.to_owned()
        } else {
            fs::read_to_string(&path).map_err(|e| Error {
                pos,
                code: "io",
                message: format!("{}: {e}", path.display()),
            })?
        };
        // Reserve one offset beyond the final byte for each file's EOF.
        let start = project
            .modules
            .last()
            .map_or(0, |m| m.start + m.source.len() + 1);
        let filename = if id == 0 {
            project.entry.clone()
        } else {
            path.display().to_string()
        };
        project.modules.push(Module {
            name: name.into(),
            path: filename,
            imports: vec![],
            source,
            start,
        });
        let unit = parse::unit(&project.modules[id].source, start)?;
        let mut seen_names = HashSet::new();
        for (pos, name) in &unit.imports {
            if !seen_names.insert(name) {
                return err(
                    *pos,
                    "duplicate_import",
                    format!("'{name}' was already imported"),
                );
            }
            project.modules[id].imports.push(name.clone());
        }
        let imports = unit.imports.clone();
        self.units.push(unit);
        self.seen.insert(path, id);
        self.chain.push(id);
        for (pos, import) in imports {
            if matches!(import.as_str(), "net" | "http" | "sqlite" | "json" | "ui" | "scan" | "hex" | "linuxsys") {
                self.visit(
                    project,
                    PathBuf::from(format!("@std/{import}.vel")),
                    &import,
                    pos,
                )?;
                continue;
            }
            let requested = self.root.join(format!("{import}.vel"));
            // Only fall back when the sibling is absent. Reject links that
            // escape the exact package directory or the project root.
            let package = self.root.join("packages").join(&import);
            let packaged = !requested.try_exists().unwrap_or(true)
                && fs::symlink_metadata(&requested).is_err();
            let requested = if packaged {
                package.join(format!("{import}.vel"))
            } else {
                requested
            };
            let canonical = fs::canonicalize(&requested).map_err(|e| Error {
                pos,
                code: "missing_module",
                message: format!("cannot load '{import}.vel': {e}"),
            })?;
            if canonical.parent() != Some(if packaged { &package } else { &self.root })
                || canonical.extension().is_none_or(|s| s != "vel")
            {
                return err(
                    pos,
                    "module_path",
                    format!("'{import}' must resolve to a sibling .vel file or a local package entry"),
                );
            }
            self.visit(project, canonical, &import, pos)?;
        }
        self.chain.pop();
        Ok(())
    }
}

struct Scope<'a> {
    prefix: String,
    imports: &'a [String],
}
fn builtin(name: &str) -> bool {
    !name.contains('.') && crate::lower::is_builtin(name)
}
impl Scope<'_> {
    fn declare(&self, pos: Pos, name: &mut String) -> Res<()> {
        if builtin(name) || matches!(name.as_str(), "Socket" | "Reactor") {
            return err(pos, "reserved", format!("'{name}' is a built-in function"));
        }
        name.insert_str(0, &self.prefix);
        Ok(())
    }
    fn qualify(&self, pos: Pos, name: &mut String) -> Res<()> {
        if let Some((module, _)) = name.split_once('.') {
            if !self.imports.iter().any(|n| n == module) {
                return err(
                    pos,
                    "unknown_module",
                    format!("add 'import {module}' before using '{name}'"),
                );
            }
        } else {
            // An unqualified reference in a dependency must never fall back
            // to a same-named entry function, even when misspelled.
            name.insert_str(0, &self.prefix);
        }
        Ok(())
    }
    fn ty(&self, pos: Pos, ty: &mut Ty) -> Res<()> {
        match ty {
            Ty::Struct(name) => self.qualify(pos, name),
            Ty::Checked(value) => self.ty(pos, value),
            Ty::Callback(inputs, output) | Ty::Scoped(inputs, output) => {
                for (_, ty) in inputs {
                    self.ty(pos, ty)?;
                }
                self.ty(pos, output)
            }
            _ => Ok(()),
        }
    }
    fn expr(&self, Expr(pos, e): &mut Expr) -> Res<()> {
        match e {
            E::Closure(closure) => self.block(&mut closure.body)?,
            E::Call(name, args) => {
                if !builtin(name) {
                    self.qualify(*pos, name)?
                }
                for (_, e) in args {
                    self.expr(e)?
                }
            }
            E::Binary(_, a, b) => {
                self.expr(a)?;
                self.expr(b)?
            }
            E::Index(_, e) | E::Unary(_, e) => self.expr(e)?,
            E::Array(items) => {
                for e in items {
                    self.expr(e)?
                }
            }
            E::Num(_)
            | E::Float(_)
            | E::Bool(_)
            | E::Str(_)
            | E::Var(_)
            | E::Len(_)
            | E::Field(..) => {}
        }
        Ok(())
    }
    fn block(&self, stmts: &mut [Stmt]) -> Res<()> {
        for Stmt(_, s) in stmts {
            match s {
                S::Eval(e) | S::Return(Some(e)) | S::Assign(_, e) | S::SetField(_, _, e) => {
                    self.expr(e)?
                }
                S::SetIndex(_, idx, e) => {
                    self.expr(idx)?;
                    self.expr(e)?
                }
                S::If(e, yes, no) => {
                    self.expr(e)?;
                    self.block(yes)?;
                    self.block(no)?
                }
                S::While(e, body) => {
                    self.expr(e)?;
                    self.block(body)?
                }
                S::Range(_, a, b, body) => {
                    self.expr(a)?;
                    self.expr(b)?;
                    self.block(body)?
                }
                S::Each(_, _, _, body) => self.block(body)?,
                S::Move(..) | S::ReturnMove(_) | S::Return(None) => {}
            }
        }
        Ok(())
    }
}
