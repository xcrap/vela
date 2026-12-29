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
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_cleanup_calls")]
    fn vela_cleanup_calls(
        owners: *const u64,
        len: usize,
        boundary: usize,
        transfer: u64,
        plan: *mut u8,
        capacity: usize,
    ) -> usize;
}

pub(in super::super) fn can_move(binding: &Binding, declared: usize, depth: usize) -> bool {
    let (kind, writable) = expr_stage::access(binding);
    // The classification functions take scalar words only.
    unsafe { vela_can_move(kind, writable, declared, depth) == 1 }
}

pub(in super::super) fn iteration(binding: &Binding, write: bool) -> u8 {
    let (kind, writable) = expr_stage::access(binding);
    let code = unsafe { vela_iteration(kind, writable, write.into()) };
    u8::try_from(code).expect("invalid Vela iteration decision")
}

// The symbol and optional stride in each record come from Vela. The
// register or immediate itself stays in the host, keyed by its input slot.
fn cleanup_calls(
    code: &mut Vec<Inst>,
    mut end: usize,
    mark: usize,
    transfer: Option<Val>,
    owner: impl Fn(usize) -> DropAction,
) {
    if end <= mark {
        return;
    }
    const WIDTH: usize = 32;
    const RECORD: usize = 24;
    let transfer = match transfer {
        None => 0,
        Some(Reg(r)) => r as u64 + 1,
        Some(Imm(_)) => unreachable!("heap return without a register"),
    };
    let mut owners = [[0u64; 2]; WIDTH];
    let mut operands = [Imm(0); WIDTH];
    let mut plan = [[0u8; RECORD]; WIDTH];
    while end > mark {
        let start = end.saturating_sub(WIDTH);
        let boundary = mark.saturating_sub(start);
        let len = end - start;
        for i in boundary..len {
            let (kind, ptr) = match owner(start + i) {
                DropAction::Release(p) => (b'T', p),
                DropAction::Free(p) => (b'F', p),
                DropAction::Dict(p) => (b'D', p),
                DropAction::WordMap(p) => (b'H', p),
                DropAction::Strings(p) => (b'S', p),
                DropAction::Vector(p, 1) => (b'U', p),
                DropAction::Vector(p, 8) => (b'V', p),
                DropAction::Vector(..) => unreachable!("unknown vector stride"),
                DropAction::Rows(p) => (b'R', p),
                DropAction::Socket(p) => (b'N', p),
                DropAction::Reactor(p) => (b'A', p),
            };
            let handle = if let Reg(r) = ptr { r as u64 + 1 } else { 0 };
            owners[i] = [kind.into(), handle];
            operands[i] = ptr;
        }
        // SAFETY: disjoint stack slices borrowed for one call. The input
        // length is in words and the output capacity is in bytes.
        let used = unsafe {
            vela_cleanup_calls(
                owners.as_ptr().cast(),
                2 * len,
                boundary,
                transfer,
                plan.as_mut_ptr().cast(),
                WIDTH * RECORD,
            )
        };
        assert!(used <= len - boundary, "invalid Vela cleanup length");
        for call in &plan[..used] {
            let slot = usize::from(call[0]);
            assert!((boundary..len).contains(&slot), "invalid Vela cleanup slot");
            let name = std::str::from_utf8(&call[3..3 + usize::from(call[2])])
                .expect("invalid Vela cleanup symbol");
            let ptr = operands[slot];
            let args = match call[1] {
                0 => vec![ptr],
                stride @ (1 | 8) => vec![ptr, Imm(stride.into())],
                _ => unreachable!("invalid Vela cleanup stride"),
            };
            code.push(Call(None, name.into(), args));
        }
        end = start;
    }
}

impl Ctx<'_> {
    pub(in super::super) fn cleanup_except(&mut self, mark: usize, transfer: Option<Val>) {
        cleanup_calls(&mut self.code, self.drops.len(), mark, transfer, |i| {
            self.drops[i]
        });
    }

    pub(in super::super) fn release_temps(&mut self, mark: usize) {
        cleanup_calls(&mut self.code, self.temps.len(), mark, None, |i| {
            DropAction::Release(self.temps[i])
        });
    }

    pub(in super::super) fn finish(&mut self, mark: usize) {
        self.release_temps(mark);
        self.temps.truncate(mark);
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
