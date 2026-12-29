// The syntax tree of one source file, stored as plain words. Both parsers
// write this layout and Vela modules can read it as a borrowed u64[].
//
// Node 0 is reserved, so a zero link always means "none". A node is five words:
//   0  kind | operator << 8 | MUTABLE | extra << 32
//   1  source position, including the file's base offset
//   2  a
//   3  b
//   4  next sibling
//
// Every node has exactly one parent. Lists are chained through word 4 and
// the parent stores the length in extra. Text is a packed reference, see text().
use super::{Operator, Pos};
use std::cell::RefCell;
use std::collections::HashMap;
use std::fmt;

pub type Id = u32;
pub const WORDS: usize = 5;
pub const MUTABLE: u64 = 1 << 24;
// Set in a text reference that points into Tree::text instead of the source.
pub const SIDE: u64 = 1 << 63;

// Stage 1 writes some kinds that only bootstrap/tree.vel has to name.
#[cfg_attr(vela_bootstrap, allow(dead_code))]
pub mod kind {
    //                                  a               b             extra
    pub const NUM: u64 = 1; //          value
    pub const FLOAT: u64 = 2; //        IEEE 754 bits
    pub const BOOL: u64 = 3; //         0 or 1
    pub const STR: u64 = 4; //          decoded text
    pub const VAR: u64 = 5; //          name
    pub const ARRAY: u64 = 6; //                        first item    count
    pub const CLOSURE: u64 = 7; //      first BINDING   BLOCK         capture count
    pub const INDEX: u64 = 8; //        name            index
    pub const LEN: u64 = 9; //          name
    pub const FIELD: u64 = 10; //       name            field name
    pub const CALL: u64 = 11; //        name            first arg     count
    pub const UNARY: u64 = 12; //                       operand
    pub const BINARY: u64 = 13; //      left            right
    // Captures come first in a closure's bindings, then its parameters.
    pub const BINDING: u64 = 14; //     name
    // Name resolution writes this one. Parsers read Enum.Case as a FIELD,
    // whose name keeps the period of module.Enum.
    pub const CASE: u64 = 15; //        enum name       number

    // Statement operands are chained in the order listed under b.
    pub const ASSIGN: u64 = 32; //      name            value
    pub const MOVE: u64 = 33; //        target name     source name
    pub const SET_INDEX: u64 = 34; //   name            index, value
    pub const SET_FIELD: u64 = 35; //   name            value, FIELD_NAME
    pub const EVAL: u64 = 36; //                        value
    pub const RETURN: u64 = 37; //                      value or 0
    pub const RETURN_MOVE: u64 = 38; // name
    pub const IF: u64 = 39; //                          test, BLOCK, BLOCK or 0
    pub const WHILE: u64 = 40; //                       test, BLOCK
    pub const RANGE: u64 = 41; //       name            from, to, BLOCK
    pub const EACH: u64 = 42; //        name            BLOCK, SOURCE_NAME
    pub const MATCH: u64 = 43; //                       subject, ARMs     arm count
    // Name resolution binds a string constant used by name, as in digits[i].
    pub const CONSTANT: u64 = 44; //    name            text
    pub const BREAK: u64 = 45; //       leaves the innermost loop
    pub const CONTINUE: u64 = 46; //    starts its next step
    pub const BLOCK: u64 = 48; //                       first stmt    count
    pub const FIELD_NAME: u64 = 49; //  name
    pub const SOURCE_NAME: u64 = 50; // name
    pub const ARM: u64 = 51; //         first CASE_NAME BLOCK             case count, 0 for else
    pub const CASE_NAME: u64 = 52; //   name
}

#[derive(Default)]
pub struct Tree {
    pub source: std::rc::Rc<str>,
    // Decoded strings, dotted call names and names qualified by the loader.
    pub text: String,
    pub words: Vec<u64>,
    // The enum of each MATCH, once checked. The project map reads it.
    matched: RefCell<HashMap<Id, String>>,
}

impl Tree {
    pub fn new(source: std::rc::Rc<str>) -> Self {
        Self { source, words: vec![0; WORDS], ..Self::default() }
    }

    pub fn len(&self) -> usize {
        self.words.len() / WORDS
    }

