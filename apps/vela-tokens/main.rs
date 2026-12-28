use serde::Deserialize;
use std::{env, fs, process::ExitCode};

#[derive(Deserialize)]
struct Report {
    entries: Vec<Entry>,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Entry {
    input: u64,
    output: u64,
    cache_read: u64,
    cache_write: u64,
    message_count: u64,
    cost: f64,
}

fn run() -> Result<(), String> {
    let path = env::args()
        .nth(1)
        .filter(|_| env::args().len() == 2)
        .ok_or("usage: tokens PATH")?;
    let data = fs::read_to_string(path).map_err(|e| e.to_string())?;
    let report: Report = serde_json::from_str(&data).map_err(|e| e.to_string())?;
    let mut messages = 0_u64;
    let mut tokens = 0_u64;
    let mut micros = 0_u64;
    for row in &report.entries {
        if !(0.0..=1_000_000.0).contains(&row.cost) {
            return Err("invalid cost".into());
        }
        for n in [row.input, row.output, row.cache_read, row.cache_write] {
            tokens = tokens.checked_add(n).ok_or("token count overflow")?;
        }
        messages = messages
            .checked_add(row.message_count)
            .ok_or("message count overflow")?;
        micros = micros
            .checked_add((row.cost * 1_000_000.0 + 0.5) as u64)
            .ok_or("cost overflow")?;
    }
    println!(
        "models {}\nmessages {messages}\ntokens {tokens}\ncost_usd {}.{:06}",
        report.entries.len(),
        micros / 1_000_000,
        micros % 1_000_000
    );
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
