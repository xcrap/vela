mod report;
mod stock;

use std::collections::HashSet;
use std::process::ExitCode;

fn run() -> Result<String, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [path, minimum] = args.as_slice() else {
        return Err("usage: app FILE MIN".into());
    };
    let minimum = stock::number(minimum).map_err(|e| format!("MIN: {e}"))?;
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;

    let mut seen = HashSet::new();
    let mut low = Vec::new();
    let mut output = Vec::new();
    let mut quantity = 0;
    let mut reserved = 0;
    for (i, line) in text.split('\n').enumerate() {
        if line.is_empty() {
            continue;
        }
        let item = stock::parse(line).map_err(|e| format!("line {}: {e}", i + 1))?;
        if !seen.insert(item.sku.clone()) {
            return Err(format!("line {}: duplicate SKU {}", i + 1, item.sku));
        }
        quantity += item.quantity;
        reserved += item.reserved;
        if item.available() < minimum {
            low.push(item.sku.clone());
        }
        output.push(report::item_line(&item));
    }
    output.push(report::total_line(quantity, reserved));
    output.push(report::low_line(&low));
    Ok(output.join("\n"))
}

fn main() -> ExitCode {
    match run() {
        Ok(output) => {
            println!("{output}");
            ExitCode::SUCCESS
        }
        Err(message) => {
            eprintln!("{message}");
            ExitCode::FAILURE
        }
    }
}