    // Append a node. extra is a list length and marks is MUTABLE or an
    // operator. The stage 1 parser writes the words itself, so there only
    // name resolution uses this.
    pub fn push(&mut self, kind: u64, marks: u64, extra: usize, pos: Pos, a: u64, b: u64) -> Id {
        let id = Id::try_from(self.len()).expect("tree size");
        let extra = u64::from(u32::try_from(extra).expect("list size"));
        self.words.extend([kind | marks | extra << 32, pos as u64, a, b, 0]);
        id
    }

    pub fn link(&mut self, before: Id, after: Id) {
        self.words[before as usize * WORDS + 4] = after.into();
    }

    pub fn set(&mut self, id: Id, word: usize, value: u64) {
        assert!(word < WORDS);
        self.words[id as usize * WORDS + word] = value;
    }

    // Give an expression another meaning. It keeps its position, its place in
    // a list and its mut marker.
    pub fn replace(&mut self, id: Id, tag: u64, a: u64, b: u64) {
        let marker = self.word(id, 0) & MUTABLE;
        self.set(id, 0, tag | marker);
        self.set(id, 2, a);
        self.set(id, 3, b);
    }

    // Chain a new statement in front of the others in a BLOCK.
    pub fn prepend(&mut self, block: Id, stmt: Id) {
        debug_assert_eq!(self.kind(block), kind::BLOCK);
        self.link(stmt, self.word(block, 3) as Id);
        self.set(block, 3, stmt.into());
        self.set(block, 0, self.word(block, 0) + (1 << 32));
    }

    #[cfg(not(vela_bootstrap))]
    pub fn mark_mutable(&mut self, id: Id) {
        self.words[id as usize * WORDS] |= MUTABLE;
    }

    // Reference source[start..start + len] without copying.
    pub fn span(start: usize, len: usize) -> u64 {
        let start = u32::try_from(start).expect("source offset");
        assert!(len < 1 << 31, "source span");
        u64::from(start) | (len as u64) << 32
    }

    // Copy text that does not appear verbatim in the source. What a parser
    // copies is never longer than its tokens, so it always fits.
    pub fn intern(&mut self, parts: &[&str]) -> u64 {
        let start = self.text.len();
        for part in parts {
            self.text.push_str(part);
        }
        Self::span(start, self.text.len() - start) | SIDE
    }

    // Copy text of any length, or return None if it would outgrow a 32-bit
    // offset.
    pub fn copy(&mut self, text: &str) -> Option<u64> {
        (self.text.len() + text.len() <= u32::MAX as usize).then(|| self.intern(&[text]))
    }

    // Put before in front of a call's name. A module's name can be far longer
    // than the call, so all calls of a function share one copy in known. Return
    // false if the text would outgrow a 32-bit offset. That depends only on
    // which names a file calls, not on the order of its nodes.
    pub fn qualify(&mut self, call: Id, before: &str, known: &mut HashMap<String, u64>) -> bool {
        let name = self.name(call, 2);
        let reference = if let Some(&reference) = known.get(name) {
            reference
        } else {
            if self.text.len() + before.len() + name.len() > u32::MAX as usize {
                return false;
            }
            let name = name.to_owned();
            let reference = self.intern(&[before, &name]);
            known.insert(name, reference);
            reference
        };
        self.set(call, 2, reference);
        true
    }

    pub fn text(&self, reference: u64) -> &str {
        let start = reference as u32 as usize;
        let len = (reference >> 32 & 0x7fff_ffff) as usize;
        let from = if reference & SIDE == 0 { &*self.source } else { &self.text };
        &from[start..start + len]
    }

    pub fn word(&self, id: Id, word: usize) -> u64 {
        assert!(id != 0 && word < WORDS, "missing tree node");
        self.words[id as usize * WORDS + word]
    }

    pub fn kind(&self, id: Id) -> u64 {
        self.word(id, 0) & 255
    }

    fn extra(&self, id: Id) -> usize {
        (self.word(id, 0) >> 32) as usize
    }

    fn name(&self, id: Id, word: usize) -> &str {
        self.text(self.word(id, word))
    }

    fn next(&self, id: Id) -> Id {
        self.word(id, 4) as Id
    }

