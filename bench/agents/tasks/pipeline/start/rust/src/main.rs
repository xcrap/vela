mod codec;
mod operations;

use std::process::ExitCode;

fn main() -> ExitCode {
    match run() {
        Ok(line) => {
            println!("{line}");
            ExitCode::SUCCESS
        }
        Err(message) => {
            eprintln!("{message}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<String, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [path, operation] = args.as_slice() else {
        return Err("usage: app FILE OPERATION".into());
    };
    let source = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    let data = codec::decode(&source)?;
    let result = operations::apply(data, operation)?;
    Ok(codec::encode(result))
}
