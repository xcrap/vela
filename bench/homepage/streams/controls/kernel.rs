// Collect decoded strings for kernel.c, which hashes them in batches.
const ROOM: usize = 1 << 16;
const COUNT: usize = 1024;

extern "C" {
    fn control_fold(text: *mut u8, size: u64, ends: *const u64, count: u64) -> u64;
}

struct Kernel {
    // Eight bytes for the length, the strings and 16 spare bytes.
    text: Box<[u64; ROOM / 8 + 4]>,
    ends: Box<[u64; COUNT]>,
    used: usize,
    size: usize,
}

impl Default for Kernel {
    fn default() -> Self {
        Kernel { text: Box::new([0; ROOM / 8 + 4]), ends: Box::new([0; COUNT]), used: 0, size: 0 }
    }
}

impl Kernel {
    #[inline]
    fn add(&mut self, s: &str, sum: &mut Wrapping<u64>) {
        if s.len() > ROOM {
            *sum += hash(s);
            return;
        }
        if self.size + s.len() > ROOM || self.used == COUNT {
            self.flush(sum);
        }
        // The check above leaves room for the string after the length.
        unsafe {
            let to = self.text.as_mut_ptr().cast::<u8>().add(8 + self.size);
            std::ptr::copy_nonoverlapping(s.as_ptr(), to, s.len());
        }
        self.size += s.len();
        self.ends[self.used] = self.size as u64;
        self.used += 1;
    }

    fn flush(&mut self, sum: &mut Wrapping<u64>) {
        let (size, used) = (self.size as u64, self.used as u64);
        *sum += unsafe { control_fold(self.text.as_mut_ptr().cast(), size, self.ends.as_ptr(), used) };
        self.used = 0;
        self.size = 0;
    }
}
