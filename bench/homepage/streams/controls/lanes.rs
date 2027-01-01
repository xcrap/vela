// Control for the serde_json driver. Fold several long strings at a time.
//
// Strings without escapes borrow the document and stay valid. serde_json reuses
// one scratch buffer for escaped strings, so those are copied into a small
// arena first. Short strings are folded at once.
const BASIS: u64 = 14695981039346656037;
const PRIME: u64 = 1099511628211;
const COUNT: usize = 8;
const CUT: usize = 32;
const ROOM: usize = 1024;
const ARENA: usize = 1 << 16;

struct Lanes {
    spans: Vec<(*const u8, usize)>,
    arena: Vec<u8>,
}

impl Default for Lanes {
    fn default() -> Self {
        Lanes { spans: Vec::with_capacity(ROOM), arena: Vec::with_capacity(ARENA) }
    }
}

fn fold(s: &[u8], h: u64) -> u64 {
    s.iter().fold(h, |h, &b| (h ^ u64::from(b)).wrapping_mul(PRIME))
}

impl Lanes {
    /// The bytes must stay in place until the next flush.
    unsafe fn borrowed(&mut self, s: &str, sum: &mut Wrapping<u64>) {
        if s.len() < CUT {
            *sum += fold(s.as_bytes(), BASIS);
            return;
        }
        self.spans.push((s.as_ptr(), s.len()));
        if self.spans.len() == ROOM {
            self.flush(sum);
        }
    }

    fn copied(&mut self, s: &str, sum: &mut Wrapping<u64>) {
        if s.len() < CUT || s.len() > ARENA {
            *sum += fold(s.as_bytes(), BASIS);
            return;
        }
        if self.arena.len() + s.len() > ARENA {
            self.flush(sum);
        }
        // The arena never grows past its capacity, so earlier spans stay valid.
        let start = self.arena.len();
        self.arena.extend_from_slice(s.as_bytes());
        self.spans.push((self.arena[start..].as_ptr(), s.len()));
        if self.spans.len() == ROOM {
            self.flush(sum);
        }
    }

    fn flush(&mut self, sum: &mut Wrapping<u64>) {
        let mut p = [std::ptr::null::<u8>(); COUNT];
        let mut left = [0usize; COUNT];
        let mut h = [BASIS; COUNT];
        let mut next = self.spans.iter();
        let mut live = 0;
        while live < COUNT {
            let Some(&(at, size)) = next.next() else { break };
            p[live] = at;
            left[live] = size;
            live += 1;
        }
        while live == COUNT {
            let n = left.iter().copied().min().unwrap();
            for i in 0..n {
                for k in 0..COUNT {
                    // Every live span has at least n bytes left.
                    h[k] = (h[k] ^ u64::from(unsafe { *p[k].add(i) })).wrapping_mul(PRIME);
                }
            }
            for k in 0..COUNT {
                p[k] = unsafe { p[k].add(n) };
                left[k] -= n;
            }
            let mut k = 0;
            while k < live {
                if left[k] != 0 {
                    k += 1;
                    continue;
                }
                *sum += h[k];
                if let Some(&(at, size)) = next.next() {
                    (p[k], left[k], h[k]) = (at, size, BASIS);
                } else {
                    live -= 1;
                    (p[k], left[k], h[k]) = (p[live], left[live], h[live]);
                }
            }
        }
        for k in 0..live {
            *sum += fold(unsafe { std::slice::from_raw_parts(p[k], left[k]) }, h[k]);
        }
        self.spans.clear();
        self.arena.clear();
    }
}
