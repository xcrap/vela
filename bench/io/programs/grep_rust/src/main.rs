// The strongest Rust counterpart of ../grep.vel that we could write: readdir
// types, openat below the open directory, one reused buffer and the memchr
// crate. Same options, order, output and exit status.
//   grep_rust [-n] [-c] [-l] PATTERN [PATH], or --files PATH to list the files
use memchr::{memchr, memchr_iter, memmem::Finder, memrchr};
use std::ffi::{CStr, CString};
use std::io::Write;

#[derive(Clone, Copy, PartialEq)]
enum Show { Lines, Numbered, Count, Names, Files }

struct Search<'a> {
    finder: Finder<'a>,
    size: usize,
    show: Show,
    path: Vec<u8>,
    data: Vec<u8>,
    out: Vec<u8>,
    found: u64,
    errors: u64,
}

fn flush(out: &mut Vec<u8>) {
    std::io::stdout().lock().write_all(out).unwrap();
    out.clear();
}

impl Search<'_> {
    fn problem(&mut self) {
        let error = std::io::Error::last_os_error();
        eprintln!("grep: {}: {error}", String::from_utf8_lossy(&self.path));
        self.errors += 1;
    }

    fn file(&mut self, folder: i32, name: &CStr) {
        if self.show == Show::Files {
            self.found += 1;
            self.out.extend_from_slice(&self.path);
            self.out.push(b'\n');
            if self.out.len() >= 65536 { flush(&mut self.out) }
            return;
        }
        let mut used = 0;
        unsafe {
            let fd = libc::openat(folder, name.as_ptr(), libc::O_RDONLY | libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NONBLOCK);
            if fd < 0 { return self.problem() }
            loop {
                if used == self.data.len() { self.data.resize(used * 2, 0) }
                let n = libc::read(fd, self.data[used..].as_mut_ptr().cast(), self.data.len() - used);
                if n < 0 { self.problem(); libc::close(fd); return }
                if n == 0 { break }
                used += n as usize;
            }
            libc::close(fd);
        }
        self.lines(used);
    }

    fn lines(&mut self, used: usize) {
        let data = &self.data[..used];
        let Some(mut at) = self.finder.find(data) else { return };
        let (path, out) = (&self.path, &mut self.out);
        if self.show == Show::Names {
            self.found += 1;
            out.extend_from_slice(path);
            out.push(b'\n');
            return;
        }
        if self.show != Show::Count && memchr(0, data).is_some() {
            self.found += 1;
            out.extend_from_slice(b"Binary file ");
            out.extend_from_slice(path);
            out.extend_from_slice(b" matches\n");
            return;
        }
        let (mut found, mut next, mut line) = (0u64, 0, 1);
        loop {
            found += 1;
            let stop = memchr(b'\n', &data[at + self.size..]).map_or(used, |k| at + self.size + k);
            if self.show != Show::Count {
                let start = memrchr(b'\n', &data[next..at]).map_or(next, |k| next + k + 1);
                out.extend_from_slice(path);
                out.push(b':');
                if self.show == Show::Numbered {
                    line += memchr_iter(b'\n', &data[next..start]).count();
                    write!(out, "{line}:").unwrap();
                    line += 1;
                }
                out.extend_from_slice(&data[start..stop]);
                out.push(b'\n');
            }
            next = stop + 1;
            if next >= used { break }
            match self.finder.find(&data[next..]) { Some(k) => at = next + k, None => break }
        }
        if self.show == Show::Count {
            out.extend_from_slice(path);
            writeln!(out, ":{found}").unwrap();
        }
        self.found += found;
        if out.len() >= 65536 { flush(out) }
    }

    fn folder(&mut self, parent: i32, name: &CStr) {
        let mut entries: Vec<(CString, bool)> = Vec::new();
        unsafe {
            let fd = libc::openat(parent, name.as_ptr(), libc::O_RDONLY | libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_CLOEXEC);
            if fd < 0 { return self.problem() }
            let dir = libc::fdopendir(fd);
            if dir.is_null() { self.problem(); libc::close(fd); return }
            loop {
                let e = libc::readdir(dir);
                if e.is_null() { break }
                let name = CStr::from_ptr((*e).d_name.as_ptr());
                if name.to_bytes() == b"." || name.to_bytes() == b".." { continue }
                match (*e).d_type {
                    libc::DT_REG => entries.push((name.to_owned(), false)),
                    libc::DT_DIR => entries.push((name.to_owned(), true)),
                    _ => {}
                }
            }
            entries.sort_unstable();
            let end = self.path.len();
            if self.path.last() != Some(&b'/') { self.path.push(b'/') }
            let base = self.path.len();
            for (name, folder) in &entries {
                self.path.truncate(base);
                self.path.extend_from_slice(name.to_bytes());
                if *folder { self.folder(fd, name) } else { self.file(fd, name) }
            }
            self.path.truncate(end);
            libc::closedir(dir);
        }
    }
}

fn main() {
    let mut show = Show::Lines;
    let mut rest = Vec::new();
    for a in std::env::args().skip(1) {
        match a.as_str() {
            "-n" => show = Show::Numbered,
            "-c" => show = Show::Count,
            "-l" => show = Show::Names,
            "--files" => { show = Show::Files; rest.push("x".into()) }
            _ => rest.push(a),
        }
    }
    let pattern = rest[0].clone();
    let root = rest.get(1).cloned().unwrap_or(".".into());
    let mut s = Search { finder: Finder::new(pattern.as_bytes()), size: pattern.len(), show, path: root.clone().into_bytes(),
                         data: vec![0; 1 << 20], out: Vec::with_capacity(1 << 17), found: 0, errors: 0 };
    let name = CString::new(root.clone()).unwrap();
    if std::fs::symlink_metadata(&root).is_ok_and(|m| m.is_file()) { s.file(libc::AT_FDCWD, &name) } else { s.folder(libc::AT_FDCWD, &name) }
    flush(&mut s.out);
    std::process::exit(if s.errors != 0 { 2 } else if s.found == 0 { 1 } else { 0 });
}
