// Managed dictionaries own five ordinary three-word vector headers:
// string keys, word keys, values, cached hashes and the sparse index.
// Only this ABI bridge handles addresses. The Vela implementation borrows
// each header separately and owns key insertion, growth and probing.
use crate::ir::{Inst::*, Op, Val::*, *};

const HEADERS: u64 = 5;
const WIDTH: u64 = 24;
const VALUES: u64 = 6; // word offset of the values header

pub fn supported(name: &str) -> bool {
    matches!(name,
        "vx_dict_new" | "vx_dict_reserved" | "vx_dict_free" | "vx_dict_len" | "vx_dict_reset"
        | "vx_dict_key" | "vx_dict_value" | "vx_dict_get" | "vx_dict_has"
        | "vx_dict_set" | "vx_dict_add" | "vx_dict_intern"
        | "vx_dict_set_at" | "vx_dict_add_at" | "vx_dict_intern_at"
        | "vx_word_new" | "vx_word_free" | "vx_word_len" | "vx_word_get"
        | "vx_word_has" | "vx_word_set" | "vx_word_add")
}

fn fresh(regs: &mut R) -> R {
    let r = *regs;
    *regs += 1;
    r
}

fn header(code: &mut Vec<Inst>, regs: &mut R, map: Val, index: u64) -> Val {
    if index == 0 { return map; }
    let ptr = fresh(regs);
    code.push(Bin(ptr, Op::Add, map, Imm(index * WIDTH)));
    Reg(ptr)
}

fn indexed(code: &mut Vec<Inst>, regs: &mut R, map: Val, index: Val, value: bool) -> Val {
    let count = fresh(regs);
    let data = fresh(regs);
    let item = fresh(regs);
    code.push(LoadWord(count, map, Imm(VALUES + 1)));
    code.push(Guard(Op::Ge, index, Reg(count), "dictionary index out of bounds".into()));
    code.push(LoadWord(data, map, Imm(if value { VALUES } else { 0 })));
    code.push(LoadWord(item, Reg(data), index));
    Reg(item)
}

pub fn emit(code: &mut Vec<Inst>, regs: &mut R, dst: Option<R>, name: &str, args: &[Val]) {
    let words = name.starts_with("vx_word_");
    let operation = &name[8..]; // vx_dict_ or vx_word_
    if matches!(operation, "new" | "reserved") {
        let owner = dst.expect("map owner");
        let hint = args.first().copied().unwrap_or(Imm(0));
        if hint != Imm(0) {
            // Same largest power-of-two table and 3/4 load limit as the
            // native map, before calculating the individual byte extents.
            code.push(Guard(Op::Gt, hint, Imm(3 << 56), "allocation failed".into()));
        }
        code.push(Call(dst, "calloc".into(), vec![Imm(HEADERS), Imm(WIDTH)]));
        code.push(Guard(Op::Eq, Reg(owner), Imm(0), "allocation failed".into()));
        if hint != Imm(0) {
            for index in [u64::from(words), 2, 3, 4] {
                let ptr = header(code, regs, Reg(owner), index);
                code.push(Call(None, "vx_vector_reserve".into(), vec![ptr, Imm(8), hint]));
            }
        }
        return;
    }
    let map = args[0];
    match operation {
        "free" => {
            code.push(Call(None, "vx_strings_free".into(), vec![map]));
            for index in 1..HEADERS {
                let ptr = header(code, regs, map, index);
                code.push(Call(None, "vx_vector_drop".into(), vec![ptr, Imm(8)]));
            }
            code.push(Call(None, "free".into(), vec![map]));
        }
        "len" => code.push(LoadWord(dst.expect("map length"), map, Imm(VALUES + 1))),
        "key" | "value" => {
            let item = indexed(code, regs, map, args[1], operation == "value");
            if operation == "key" {
                code.push(Call(None, "vx_retain".into(), vec![item]));
            }
            code.push(Copy(dst.expect("indexed item"), item));
        }
        _ => {
            // A forwarded key remains owned by the source, including when
            // both maps are the same and a destination access can resize.
            let (key, change) = if operation.ends_with("_at") {
                (indexed(code, regs, args[1], args[2], false), args.get(3))
            } else {
                (args[1], args.get(2))
            };
            let mut input = Vec::with_capacity(9);
            for index in 0..HEADERS {
                input.push(header(code, regs, map, index));
            }
            if words || operation == "reset" {
                let empty = fresh(regs);
                code.push(Literal(empty, String::new()));
                input.extend([Reg(empty), key]);
            } else {
                input.extend([key, Imm(0)]);
            }
            let mode = operation.as_bytes()[0] as u64 | (u64::from(words) << 8);
            input.extend([change.copied().unwrap_or(Imm(0)), Imm(mode)]);
            code.push(Call(dst, "vx_map_action".into(), input));
        }
    }
}
