use crate::{black_box, fold, lcg, mix, GOLDEN, SEED};
use Node::*;

#[derive(Clone, Copy)]
enum Node {
    Int(i64),
    Bool(bool),
    Byte(u8),
    Var(u32),
    Neg(u32),
    Not(u32),
    BitNot(u32),
    Abs(u32),
    Add(u32, u32),
    Sub(u32, u32),
    Mul(u32, u32),
    Xor(u32, u32),
    And(u32, u32),
    Or(u32, u32),
    Shl(u32, u8),
    Shr(u32, u8),
    Eq(u32, u32),
    Lt(u32, u32),
    If(u32, u32, u32),
    Let(u32, u32, u32, bool),
}

pub struct Forest {
    nodes: Vec<Node>,
    roots: Vec<u32>,
}

fn build(nodes: &mut Vec<Node>, rng: &mut u64, n: u64) -> u32 {
    let r = lcg(rng) >> 32;
    let rem = n - 1;
    let kind = match n {
        1 => r & 3,
        2 => r % 6,
        3 => 6 + (r & 7),
        _ => r % 16,
    };
    let node = if n == 1 {
        match kind {
            0 => Int(((r as i64 - 1073741824) & 65535) - 32768),
            1 => Bool(r & 4 != 0),
            2 => Byte((r >> 3) as u8),
            _ => Var(((r >> 4) & 63) as u32),
        }
    } else if kind < 6 {
        let a = build(nodes, rng, rem);
        let shift = ((r >> if n == 2 { 4 } else { 5 }) & 7) as u8;
        match kind {
            0 => Neg(a),
            1 => Not(a),
            2 => BitNot(a),
            3 => Abs(a),
            4 => Shl(a, shift),
            _ => Shr(a, shift),
        }
    } else if kind < 14 {
        let split = if n == 3 {
            1
        } else {
            1 + ((lcg(rng) >> 32) % (rem - 1))
        };
        let a = build(nodes, rng, split);
        let b = build(nodes, rng, rem - split);
        match kind {
            6 => Add(a, b),
            7 => Sub(a, b),
            8 => Mul(a, b),
            9 => Xor(a, b),
            10 => And(a, b),
            11 => Or(a, b),
            12 => Eq(a, b),
            _ => Lt(a, b),
        }
    } else {
        let s1 = 1 + ((lcg(rng) >> 32) % (rem - 2));
        let s2 = 1 + ((lcg(rng) >> 32) % (rem - s1 - 1));
        let a = build(nodes, rng, s1);
        let b = build(nodes, rng, s2);
        // Upstream also emits a third subtree for Let, included in the full scan.
        let c = build(nodes, rng, rem - s1 - s2);
        if kind == 14 {
            If(a, b, c)
        } else {
            Let(((r >> 6) & 63) as u32, a, b, r & 4096 != 0)
        }
    };
    let idx = nodes.len() as u32;
    nodes.push(node);
    idx
}

pub fn forest(trees: usize, size: usize) -> Forest {
    let mut nodes = Vec::with_capacity(trees * size);
    let mut rng = 0x123456789abcdef0;
    let roots = (0..trees)
        .map(|_| build(&mut nodes, &mut rng, size as u64))
        .collect();
    Forest { nodes, roots }
}

fn eval(nodes: &[Node], idx: u32, env: u64) -> u64 {
    let get = |a| eval(nodes, a, env);
    match nodes[idx as usize] {
        Int(v) => v as u64,
        Bool(b) => b as u64,
        Byte(b) => b as u64,
        Var(i) => (env ^ (i as u64).wrapping_mul(GOLDEN)) & 0xffffffff,
        Neg(a) => get(a).wrapping_neg(),
        Not(a) => (get(a) == 0) as u64,
        BitNot(a) => !get(a),
        Abs(a) => (get(a) as i64).unsigned_abs(),
        Add(a, b) => get(a).wrapping_add(get(b)),
        Sub(a, b) => get(a).wrapping_sub(get(b)),
        Mul(a, b) => get(a).wrapping_mul(get(b) | 1),
        Xor(a, b) => get(a) ^ get(b),
        And(a, b) => get(a) & get(b),
        Or(a, b) => get(a) | get(b),
        Shl(a, k) => get(a) << (k & 31),
        Shr(a, k) => get(a) >> (k & 31),
        Eq(a, b) => (get(a) == get(b)) as u64,
        Lt(a, b) => ((get(a) as i64) < get(b) as i64) as u64,
        If(c, t, e) => get(if get(c) & 1 != 0 { t } else { e }),
        Let(i, a, b, m) => eval(
            nodes,
            b,
            env ^ get(a).wrapping_add(i as u64 + if m { 17 } else { 3 }),
        ),
    }
}

fn check(nodes: &[Node]) -> u64 {
    let mut hits = 0u64;
    for &node in nodes {
        let delta = match node {
            Add(a, b) | Sub(a, b) | Mul(a, b) => match (nodes[a as usize], nodes[b as usize]) {
                (Int(x), Int(y)) => match node {
                    Add(..) => x.wrapping_add(y) as u64 ^ 1,
                    Sub(..) => x.wrapping_sub(y) as u64 ^ 2,
                    _ => x.wrapping_mul(y) as u64 ^ 3,
                },
                _ => 0,
            },
            Neg(a) => match nodes[a as usize] {
                Int(x) => x.wrapping_neg() as u64 ^ 4,
                _ => 0,
            },
            If(c, t, e) => match nodes[c as usize] {
                Bool(true) => t as u64 + 5,
                Bool(false) => e as u64 + 6,
                _ => 0,
            },
            Not(a) => match nodes[a as usize] {
                Bool(true) => 7,
                Bool(false) => 8,
                _ => 0,
            },
            _ => 0,
        };
        hits = hits.wrapping_add(delta);
    }
    hits
}

pub fn evaluate(f: &Forest) -> u64 {
    let mut h = SEED;
    let base = black_box(1);
    for round in 0..4 {
        let env = mix(round + base);
        for &idx in &f.roots {
            h = fold(h, eval(&f.nodes, idx, env));
        }
    }
    fold(h, check(&f.nodes))
}
