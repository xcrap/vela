// Native code is trusted only when selected explicitly by the CLI. This
// manifest has no commands, hooks, flag interpolation or automatic discovery.
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

#[derive(Default)]
pub struct Link {
    pub manifest: PathBuf,
    pub inputs: Vec<PathBuf>,
    includes: Vec<PathBuf>,
    libraries: Vec<String>,
}

impl Link {
    pub fn load(path: &Path) -> Result<Self, String> {
        let path = path
            .canonicalize()
            .map_err(|e| format!("{}: {e}", path.display()))?;
        if !path.is_file() || path.extension().is_none_or(|s| s != "link") {
            return Err("expected a trusted .link manifest".into());
        }
        let base = path.parent().unwrap();
        let data = fs::read_to_string(&path).map_err(|e| e.to_string())?;
        let mut link = Self {
            manifest: path.clone(),
            ..Self::default()
        };
        for (i, line) in data.lines().enumerate() {
            let item = line.trim();
            if item.is_empty() || item.starts_with('#') {
                continue;
            }
            let at = format!("{}:{}", path.display(), i + 1);
            let Some((kind, value)) = item.split_once(char::is_whitespace) else {
                return Err(format!(
                    "{at}: expected input PATH, include DIR or library NAME"
                ));
            };
            let value = value.trim();
            match kind {
                "input" => {
                    let file = base
                        .join(value)
                        .canonicalize()
                        .map_err(|e| format!("{at}: {e}"))?;
                    if !file.is_file()
                        || !matches!(
                            file.extension().and_then(|s| s.to_str()),
                            Some("c" | "o" | "a" | "dylib")
                        )
                    {
                        return Err(format!(
                            "{at}: expected a C source, object, static archive or dynamic library"
                        ));
                    }
                    link.inputs.push(file);
                }
                "include" => {
                    let dir = base
                        .join(value)
                        .canonicalize()
                        .map_err(|e| format!("{at}: {e}"))?;
                    if !dir.is_dir() {
                        return Err(format!("{at}: expected an include directory"));
                    }
                    link.includes.push(dir);
                }
                "library"
                    if value
                        .bytes()
                        .all(|c| c.is_ascii_alphanumeric() || b"_+-.".contains(&c)) =>
                {
                    link.libraries.push(format!("-l{value}"));
                }
                _ => {
                    return Err(format!(
                        "{at}: expected input PATH, include DIR or library NAME"
                    ))
                }
            }
        }
        if link.inputs.is_empty() && link.libraries.is_empty() {
            return Err("empty native link manifest".into());
        }
        Ok(link)
    }

    pub fn apply(&self, clang: &mut Command, dir: &Path) -> Result<(), String> {
        fs::write(dir.join("vela.h"), include_bytes!("vela.h")).map_err(|e| e.to_string())?;
        clang.arg("-O3").arg("-I").arg(dir);
        for include in &self.includes {
            clang.arg("-I").arg(include);
        }
        clang.args(&self.inputs).args(&self.libraries);
        Ok(())
    }
}
