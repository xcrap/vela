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
    let [path, operations @ ..] = args.as_slice() else {
        return Err("usage: app FILE OPERATION...".into());
    };
    if !(1..=16).contains(&operations.len()) {
        return Err("usage: app FILE OPERATION..., with 1 to 16 operations".into());
    }
    let source = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    let mut data = codec::decode(&source)?;
    if data.len() > operations::LIMIT {
        return Err(format!("{path} holds more than {} bytes", operations::LIMIT));
    }
    for (position, operation) in (1..).zip(operations) {
        data = operations::apply(data, operation)
            .map_err(|e| format!("operation {position}: {e}"))?;
    }
    Ok(codec::encode(data))
}
