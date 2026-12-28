//! Prints the values of settings from a file.

mod settings;

use std::process::ExitCode;

fn run() -> Result<String, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [path, names @ ..] = args.as_slice() else {
        return Err("usage: app FILE KEY...".into());
    };
    if names.is_empty() {
        return Err("usage: app FILE KEY...".into());
    }
    let data = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    let settings = settings::parse(&data)?;

    let mut found = String::new();
    for name in names {
        found.push_str(settings::lookup(&settings, name)?);
        found.push('\n');
    }
    Ok(found)
}

fn main() -> ExitCode {
    match run() {
        Ok(found) => {
            print!("{found}");
            ExitCode::SUCCESS
        }
        Err(message) => {
            eprintln!("{message}");
            ExitCode::FAILURE
        }
    }
}
