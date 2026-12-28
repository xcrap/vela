use std::collections::BTreeMap;
use std::process::ExitCode;

struct Booking<'a> {
    room: &'a str,
    start: u32,
    end: u32,
}

fn two_digits(text: &str) -> Option<u32> {
    if text.len() != 2 || !text.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    text.parse().ok()
}

/// Minutes since midnight, up to 24:00.
fn minutes(text: &str) -> Option<u32> {
    let (hour, minute) = text.split_once(':')?;
    let (hour, minute) = (two_digits(hour)?, two_digits(minute)?);
    let time = hour * 60 + minute;
    (minute < 60 && time <= 24 * 60).then_some(time)
}

fn is_room(text: &str) -> bool {
    (1..=16).contains(&text.len())
        && text.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit())
}

fn parse(line: &str) -> Result<Booking<'_>, &'static str> {
    let fields: Vec<&str> = line.split(' ').collect();
    let [room, start, end] = fields[..] else {
        return Err("expected a room, a start and an end");
    };
    if !is_room(room) {
        return Err("bad room name");
    }
    // With end after start, only an end can be 24:00.
    let start = minutes(start).ok_or("bad start time")?;
    let end = minutes(end).ok_or("bad end time")?;
    if end <= start {
        return Err("the end must be later than the start");
    }
    Ok(Booking { room, start, end })
}

/// Joins periods that overlap or touch.
fn merge(mut periods: Vec<(u32, u32)>) -> Vec<(u32, u32)> {
    periods.sort_unstable();
    let mut merged: Vec<(u32, u32)> = Vec::new();
    for (start, end) in periods {
        match merged.last_mut() {
            Some(last) if start <= last.1 => last.1 = last.1.max(end),
            _ => merged.push((start, end)),
        }
    }
    merged
}

fn clock(time: u32) -> String {
    format!("{:02}:{:02}", time / 60, time % 60)
}

fn run() -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [path] = args.as_slice() else {
        return Err("usage: app FILE".into());
    };
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;

    let mut rooms: BTreeMap<&str, Vec<(u32, u32)>> = BTreeMap::new();
    for (index, line) in text.split('\n').enumerate() {
        if line.is_empty() {
            continue;
        }
        let booking = parse(line).map_err(|e| format!("line {}: {e}", index + 1))?;
        rooms.entry(booking.room).or_default().push((booking.start, booking.end));
    }
    for (room, periods) in rooms {
        let merged = merge(periods);
        let busy: u32 = merged.iter().map(|(start, end)| end - start).sum();
        print!("{room} {busy}");
        for (start, end) in merged {
            print!(" {}-{}", clock(start), clock(end));
        }
        println!();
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
