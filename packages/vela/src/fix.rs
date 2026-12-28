// vela fix FILE [--write]. Preview or apply the exact edits from a check.
use crate::inspect::text::{clean, PATH};
use crate::project::Project;
use crate::recover::{self, file::File, Options};
use crate::{lower, report};
use std::fs;
use std::io::{IsTerminal, Write};
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};

const CONTEXT: usize = 3;

pub fn run(args: &[String]) -> Result<u8, String> {
    let (file, write) = match args {
        [file] if !file.starts_with('-') => (file, false),
        [flag, file] | [file, flag] if flag == "--write" && !file.starts_with('-') => (file, true),
        _ => return Err("usage: vela fix FILE [--write]".into()),
    };
    // Any text can be given to the checker, but only Vela source may change.
    if Path::new(file).extension().is_none_or(|e| e != "vel") {
        return Err(format!("vela fix changes only .vel files, not {file}"));
    }
    let mut project = Project::new();
    let checked = project
        .load(file)
        .and_then(|_| lower::lower(&project.funcs, &project.records, &project.names, false, false, false));
    let Err(error) = checked else {
        println!("OK  {}  (nothing to fix)", clean(file, PATH));
        return Ok(0);
    };
    let Some(mut outcome) = recover::run(file, Options { executable: false, trusted: false }) else {
        report::alone(&project, error, false);
        return Ok(1);
    };
    let changed: Vec<&File> = outcome.files.iter().filter(|f| f.fixed != f.original).collect();
    let fixes = outcome.diagnostics.iter().filter(|d| d.fix.is_some()).count();
    if write {
        apply(file, &changed)?;
    }
    let mut out = String::new();
    for f in &changed {
        diff(f, &mut out);
    }
    // patch needs the exact text. A person at a terminal must not get bytes
    // from the file that control it.
    if std::io::stdout().is_terminal() {
        out = out.lines().map(|line| clean(line, usize::MAX) + "\n").collect();
    }
    std::io::stdout().write_all(out.as_bytes()).map_err(|e| e.to_string())?;
    let count = |n: usize, what: &str, more: &str| format!("{n} {what}{}", if n == 1 { "" } else { more });
    let applied = format!("{} in {}", count(fixes, "fix", "es"), count(changed.len(), "file", "s"));
    if fixes == 0 {
        eprintln!("No exact fixes");
    } else if write {
        eprintln!("Applied {applied}");
    } else {
        eprintln!("{applied}. Apply with: vela fix {} --write", clean(file, PATH));
    }
    // The ordinary check of the corrected text decides whether it is right.
    let mut project = Project::new();
    project.overlay = changed.iter().map(|f| (f.path.clone(), f.fixed.clone())).collect();
    let checked = project
        .load(file)
        .and_then(|_| lower::lower(&project.funcs, &project.records, &project.names, false, false, false));
    let Err(error) = checked else { return Ok(0) };
    if write && fixes != 0 {
        // Report the rest at their places in the new text.
        let Some(rest) = recover::run(file, Options { executable: false, trusted: false }) else {
            report::alone(&project, error, false);
            return Ok(1);
        };
        outcome = rest;
    } else {
        outcome.diagnostics.retain(|d| d.fix.is_none());
    }
    if outcome.diagnostics.is_empty() {
        report::alone(&project, error, false);
        return Ok(1);
    }
    eprintln!("{} left to resolve", count(outcome.diagnostics.len(), "error", "s"));
    report::show(&outcome, file, 0, false);
    Ok(1)
}

// Check every file and write every new text beside it before the first one is
// replaced. The loader accepts modules only beside the entry or in its
// packages folder. Confirm that here as well, since a link could lead anywhere.
fn apply(entry: &str, files: &[&File]) -> Result<(), String> {
    let link = |path: &Path| fs::symlink_metadata(path).map(|m| m.file_type().is_symlink());
    if link(Path::new(entry)).map_err(|e| format!("{entry}: {e}"))? {
        return Err(format!("{entry} is a link. Run vela fix on the file it names"));
    }
    let main = fs::canonicalize(entry).map_err(|e| format!("{entry}: {e}"))?;
    let root = main.parent().ok_or("the entry has no folder")?;
    for file in files {
        let refuse = |why: &str| Err(format!("{} {why}. Nothing was changed", file.shown));
        let folder = file.path.parent().unwrap_or(root);
        let inside = folder == root || folder.parent() == Some(&root.join("packages"));
        if !inside || fs::canonicalize(&file.path).ok().as_ref() != Some(&file.path) {
            return refuse("is outside this project");
        }
        if fs::read_to_string(&file.path).ok().as_ref() != Some(&file.original) {
            return refuse("changed during the check");
        }
        // Replacing a file needs no permission for the file itself and gives
        // the new text to only one of its names.
        if fs::OpenOptions::new().write(true).open(&file.path).is_err() {
            return refuse("is read-only");
        }
        if fs::metadata(&file.path).is_ok_and(|m| m.nlink() > 1) {
            return refuse("has a second name, a hard link that would keep the old text");
        }
    }
    let edits: Vec<_> = files.iter().map(|f| (f.path.as_path(), f.original.as_str(), f.fixed.as_str())).collect();
    replace(&edits).map_err(|(at, e, stuck)| {
        let shown = |path: &Path| files.iter().find(|f| f.path == path).map_or("", |f| f.shown.as_str());
        let after = match stuck.as_slice() {
            [] => "Nothing was changed".into(),
            _ => format!("These files were changed and could not be restored: {}", stuck.iter().map(|p| shown(p)).collect::<Vec<_>>().join(", ")),
        };
        format!("{}: {e}. {after}", shown(at))
    })
}

