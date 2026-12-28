use std::{env, fs, process::ExitCode};

fn run() -> Result<(), String> {
    let path = env::args()
        .nth(1)
        .filter(|_| env::args().len() == 2)
        .ok_or("usage: ledger PATH")?;
    let data = fs::read_to_string(path).map_err(|e| e.to_string())?;
    if data.as_bytes().contains(&0) {
        return Err("expected text without NUL bytes".into());
    }
    let data = data.as_bytes();
    let mut entry = 0_u64;
    let mut balance = 0_i64;
    let mut credits = 0_u64;
    let mut debits = 0_u64;
    let mut i = 0;
    while i < data.len() {
        entry += 1;
        let negative = data[i] == b'-';
        if negative || data[i] == b'+' {
            i += 1;
        }
        let start = i;
        let mut cents = 0_i64;
        while i < data.len() && data[i].is_ascii_digit() {
            cents = cents
                .wrapping_mul(10)
                .wrapping_add(i64::from(data[i] - b'0'));
            i += 1;
        }
        if i == start || i - start > 18 {
            return Err(format!("invalid amount on line {entry}"));
        }
        if i < data.len() {
            if data[i] == b'\r' {
                i += 1;
            }
            if i == data.len() || data[i] != b'\n' {
                return Err(format!("invalid amount on line {entry}"));
            }
            i += 1;
        }
        if negative {
            cents = -cents;
        }
        if cents > 0 {
            credits += 1;
        } else if cents < 0 {
            debits += 1;
        }
        balance = balance
            .checked_add(cents)
            .ok_or_else(|| format!("balance overflow on line {entry}"))?;
    }
    println!("entries {entry}\ncredits {credits}\ndebits {debits}\nnet_cents {balance}");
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