    pub fn expr(&self, id: Id) -> Expr<'_> {
        Expr { tree: self, id }
    }
}

// Views are two words and borrow the tree, never the enclosing node.
#[derive(Clone, Copy)]
pub struct Expr<'t> {
    pub tree: &'t Tree,
    pub id: Id,
}

#[derive(Clone, Copy, Debug)]
pub enum E<'t> {
    Num(u64),
    Float(f64),
    Bool(bool),
    Str(&'t str),
    Var(&'t str),
    Array(Args<'t>),
    Closure(Closure<'t>),
    Index(&'t str, Expr<'t>),
    Len(&'t str),
    // The base of module.Enum.Case keeps its period.
    Field(&'t str, &'t str),
    // The qualified enum and the number of the case.
    Case(&'t str, u64),
    // Arguments keep their explicit mut marker at the call site.
    Call(&'t str, Args<'t>),
    Unary(Operator, Expr<'t>),
    Binary(Operator, Expr<'t>, Expr<'t>),
}

impl<'t> Expr<'t> {
    pub fn pos(self) -> Pos {
        self.tree.word(self.id, 1) as Pos
    }

    fn at(self, word: usize) -> Self {
        self.tree.expr(self.tree.word(self.id, word) as Id)
    }

    fn operator(self) -> Operator {
        Operator(((self.tree.word(self.id, 0) >> 8) as u16).to_le_bytes())
    }

    pub fn node(self) -> E<'t> {
        let (tree, id) = (self.tree, self.id);
        match tree.kind(id) {
            kind::NUM => E::Num(tree.word(id, 2)),
            kind::FLOAT => E::Float(f64::from_bits(tree.word(id, 2))),
            kind::BOOL => E::Bool(tree.word(id, 2) != 0),
            kind::STR => E::Str(tree.name(id, 2)),
            kind::VAR => E::Var(tree.name(id, 2)),
            kind::ARRAY => E::Array(Args::new(tree, id)),
            kind::CLOSURE => E::Closure(Closure { tree, id }),
            kind::INDEX => E::Index(tree.name(id, 2), self.at(3)),
            kind::LEN => E::Len(tree.name(id, 2)),
            kind::FIELD => E::Field(tree.name(id, 2), tree.name(id, 3)),
            kind::CASE => E::Case(tree.name(id, 2), tree.word(id, 3)),
            kind::CALL => E::Call(tree.name(id, 2), Args::new(tree, id)),
            kind::UNARY => E::Unary(self.operator(), self.at(3)),
            kind::BINARY => E::Binary(self.operator(), self.at(2), self.at(3)),
            other => unreachable!("node {id} has kind {other}, not an expression"),
        }
    }
}

// The items of a call or an array. Array items never carry a marker.
#[derive(Clone, Copy)]
pub struct Args<'t> {
    tree: &'t Tree,
    first: Id,
    len: usize,
}

impl<'t> Args<'t> {
    fn new(tree: &'t Tree, parent: Id) -> Self {
        Self { tree, first: tree.word(parent, 3) as Id, len: tree.extra(parent) }
    }

    pub fn len(&self) -> usize {
        self.len
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    pub fn iter(self) -> impl Iterator<Item = (bool, Expr<'t>)> {
        let mut id = self.first;
        (0..self.len).map(move |_| {
            let item = (self.tree.word(id, 0) & MUTABLE != 0, self.tree.expr(id));
            id = self.tree.next(id);
            item
        })
    }

    pub fn first(self) -> Option<(bool, Expr<'t>)> {
        self.iter().next()
    }

    // Match an exact argument count: let Some([(false, x)]) = args.exact() else { .. }
    pub fn exact<const N: usize>(self) -> Option<[(bool, Expr<'t>); N]> {
        if self.len != N {
            return None;
        }
        let mut items = self.iter();
        Some(std::array::from_fn(|_| items.next().expect("argument count")))
    }
}

#[derive(Clone, Copy)]
pub struct Closure<'t> {
    tree: &'t Tree,
    id: Id,
}

impl<'t> Closure<'t> {
    fn bindings(self) -> impl Iterator<Item = (Pos, bool, &'t str)> {
        let tree = self.tree;
        let first = tree.word(self.id, 2) as Id;
        std::iter::successors((first != 0).then_some(first), move |&id| {
            let next = tree.next(id);
            (next != 0).then_some(next)
        })
        .map(move |id| (tree.word(id, 1) as Pos, tree.word(id, 0) & MUTABLE != 0, tree.name(id, 2)))
    }

    pub fn captures(self) -> impl Iterator<Item = (Pos, &'t str)> {
        self.bindings().take(self.tree.extra(self.id)).map(|(pos, _, name)| (pos, name))
    }

    pub fn params(self) -> impl Iterator<Item = (Pos, bool, &'t str)> {
        self.bindings().skip(self.tree.extra(self.id))
    }

    pub fn body_id(self) -> Id {
        self.tree.word(self.id, 3) as Id
    }

    pub fn body(self) -> Block<'t> {
        Block::new(self.tree, self.body_id())
    }
}

#[derive(Clone, Copy)]
pub struct Stmt<'t> {
    pub tree: &'t Tree,
    pub id: Id,
}

#[derive(Clone, Copy, Debug)]
pub enum S<'t> {
    Assign(&'t str, Expr<'t>),
    Move(&'t str, &'t str),
    SetIndex(&'t str, Expr<'t>, Expr<'t>),
    SetField(&'t str, &'t str, Expr<'t>),
    Eval(Expr<'t>),
    Return(Option<Expr<'t>>),
    ReturnMove(&'t str),
    If(Expr<'t>, Block<'t>, Block<'t>),
    While(Expr<'t>, Block<'t>),
    Range(&'t str, Expr<'t>, Expr<'t>, Block<'t>),
    Each(&'t str, bool, &'t str, Block<'t>),
    Match(Expr<'t>, Arms<'t>),
    // A string constant bound on entry to the body that uses it by name.
    Constant(&'t str, &'t str),
    Break,
    Continue,
}

impl<'t> Stmt<'t> {
    pub fn pos(self) -> Pos {
        self.tree.word(self.id, 1) as Pos
    }

    pub fn node(self) -> S<'t> {
        let (tree, id) = (self.tree, self.id);
        let first = tree.word(id, 3) as Id;
        let after = |id| tree.next(id);
        let block = |id| Block::new(tree, id);
        match tree.kind(id) {
            kind::ASSIGN => S::Assign(tree.name(id, 2), tree.expr(first)),
            kind::MOVE => S::Move(tree.name(id, 2), tree.name(id, 3)),
            kind::SET_INDEX => S::SetIndex(tree.name(id, 2), tree.expr(first), tree.expr(after(first))),
            kind::SET_FIELD => S::SetField(tree.name(id, 2), tree.name(after(first), 2), tree.expr(first)),
            kind::EVAL => S::Eval(tree.expr(first)),
            kind::RETURN => S::Return((first != 0).then(|| tree.expr(first))),
            kind::RETURN_MOVE => S::ReturnMove(tree.name(id, 2)),
            kind::IF => S::If(tree.expr(first), block(after(first)), block(after(after(first)))),
            kind::WHILE => S::While(tree.expr(first), block(after(first))),
            kind::RANGE => {
                let to = after(first);
                S::Range(tree.name(id, 2), tree.expr(first), tree.expr(to), block(after(to)))
            }
            kind::EACH => S::Each(
                tree.name(id, 2),
                tree.word(id, 0) & MUTABLE != 0,
                tree.name(after(first), 2),
                block(first),
            ),
            kind::MATCH => S::Match(tree.expr(first), Arms { tree, id, first: after(first), len: tree.extra(id) }),
            kind::CONSTANT => S::Constant(tree.name(id, 2), tree.name(id, 3)),
            kind::BREAK => S::Break,
            kind::CONTINUE => S::Continue,
            other => unreachable!("node {id} has kind {other}, not a statement"),
        }
    }
}

// The arms of a match, or those after the first ones. id is the MATCH.
#[derive(Clone, Copy)]
pub struct Arms<'t> {
    tree: &'t Tree,
    id: Id,
    first: Id,
    len: usize,
}

impl<'t> Arms<'t> {
    pub fn len(&self) -> usize {
        self.len
    }

    pub fn iter(self) -> impl Iterator<Item = Arm<'t>> {
        std::iter::successors(self.split_first(), |(_, rest)| rest.split_first()).map(|(arm, _)| arm)
    }

    pub fn split_first(self) -> Option<(Arm<'t>, Self)> {
        if self.len == 0 {
            return None;
        }
        let arm = Arm { tree: self.tree, id: self.first };
        Some((arm, Self { first: self.tree.next(self.first), len: self.len - 1, ..self }))
    }

    // The enum of the subject. Only the type checker can tell.
    pub fn note_enum(self, name: &str) {
        self.tree.matched.borrow_mut().entry(self.id).or_insert_with(|| name.into());
    }

    pub fn noted_enum(self) -> Option<String> {
        self.tree.matched.borrow().get(&self.id).cloned()
    }
}

#[derive(Clone, Copy)]
pub struct Arm<'t> {
    tree: &'t Tree,
    id: Id,
}

impl<'t> Arm<'t> {
    pub fn pos(self) -> Pos {
        self.tree.word(self.id, 1) as Pos
    }

    // An else arm names no case.
    pub fn is_else(self) -> bool {
        self.tree.extra(self.id) == 0
    }

    pub fn cases(self) -> impl Iterator<Item = (Pos, &'t str)> {
        let tree = self.tree;
        let mut id = tree.word(self.id, 2) as Id;
        (0..tree.extra(self.id)).map(move |_| {
            let case = (tree.word(id, 1) as Pos, tree.name(id, 2));
            id = tree.next(id);
            case
        })
    }

    pub fn body(self) -> Block<'t> {
        Block::new(self.tree, self.tree.word(self.id, 3) as Id)
    }
}

#[derive(Clone, Copy)]
pub struct Block<'t> {
    tree: &'t Tree,
    first: Id,
    len: usize,
}

impl<'t> Block<'t> {
    // Zero is an absent else branch or the body of an external function.
    pub fn new(tree: &'t Tree, id: Id) -> Self {
        if id == 0 {
            return Self { tree, first: 0, len: 0 };
        }
        debug_assert_eq!(tree.kind(id), kind::BLOCK);
        Self { tree, first: tree.word(id, 3) as Id, len: tree.extra(id) }
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    // Tell blocks apart, also between files. All empty blocks are the same.
    pub fn key(self) -> (*const Tree, Id) {
        (self.tree, self.first)
    }

    pub fn iter(self) -> impl Iterator<Item = Stmt<'t>> {
        let mut id = self.first;
        (0..self.len).map(move |_| {
            let stmt = Stmt { tree: self.tree, id };
            id = self.tree.next(id);
            stmt
        })
    }

    pub fn split_first(self) -> Option<(Stmt<'t>, Block<'t>)> {
        if self.len == 0 {
            return None;
        }
        let stmt = Stmt { tree: self.tree, id: self.first };
        Some((stmt, Self { tree: self.tree, first: self.tree.next(self.first), len: self.len - 1 }))
    }

    pub fn exact<const N: usize>(self) -> Option<[Stmt<'t>; N]> {
        if self.len != N {
            return None;
        }
        let mut items = self.iter();
        Some(std::array::from_fn(|_| items.next().expect("statement count")))
    }
}

// Debug output is structural. It omits node IDs, so the two parsers may
// number their nodes differently and still compare equal.
impl fmt::Debug for Expr<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "Expr({}, {:?})", self.pos(), self.node())
    }
}

impl fmt::Debug for Stmt<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "Stmt({}, {:?})", self.pos(), self.node())
    }
}

impl fmt::Debug for Args<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_list().entries(self.iter()).finish()
    }
}

impl fmt::Debug for Block<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_list().entries(self.iter()).finish()
    }
}

impl fmt::Debug for Arms<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_list().entries(self.iter()).finish()
    }
}

impl fmt::Debug for Arm<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Arm")
            .field("pos", &self.pos())
            .field("cases", &self.cases().collect::<Vec<_>>())
            .field("body", &self.body())
            .finish()
    }
}

impl fmt::Debug for Closure<'_> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Closure")
            .field("captures", &self.captures().collect::<Vec<_>>())
            .field("params", &self.params().collect::<Vec<_>>())
            .field("body", &self.body())
            .finish()
    }
}

impl fmt::Debug for Tree {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "Tree")
    }
}
