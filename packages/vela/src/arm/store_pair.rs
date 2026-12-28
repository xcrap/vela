use super::*;

impl Asm<'_> {
    // At this point any bounds checks still needed are explicit IR operations.
    // Never combine across a guard or other intervening instruction.
    pub(super) fn store_pair(&mut self, ops: &[Inst]) -> bool {
        let [StoreWord(Reg(a), Imm(i), Reg(u)), StoreWord(Reg(b), Imm(j), Reg(v)), ..] = *ops
        else {
            return false;
        };
        // STP encodes a signed seven-bit word displacement.
        if a != b || i > 63 || j != i + 1 {
            return false;
        }
        let [Home::Cpu(ptr), Home::Cpu(x), Home::Cpu(y)] = [a, u, v].map(|r| self.frame.homes[r])
        else {
            return false;
        };
        line!(self, "    stp x{x}, x{y}, [x{ptr}, #{}]", i * 8);
        true
    }
}

#[test]
fn adjacent_stores_require_identical_base_and_encodable_start() {
    fn emit(base: usize, first: u64, next: u64, gap: bool) -> String {
        let mut code = vec![Arg(0, 0), Arg(1, 1), Arg(2, 2), Arg(3, 3)];
        code.push(StoreWord(Reg(0), Imm(first), Reg(2)));
        if gap {
            code.push(Guard(Eq, Reg(1), Imm(0), "invalid index".into()));
        }
        code.push(StoreWord(Reg(base), Imm(next), Reg(3)));
        code.push(Return(None));
        let f = Function {
            name: "store".into(),
            regs: 4,
            storage: 0,
            code,
        };
        generate_with_branches(&[f], Target::Darwin, false, &mut |_| None).unwrap()
    }
    for start in [0, 1, 63] {
        assert!(emit(0, start, start + 1, false)
            .lines()
            .any(|s| s.contains("stp x")
                && s.contains("[x")
                && s.ends_with(&format!("#{}]", start * 8))));
    }
    for (base, first, next, gap) in [
        (0, 0, 1, true),
        (1, 0, 1, false),
        (0, 64, 65, false),
        (0, 5, 5, false),
        (0, 2, 4, false),
    ] {
        assert_eq!(emit(base, first, next, gap).matches("    str x").count(), 2);
    }
}
