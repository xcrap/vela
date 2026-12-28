mod ledger;
mod parse;

use std::collections::HashMap;
use std::process::ExitCode;

fn run() -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [path] = args.as_slice() else {
        return Err("usage: app FILE".into());
    };
    let data = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;

    let mut names: Vec<&str> = Vec::new();
    let mut ids: HashMap<String, usize> = HashMap::new();
    let mut balances: Vec<u64> = Vec::new();
    let mut rejected = Vec::new();
    let mut batches = 0;
    let mut listing = true;
    let lines = data.strip_suffix('\n').unwrap_or(&data).split('\n');
    for (number, line) in (1..).zip(lines) {
        let located = |message: String| format!("line {number}: {message}");
        if listing && line.is_empty() {
            listing = false;
        } else if listing {
            let (name, balance) = parse::account(line).map_err(located)?;
            if ids.insert(name.to_string(), balances.len()).is_some() {
                return Err(located("duplicate account".into()));
            }
            names.push(name);
            balances.push(balance);
        } else {
            let transfers = parse::batch(line, &ids).map_err(located)?;
            batches += 1;
            if !ledger::apply(&mut balances, &transfers) {
                rejected.push(batches);
            }
        }
    }

    for batch in rejected {
        println!("rejected {batch}");
    }
    for (name, balance) in names.iter().zip(&balances) {
        println!("{name} {balance}");
    }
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
