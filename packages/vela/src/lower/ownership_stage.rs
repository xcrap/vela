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
}

impl Ctx<'_> {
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
