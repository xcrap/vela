use std::process::ExitCode;

struct Frame {
    line: String,
    end: usize,
}

fn main() -> ExitCode {
    match run() {
        Ok(lines) => {
            for line in lines {
                println!("{line}");
            }
            ExitCode::SUCCESS
        }
        Err(message) => {
            eprintln!("{message}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<Vec<String>, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [path] = args.as_slice() else {
        return Err("usage: app FILE".into());
    };
    let source = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    let message = decode(&source)?;
    let mut lines = Vec::new();
    let mut start = 0;
    while start < message.len() {
        let next =
            frame(&message, start).map_err(|e| format!("frame at offset {start}: {e}"))?;
        lines.push(next.line);
        start = next.end;
    }
    Ok(lines)
}

fn decode(source: &str) -> Result<Vec<u8>, String> {
    let mut digits = Vec::new();
    for c in source.chars().filter(|c| !matches!(c, ' ' | '\n')) {
        let value = c.to_digit(16).ok_or("FILE may only hold hexadecimal digits")?;
        digits.push(value as u8);
    }
    if digits.len() % 2 == 1 {
        return Err("FILE holds an odd number of digits".into());
    }
    Ok(digits.chunks(2).map(|pair| pair[0] * 16 + pair[1]).collect())
}

/// Check the frame at `start` and describe it. `end` is the start of the next one.
fn frame(message: &[u8], start: usize) -> Result<Frame, String> {
    let &[kind, size, ref rest @ ..] = &message[start..] else {
        return Err("cut short".into());
    };
    let size = size as usize;
    if rest.len() < size + 1 {
        return Err("cut short".into());
    }
    let payload = &rest[..size];
    let sum = payload.iter().fold(kind.wrapping_add(size as u8), |sum, b| sum.wrapping_add(*b));
    if sum != rest[size] {
        return Err("wrong checksum".into());
    }

    let line = match kind {
        1 => labelled("text", &plain(payload)?),
        2 => labelled("number", &number(payload)?),
        3 => {
            let digits: String = payload.iter().map(|b| format!("{b:02x}")).collect();
            labelled(&format!("raw {size}"), &digits)
        }
        _ => return Err("unknown type".into()),
    };
    Ok(Frame { line, end: start + size + 3 })
}

fn labelled(label: &str, value: &str) -> String {
    if value.is_empty() {
        return label.into();
    }
    format!("{label} {value}")
}

fn plain(payload: &[u8]) -> Result<String, String> {
    if !payload.iter().all(|b| (0x20..=0x7f).contains(b)) {
        return Err("text holds a control or non-ASCII byte".into());
    }
    Ok(payload.iter().map(|&b| b as char).collect())
}

fn number(payload: &[u8]) -> Result<String, String> {
    if payload.is_empty() || payload.len() > 8 {
        return Err("a number needs 1 to 8 bytes".into());
    }
    let value = payload.iter().fold(0u64, |value, &b| value << 8 | u64::from(b));
    Ok(value.to_string())
}
