// Recursive descent for declarations/statements, precedence climbing for expressions.
use crate::ast::*;
use std::rc::Rc;

#[cfg(vela_bootstrap)]
mod bootstrap;
#[cfg(vela_bootstrap)]
mod declarations;
#[cfg(vela_bootstrap)]
mod types;
#[cfg(not(vela_bootstrap))]
mod expressions;
mod lexer;
mod names;
#[cfg(test)]
use lexer::lex;
use lexer::{lex_unit, Token, Tokens};

#[derive(Debug, Default)]
pub struct Unit {
    pub imports: Vec<(Pos, String)>,
    pub funcs: Vec<Func>,
    pub records: Vec<Record>,
    pub consts: Vec<Const>,
    pub enums: Vec<Enum>,
    pub tree: Tree,
}

impl Unit {
    // Give every function the finished tree. The loader qualifies call names
    // in unit.tree first, while nothing else refers to it.
    pub fn seal(&mut self) {
        let tree = Rc::new(std::mem::take(&mut self.tree));
        for function in &mut self.funcs {
            function.tree = tree.clone();
        }
    }
}

// Positions in the unit and in an error include base. Text references are
// relative to the start of this file.
pub fn unit(source: &Rc<str>, base: Pos) -> Res<Unit> {
    let parser = Parser {
        tokens: lex_unit(source, base)?,
        index: 0,
        #[cfg(not(vela_bootstrap))]
        in_closure: false,
        base,
        tree: Tree::new(source.clone()),
    };
    #[cfg(vela_bootstrap)]
    return declarations::parse(parser);
    #[cfg(not(vela_bootstrap))]
    parse_unit(parser)
}

// Recovery must use the active compiler's literal decoder too. In
// particular, 1e2 is a float while 0x1e2 is an integer.
pub fn numeric_literal(text: &str) -> Option<(Ty, u64)> {
    let token = Token { pos: 0, text, new_line: false };
    if text.len() >= 2 && text.starts_with('\'') && text.ends_with('\'') {
        return Some((Ty::U64, lexer::byte(token).ok()?.into()));
    }
    if !text.as_bytes().first().is_some_and(u8::is_ascii_digit) {
        return None;
    }
    match lexer::number(token).ok()? {
        E::Num(n) => Some((Ty::U64, n)),
        E::Float(n) => Some((Ty::F64, n.to_bits())),
        _ => None,
    }
}

// Error recovery reads the same tokens as the parser: offset, spelling and
// whether a line break precedes it. The last one is empty.
pub fn tokens(source: &str) -> Res<Vec<(Pos, &str, bool)>> {
    let tokens = lex_unit(source, 0)?;
    let all = (0..tokens.len()).map(|i| tokens.at(i));
    Ok(all.map(|t| (t.pos, t.text, t.new_line)).collect())
}

#[cfg(not(vela_bootstrap))]
fn parse_unit(mut parser: Parser<'_>) -> Res<Unit> {
    let mut unit = Unit::default();
    while parser.take("import") {
        let t = parser.peek();
        if t.new_line {
            return parser.expected("a module name on the same line");
        }
        let name = parser.name()?;
        if !parser.peek().new_line && !parser.peek().text.is_empty() {
            return parser.expected("a newline after the module name");
        }
        unit.imports.push((t.pos, name));
    }
    while !parser.peek().text.is_empty() {
        match parser.peek().text {
            "fn" | "extern" => unit.funcs.push(parser.function()?),
            "struct" => unit.records.push(parser.record()?),
            "const" => unit.consts.push(parser.constant()?),
            "enum" => unit.enums.push(parser.variants()?),
            "import" => {
                return err(
                    parser.peek().pos,
                    "import_order",
                    "put imports before any declarations",
                )
            }
            _ => return parser.expected(names::DECLARATION),
        }
    }
    unit.tree = parser.tree;
    Ok(unit)
}

#[cfg(test)]
fn parse(source: &str) -> Res<Vec<Func>> {
    let mut unit = unit(&source.into(), 0)?;
    unit.seal();
    Ok(unit.funcs)
}

struct Parser<'a> {
    tokens: Tokens<'a>,
    index: usize,
    #[cfg(not(vela_bootstrap))]
    in_closure: bool,
    // Offset of the file's first byte. Text references do not include it.
    base: Pos,
    tree: Tree,
}

// The items of one block, call, array or closure, chained as they arrive.
#[cfg(not(vela_bootstrap))]
#[derive(Default)]
struct List {
    first: Id,
    last: Id,
    len: usize,
}

