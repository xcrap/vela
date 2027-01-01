// Imports resolve to a sibling file or a project-local package entry.
// Keep source text so every diagnostic can be mapped to its original file.
use crate::ast::*;
#[cfg(vela_bootstrap)]
use crate::names_stage::qualify_calls;
use crate::parse;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::rc::Rc;
mod places;
pub use places::bundled;

#[derive(Debug)]
pub struct Module {
    pub name: String,
    pub path: String,
    pub imports: Vec<String>,
    // Shared with the file's syntax tree, which refers to it by offset.
    pub source: Rc<str>,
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
            let prefix = if index == 0 {
                String::new()
            } else {
                format!("{}.", module.name)
            };
            let scope = Scope {
                prefix: &prefix,
                imports: &module.imports,
            };
            for record in &mut unit.records {
                scope.declare(record.pos, &mut record.name)?;
                for field in &mut record.fields {
                    scope.ty(field.pos, &mut field.ty)?;
                }
            }
            // Name resolution has changed the trees that check_tree accepted
            // after parsing. It leaves the values of constants unused.
            #[cfg(vela_bootstrap)]
            debug_assert!(
                crate::names_stage::check_tree(&unit.tree, unit.funcs.iter().map(|f| f.body), std::iter::empty()).is_ok(),
                "name resolution broke the tree"
            );
            // One pass covers the whole file. Hold its error until the loop
            // below reaches the function that contains the call.
            let Some(unknown) = qualify_calls(&mut unit.tree, &prefix, &module.imports) else {
                return err(
                    module.start,
                    "source_limit",
                    "split this file, the qualified names of the functions it calls exceed 4 GiB",
                );
            };
            let mut unknown = (unknown != 0).then(|| {
                let pos = unit.tree.expr(unknown).pos();
                let name = unit.tree.text(unit.tree.word(unknown, 2));
                let next = unit.funcs.partition_point(|f| f.pos < pos);
                (next - 1, unknown_module(pos, name))
            });
            let imports: Rc<[String]> = module.imports.clone().into();
            for (i, function) in unit.funcs.iter_mut().enumerate() {
                function.imports = imports.clone();
                scope.declare(function.pos, &mut function.name)?;
                for param in &mut function.params {
                    scope.ty(param.pos, &mut param.ty)?;
                }
                scope.ty(function.pos, &mut function.ret)?;
                if let Some((_, error)) = unknown.take_if(|(owner, _)| *owner == i) {
                    return Err(error);
                }
            }
            unit.seal();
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
            Some("@std/fs.vel") => Some(concat!(include_str!("runtime/fs.vel"), "\n", include_str!("runtime/fs_map.vel"), "\n",
                include_str!("runtime/fs_stream.vel"), "\n", include_str!("runtime/fs_walk.vel"))),
            Some("@std/flate.vel") => Some(concat!(include_str!("runtime/flate.vel"), "\n", include_str!("runtime/inflate.vel"), "\n",
                include_str!("runtime/checksum.vel"))),
            Some("@std/regex.vel") => Some(include_str!("runtime/regex.vel")),
            Some("@std/batch.vel") => Some(include_str!("runtime/batch.vel")),
            Some("@std/builder.vel") => Some(include_str!("runtime/builder.vel")),
            Some("@std/modelcheck.vel") => Some(include_str!("runtime/modelcheck.vel")),
            Some("@std/taskgroup.vel") => Some(include_str!("runtime/taskgroup.vel")),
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
            Some("@std/http/kex.vel") => Some(include_str!("../../vela-http/pure/kex.vel")),
            Some("@std/http/qrecovery.vel") => Some(include_str!("../../vela-http/pure/qrecovery.vel")),
            Some("@std/http/tls.vel") => Some(include_str!("../../vela-http/pure/tls.vel")),
            Some("@std/http/tls12.vel") => Some(include_str!("../../vela-http/pure/tls12.vel")),
            Some("@std/http/tls12client.vel") => Some(include_str!("../../vela-http/pure/tls12client.vel")),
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
            Some("@std/http/chacha.vel") => Some(include_str!("../../vela-http/pure/chacha.vel")),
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
                include_str!("../../vela-http/src/host_resume.vel"), "\n",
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
        let file = embedded.is_none().then(|| path.clone());
        let source: Rc<str> = if let Some(text) = embedded {
            text.into()
        } else if let Some(text) = project.overlay.get(&path) {
            text.as_str().into()
        } else {
            read(&path, pos)?.into()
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
        // bootstrap/names_cases.py runs this on the trees of both parsers.
        // Here it would cost more than loading the project does.
        #[cfg(vela_bootstrap)]
        debug_assert_eq!(
            crate::names_stage::check_tree(
                &unit.tree,
                unit.funcs.iter().map(|f| f.body),
                unit.consts.iter().map(|c| c.value)
            ),
            Ok(unit.tree.len().max(1) - 1),
            "the parser left a node out of the tree"
        );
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

// Tokens and text references keep a length in 31 bits. Refuse a file that does
// not fit before either parser sees it, and from its size alone if possible.
const SOURCE_LIMIT: u64 = 1 << 31;

fn read(path: &Path, pos: Pos) -> Res<String> {
    let shown = path.display();
    let size = match fs::metadata(path) {
        Ok(file) if file.is_file() => file.len(),
        _ => return err(pos, "io", format!("'{shown}' is not a regular file")),
    };
    let too_large = || err(pos, "source_limit", format!("'{shown}' is too large, a source file must be smaller than 2 GiB"));
    if size >= SOURCE_LIMIT {
        return too_large();
    }
    let text = fs::read_to_string(path).map_err(|e| Error {
        pos,
        code: "io",
        message: format!("{shown}: {e}"),
    })?;
    // The file can have grown, and some systems report a size of zero.
    if text.len() as u64 >= SOURCE_LIMIT {
        return too_large();
    }
    Ok(text)
}

struct Scope<'a> {
    prefix: &'a str,
    imports: &'a [String],
}
fn builtin(name: &str) -> bool {
    !name.contains('.') && crate::lower::is_builtin(name)
}
fn unknown_module(pos: Pos, name: &str) -> Error {
    let module = name.split('.').next().unwrap();
    Error {
        pos,
        code: "unknown_module",
        message: format!("add 'import {module}' before using '{name}'"),
    }
}
impl<'a> Scope<'a> {
    fn declare(&self, pos: Pos, name: &mut String) -> Res<()> {
        if builtin(name) || matches!(name.as_str(), "Socket" | "Reactor") {
            return err(pos, "reserved", format!("'{name}' is a built-in function"));
        }
        name.insert_str(0, self.prefix);
        Ok(())
    }
    // The text to put before a name, or None if its module is not imported.
    fn qualifier(&self, name: &str) -> Option<&'a str> {
        let Some((module, _)) = name.split_once('.') else {
            // An unqualified reference in a dependency must never fall back
            // to a same-named entry function, even when misspelled.
            return Some(self.prefix);
        };
        if !self.imports.iter().any(|n| n == module) {
            return None;
        }
        let private = self.prefix.starts_with("http.")
            && !matches!(module, "net" | "scan" | "json" | "hex");
        Some(if private { "http." } else { "" })
    }
    fn ty(&self, pos: Pos, ty: &mut Ty) -> Res<()> {
        match ty {
            Ty::Struct(name) => {
                let Some(before) = self.qualifier(name) else {
                    return Err(unknown_module(pos, name));
                };
                name.insert_str(0, before);
                Ok(())
            }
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
}

// Give every call in a file its project-wide name. Names that change are
// appended to the tree's text. The result is the first call in source order
// whose module is not imported, or 0. That call keeps its original name. With
// every module known, None means that the names do not fit in the tree.
//
// Nodes are visited in storage order, which depends on the parser. Compare
// positions to find the first error: a call starts at its name, so an outer
// call precedes its arguments and operands run from left to right.
// Stage 1 does the same in bootstrap/names.vel.
#[cfg(not(vela_bootstrap))]
fn qualify_calls(tree: &mut Tree, prefix: &str, imports: &[String]) -> Option<Id> {
    let scope = Scope { prefix, imports };
    let mut unknown = 0;
    let mut known = HashMap::new();
    let mut fits = true;
    for id in 1..tree.len() as Id {
        if tree.kind(id) != kind::CALL {
            continue;
        }
        let name = tree.text(tree.word(id, 2));
        if builtin(name) {
            continue;
        }
        match scope.qualifier(name) {
            Some("") => {}
            Some(before) => fits = fits && tree.qualify(id, before, &mut known),
            None => {
                if unknown == 0 || tree.word(id, 1) < tree.word(unknown, 1) {
                    unknown = id;
                }
            }
        }
    }
    (fits || unknown != 0).then_some(unknown)
}

#[cfg(test)]
mod tests;
