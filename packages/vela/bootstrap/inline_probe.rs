// Run the real inliner on both sides of each policy bound. Dump the resulting
// IR so the driver also checks register snapshots, guards and label remapping.
#![allow(dead_code)]
#[path = "../src/ir.rs"]
mod ir;
#[path = "../src/opt/shallow.rs"]
mod shallow;
#[path = "../src/opt/small_calls.rs"]
mod small_calls;

use ir::{Inst::*, Op::*, Val::*, *};
use std::collections::BTreeMap;

fn fresh(next: &mut usize) -> usize {
    let n = *next;
    *next += 1;
    n
}

fn function(name: &str, code: Vec<Inst>) -> Function {
    Function {
        name: name.into(),
        code,
        regs: 2,
        storage: 0,
    }
}

fn helper(name: &str, size: usize) -> Function {
    let mut code = vec![
        Arg(0, 0),
        Guard(Eq, Reg(0), Imm(0), "invalid index".into()),
        Load(1, Reg(0), Imm(0)),
    ];
    code.resize(size - 1, Copy(1, Reg(1)));
    code.push(Return(Some(Reg(1))));
    function(name, code)
}

fn check(mut functions: Vec<Function>, sites: &[&str], expected: usize) {
    let mut code = vec![Arg(0, 0)];
    for &name in sites {
        code.push(Call(Some(0), name.into(), vec![Reg(0)]));
    }
    code.push(Return(Some(Reg(0))));
    functions.push(function("caller", code));
    small_calls::small_calls(&mut functions);
    let code = &functions.last().unwrap().code;
    let inlined = code.iter().filter(|op| matches!(op, Guard(..))).count();
    assert_eq!(inlined, expected);
    for f in &functions {
        print!("{} {} {:?} ", f.name, f.regs, f.code);
    }
    println!();
}

fn main() {
    for size in [71, 72, 73, 129] {
        for regs in [127, 128, 129] {
            let mut f = helper("read", size);
            f.regs = regs;
            check(vec![f], &["read"], usize::from(size <= 72 && regs <= 128));
        }
    }
    // The diagnostic should agree with both implementations of the policy.
    let mut f = helper("read", 4);
    assert!(matches!(small_calls::refusal(&f), Some(small_calls::Refusal::Budget)));
    f.storage = 1;
    assert!(small_calls::refusal(&f).is_none());
    check(vec![f], &["read"], 0);

    // Non-byte leaves, effects and indirect calls must stay out of line.
    for (inst, allowed) in [
        (Copy(1, Reg(0)), false),
        (Store(Reg(0), Imm(0), Imm(7)), true),
    ] {
        let mut f = helper("step", 4);
        f.code[2] = inst;
        f.code[3] = Return(Some(Reg(0)));
        assert_eq!(matches!(small_calls::refusal(&f), Some(small_calls::Refusal::Arithmetic)), !allowed);
        check(vec![f], &["step"], usize::from(allowed));
    }
    for (op, allowed) in [
        (Call(None, "vx_fail".into(), vec![]), true),
        (Call(Some(1), "vx_fail".into(), vec![]), false),
        (Call(None, "other".into(), vec![]), false),
        (Invoke(vec![1], "other".into(), vec![]), false),
        (Indirect(vec![1], Reg(0), vec![], false), false),
        (Print(Reg(1), false), false),
    ] {
        let mut f = helper("step", 4);
        f.code
            .splice(3..3, [Branch(Ne, Reg(1), Imm(0), 0), op, Mark(0)]);
        check(vec![f], &["step"], usize::from(allowed));
    }

    // 3 * 72 leaves 40. A rejected site must not spend that remainder.
    for cost in [39, 40, 41] {
        check(
            vec![helper("a", 72), helper("b", cost)],
            &["a", "a", "a", "b"],
            if cost <= 40 { 4 } else { 3 },
        );
    }
    check(
        vec![helper("a", 72), helper("b", 41), helper("c", 40)],
        &["a", "a", "a", "b", "c", "c"],
        4,
    );

    // Only the function itself can expose a single recursive frame.
    for (calls, bytes) in [(1, false), (2, false), (1, true), (2, true)] {
        let recurse = Invoke(vec![0, 1], "walk".into(), vec![Reg(0)]);
        let mut body = vec![
            Arg(0, 0),
            Branch(Ne, Reg(0), Imm(0), 0),
            Yield(vec![Imm(0), Imm(0)]),
            Mark(0),
        ];
        if bytes {
            body.push(Load(1, Reg(0), Imm(0)));
        }
        body.push(Bin(0, Sub, Reg(0), Imm(1)));
        body.extend(vec![recurse.clone(); calls]);
        body.push(Yield(vec![Reg(0), Reg(1)]));
        let outside = vec![Arg(0, 0), recurse, Yield(vec![Reg(0), Reg(1)])];
        let mut fs = [function("walk", body), function("outside", outside)];
        small_calls::small_calls(&mut fs);
        assert_eq!(fs[0].regs, if calls == 1 { 4 } else { 2 });
        assert!(matches!(
            fs[1].code.as_slice(),
            [Arg(..), Invoke(..), Yield(..)]
        ));
        println!("{} {:?} {:?}", fs[0].regs, fs[0].code, fs[1].code);
    }
}
