use std::fs;
use std::path::Path;
use std::process::ExitCode;

/// Adds the text files below `folder`, named relative to the starting folder.
fn collect(folder: &Path, prefix: &str, names: &mut Vec<String>) -> Result<(), String> {
    let failed = |e: std::io::Error| format!("{}: {e}", folder.display());
    let mut entries = fs::read_dir(folder)
        .and_then(|found| found.collect::<Result<Vec<_>, _>>())
        .map_err(failed)?;
    entries.sort_by_key(|entry| entry.file_name());
    for entry in entries {
        let leaf = entry.file_name();
        let leaf = leaf.to_str().ok_or_else(|| format!("{}: name is not UTF-8", entry.path().display()))?;
        let name = format!("{prefix}{leaf}");
        if entry.file_type().map_err(failed)?.is_dir() {
            collect(&entry.path(), &format!("{name}/"), names)?;
        } else if name.ends_with(".txt") {
            names.push(name);
        }
    }
    Ok(())
}

fn run() -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [root, out] = args.as_slice() else {
        return Err("usage: app DIR OUT".into());
    };
    let root = Path::new(root);
    let mut names = Vec::new();
    collect(root, "", &mut names)?;

    let mut manifest = String::new();
    let mut total = 0;
    for name in &names {
        let path = root.join(name);
        let text = fs::read_to_string(&path).map_err(|e| format!("{}: {e}", path.display()))?;
        manifest += &format!("{name} {} {}\n", text.len(), text.lines().count());
        total += text.len();
    }
    fs::write(out, manifest).map_err(|e| format!("{out}: {e}"))?;
    println!("{} files, {total} bytes", names.len());
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(message) => {
            eprintln!("{message}");
            ExitCode::FAILURE
        }
    }
}
