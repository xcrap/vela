// Bootstrap tests only. expressions.py compiles this host twice, once for
// each parser, beside links to the real sources in src.
#[allow(dead_code)]
mod ast;
mod parse;

use ast::{kind, Id, Tree, SIDE};
use std::io::{self, BufWriter, Read, Write};

// What words a and b of each kind hold: t is text, l a link, v a value and
// a dot must be zero.
fn shape(id: u64) -> &'static [u8; 2] {
    use kind::*;
    match id {
        NUM | FLOAT | BOOL => b"v.",
        STR | VAR | LEN | BINDING | RETURN_MOVE | FIELD_NAME | SOURCE_NAME | CASE_NAME => b"t.",
        FIELD | MOVE => b"tt",
        CLOSURE | BINARY | ARM => b"ll",
        INDEX | CALL | ASSIGN | SET_INDEX | SET_FIELD | RANGE | EACH => b"tl",
        ARRAY | UNARY | EVAL | RETURN | IF | WHILE | MATCH | BLOCK => b".l",
        BREAK | CONTINUE => b"..",
        _ => panic!("unknown node kind {id}"),
    }
}

// The structural output omits what lowering cannot see: positions of blocks
// and field names, whether text was copied and stray links or operands.
// Write every word except the node numbers, which may differ.
fn chain(tree: &Tree, mut id: Id, out: &mut impl Write) -> io::Result<usize> {
    let mut count = 0;
    while id != 0 {
        write!(out, " {:x}@{}", tree.word(id, 0), tree.word(id, 1))?;
        count += 1;
        let shape = shape(tree.kind(id));
        for (word, form) in [2, 3].into_iter().zip(shape) {
            let value = tree.word(id, word);
            match form {
                b'v' => write!(out, " {value:x}")?,
                b'.' => assert_eq!(value, 0, "unused word {word}"),
                b't' => write!(out, " {}{}", if value & SIDE == 0 { "s" } else { "d" }, tree.text(value).len())?,
                _ => {
                    write!(out, "(")?;
                    count += chain(tree, value as Id, out)?;
                    write!(out, ")")?;
                }
            }
        }
        id = tree.word(id, 4) as Id;
    }
    Ok(count)
}

fn main() -> io::Result<()> {
    // Recovery reads the same token positions and literals with either parser.
    let tokens = parse::tokens("0x1e2\n1e2 'x'").unwrap();
    assert_eq!(tokens, [(0, "0x1e2", false), (6, "1e2", true), (10, "'x'", false), (13, "", false)]);
    assert_eq!(parse::numeric_literal(tokens[0].1), Some((ast::Ty::U64, 482)));
    assert_eq!(parse::numeric_literal(tokens[1].1), Some((ast::Ty::F64, 100f64.to_bits())));
    assert_eq!(parse::numeric_literal(tokens[2].1), Some((ast::Ty::U64, b'x' as u64)));
    assert!(parse::numeric_literal("1e+").is_none());

    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input)?;
    let mut out = BufWriter::new(io::stdout().lock());
    let mut remaining = input.as_slice();
    while !remaining.is_empty() {
        let (prefix, payload) = remaining.split_at(4);
        let len = u32::from_le_bytes(prefix.try_into().unwrap()) as usize;
        let (bytes, rest) = payload.split_at(len);
        remaining = rest;
        let source = std::str::from_utf8(bytes).unwrap();
        let mut unit = parse::unit(&source.into(), 173);
        let (mut constants, mut reached, mut nodes) = (Vec::new(), 0, 0);
        if let Ok(unit) = &mut unit {
            nodes = unit.tree.len().max(1) - 1;
            for c in &unit.consts {
                write!(constants, " = {:?}", unit.tree.expr(c.value))?;
                reached += chain(&unit.tree, c.value, &mut constants)?;
            }
            unit.seal();
        }
        write!(out, "{unit:?}")?;
        if let Ok(unit) = &unit {
            out.write_all(&constants)?;
            for f in &unit.funcs {
                write!(out, " |")?;
                reached += chain(&f.tree, f.body, &mut out)?;
            }
            // Every node has exactly one parent, except the reserved one.
            assert_eq!(reached, nodes, "unreachable or shared nodes");
        }
        writeln!(out)?;
    }
    out.flush()
}
