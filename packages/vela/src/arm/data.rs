// Keep sections, alignment, length headers and the trailing NUL in the
// caller. This writer feeds literal and diagnostic bytes to the assembler.
#[cfg(vela_bootstrap)]
pub(super) fn emit(out: &mut String, bytes: &[u8]) {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_data")]
        fn vela_arm_data(src: *const u8, len: usize, out: *mut u8, capacity: usize) -> usize;
    }
    // Eight 24-byte rows, with ten prefix bytes and up to four bytes per value.
    let mut buffer = [0; 8 * (10 + 24 * 4)];
    for batch in bytes.chunks(8 * 24) {
        // SAFETY: the two disjoint slices are borrowed only during this call.
        let n = unsafe {
            vela_arm_data(batch.as_ptr(), batch.len(), buffer.as_mut_ptr(), buffer.len())
        };
        assert!((1..=buffer.len()).contains(&n));
        out.push_str(std::str::from_utf8(&buffer[..n]).expect("ASCII data directives"));
    }
}

#[cfg(not(vela_bootstrap))]
pub(super) fn emit(out: &mut String, bytes: &[u8]) {
    use std::fmt::Write;
    for chunk in bytes.chunks(24) {
        out.push_str("    .byte ");
        for b in chunk {
            write!(out, "{b},").unwrap()
        }
        out.pop();
        out.push('\n');
    }
}
