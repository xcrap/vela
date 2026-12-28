// Name the source of a runtime check as the user would type it. The entry
// keeps its command-line spelling, and imported files follow it, so a built
// program carries an absolute path only when the entry was given as one.
use crate::arm::Origin;
use crate::position::Lines;
use crate::project::Project;
use std::path::{Path, PathBuf};
use std::rc::Rc;

pub struct Origins<'a> {
    project: &'a Project,
    root: Option<PathBuf>,
    // The generator asks in ascending order. Keep only the current module.
    current: Option<(&'a str, Rc<str>, Lines)>,
}

impl<'a> Origins<'a> {
    pub fn new(project: &'a Project) -> Self {
        let root = project.modules.first().and_then(|entry| {
            Some(std::fs::canonicalize(&entry.path).ok()?.parent()?.to_owned())
        });
        Self { project, root, current: None }
    }

    fn name(&self, path: &str) -> Rc<str> {
        let entry = &self.project.modules[0].path;
        if path == entry || path.starts_with("@std/") {
            return path.into();
        }
        let file = Path::new(path);
        let inside = self.root.as_ref().and_then(|root| file.strip_prefix(root).ok());
        let relative = inside.or_else(|| file.file_name().map(Path::new)).unwrap_or(file);
        let folder = Path::new(entry).parent().unwrap_or(Path::new(""));
        folder.join(relative).display().to_string().into()
    }

    pub fn locate(&mut self) -> impl FnMut(usize) -> Option<Origin> + use<'_, 'a> {
        move |pos| {
            let (path, source, offset) = self.project.location(pos);
            if source.is_empty() {
                return None;
            }
            if self.current.as_ref().is_none_or(|(open, ..)| *open != path) {
                self.current = Some((path, self.name(path), Lines::default()));
            }
            let (_, name, lines) = self.current.as_mut()?;
            let (line, column) = lines.at(source, offset);
            Some((name.clone(), line, column))
        }
    }
}