#[cfg(not(vela_bootstrap))]
impl List {
    fn push(&mut self, tree: &mut Tree, node: Id) {
        if self.len == 0 {
            self.first = node;
        } else {
            tree.link(self.last, node);
        }
        self.last = node;
        self.len += 1;
    }
}

// Children are complete before their parent is appended. Only an assignment
// target and the array of a for loop change after that, see retag.
#[cfg(not(vela_bootstrap))]
impl Parser<'_> {
    fn node(&mut self, kind: u64, pos: Pos, a: u64, b: u64) -> Id {
        self.tree.push(kind, 0, 0, pos, a, b)
    }

    fn list(&mut self, kind: u64, pos: Pos, a: u64, items: List) -> Id {
        self.tree.push(kind, 0, items.len, pos, a, items.first.into())
    }

    // Link the operands of one statement and return the first.
    fn chain(&mut self, nodes: &[Id]) -> u64 {
        for pair in nodes.windows(2) {
            self.tree.link(pair[0], pair[1]);
        }
        nodes[0].into()
    }

    // Turn an expression into the statement or name that replaces it. Its
    // name stays in word 2 and no unreachable node is left behind.
    fn retag(&mut self, id: Id, kind: u64, pos: Pos, b: u64) -> Id {
        self.tree.set(id, 0, kind);
        self.tree.set(id, 1, pos as u64);
        self.tree.set(id, 3, b);
        id
    }

    fn label(&mut self) -> Res<u64> {
        let word = self.word()?;
        Ok(self.span(word))
    }
}

impl<'a> Parser<'a> {
    fn peek(&self) -> Token<'a> {
        self.tokens.at(self.index)
    }

    fn expected<T>(&self, what: &str) -> Res<T> {
        let t = self.peek();
        let found = if t.text.is_empty() {
            "end of file".into()
        } else {
            format!("'{}'", t.text)
        };
        err(
            t.pos,
            "syntax_error",
            format!("Expected {what}, found {found}"),
        )
    }
}

#[cfg(not(vela_bootstrap))]
impl<'a> Parser<'a> {
    fn take(&mut self, text: &str) -> bool {
        if self.peek().text == text {
            self.index += 1;
            true
        } else {
            false
        }
    }

    fn need(&mut self, text: &str) -> Res<()> {
        if self.take(text) {
            Ok(())
        } else {
            self.expected(&format!("'{text}'"))
        }
    }

    // Reference a token's own spelling without copying it.
    fn span(&self, token: Token<'_>) -> u64 {
        Tree::span(token.pos - self.base, token.text.len())
    }

    fn name(&mut self) -> Res<String> {
        Ok(self.word()?.text.into())
    }

