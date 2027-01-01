// Rust rivals for streaming input and output. "std" is idiomatic: a 128 KiB
// BufReader, one reused line from read_until, and a BufWriter. "tuned" reads
// into one buffer by hand and scans whole blocks with the memchr crate.
use memchr::{memchr, memchr_iter, memmem, memrchr};
use std::fs::File;
use std::io::{self, BufRead, BufReader, BufWriter, Read, Write};

const SIZE: usize = 128 << 10;

fn number(text: &[u8]) -> u64 {
    assert!(!text.is_empty());
    let mut n = 0u64;
    for &c in text {
        let d = c.wrapping_sub(b'0');
        assert!(d < 10);
        n = n.wrapping_mul(10).wrapping_add(d as u64);
    }
    n
}

fn column(line: &[u8]) -> u64 {
    let a = memchr(b'\t', line).unwrap() + 1;
    let b = a + memchr(b'\t', &line[a..]).unwrap() + 1;
    let c = b + memchr(b'\t', &line[b..]).unwrap();
    number(&line[b..c])
}

fn open(path: &str) -> Box<dyn Read> {
    if path == "/dev/stdin" { Box::new(io::stdin().lock()) } else { Box::new(File::open(path).unwrap()) }
}

fn std_lines(path: &str, mut each: impl FnMut(&[u8])) -> u64 {
    let mut input = BufReader::with_capacity(SIZE, open(path));
    let (mut line, mut count) = (Vec::new(), 0);
    loop {
        line.clear();
        if input.read_until(b'\n', &mut line).unwrap() == 0 { return count; }
        if line.last() == Some(&b'\n') { line.pop(); }
        count += 1;
        each(&line);
    }
}

// Blocks of whole lines from one buffer. Only the last can lack an LF.
fn blocks(path: &str, mut each: impl FnMut(&[u8])) {
    let mut input = open(path);
    let mut buffer = vec![0u8; SIZE];
    let mut used = 0;
    loop {
        if used == buffer.len() { buffer.resize(used * 2, 0); }
        let got = input.read(&mut buffer[used..]).unwrap();
        if got == 0 { break; }
        let fresh = used;
        used += got;
        if let Some(i) = memrchr(b'\n', &buffer[fresh..used]) {
            let cut = fresh + i + 1;
            each(&buffer[..cut]);
            buffer.copy_within(cut..used, 0);
            used -= cut;
        }
    }
    if used != 0 { each(&buffer[..used]); }
}

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let tuned = a[1] == "tuned";
    match a[2].as_str() {
        "count" if tuned => {
            let mut input = open(&a[3]);
            let mut buffer = vec![0u8; SIZE];
            let (mut count, mut last) = (0, b'\n');
            loop {
                let got = input.read(&mut buffer).unwrap();
                if got == 0 { break; }
                count += memchr_iter(b'\n', &buffer[..got]).count() as u64;
                last = buffer[got - 1];
            }
            println!("{}", count + (last != b'\n') as u64);
        }
        "count" => println!("{}", std_lines(&a[3], |_| {})),
        "sum" if tuned => {
            let mut sum = 0u64;
            blocks(&a[3], |data| {
                let mut at = 0;
                while at < data.len() {
                    let end = memchr(b'\n', &data[at..]).map_or(data.len(), |i| at + i);
                    sum = sum.wrapping_add(column(&data[at..end]));
                    at = end + 1;
                }
            });
            println!("{sum}");
        }
        "sum" => {
            let mut sum = 0u64;
            std_lines(&a[3], |line| sum = sum.wrapping_add(column(line)));
            println!("{sum}");
        }
        "filter" => {
            let find = memmem::Finder::new(&a[4]);
            let mut kept = 0u64;
            let mut out = BufWriter::with_capacity(SIZE, File::create(&a[5]).unwrap());
            if tuned {
                blocks(&a[3], |data| {
                    let mut at = 0;
                    while let Some(i) = find.find(&data[at..]) {
                        let start = memrchr(b'\n', &data[at..at + i]).map_or(at, |j| at + j + 1);
                        let end = memchr(b'\n', &data[at + i..]).map_or(data.len(), |j| at + i + j);
                        out.write_all(&data[start..end]).unwrap();
                        out.write_all(b"\n").unwrap();
                        kept += 1;
                        if end == data.len() { break; }
                        at = end + 1;
                    }
                });
            } else {
                std_lines(&a[3], |line| {
                    if find.find(line).is_some() {
                        kept += 1;
                        out.write_all(line).unwrap();
                        out.write_all(b"\n").unwrap();
                    }
                });
            }
            out.flush().unwrap();
            println!("{kept}");
        }
        "copy" if tuned => {
            let (mut input, mut out) = (open(&a[3]), File::create(&a[4]).unwrap());
            let mut buffer = vec![0u8; 1 << 20];
            let mut total = 0;
            loop {
                let got = input.read(&mut buffer).unwrap();
                if got == 0 { break; }
                out.write_all(&buffer[..got]).unwrap();
                total += got;
            }
            println!("{total}");
        }
        "copy" => println!("{}", std::fs::copy(&a[3], &a[4]).unwrap()),
        "cat" if tuned => {
            let (mut input, mut out) = (open(&a[3]), io::stdout().lock());
            let mut buffer = vec![0u8; 1 << 20];
            loop {
                let got = input.read(&mut buffer).unwrap();
                if got == 0 { break; }
                // The descriptor itself. Stdout would look for line ends.
                let mut raw = std::mem::ManuallyDrop::new(unsafe { <File as std::os::fd::FromRawFd>::from_raw_fd(1) });
                raw.write_all(&buffer[..got]).unwrap();
            }
            out.flush().unwrap();
        }
        "cat" => { io::copy(&mut open(&a[3]), &mut io::stdout().lock()).unwrap(); }
        "emit" if tuned => {
            let mut out = BufWriter::with_capacity(SIZE, io::stdout().lock());
            for i in 0..a[3].parse::<u64>().unwrap() {
                let (mut text, mut at, mut n) = ([b'\n'; 21], 20, i);
                loop {
                    at -= 1;
                    text[at] = b'0' + (n % 10) as u8;
                    n /= 10;
                    if n == 0 { break; }
                }
                out.write_all(&text[at..]).unwrap();
            }
            out.flush().unwrap();
        }
        "emit" => for i in 0..a[3].parse::<u64>().unwrap() { println!("{i}"); },
        mode => panic!("unknown mode {mode}"),
    }
}
