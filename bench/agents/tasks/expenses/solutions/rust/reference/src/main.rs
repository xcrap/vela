use std::collections::HashMap;
use std::process::ExitCode;

struct Expense<'a> {
    category: &'a str,
    cents: i64,
}

/// The value of a text that consists of decimal digits only.
fn digits(text: &str) -> Option<i64> {
    if text.is_empty() || !text.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    text.parse().ok()
}

fn is_date(text: &str) -> bool {
    let parts: Vec<&str> = text.split('-').collect();
    let [year, month, day] = parts[..] else {
        return false;
    };
    (year.len(), month.len(), day.len()) == (4, 2, 2)
        && digits(year).is_some()
        && digits(month).is_some_and(|m| (1..=12).contains(&m))
        && digits(day).is_some_and(|d| (1..=31).contains(&d))
}

fn is_category(text: &str) -> bool {
    (1..=20).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_lowercase())
}

fn amount(text: &str) -> Option<i64> {
    let size = text.strip_prefix('-').unwrap_or(text);
    let (whole, fraction) = size.split_once('.')?;
    if whole.len() > 9 || fraction.len() != 2 {
        return None;
    }
    let cents = digits(whole)? * 100 + digits(fraction)?;
    Some(if text.starts_with('-') { -cents } else { cents })
}

fn parse(line: &str) -> Result<Expense<'_>, &'static str> {
    let fields: Vec<&str> = line.split(';').collect();
    let [date, category, value] = fields[..] else {
        return Err("expected three fields");
    };
    if !is_date(date) {
        return Err("bad date");
    }
    if !is_category(category) {
        return Err("bad category");
    }
    let cents = amount(value).ok_or("bad amount")?;
    Ok(Expense { category, cents })
}

fn money(cents: i64) -> String {
    let sign = if cents < 0 { "-" } else { "" };
    let size = cents.abs();
    format!("{sign}{}.{:02}", size / 100, size % 100)
}

fn run() -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [path] = args.as_slice() else {
        return Err("usage: app FILE".into());
    };
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;

    let mut sums: Vec<(&str, i64)> = Vec::new();
    let mut places: HashMap<&str, usize> = HashMap::new();
    let mut total = 0;
    for (index, line) in text.split('\n').enumerate() {
        if line.is_empty() {
            continue;
        }
        let expense = parse(line).map_err(|e| format!("line {}: {e}", index + 1))?;
        let place = *places.entry(expense.category).or_insert_with(|| {
            sums.push((expense.category, 0));
            sums.len() - 1
        });
        sums[place].1 += expense.cents;
        total += expense.cents;
    }
    for (category, cents) in sums {
        println!("{category} {}", money(cents));
    }
    println!("total {}", money(total));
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
