//! tree words|count FOLDER NEEDLE [WORKERS]. Output follows path order.
use io_rivals::{decimal, finish, read_into, walk};
use memchr::{memchr, memchr_iter, memmem::Finder};
use rayon::prelude::*;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};

fn search(path: &PathBuf, finder: &Finder, counting: bool, buffer: &mut Vec<u8>, out: &mut Vec<u8>) -> std::io::Result<()> {
    read_into(path, buffer)?;
    let data = &buffer[..];
    let (mut from, mut line, mut hits) = (0, 1u64, 0u64);
    while let Some(at) = data.get(from..).and_then(|rest| finder.find(rest)).map(|i| from + i) {
        let end = memchr(b'\n', &data[at..]).map_or(data.len(), |i| at + i);
        if !counting {
            let mut start = from;
            for i in memchr_iter(b'\n', &data[from..at]) {
                line += 1;
                start = from + i + 1;
            }
            out.extend_from_slice(path.as_os_str().as_bytes());
            out.push(b':');
            decimal(out, line);
            out.push(b':');
            out.extend_from_slice(&data[start..end]);
            out.push(b'\n');
            line += 1;
        }
        hits += 1;
        from = end + 1;
    }
    if counting && hits != 0 {
        out.extend_from_slice(path.as_os_str().as_bytes());
        out.push(b':');
        decimal(out, hits);
        out.push(b'\n');
    }
    Ok(())
}

fn main() -> std::io::Result<()> {
    let args: Vec<String> = std::env::args().collect();
    let counting = args[1] == "count";
    let finder = Finder::new(args[3].as_bytes());
    let mut names = Vec::new();
    walk(Path::new(args[2].trim_end_matches('/')), &mut names)?;
    if let Some(workers) = args.get(4) {
        rayon::ThreadPoolBuilder::new().num_threads(workers.parse().unwrap()).build_global().unwrap();
        // Each chunk keeps one buffer. Results are joined in path order.
        let parts = names.par_chunks(32).map(|chunk| {
            let (mut buffer, mut out) = (Vec::with_capacity(1 << 16), Vec::new());
            for name in chunk {
                search(name, &finder, counting, &mut buffer, &mut out)?;
            }
            Ok(out)
        }).collect::<std::io::Result<Vec<_>>>()?;
        return finish(&parts.concat());
    }
    let (mut buffer, mut out) = (Vec::with_capacity(1 << 16), Vec::with_capacity(1 << 16));
    for name in &names {
        search(name, &finder, counting, &mut buffer, &mut out)?;
    }
    finish(&out)
}
