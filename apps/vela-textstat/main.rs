use std::{env, fs, process::ExitCode};

fn run() -> Result<(), String> {
    let path = env::args()
        .nth(1)
        .filter(|_| env::args().len() == 2)
        .ok_or("usage: textstat PATH")?;
    let data = fs::read_to_string(path).map_err(|e| e.to_string())?;
    if data.as_bytes().contains(&0) {
        return Err("expected text without NUL bytes".into());
    }
    let mut lines = 0_u64;
    let mut words = 0_u64;
    let mut inside = false;
    for b in data.bytes() {
        lines += u64::from(b == b'\n');
        let word = !matches!(b, b' ' | 9..=13);
        words += u64::from(word && !inside);
        inside = word;
    }
    println!("lines {lines}\nwords {words}\nbytes {}", data.len());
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
