use super::*;

#[cfg(vela_bootstrap)]
#[repr(C)]
struct StackWord {
    base: usize,
    offset: usize,
}

#[cfg(vela_bootstrap)]
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_stack_word")]
    fn vela_arm_stack_word(slot: usize, calls: usize, bytes: usize, saved: usize) -> StackWord;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_frame_code")]
    fn vela_arm_frame_code(
        bytes: usize,
        calls: usize,
        restore: usize,
        saved: *const u8,
        count: usize,
        out: *mut u8,
        capacity: usize,
    ) -> usize;
}

#[cfg(vela_bootstrap)]
impl Frame {
    pub(super) fn stack_word(&self, slot: usize) -> (&'static str, usize) {
        // SAFETY: the Vela helper only accepts and returns machine words.
        let word =
            unsafe { vela_arm_stack_word(slot, self.calls as usize, self.bytes, self.saved.len()) };
        let base = match word.base {
            29 => "x29",
            31 => "sp",
            _ => unreachable!("invalid Vela stack base"),
        };
        (base, word.offset)
    }

    pub(super) fn prologue(&self, out: &mut String) {
        self.frame_code(out, false);
    }

    pub(super) fn epilogue(&self, out: &mut String) {
        self.frame_code(out, true);
    }

    fn frame_code(&self, out: &mut String, restore: bool) {
        // Five register pairs and at most twelve 4096-byte probes.
        let mut buf = [0; 800];
        // SAFETY: Vela borrows two disjoint byte slices for this call only.
        let used = unsafe {
            vela_arm_frame_code(
                self.bytes,
                self.calls as usize,
                restore as usize,
                self.saved.as_ptr(),
                self.saved.len(),
                buf.as_mut_ptr(),
                buf.len(),
            )
        };
        assert!(used <= buf.len(), "invalid Vela frame");
        out.push_str(std::str::from_utf8(&buf[..used]).expect("ASCII frame code"));
    }
}

#[cfg(not(vela_bootstrap))]
impl Frame {
    pub(super) fn stack_word(&self, slot: usize) -> (&'static str, usize) {
        // A non-leaf sets x29 before saving registers. A leaf has no
        // frame record, so walk back over spills, locals and saved pairs.
        let (base, saved) = if self.calls {
            ("x29", 16)
        } else {
            ("sp", self.bytes + self.saved.len().div_ceil(2) * 16)
        };
        (base, saved + slot * 8)
    }

    pub(super) fn prologue(&self, out: &mut String) {
        if self.calls {
            writeln!(out, "    stp x29, x30, [sp, #-16]!\n    mov x29, sp").unwrap();
        }
        for pair in self.saved.chunks(2) {
            let x = pair[0];
            let y = pair.get(1).map(|r| format!("x{r}")).unwrap_or("xzr".into());
            writeln!(out, "    stp x{x}, {y}, [sp, #-16]!").unwrap();
        }
        let mut size = self.bytes;
        while size >= 4096 {
            writeln!(out, "    sub sp, sp, #1, lsl #12\n    str xzr, [sp]").unwrap();
            size -= 4096;
        }
        if size != 0 {
            writeln!(out, "    sub sp, sp, #{size}").unwrap();
        }
    }

    pub(super) fn epilogue(&self, out: &mut String) {
        let size = self.bytes % 4096;
        if size != 0 {
            writeln!(out, "    add sp, sp, #{size}").unwrap();
        }
        if self.bytes >= 4096 {
            writeln!(out, "    add sp, sp, #{}, lsl #12", self.bytes / 4096).unwrap();
        }
        for pair in self.saved.chunks(2).rev() {
            let x = pair[0];
            let y = pair.get(1).map(|r| format!("x{r}")).unwrap_or("xzr".into());
            writeln!(out, "    ldp x{x}, {y}, [sp], #16").unwrap();
        }
        if self.calls {
            writeln!(out, "    ldp x29, x30, [sp], #16").unwrap();
        }
        writeln!(out, "    ret").unwrap();
    }
}
