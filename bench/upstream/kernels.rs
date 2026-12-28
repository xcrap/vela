// The driver supplies a live, aligned, read-only slice, also for length zero.
#[no_mangle]
pub unsafe extern "C" fn rust_vec_sum_i64(ptr: *const u64, n: usize) -> u64 {
    let words = std::slice::from_raw_parts(ptr, n);
    words.iter().fold(0u64, |sum, &x| sum.wrapping_add(x))
}

#[no_mangle]
pub unsafe extern "C" fn rust_u64_to_str(ptr: *const u64, n: usize) -> u64 {
    let mut acc = 0u64;
    for x in std::slice::from_raw_parts(ptr, n) {
        let s = x.to_string();
        let bytes = s.as_bytes();
        acc = (acc ^ bytes.len() as u64).wrapping_mul(0x100000001b3);
        if !bytes.is_empty() {
            let ends = bytes[0] as u64 + bytes[bytes.len() - 1] as u64;
            acc = (acc ^ ends).wrapping_mul(0x100000001b3);
        }
    }
    acc
}

#[no_mangle]
pub extern "C" fn rust_vec_index_write(n: u64) -> u64 {
    let mut v = vec![0u64; 4096];
    for i in 0..n {
        v[((i * 7) & 4095) as usize] = i;
    }
    v[0] ^ v[4095]
}