type Failed<'a> = (&'a Path, std::io::Error, Vec<&'a Path>);

// Replace the old text of every file with its new one, or of none. An error
// names the files that could not get their old text back.
fn replace<'a>(edits: &[(&'a Path, &str, &str)]) -> Result<(), Failed<'a>> {
    let mut ready = Vec::new();
    for (i, (path, _, new)) in edits.iter().enumerate() {
        match stage(path, i, new) {
            Ok(temp) => ready.push(temp),
            Err(e) => {
                discard(&ready);
                return Err((path, e, Vec::new()));
            }
        }
    }
    for (i, (path, ..)) in edits.iter().enumerate() {
        if let Err(e) = fs::rename(&ready[i], path) {
            discard(&ready[i..]);
            let mut stuck = Vec::new();
            for (k, (path, old, _)) in edits[..i].iter().enumerate() {
                let restored = stage(path, k, old).and_then(|temp| fs::rename(&temp, path).inspect_err(|_| discard(&[temp])));
                if restored.is_err() {
                    stuck.push(*path);
                }
            }
            return Err((path, e, stuck));
        }
    }
    Ok(())
}

fn stage(path: &Path, number: usize, text: &str) -> std::io::Result<PathBuf> {
    let temp = path.with_file_name(format!(".vela-fix-{}-{number}.tmp", std::process::id()));
    let mode = fs::metadata(path)?.permissions();
    let mut out = fs::OpenOptions::new().create_new(true).write(true).open(&temp)?;
    let done = out.write_all(text.as_bytes()).and_then(|_| fs::set_permissions(&temp, mode));
    done.inspect_err(|_| discard(&[temp.clone()])).map(|_| temp)
}

fn discard(temps: &[PathBuf]) {
    for temp in temps {
        let _ = fs::remove_file(temp);
    }
}

#[test]
fn a_failed_replacement_restores_the_others() {
    let root = std::env::temp_dir().join(format!("vela-fix-test-{}", std::process::id()));
    fs::create_dir_all(root.join("c/full")).unwrap();
    let [a, b, c] = ["a", "b", "c"].map(|name| root.join(name));
    fs::write(&a, "1").unwrap();
    fs::write(&b, "2").unwrap();
    // A file cannot replace a folder.
    let (at, _, stuck) = replace(&[(&a, "1", "x"), (&b, "2", "y"), (&c, "3", "z")]).unwrap_err();
    assert_eq!((at, stuck.len()), (c.as_path(), 0));
    assert_eq!((fs::read_to_string(&a).unwrap(), fs::read_to_string(&b).unwrap()), ("1".into(), "2".into()));
    assert_eq!(fs::read_dir(&root).unwrap().count(), 3);
    assert!(replace(&[(&a, "1", "x"), (&b, "2", "y")]).is_ok());
    assert_eq!((fs::read_to_string(&a).unwrap(), fs::read_to_string(&b).unwrap()), ("x".into(), "y".into()));
    fs::remove_dir_all(&root).unwrap();
}

enum Line<'a> {
    Same(&'a str),
    Old(&'a str),
    New(&'a str),
}

// Edits record which original bytes survive, so whole unchanged lines are
// known without searching for a common subsequence.
fn diff(file: &File, out: &mut String) {
    let old: Vec<&str> = file.original.split_inclusive('\n').collect();
    let mut lines = Vec::new();
    let mut next = 0;
    // Removed lines come before the added ones they became.
    let mut at = 0;
    for (text, origin) in file.fixed.split_inclusive('\n').zip(file.unchanged_lines()) {
        match origin {
            Some(k) => {
                lines.splice(at..at, old[next..k].iter().map(|s| Line::Old(s)));
                lines.push(Line::Same(text));
                at = lines.len();
                next = k + 1;
            }
            None => lines.push(Line::New(text)),
        }
    }
    lines.splice(at..at, old[next..].iter().map(|s| Line::Old(s)));

    *out += &format!("--- {0}\n+++ {0}\n", file.shown);
    let changes: Vec<usize> = (0..lines.len()).filter(|&i| !matches!(lines[i], Line::Same(_))).collect();
    let mut i = 0;
    // The lines before a hunk, in the old and in the new text.
    let (mut a, mut b, mut done) = (0, 0, 0);
    while i < changes.len() {
        let first = i;
        while i + 1 < changes.len() && changes[i + 1] - changes[i] <= 2 * CONTEXT {
            i += 1;
        }
        let span = changes[first].saturating_sub(CONTEXT)..(changes[i] + CONTEXT + 1).min(lines.len());
        let count = |lines: &[Line], new: bool| {
            lines.iter().filter(|l| if new { !matches!(l, Line::Old(_)) } else { !matches!(l, Line::New(_)) }).count()
        };
        a += count(&lines[done..span.start], false);
        b += count(&lines[done..span.start], true);
        done = span.start;
        let (n, m) = (count(&lines[span.clone()], false), count(&lines[span.clone()], true));
        *out += &format!("@@ -{},{n} +{},{m} @@\n", a + usize::from(n > 0), b + usize::from(m > 0));
        for line in &lines[span] {
            let (mark, text) = match line {
                Line::Same(s) => (' ', s),
                Line::Old(s) => ('-', s),
                Line::New(s) => ('+', s),
            };
            out.push(mark);
            *out += text;
            if !text.ends_with('\n') {
                *out += "\n\\ No newline at end of file\n";
            }
        }
        i += 1;
    }
}
