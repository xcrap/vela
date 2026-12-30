// Companion module for Vela's scalar-only Wasm target. Use the same crate
// versions and borrowed strings as the pinned Rust worker. Single live input.
use std::cell::{Cell, RefCell};
use aho_corasick::{AhoCorasick, MatchKind};
use serde::Deserialize;

#[link(wasm_import_module = "kernels")]
extern "C" {
    fn runVela(kind: u64, base: u64, len: u64, seed: u64, iters: u64, scratch: u64) -> u64;
    fn foldMatch(h: u64, start: u64, len: u64, number: u64) -> u64;
}

thread_local! {
    static DATA: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
    static OUT: Cell<[u64; 6]> = const { Cell::new([0; 6]) };
}

#[no_mangle]
pub extern "C" fn bench_alloc(len: u32) -> u32 {
    DATA.with_borrow_mut(|bytes| {
        bytes.resize(len as usize, 0);
        bytes.as_mut_ptr() as u32
    })
}
#[no_mangle]
pub extern "C" fn bench_free(_: u32, _: u32) {
    DATA.with_borrow_mut(|bytes| *bytes = Vec::new());
}

#[derive(Deserialize)]
struct Record<'a> {
    id: u64,
    ts: u64,
    lat: u64,
    msg: &'a str,
    level: &'a str,
}

// NEEDLES is copied verbatim by build.sh from the verified workload.
#[no_mangle]
pub extern "C" fn provider(kind: u64, ptr: u64, len: u64, _: u64) -> u64 {
    DATA.with_borrow(|bytes| {
        let start = (ptr - bytes.as_ptr() as u64) as usize;
        let data = &bytes[start..start + len as usize];
        let mut words = [0u64; 6];
        let mut answer = 1;
        match kind {
            2 => {
                let matcher = AhoCorasick::builder().match_kind(MatchKind::LeftmostLongest)
                    .build(NEEDLES).unwrap();
                answer = 0xcbf29ce484222325;
                for hit in matcher.find_iter(data) {
                    // The linked scalar function only evaluates integer operations.
                    answer = unsafe {
                        foldMatch(answer, hit.start() as u64, hit.len() as u64,
                                  hit.pattern().as_usize() as u64)
                    };
                    words[0] += 1;
                }
            }
            3 => {
                let Ok(row) = serde_json::from_slice::<Record>(data) else { return 0 };
                let code = match row.level {
                    "info" => 1, "warn" => 2, "error" => 3, "debug" => 4, _ => 5,
                };
                words = [row.id, row.ts, row.lat, code, row.msg.as_ptr() as u64, row.msg.len() as u64];
            }
            4 | 5 => {
                use sha2::{Digest, Sha256};
                let digest: [u8; 32] = if kind == 4 { *blake3::hash(data).as_bytes() }
                    else { Sha256::digest(data).into() };
                for (word, octets) in words.iter_mut().zip(digest.chunks_exact(8)) {
                    *word = u64::from_le_bytes(octets.try_into().unwrap());
                }
            }
            _ => return 0,
        }
        OUT.with(|cell| cell.set(words));
        answer
    })
}

macro_rules! worker {
    ($name:ident, $kind:literal) => {
        #[no_mangle]
        pub extern "C" fn $name(ptr: u32, len: u32, seed: u32, iters: u32) -> u64 {
            if !DATA.with_borrow(|b| b.as_ptr() as u32 == ptr && b.len() >= len as usize) {
                return 0xdeadbeefdeadbeef;
            }
            // The input stays allocated until the caller frees it. The linked
            // Vela entry takes scalar arguments and reads only this buffer,
            // OUT and the borrowed message ranges reported by provider.
            let scratch = OUT.with(|cell| cell.as_ptr() as u64);
            unsafe { runVela($kind, ptr.into(), len.into(), seed.into(), iters.into(), scratch) }
        }
    };
}
worker!(b_bench_csv_parse, 0);
worker!(b_bench_csv_count, 1);
worker!(b_bench_regex_teddy, 2);
worker!(b_bench_json_ndjson, 3);
worker!(b_bench_blake3, 4);
worker!(b_bench_sha256, 5);
