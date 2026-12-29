// Marshal the host's virtual registers and apply the ordered Vela actions.
// Keep both slices on the stack, including the ninth word of Result<Record>.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_ownership")]
    fn vela_ownership(
        fields: *const u8,
        len: usize,
        mode: u64,
        plan: *mut u8,
        capacity: usize,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_can_move")]
    fn vela_can_move(kind: u64, writable: u64, declared: usize, depth: usize) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_iteration")]
    fn vela_iteration(kind: u64, writable: u64, write: u64) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_cleanup")]
    fn vela_cleanup(
        handles: *const u64,
        len: usize,
        boundary: usize,
        transfer: u64,
        plan: *mut u8,
        capacity: usize,
    ) -> usize;
}

// Encode the present binding, including any active loan. Elements,
// ordinary scalars and unavailable names are never transferable.
fn facts(binding: &Binding) -> (u64, u64) {
    use Binding::*;
    let (kind, writable) = match *binding {
        Buffer(.., w) => (b'B', w),
        Vector(Ty::StringVector, _, w) => (b'S', w),
        Vector(.., w) => (b'V', w),
        Rows(.., w) => (b'R', w),
        Dict(_, w) => (b'D', w),
        WordMap(_, w) => (b'H', w),
        Socket(_, w) => (b'N', w),
        Reactor(_, w) => (b'A', w),
        Scalar(Ty::Str | Ty::Blob, ..) => (b'T', false),
        Scalar(..) | Element(..) | Moved | Loaned | Unknown => (b'?', false),
    };
    (kind.into(), writable.into())
}

pub(in super::super) fn can_move(binding: &Binding, declared: usize, depth: usize) -> bool {
    let (kind, writable) = facts(binding);
    // The classification functions take scalar words only.
    unsafe { vela_can_move(kind, writable, declared, depth) == 1 }
}

pub(in super::super) fn iteration(binding: &Binding, write: bool) -> u8 {
    let (kind, writable) = facts(binding);
    let code = unsafe { vela_iteration(kind, writable, write.into()) };
    u8::try_from(code).expect("invalid Vela iteration decision")
}

impl Ctx<'_> {
    pub(in super::super) fn cleanup_except(&mut self, mark: usize, transfer: Option<Val>) {
        // Work backwards in small stack windows, even for thousands of
        // live bindings. A heap buffer always lives in a register.
        const WIDTH: usize = 32;
        let transfer = match transfer {
            None => 0,
            Some(Reg(r)) => r as u64 + 1,
            Some(Imm(_)) => unreachable!("heap return without a register"),
        };
        let mut handles = [0u64; WIDTH];
        let mut plan = [0u8; WIDTH];
        let mut end = self.drops.len();
        while end > mark {
            let start = end.saturating_sub(WIDTH);
            let boundary = mark.saturating_sub(start);
            let len = end - start;
            if transfer != 0 {
                for (i, drop) in self.drops[start..end].iter().enumerate().skip(boundary) {
                    handles[i] = match drop {
                        DropAction::Free(Reg(r)) => *r as u64 + 1,
                        _ => 0,
                    };
                }
            }
            // Vela borrows two disjoint stack slices for this call only.
            let used = unsafe {
                vela_cleanup(
                    handles.as_ptr(),
                    len,
                    boundary,
                    transfer,
                    plan.as_mut_ptr(),
                    plan.len(),
                )
            };
            assert!(used <= len - boundary, "invalid Vela cleanup length");
            for &slot in &plan[..used] {
                let i = usize::from(slot);
                assert!((boundary..len).contains(&i), "invalid Vela cleanup index");
                self.emit_drop(self.drops[start + i]);
            }
            end = start;
        }
    }

    pub(in super::super) fn keep(&mut self, v: Val) {
        self.plan_ownership(std::iter::once((v, true)), 0, b'K');
    }

    pub(super) fn plan_ownership(
        &mut self,
        words: impl ExactSizeIterator<Item = (Val, bool)>,
        dst: R,
        mode: u8,
    ) {
        let mut fields = [0u8; 9];
        let mut source = [Imm(0); 9];
        let len = words.len();
        assert!((1..=fields.len()).contains(&len));
        for (i, (word, managed)) in words.enumerate() {
            source[i] = word;
            fields[i] = u8::from(managed) | (u8::from(word == Reg(dst + i)) << 2);
            if managed && !self.temps.is_empty() {
                // A temporary owns just one reference. Repeated source words
                // must each have a distinct temporary to avoid a retain.
                let prior = (0..i)
                    .filter(|&j| source[j] == word && fields[j] & 2 != 0)
                    .count();
                if self
                    .temps
                    .iter()
                    .filter(|&&v| v == word)
                    .nth(prior)
                    .is_some()
                {
                    fields[i] |= 2;
                }
            }
        }
        let mut plan = [0u8; 6 * 9];
        // Vela borrows two distinct live slices for this call only.
        let used = unsafe {
            vela_ownership(
                fields.as_ptr(),
                len,
                mode.into(),
                plan.as_mut_ptr(),
                plan.len(),
            )
        };
        assert!(
            used <= plan.len() && used % 2 == 0,
            "invalid ownership plan"
        );
        for action in plan[..used].chunks_exact(2) {
            let i = usize::from(action[1]);
            let word = source[..len][i];
            let slot = dst + i;
            match action[0] {
                b'T' => {
                    let index = self.temps.iter().position(|&x| x == word).unwrap();
                    self.temps.remove(index);
                }
                b'+' => self.code.push(Call(None, "vx_retain".into(), vec![word])),
                b'D' => self.drops.push(DropAction::Release(Reg(slot))),
                b'-' => self.release(Reg(slot)),
                b'=' => self.code.push(Copy(slot, word)),
                _ => unreachable!("invalid Vela ownership action"),
            }
        }
    }
}
