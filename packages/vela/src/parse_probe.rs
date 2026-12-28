// Bootstrap tests only. Compile this small host twice, selecting either
// expression parser. Debug output includes every AST node and source offset.
#[allow(dead_code)]
mod ast;
mod parse;

use std::io::{self, Read};

fn main() {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input).unwrap();
    let mut remaining = input.as_slice();
    while !remaining.is_empty() {
        let (prefix, payload) = remaining.split_at(4);
        let len = u32::from_le_bytes(prefix.try_into().unwrap()) as usize;
        let (bytes, rest) = payload.split_at(len);
        remaining = rest;
        let source = std::str::from_utf8(bytes).unwrap();
        println!("{:?}", parse::unit(source, 173));
    }
}
