// The seed and stage 1 consume identical physical homes. Keep constants
// intact, including all bits of a stored binary64 or a large unsigned index.
use super::*;

#[cfg(vela_bootstrap)]
impl Asm<'_> {
    pub(super) fn operand(&self, value: Val) -> (u8, u64) {
        match value {
            Imm(n) => (b'#', n),
            Reg(r) => match self.frame.homes[r] {
                Home::Cpu(x) => (b'x', x.into()),
                Home::Fpu(d) => (b'd', d.into()),
                Home::Stack(offset) => (b's', offset as u64),
            },
        }
    }

    pub(super) fn memory(&mut self, inst: &Inst) {
        extern "C" {
            #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_memory")]
            fn vela_arm_memory(
                op: u64,
                kinds: u64,
                base: u64,
                index: u64,
                data: u64,
                out: *mut u8,
                capacity: usize,
            ) -> usize;
        }
        let (op, base, index, data) = match *inst {
            Load(r, base, i) => (b'b', base, i, Reg(r)),
            LoadWord(r, base, i) => (b'w', base, i, Reg(r)),
            Store(base, i, v) => (b'B', base, i, v),
            StoreWord(base, i, v) => (b'W', base, i, v),
            Length(r, base) => (b'L', base, Imm(0), Reg(r)),
            Address(r, n) => (b'A', Imm((self.frame.base + n) as u64), Imm(0), Reg(r)),
            Zero(base, size) => (b'Z', base, Imm(size as u64), Imm(0)),
            _ => unreachable!(),
        };
        let (a, base) = self.operand(base);
        let (b, index) = self.operand(index);
        let (c, data) = self.operand(data);
        let kinds = u32::from_le_bytes([a, b, c, 0]);
        // Three synthesized constants (up to 120 bytes each) and one access.
        let mut bytes = [0; 400];
        // SAFETY: the emitter borrows the bounded scratch buffer only for this call.
        let n = unsafe {
            vela_arm_memory(
                op.into(),
                kinds.into(),
                base,
                index,
                data,
                bytes.as_mut_ptr(),
                bytes.len(),
            )
        };
        assert!(n <= bytes.len(), "invalid Vela memory operation {inst:?}");
        self.out
            .push_str(std::str::from_utf8(&bytes[..n]).expect("ASCII memory code"));
    }
}

#[cfg(not(vela_bootstrap))]
impl Asm<'_> {
    pub(super) fn memory(&mut self, inst: &Inst) {
        match *inst {
            Length(r, a) => {
                let x = self.read(a, 0);
                let d = self.dst(r);
                line!(self, "    ldur x{d}, [x{x}, #-8]");
                self.write(r, d)
            }
            Address(r, n) => {
                let d = self.dst(r);
                let offset = self.frame.base + n;
                if offset <= 4095 {
                    line!(self, "    add x{d}, sp, #{offset}")
                } else {
                    self.literal(0, offset as u64);
                    line!(self, "    add x{d}, sp, x0")
                }
                self.write(r, d)
            }
            Load(r, base, i) | LoadWord(r, base, i) => {
                let d = self.dst(r);
                let x = self.read(base, 0);
                if let (LoadWord(..), Imm(k @ 0..=4095)) = (inst, i) {
                    if let Home::Fpu(fp) = self.frame.homes[r] {
                        line!(self, "    ldr d{fp}, [x{x}, #{}]", k * 8);
                    } else {
                        line!(self, "    ldr x{d}, [x{x}, #{}]", k * 8);
                        self.write(r, d);
                    }
                    return;
                }
                let y = self.read(i, 1);
                if matches!(inst, LoadWord(..)) {
                    if let Home::Fpu(fp) = self.frame.homes[r] {
                        line!(self, "    ldr d{fp}, [x{x}, x{y}, lsl #3]");
                        return;
                    }
                    line!(self, "    ldr x{d}, [x{x}, x{y}, lsl #3]");
                } else {
                    line!(self, "    ldrb w{d}, [x{x}, x{y}]");
                }
                self.write(r, d)
            }
            Store(base, i, v) | StoreWord(base, i, v) => {
                let x = self.read(base, 0);
                if let (StoreWord(..), Imm(k @ 0..=4095)) = (inst, i) {
                    if let Reg(r) = v {
                        if let Home::Fpu(fp) = self.frame.homes[r] {
                            line!(self, "    str d{fp}, [x{x}, #{}]", k * 8);
                            return;
                        }
                    }
                    let z = self.read(v, 2);
                    line!(self, "    str x{z}, [x{x}, #{}]", k * 8);
                    return;
                }
                let y = self.read(i, 1);
                if let StoreWord(_, _, Reg(r)) = *inst {
                    if let Home::Fpu(fp) = self.frame.homes[r] {
                        line!(self, "    str d{fp}, [x{x}, x{y}, lsl #3]");
                        return;
                    }
                }
                let z = self.read(v, 2);
                if matches!(inst, StoreWord(..)) {
                    line!(self, "    str x{z}, [x{x}, x{y}, lsl #3]")
                } else {
                    line!(self, "    strb w{z}, [x{x}, x{y}]")
                }
            }
            Zero(base, n) if n <= 64 && n % 8 == 0 => {
                let x = self.read(base, 0);
                for i in 0..n / 16 {
                    line!(self, "    stp xzr, xzr, [x{x}, #{}]", i * 16);
                }
                if n % 16 != 0 {
                    line!(self, "    str xzr, [x{x}, #{}]", n - 8);
                }
            }
            Zero(base, n) => {
                self.mov(0, base);
                self.literal(1, n as u64);
                line!(self, "    bl _bzero")
            }
            _ => unreachable!(),
        }
    }
}
