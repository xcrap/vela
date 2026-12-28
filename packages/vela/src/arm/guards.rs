use super::*;

impl Asm<'_> {
    // A masked value used only by the next zero guard needs no integer
    // destination. Test its bits directly, including both signs of f64 zero.
    pub(super) fn masked_guard(&mut self, ops: &[Inst], refs: &[usize]) -> bool {
        let [Bin(tmp, And, source, Imm(mask)), Guard(op @ (Eq | Ne), Reg(test), Imm(0), why), ..] =
            ops
        else {
            return false;
        };
        // A nonempty low-bit run shorter than 64 bits is encodable as
        // an AArch64 logical immediate. Leave other masks to ordinary ALU.
        if self.long_branches
            || tmp != test
            || refs[*tmp] != 2
            || *mask == 0
            || !mask.wrapping_add(1).is_power_of_two()
        {
            return false;
        }
        let next = self.traps.len();
        let trap = *self.traps.entry(why).or_insert(next);
        let value = self.read(*source, 0);
        line!(self, "    tst x{value}, #{mask}");
        line!(self, "    b.{} Ltrap{trap}", cond(*op));
        true
    }
}

#[test]
fn mask_and_branch_restrictions() {
    let emit = |mask, far| {
        let f = Function {
            name: "check".into(),
            regs: 2,
            storage: 0,
            code: vec![
                Arg(0, 0),
                Bin(1, And, Reg(0), Imm(mask)),
                Guard(Ne, Reg(1), Imm(0), "bad bits"),
                Return(None),
            ],
        };
        generate_with_branches(&[f], false, far).unwrap()
    };
    assert!(emit(7, false).contains("b.ne Ltrap"));
    for (mask, far) in [(0, false), (u64::MAX, false), (0x105, false), (7, true)] {
        let text = emit(mask, far);
        assert!(text.contains("    and "));
        assert!(!text.contains("    tst "));
    }
}