    // Accept one token that can name something.
    fn word(&mut self) -> Res<Token<'a>> {
        let token = self.peek();
        let word = token.text;
        let invalid = !matches!(
            word.as_bytes().first(),
            Some(b'a'..=b'z' | b'A'..=b'Z' | b'_')
        ) || matches!(
            word,
            "fn" | "extern"
                | "mut"
                | "move"
                | "struct"
                | "import"
                | "string"
                | "Blob"
                | "return"
                | "if"
                | "else"
                | "for"
                | "in"
                | "while"
                | "break"
                | "continue"
                | "true"
                | "false"
                | "u64"
                | "i64"
                | "f64"
                | "dict"
                | "Result"
                | "bool"
                | "u8"
                | "void"
        );
        if invalid {
            return self.expected("a name");
        }
        self.index += 1;
        Ok(token)
    }

    fn ty(&mut self) -> Res<Ty> {
        if self.take("u64") {
            if self.take("[") {
                self.need("]")?;
                Ok(Ty::Words)
            } else {
                Ok(Ty::U64)
            }
        } else if self.take("i64") {
            Ok(Ty::I64)
        } else if self.take("f64") {
            if self.take("[") {
                self.need("]")?;
                Ok(Ty::Floats)
            } else {
                Ok(Ty::F64)
            }
        } else if self.take("vector") {
            Ok(Ty::Vector)
        } else if self.take("byteVector") {
            Ok(Ty::ByteVector)
        } else if self.take("stringVector") {
            Ok(Ty::StringVector)
        } else if self.take("Socket") {
            Ok(Ty::Socket)
        } else if self.take("Reactor") {
            Ok(Ty::Reactor)
        } else if self.take("vectors") {
            Ok(Ty::Vectors)
        } else if self.take("byteVectors") {
            Ok(Ty::ByteVectors)
        } else if self.take("wordMap") {
            Ok(Ty::WordMap)
        } else if self.take("dict") {
            Ok(Ty::Dict)
        } else if self.take("Result") {
            if !self.take("<") {
                return Ok(Ty::Result);
            }
            let pos = self.peek().pos;
            // Keep type parsing bounded even for maliciously nested inputs.
            if self.peek().text == "Result" {
                return err(pos, "result_type", "nested Result types are unsupported");
            }
            let value = self.ty()?;
            self.need(">")?;
            Ty::result(pos, value)
        } else if self.take("bool") {
            Ok(Ty::Bool)
        } else if self.take("u8") {
            self.need("[")?;
            self.need("]")?;
            Ok(Ty::Bytes)
        } else if self.take("Blob") {
            Ok(Ty::Blob)
        } else if self.take("string") {
            Ok(Ty::Str)
        } else {
            let mut name = self.name()?;
            if self.take(".") {
                name.push('.');
                name.push_str(&self.name()?);
            }
            Ok(Ty::Struct(name))
        }
    }

    fn record(&mut self) -> Res<Record> {
        self.need("struct")?;
        let pos = self.peek().pos;
        let name = self.name()?;
        self.need("{")?;
        let mut fields = Vec::new();
        while !self.take("}") {
            let field = self.peek().pos;
            let name = self.name()?;
            if name == "len" {
                return err(
                    field,
                    "reserved_field",
                    "'len' is reserved for byte lengths",
                );
            }
            self.need(":")?;
            let ty = self.ty()?;
            fields.push(Param {
                pos: field,
                name,
                ty,
                mutable: false,
            });
            if !self.take(",") && !self.peek().new_line && self.peek().text != "}" {
                return self.expected("a comma, newline or '}' after the field");
            }
        }
        Ok(Record { pos, name, fields })
    }

    // Only parameters introduce callback signatures. Their inputs and
    // output are ordinary types, keeping type parsing non-recursive.
    fn parameter_type(&mut self) -> Res<Ty> {
        let scoped = self.peek().text == "scoped" && self.tokens.at(self.index + 1).text == "fn";
        if scoped { self.index += 1; }
        if !self.take("fn") {
            return self.ty();
        }
        self.need("(")?;
        let mut inputs = Vec::new();
        while !self.take(")") {
            inputs.push((self.take("mut"), self.ty()?));
            if !self.take(",") {
                self.need(")")?;
                break;
            }
        }
        let output = if self.take("->") && !self.take("void") {
            self.ty()?
        } else {
            Ty::Void
        };
        if scoped {
            Ok(Ty::Scoped(inputs, Box::new(output)))
        } else {
            Ok(Ty::Callback(inputs, Box::new(output)))
        }
    }

    fn function(&mut self) -> Res<Func> {
        let external = self.take("extern");
        self.need("fn")?;
        let pos = self.peek().pos;
        let name = self.name()?;
        self.need("(")?;
        let mut params = Vec::new();
        while !self.take(")") {
            let mutable = self.take("mut");
            let pos = self.peek().pos;
            let name = self.name()?;
            self.need(":")?;
            let ty = self.parameter_type()?;
            params.push(Param {
                pos,
                name,
                ty,
                mutable,
            });
            if !self.take(",") {
                self.need(")")?;
                break;
            }
        }
        let ret = if self.take("->") && !self.take("void") {
            self.ty()?
        } else {
            Ty::Void
        };
        let body = if external {
            if !self.peek().new_line && !self.peek().text.is_empty() {
                return self.expected("a newline after the external declaration");
            }
            0
        } else {
            self.block(0)?
        };
        Ok(Func {
            external,
            imports: Default::default(),
            pos,
            name,
            params,
            ret,
            tree: Default::default(),
            body,
        })
    }

    fn block(&mut self, depth: usize) -> Res<Id> {
        let pos = self.peek().pos;
        self.need("{")?;
        let mut stmts = List::default();
        while !self.take("}") {
            if self.peek().text.is_empty() {
                return self.expected("'}'");
            }
            let stmt = self.statement(depth)?;
            stmts.push(&mut self.tree, stmt);
            if !self.at_end_of_stmt() {
                return self.trailing();
            }
        }
        Ok(self.list(kind::BLOCK, pos, 0, stmts))
    }

    fn at_end_of_stmt(&self) -> bool {
        let next = self.peek();
        next.new_line || matches!(next.text, "}" | "")
    }

    fn statement(&mut self, depth: usize) -> Res<Id> {
        let pos = self.peek().pos;
        if depth >= 48 {
            return err(pos, "nesting_limit", "Too many nested statements");
        }
        if self.take("return") {
            if self.at_end_of_stmt() {
                Ok(self.node(kind::RETURN, pos, 0, 0))
            } else if self.take("move") {
                let name = self.label()?;
                Ok(self.node(kind::RETURN_MOVE, pos, name, 0))
            } else {
                let value = self.expr()?;
                Ok(self.node(kind::RETURN, pos, 0, value.into()))
            }
        } else if self.take("if") {
            let test = self.expr()?;
            let yes = self.block(depth + 1)?;
            let no = self.otherwise(depth + 1)?;
            let first = self.chain(&[test, yes, no]);
            Ok(self.node(kind::IF, pos, 0, first))
        } else if self.take("break") {
            Ok(self.node(kind::BREAK, pos, 0, 0))
        } else if self.take("continue") {
            Ok(self.node(kind::CONTINUE, pos, 0, 0))
        } else if self.take("while") {
            let test = self.expr()?;
            let body = self.block(depth + 1)?;
            let first = self.chain(&[test, body]);
            Ok(self.node(kind::WHILE, pos, 0, first))
        } else if self.take("for") {
            let mutable = self.take("mut");
            self.for_body(pos, depth, mutable)
        } else if self.starts_match() {
            self.index += 1;
            let subject = self.expr()?;
            let arms = self.arms(depth + 1)?;
            self.tree.link(subject, arms.first);
            Ok(self.tree.push(kind::MATCH, 0, arms.len, pos, 0, subject.into()))
        } else {
            self.expression_statement(pos)
        }
    }

    // The else branch of an if, or 0 without one. An else if is a block
    // that holds a single statement.
    fn otherwise(&mut self, depth: usize) -> Res<Id> {
        if !self.take("else") {
            return Ok(0);
        }
        let next = self.peek();
        if next.text != "if" {
            return self.block(depth);
        }
        let nested = self.statement(depth)?;
        Ok(self.tree.push(kind::BLOCK, 0, 1, next.pos, 0, nested.into()))
    }

    fn for_body(&mut self, pos: Pos, depth: usize, mutable: bool) -> Res<Id> {
        let name = self.label()?;
        self.need("in")?;
        let start = self.expr()?;
        if self.take("..") {
            if mutable {
                return err(pos, "mutable_range", "A range index is read-only");
            }
            let end = self.expr()?;
            let body = self.block(depth + 1)?;
            let first = self.chain(&[start, end, body]);
            Ok(self.node(kind::RANGE, pos, name, first))
        } else if self.tree.kind(start) == kind::VAR {
            let body = self.block(depth + 1)?;
            let array = self.retag(start, kind::SOURCE_NAME, self.tree.expr(start).pos(), 0);
            let first = self.chain(&[body, array]);
            let marks = if mutable { MUTABLE } else { 0 };
            Ok(self.tree.push(kind::EACH, marks, 0, pos, name, first))
        } else {
            err(
                self.tree.expr(start).pos(),
                "invalid_loop",
                "Expected an array name or a start..end range",
            )
        }
    }

    fn expression_statement(&mut self, pos: Pos) -> Res<Id> {
        let left = self.expr()?;
        if self.peek().new_line || !self.take("=") {
            return Ok(self.node(kind::EVAL, pos, 0, left.into()));
        }
        // The index or field name of the target.
        let member = self.tree.word(left, 3);
        match self.tree.kind(left) {
            kind::VAR if self.take("move") => {
                let source = self.label()?;
                Ok(self.retag(left, kind::MOVE, pos, source))
            }
            kind::VAR => {
                let value = self.expr()?;
                Ok(self.retag(left, kind::ASSIGN, pos, value.into()))
            }
            kind::INDEX => {
                let value = self.expr()?;
                let first = self.chain(&[member as Id, value]);
                Ok(self.retag(left, kind::SET_INDEX, pos, first))
            }
            kind::FIELD => {
                let value = self.expr()?;
                let at = self.base + member as u32 as usize;
                let field = self.node(kind::FIELD_NAME, at, member, 0);
                let first = self.chain(&[value, field]);
                Ok(self.retag(left, kind::SET_FIELD, pos, first))
            }
            _ => err(
                pos,
                "invalid_assignment",
                "Assign to a variable, field or buffer element",
            ),
        }
    }
}

#[cfg(test)]
mod tests;
