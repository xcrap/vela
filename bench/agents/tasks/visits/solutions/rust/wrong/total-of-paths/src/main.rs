use std::collections::HashMap;
use std::process::ExitCode;

struct Request {
    path: String,
    status: u64,
    duration: u64,
}

struct Summary {
    path: String,
    hits: u64,
    errors: u64,
    duration: u64,
    longest: u64,
}

fn number(digits: &str) -> Result<u64, String> {
    if digits.len() > 7 || !digits.bytes().all(|b| b.is_ascii_digit()) {
        return Err("expected 1 to 7 digits".into());
    }
    digits.parse().map_err(|_| "expected 1 to 7 digits".into())
}

fn parse(line: &str) -> Result<Request, String> {
    let parts: Vec<&str> = line.split(' ').collect();
    if parts.len() != 3 || parts[0].is_empty() {
        return Err("expected PATH STATUS DURATION".into());
    }
    let status = number(parts[1])?;
    if parts[1].len() != 3 || !(100..=599).contains(&status) {
        return Err("the status is not from 100 to 599".into());
    }
    let duration = number(parts[2])?;
    Ok(Request {
        path: parts[0].to_string(),
        status,
        duration,
    })
}

fn text_line(summary: &Summary) -> String {
    let average = summary.duration / summary.hits;
    format!(
        "{} hits={} errors={} avg={average} max={}",
        summary.path, summary.hits, summary.errors, summary.longest
    )
}

fn json_item(summary: &Summary) -> String {
    let path = summary.path.replace('\\', "\\\\").replace('"', "\\\"");
    let average = summary.duration / summary.hits;
    format!(
        r#"{{"path":"{path}","hits":{},"errors":{},"avg":{average},"max":{}}}"#,
        summary.hits, summary.errors, summary.longest
    )
}

fn run() -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (path, json) = match args.as_slice() {
        [path] => (path, false),
        [path, option] if option == "--json" => (path, true),
        _ => return Err("usage: app FILE [--json]".into()),
    };
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;

    let mut ids: HashMap<String, usize> = HashMap::new();
    let mut summaries: Vec<Summary> = Vec::new();
    let mut total = 0;
    for (i, line) in text.split('\n').enumerate() {
        if line.is_empty() {
            continue;
        }
        let request = parse(line).map_err(|e| format!("line {}: {e}", i + 1))?;
        let id = *ids.entry(request.path.clone()).or_insert(summaries.len());
        if id == summaries.len() {
            summaries.push(Summary {
                path: request.path,
                hits: 0,
                errors: 0,
                duration: 0,
                longest: 0,
            });
        }
        let summary = &mut summaries[id];
        summary.hits += 1;
        if request.status >= 500 {
            summary.errors += 1;
        }
        summary.duration += request.duration;
        summary.longest = summary.longest.max(request.duration);
        total += 1;
    }

    if json {
        let items: Vec<String> = summaries.iter().map(json_item).collect();
        println!(r#"{{"paths":[{}],"total":{}}}"#, items.join(","), items.len());
        return Ok(());
    }
    for summary in &summaries {
        println!("{}", text_line(summary));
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
