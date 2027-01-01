//! Shared pieces of the rivals: reading, walking and buffered output.
use memmap2::Mmap;
use std::fs::File;
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};

/// A file's bytes, mapped when that is cheaper than copying.
pub enum Input {
    Owned(Vec<u8>),
    Mapped(Mmap),
}

impl std::ops::Deref for Input {
    type Target = [u8];
    fn deref(&self) -> &[u8] {
        match self {
            Input::Owned(v) => v,
            Input::Mapped(m) => m,
        }
    }
}

pub fn read(path: &Path) -> io::Result<Input> {
    std::fs::read(path).map(Input::Owned)
}

/// The caller promises that nobody truncates the file while it is in use.
pub fn map(path: &Path) -> io::Result<Input> {
    let file = File::open(path)?;
    if file.metadata()?.len() == 0 {
        return Ok(Input::Owned(Vec::new()));
    }
    unsafe { Mmap::map(&file) }.map(Input::Mapped)
}

/// Read a small file into a reused buffer, without asking for its size first.
pub fn read_into(path: &Path, buffer: &mut Vec<u8>) -> io::Result<()> {
    buffer.clear();
    File::open(path)?.read_to_end(buffer).map(|_| ())
}

/// Regular files below a folder, in byte order within each folder.
pub fn walk(folder: &Path, found: &mut Vec<PathBuf>) -> io::Result<()> {
    let mut entries = std::fs::read_dir(folder)?.collect::<io::Result<Vec<_>>>()?;
    entries.sort_unstable_by_key(|e| e.file_name());
    for entry in entries {
        let kind = entry.file_type()?;
        if kind.is_dir() {
            walk(&entry.path(), found)?;
        } else if kind.is_file() {
            found.push(entry.path());
        }
    }
    Ok(())
}

pub fn decimal(out: &mut Vec<u8>, value: u64) {
    write!(out, "{value}").unwrap();
}

/// Write everything at once. The buffer already holds the whole answer.
pub fn finish(out: &[u8]) -> io::Result<()> {
    let mut stdout = io::stdout().lock();
    stdout.write_all(out)?;
    stdout.flush()
}
