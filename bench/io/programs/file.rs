// Two Rust rivals for whole-file reads. "std" uses std::fs. "pread" is
// tuned by hand: one open, fstat, a pread of size + 1 and close per file,
// into uninitialized memory, with no end-of-file probe.
use std::ffi::{c_char, c_int, c_void, CString};
use std::fs;
use std::mem::MaybeUninit;

extern "C" {
    fn open(path: *const c_char, flags: c_int, ...) -> c_int;
    fn fstat(fd: c_int, out: *mut Stat) -> c_int;
    fn pread(fd: c_int, buf: *mut c_void, count: usize, at: i64) -> isize;
    fn pwrite(fd: c_int, buf: *const c_void, count: usize, at: i64) -> isize;
    fn close(fd: c_int) -> c_int;
}

#[repr(C)]
struct Stat {
    dev: i32,
    mode: u16,
    links: u16,
    rest: [u64; 11],
    size: i64,
    tail: [u64; 5],
}

const LIMIT: usize = 1 << 30; // One Darwin transfer is at most INT_MAX bytes.

unsafe fn tuned(path: &str, out: &mut Vec<u8>) {
    let name = CString::new(path).unwrap();
    let fd = open(name.as_ptr(), 0x1000000);
    assert!(fd >= 0, "open {path}");
    let mut st = MaybeUninit::<Stat>::uninit();
    assert_eq!(fstat(fd, st.as_mut_ptr()), 0);
    let size = st.assume_init().size as usize;
    out.clear();
    out.reserve_exact(size + 1);
    let mut got = 0;
    loop {
        let want = (out.capacity() - got).min(LIMIT);
        let n = pread(fd, out.as_mut_ptr().add(got) as *mut c_void, want, got as i64);
        assert!(n >= 0, "read {path}");
        got += n as usize;
        out.set_len(got);
        if n == 0 || got == size {
            break;
        }
        if got == out.capacity() {
            out.reserve(size.max(4096));
        }
    }
    close(fd);
}

fn sample(data: &[u8]) -> u64 {
    if data.is_empty() {
        return 1;
    }
    let n = data.len();
    n as u64 + data[0] as u64 + data[n / 2] as u64 * 256 + data[n - 1] as u64 * 65536
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let repeat: u64 = args[3].parse().unwrap();
    let list = fs::read_to_string(&args[2]).unwrap();
    let paths: Vec<&str> = list.lines().collect();
    let mut sum = 0u64;
    match args[1].as_str() {
        "std" => for _ in 0..repeat { for p in &paths { sum += sample(&fs::read(p).unwrap()); } },
        "pread" => for _ in 0..repeat { for p in &paths {
            let mut data = Vec::new();
            unsafe { tuned(p, &mut data) };
            sum += sample(&data);
        } },
        "reuse" => {
            let mut data = Vec::new();
            for _ in 0..repeat { for p in &paths {
                unsafe { tuned(p, &mut data) };
                sum += sample(&data);
            } }
        }
        "text" => for _ in 0..repeat { for p in &paths {
            let text = fs::read_to_string(p).unwrap();
            sum += text.len() as u64 + text.as_bytes()[text.len() / 2] as u64;
        } },
        "textpread" => for _ in 0..repeat { for p in &paths {
            let mut data = Vec::new();
            unsafe { tuned(p, &mut data) };
            let text = String::from_utf8(data).unwrap();
            sum += text.len() as u64 + text.as_bytes()[text.len() / 2] as u64;
        } },
        "write" => for p in &paths {
            let body = fs::read(p).unwrap();
            for _ in 0..repeat { fs::write(&args[4], &body).unwrap(); }
            sum += sample(&fs::read(&args[4]).unwrap());
        },
        "pwrite" => for p in &paths {
            let body = fs::read(p).unwrap();
            let name = CString::new(args[4].as_str()).unwrap();
            for _ in 0..repeat { unsafe {
                let fd = open(name.as_ptr(), 0x1000601, 0o600 as c_int);
                assert!(fd >= 0);
                let mut done = 0;
                while done < body.len() {
                    let n = pwrite(fd, body.as_ptr().add(done) as *const c_void, (body.len() - done).min(LIMIT), done as i64);
                    assert!(n > 0);
                    done += n as usize;
                }
                close(fd);
            } }
            sum += sample(&fs::read(&args[4]).unwrap());
        },
        _ => panic!("unknown mode"),
    }
    println!("{sum}");
}
