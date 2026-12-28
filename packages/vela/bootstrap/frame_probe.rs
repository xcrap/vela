// Feed the real seed and stage-1 frame writers the same frame and stack
// words. The allocator comparison separately covers the full register IR.
#[cfg(not(vela_bootstrap))]
use std::fmt::Write;

struct Frame {
    saved: Vec<u8>,
    bytes: usize,
    calls: bool,
}

mod frames {
    include!("../src/arm/frames.rs");

    #[cfg(vela_bootstrap)]
    pub(super) fn rejected_inputs() {
        // A bad frame or a short buffer must fail before writing anything.
        for (size, saved, capacity) in [
            (16, &[19, 20][..], 799),
            (0, &[], 0),
            (15, &[], 800),
            (49168, &[], 800),
            (16, &[18], 800),
            (16, &[29], 800),
            (16, &[20, 20], 800),
            (16, &[28, 19], 800),
            (16, &[19; 11], 800),
        ] {
            for restore in [0, 1] {
                let mut out = [0x55; 816];
                // SAFETY: lend at most 800 bytes, leaving a guard at both ends.
                let used = unsafe {
                    vela_arm_frame_code(
                        size,
                        1,
                        restore,
                        saved.as_ptr(),
                        saved.len(),
                        out[8..].as_mut_ptr(),
                        capacity,
                    )
                };
                assert_eq!(used, usize::MAX);
                assert_eq!(out, [0x55; 816]);
            }
        }
    }
}

fn probe(bytes: usize, calls: bool, saved: Vec<u8>) {
    let frame = Frame {
        saved,
        bytes,
        calls,
    };
    let mut out = String::new();
    frame.prologue(&mut out);
    assert_eq!(out.matches("str xzr, [sp]").count(), bytes / 4096);
    frame.epilogue(&mut out);
    assert!(out.ends_with("    ret\n"));
    // A leaf with a 32752-byte frame and no saved registers reaches the
    // last immediate offset at slot 1 and needs indexed addressing at 2.
    let words = [0, 1, 2, 2039].map(|slot| frame.stack_word(slot));
    println!("{bytes} {calls} {:?} {words:?} {out:?}", frame.saved);
}

fn main() {
    #[cfg(vela_bootstrap)]
    frames::rejected_inputs();
    for calls in [false, true] {
        // Cover every legal page and tail size and vary register pressure.
        for n in 0..=3072 {
            probe(n * 16, calls, (19..19 + (n % 11) as u8).collect());
        }
        for bytes in [0, 16, 4080, 4096, 4112, 32752, 32768, 49136, 49152] {
            for count in 0..=10 {
                probe(bytes, calls, (19..19 + count).collect());
            }
            probe(bytes, calls, vec![19, 25, 28]);
        }
    }
}
