// Stage 1. Vela consumes the punctuation of constants, enums and match arms.
// Rust owns the names, values and arm bodies.
use super::*;

#[allow(improper_ctypes)]
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_constant")]
    fn vela_parse_constant(
        r: &mut Reader<Const>,
        at: Test<Const>,
        require: Test<Const>,
        newline: Step<Const>,
        name: Step<Const>,
        value: Step<Const>,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_enum")]
    fn vela_parse_enum(
        r: &mut Reader<Enum>,
        at: Test<Enum>,
        take: Test<Enum>,
        require: Test<Enum>,
        newline: Step<Enum>,
        name: Step<Enum>,
        case: Step<Enum>,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_arms")]
    fn vela_parse_arms(
        r: &mut Reader<Arms>,
        at: Test<Arms>,
        take: Test<Arms>,
        require: Test<Arms>,
        newline: Step<Arms>,
        begin: Step<Arms>,
        case: Step<Arms>,
        body: Step<Arms>,
    ) -> usize;
}

struct Arms {
    depth: usize,
    list: Vec<Arm>,
}

pub(super) extern "C" fn constant(r: &mut Reader<Unit>) -> usize {
    r.read(|p, u| {
        u.consts.push(p.constant()?);
        Ok(())
    })
}

pub(super) extern "C" fn variants(r: &mut Reader<Unit>) -> usize {
    r.read(|p, u| {
        u.enums.push(p.variants()?);
        Ok(())
    })
}

extern "C" fn constant_name(r: &mut Reader<Const>) -> usize {
    r.read(|p, c| {
        c.pos = p.peek().pos;
        c.name = p.name()?;
        Ok(())
    })
}

extern "C" fn value(r: &mut Reader<Const>) -> usize {
    r.read(|p, c| {
        c.value = p.expr()?;
        Ok(())
    })
}

extern "C" fn enum_name(r: &mut Reader<Enum>) -> usize {
    r.read(|p, e| {
        e.pos = p.peek().pos;
        e.name = p.name()?;
        Ok(())
    })
}

extern "C" fn enum_case(r: &mut Reader<Enum>) -> usize {
    r.read(|p, e| {
        e.cases.push((p.peek().pos, p.name()?));
        Ok(())
    })
}

extern "C" fn begin_arm(r: &mut Reader<Arms>) -> usize {
    let pos = r.parser.peek().pos;
    r.out.list.push(Arm { pos, cases: Vec::new(), body: Vec::new() });
    1
}

impl Arms {
    fn last(&mut self) -> &mut Arm {
        self.list.last_mut().expect("an arm begins before its parts")
    }
}

extern "C" fn arm_case(r: &mut Reader<Arms>) -> usize {
    r.read(|p, arms| {
        arms.last().cases.push((p.peek().pos, p.name()?));
        Ok(())
    })
}

extern "C" fn arm_body(r: &mut Reader<Arms>) -> usize {
    r.read(|p, arms| {
        arms.last().body = p.block(arms.depth)?;
        Ok(())
    })
}

impl Parser<'_> {
    fn constant(&mut self) -> Res<Const> {
        let empty = Const { pos: 0, name: String::new(), value: Expr(0, E::Num(0)) };
        let mut r = Reader::new(self, empty);
        // SAFETY: the parser and unfinished constant outlive all callbacks.
        match unsafe { vela_parse_constant(&mut r, at, require, newline, constant_name, value) } {
            0 => r.finish(),
            1 => self.reserved_name(),
            _ => self.expected(names::NEWLINE),
        }
    }

    fn variants(&mut self) -> Res<Enum> {
        let mut r = Reader::new(self, Enum { pos: 0, name: String::new(), cases: Vec::new() });
        // SAFETY: the parser and unfinished enum outlive all callbacks.
        match unsafe { vela_parse_enum(&mut r, at, take, require, newline, enum_name, enum_case) } {
            0 => r.finish(),
            1 => self.reserved_name(),
            _ => self.expected(names::SEPARATOR),
        }
    }

    pub(in crate::parse) fn arms(&mut self, depth: usize) -> Res<Vec<Arm>> {
        let mut r = Reader::new(self, Arms { depth, list: Vec::new() });
        // SAFETY: the parser and unfinished arms outlive all callbacks.
        match unsafe {
            vela_parse_arms(&mut r, at, take, require, newline, begin_arm, arm_case, arm_body)
        } {
            0 => Ok(r.finish()?.list),
            1 => self.expected("'}'"),
            2 => self.qualified_arm(),
            3 => self.expected(names::ARM_END),
            _ => self.expected(names::LAST_ARM),
        }
    }
}
