// Imports resolve to a sibling file or a project-local package entry.
// Keep source text so every diagnostic can be mapped to its original file.
use crate::ast::*;
use crate::parse;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
mod places;
pub use places::bundled;

#[derive(Debug)]
pub struct Module {
    pub name: String,
    pub path: String,
    pub imports: Vec<String>,
    pub source: String,
    pub start: Pos,
    // The canonical path of a source file. Built-in modules have none.
    file: Option<PathBuf>,
}

impl Module {
    // Embedded HTTP modules import each other under the http prefix.
    pub fn dependency<'a>(&self, import: &'a str) -> std::borrow::Cow<'a, str> {
        let bundled = self.path == "@std/http.vel" || self.path.starts_with("@std/http/");
        if bundled && !matches!(import, "net" | "scan" | "json" | "hex") {
            return format!("http.{import}").into();
        }
        import.into()
    }
}

#[derive(Default)]
pub struct Project {
    // Replacement text for source files, used only to look for more errors.
    pub overlay: HashMap<PathBuf, String>,
    pub funcs: Vec<Func>,
    pub records: Vec<Record>,
    pub names: crate::names::Names,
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
            overlay: std::mem::take(&mut self.overlay),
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
            complete: HashSet::new(),
            chain: Vec::new(),
            units: Vec::new(),
        };
        loader.visit(self, canonical, name, 0)?;

        self.names = crate::names::resolve(&self.modules, &mut loader.units)?;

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
    // Every import uses the same root. Share finished dependencies within
    // this load only. Active visits still resolve by canonical path so that
    // aliases and cycles report the original edge and source location.
    complete: HashSet<String>,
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
            Some("@std/json.vel") => Some(concat!(
                "import scan\n",
                include_str!("../../vela-json/src/json.vel"), "\n",
                include_str!("../../vela-json/src/portable.vel"),
            )),
            Some("@std/scan.vel") => Some(include_str!("runtime/scan.vel")),
            Some("@std/ui.vel") => Some(include_str!("../../vela-ui/src/ui.vel")),
            Some("@std/net.vel") => Some(include_str!("runtime/net.vel")),
            Some("@std/linuxsys.vel") => Some(concat!(
                include_str!("runtime/linuxsys.vel"), "\n",
                include_str!("runtime/zero.vel"), "\n",
                include_str!("runtime/memory.vel"),
            )),
            Some("@std/http/sock.vel") => Some(include_str!("../../vela-http/pure/sock.vel")),
            Some("@std/http/client.vel") => Some(include_str!("../../vela-http/pure/client.vel")),
            Some("@std/http/dns.vel") => Some(include_str!("../../vela-http/pure/dns.vel")),
            Some("@std/http/resolve.vel") => Some(include_str!("../../vela-http/pure/resolve.vel")),
            Some("@std/http/tls.vel") => Some(include_str!("../../vela-http/pure/tls.vel")),
            Some("@std/http/tls12.vel") => Some(include_str!("../../vela-http/pure/tls12.vel")),
            Some("@std/http/tlsio.vel") => Some(include_str!("../../vela-http/pure/tlsio.vel")),
            Some("@std/http/quic.vel") => Some(include_str!("../../vela-http/pure/quic.vel")),
            Some("@std/http/certfetch.vel") => Some(include_str!("../../vela-http/pure/certfetch.vel")),
            Some("@std/http/crl.vel") => Some(include_str!("../../vela-http/pure/crl.vel")),
            Some("@std/http/ocsp.vel") => Some(include_str!("../../vela-http/pure/ocsp.vel")),
            Some("@std/http/qretry.vel") => Some(include_str!("../../vela-http/pure/qretry.vel")),
            Some("@std/http/qupdate.vel") => Some(include_str!("../../vela-http/pure/qupdate.vel")),
            Some("@std/http/qearly.vel") => Some(include_str!("../../vela-http/pure/qearly.vel")),
            Some("@std/http/tickets.vel") => Some(include_str!("../../vela-http/pure/tickets.vel")),
            Some("@std/http/h2.vel") => Some(include_str!("../../vela-http/pure/h2.vel")),
            Some("@std/http/h2client.vel") => Some(include_str!("../../vela-http/pure/h2client.vel")),
            Some("@std/http/hpack.vel") => Some(include_str!("../../vela-http/pure/hpack.vel")),
            Some("@std/http/huff.vel") => Some(include_str!("../../vela-http/pure/huff.vel")),
            Some("@std/http/inflate.vel") => Some(include_str!("../../vela-http/pure/inflate.vel")),
            Some("@std/http/gzip.vel") => Some(include_str!("../../vela-http/pure/gzip.vel")),
            Some("@std/http/cert.vel") => Some(include_str!("../../vela-http/pure/cert.vel")),
            Some("@std/http/certnames.vel") => Some(include_str!("../../vela-http/pure/certnames.vel")),
            Some("@std/http/sha256.vel") => Some(include_str!("../../vela-http/pure/sha256.vel")),
            Some("@std/http/ed25519.vel") => Some(include_str!("../../vela-http/pure/ed25519.vel")),
            Some("@std/http/qpacket.vel") => Some(include_str!("../../vela-http/pure/qpacket.vel")),
            Some("@std/http/h3.vel") => Some(include_str!("../../vela-http/pure/h3.vel")),
            Some("@std/http/wsframe.vel") => Some(include_str!("../../vela-http/pure/wsframe.vel")),
            Some("@std/http/wsauth.vel") => Some(include_str!("../../vela-http/pure/wsauth.vel")),
            Some("@std/http/x25519.vel") => Some(include_str!("../../vela-http/pure/x25519.vel")),
            Some("@std/http/hello.vel") => Some(include_str!("../../vela-http/pure/hello.vel")),
            Some("@std/http/helloread.vel") => Some(include_str!("../../vela-http/pure/helloread.vel")),
            Some("@std/http/gcm.vel") => Some(include_str!("../../vela-http/pure/gcm.vel")),
            Some("@std/http/aes.vel") => Some(include_str!("../../vela-http/pure/aes.vel")),
            Some("@std/http/hkdf.vel") => Some(include_str!("../../vela-http/pure/hkdf.vel")),
            Some("@std/http/sha512.vel") => Some(include_str!("../../vela-http/pure/sha512.vel")),
            Some("@std/http/qpack.vel") => Some(include_str!("../../vela-http/pure/qpack.vel")),
            Some("@std/http/p384.vel") => Some(include_str!("../../vela-http/pure/p384.vel")),
            Some("@std/http/p256.vel") => Some(include_str!("../../vela-http/pure/p256.vel")),
            Some("@std/http/qpath.vel") => Some(include_str!("../../vela-http/pure/qpath.vel")),
            Some("@std/http/qtable.vel") => Some(include_str!("../../vela-http/pure/qtable.vel")),
            Some("@std/http/rsa.vel") => Some(include_str!("../../vela-http/pure/rsa.vel")),
            Some("@std/http/rsaalg.vel") => Some(include_str!("../../vela-http/pure/rsaalg.vel")),
            Some("@std/http/rsader.vel") => Some(include_str!("../../vela-http/pure/rsader.vel")),
            Some("@std/http/rsaops.vel") => Some(include_str!("../../vela-http/pure/rsaops.vel")),
            Some("@std/http/rsapad.vel") => Some(include_str!("../../vela-http/pure/rsapad.vel")),
            Some("@std/http/constraints.vel") => Some(include_str!("../../vela-http/pure/constraints.vel")),
            Some("@std/http/chain.vel") => Some(include_str!("../../vela-http/pure/chain.vel")),
            Some("@std/http/linuxsys.vel") => Some(concat!(
                include_str!("runtime/linuxsys.vel"), "\n",
                include_str!("runtime/zero.vel"), "\n",
                include_str!("runtime/memory.vel"), "\n",
                include_str!("runtime/hostsys.vel"),
            )),
            Some("@std/http.vel") => Some(concat!(
                "import sock\n",
                "import client\n",
                "import linuxsys\n",
                "import dns\n",
                "import resolve\n",
                "import tls\n",
                "import tls12\n",
                "import tlsio\n",
                "import quic\n",
                "import h2\n",
                "import h2client\n",
                "import hpack\n",
                "import huff\n",
                "import inflate\n",
                "import gzip\n",
                "import cert\n",
                "import certnames\n",
                "import rsa\n",
                "import p384\n",
                "import sha256\n",
                "import ed25519\n",
                "import qpacket\n",
                "import h3\n",
                "import wsframe\n",
                "import wsauth\n",
                "import x25519\n",
                "import hello\n",
                "import helloread\n",
                "import gcm\n",
                "import aes\n",
                "import hkdf\n",
                "import sha512\n",
                "import qpack\n",
                "import p256\n",
                "import chain\n",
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
                include_str!("../../vela-http/src/websocket.vel"), "\n",
                include_str!("../../vela-http/src/host_assets.vel"), "\n",
                include_str!("../../vela-http/src/host_client.vel"), "\n",
                include_str!("../../vela-http/src/host_client_attempt.vel"), "\n",
                include_str!("../../vela-http/src/host_client_files.vel"), "\n",
                include_str!("../../vela-http/src/host_client_modern.vel"), "\n",
                include_str!("../../vela-http/src/host_client_stream.vel"), "\n",
                include_str!("../../vela-http/src/host_client_wire.vel"), "\n",
                include_str!("../../vela-http/src/host_client_worker.vel"), "\n",
                include_str!("../../vela-http/src/host_compress.vel"), "\n",
                include_str!("../../vela-http/src/host_cookie.vel"), "\n",
                include_str!("../../vela-http/src/host_deflate.vel"), "\n",
                include_str!("../../vela-http/src/host_dns.vel"), "\n",
                include_str!("../../vela-http/src/host_h2.vel"), "\n",
                include_str!("../../vela-http/src/host_h2_fields.vel"), "\n",
                include_str!("../../vela-http/src/host_h2_stream.vel"), "\n",
                include_str!("../../vela-http/src/host_h3_body.vel"), "\n",
                include_str!("../../vela-http/src/host_h3_stream.vel"), "\n",
                include_str!("../../vela-http/src/host_handoff.vel"), "\n",
                include_str!("../../vela-http/src/host_hpack.vel"), "\n",
                include_str!("../../vela-http/src/host_identity.vel"), "\n",
                include_str!("../../vela-http/src/host_io.vel"), "\n",
                include_str!("../../vela-http/src/host_quic.vel"), "\n",
                include_str!("../../vela-http/src/host_run.vel"), "\n",
                include_str!("../../vela-http/src/host_server.vel"), "\n",
                include_str!("../../vela-http/src/host_server_address.vel"), "\n",
                include_str!("../../vela-http/src/host_server_input.vel"), "\n",
                include_str!("../../vela-http/src/host_server_output.vel"), "\n",
                include_str!("../../vela-http/src/host_server_poll.vel"), "\n",
                include_str!("../../vela-http/src/host_service.vel"), "\n",
                include_str!("../../vela-http/src/host_slots.vel"), "\n",
                include_str!("../../vela-http/src/host_trust.vel"), "\n",
                include_str!("../../vela-http/src/host_cert_policy.vel"), "\n",
                include_str!("../../vela-http/src/host_early.vel"), "\n",
                include_str!("../../vela-http/src/host_ws_open.vel"), "\n",
                include_str!("../../vela-http/src/host_ws_read.vel"), "\n",
                include_str!("../../vela-http/src/host_ws_send.vel"), "\n",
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
        let file = embedded.is_none().then(|| path.clone());
        let source = if let Some(text) = embedded {
            text.to_owned()
        } else if let Some(text) = project.overlay.get(&path) {
            text.clone()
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
            file,
        });
        let mut unit = parse::unit(&project.modules[id].source, start)?;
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
        let imports = std::mem::take(&mut unit.imports);
        self.units.push(unit);
        self.seen.insert(path, id);
        self.chain.push(id);
        for (pos, import) in imports {
            let key = project.modules[id].dependency(&import).into_owned();
            if key != import {
                self.visit(project, PathBuf::from(format!("@std/http/{import}.vel")), &key, pos)?;
                continue;
            }
            if self.complete.contains(&import) {
                continue;
            }
            if bundled(&import) {
                self.visit(
                    project,
                    PathBuf::from(format!("@std/{import}.vel")),
                    &import,
                    pos,
                )?;
                self.complete.insert(import);
                continue;
            }
            let requested = self.root.join(format!("{import}.vel"));
            // Only fall back when the sibling is absent. Reject links that
            // escape the exact package directory or the project root.
            let package = self.root.join("packages").join(&import);
            let packaged = fs::symlink_metadata(&requested)
                .is_err_and(|e| e.kind() == std::io::ErrorKind::NotFound);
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
            self.complete.insert(import);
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
            if self.prefix.starts_with("http.") && !matches!(module, "net" | "scan" | "json" | "hex") {
                name.insert_str(0, "http.");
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
            | E::Case(..)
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
                S::Match(e, arms, _) => {
                    self.expr(e)?;
                    for arm in arms {
                        self.block(&mut arm.body)?
                    }
                }
                S::Constant(..) | S::Move(..) | S::ReturnMove(_) | S::Return(None) => {}
            }
        }
        Ok(())
    }
}
