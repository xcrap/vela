use super::*;

impl Asm<'_> {
    // A freestanding linker may place the trap's section outside the ±1 MiB
    // range of a conditional branch, even for a short function.
    pub(super) fn far_traps(&self) -> bool {
        self.long_branches || self.target == Target::Freestanding
    }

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
        if self.far_traps()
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
        generate_with_branches(&[f], Target::Darwin, far).unwrap()
    };
    assert!(emit(7, false).contains("b.ne Ltrap"));
    for (mask, far) in [(0, false), (u64::MAX, false), (0x105, false), (7, true)] {
        let text = emit(mask, far);
        assert!(text.contains("    and "));
        assert!(!text.contains("    tst "));
    }
}

#[test]
fn freestanding_traps_can_be_linked_far_from_their_callers() {
    let f = Function {
        name: crate::runtime::symbol("start"),
        regs: 3,
        storage: 0,
        code: vec![
            Arg(0, 0),
            Bin(1, And, Reg(0), Imm(7)),
            Guard(Ne, Reg(1), Imm(0), "bad bits"),
            FunctionAddress(2, "start".into()),
            Call(None, "vx_ext_osExit".into(), vec![Imm(1)]),
            Return(Some(Reg(2))),
        ],
    };
    let text = generate_freestanding(&[f]).unwrap();
    assert!(text.contains(".section .text._vx_user.start,"));
    assert!(text.contains(":lo12:_vx_user.start"));
    assert!(text.contains("    bl _vx_ext_osExit"));
    assert!(text.contains("    b Ltrap0\n1:"));
    assert!(text.contains(".section .text.Ltrap0,"));
    assert!(text.contains(".section .rodata.Lstr0,"));
    assert!(text.contains(":lo12:Lstr0"));
    assert!(!text.contains("@PAGE") && !text.contains("_vx_retain:"));
}
