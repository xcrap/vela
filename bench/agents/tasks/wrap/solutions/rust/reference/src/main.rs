//! Wraps the text of a file to a given width.

use std::process::ExitCode;

struct Options {
    path: String,
    width: usize,
}

/// A width from 1 to 200, digits only.
fn limit(value: &str) -> Option<usize> {
    if value.is_empty() || !value.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    value.parse().ok().filter(|n| (1..=200).contains(n))
}

fn options() -> Result<Options, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [path, width] = args.as_slice() else {
        return Err("usage: app FILE WIDTH".into());
    };
    let width = limit(width).ok_or("WIDTH must be from 1 to 200")?;
    Ok(Options { path: path.clone(), width })
}

/// Reports whether a word can follow the text of a line.
fn fits(line: &str, word: &str, width: usize) -> bool {
    line.chars().count() + 1 + word.chars().count() <= width
}

/// Adds a word to the open line. A line that has no room for the word is
/// moved to the finished lines and the word opens the next one. Without an
/// open line, the word starts a paragraph.
fn place(lines: &mut Vec<String>, line: &mut String, word: &str, width: usize) {
    if line.is_empty() {
        if !lines.is_empty() {
            lines.push(String::new());
        }
        line.push_str(word);
    } else if fits(line, word, width) {
        line.push(' ');
        line.push_str(word);
    } else {
        lines.push(std::mem::replace(line, word.to_string()));
    }
}

/// Joins the lines of each paragraph and breaks them again at the width.
fn wrap(data: &str, width: usize) -> String {
    let mut lines = Vec::new();
    let mut line = String::new();
    let mut start = 0;
    let mut blank = true;
    for (i, byte) in data.bytes().enumerate() {
        if byte == b' ' || byte == b'\n' {
            if i > start {
                place(&mut lines, &mut line, &data[start..i], width);
                blank = false;
            }
            start = i + 1;
        }
        if byte == b'\n' {
            // A blank line closes the paragraph.
            if blank && !line.is_empty() {
                lines.push(std::mem::take(&mut line));
            }
            blank = true;
        }
    }
    if start < data.len() {
        place(&mut lines, &mut line, &data[start..], width);
    }
    if !line.is_empty() {
        lines.push(line);
    }
    lines.join("\n")
}

fn run() -> Result<String, String> {
    let chosen = options()?;
    let data = std::fs::read_to_string(&chosen.path).map_err(|e| format!("{}: {e}", chosen.path))?;
    Ok(wrap(&data, chosen.width))
}

fn main() -> ExitCode {
    match run() {
        Ok(wrapped) => {
            if !wrapped.is_empty() {
                println!("{wrapped}");
            }
            ExitCode::SUCCESS
        }
        Err(message) => {
            eprintln!("{message}");
            ExitCode::FAILURE
        }
    }
}
