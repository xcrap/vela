// Recursive descent for declarations/statements, precedence climbing for expressions.
use crate::ast::*;

#[cfg(vela_bootstrap)]
mod bootstrap;
#[cfg(vela_bootstrap)]
mod declarations;
#[cfg(vela_bootstrap)]
mod spelling;
#[cfg(vela_bootstrap)]
mod statements;
#[cfg(vela_bootstrap)]
mod types;
mod expressions;
mod lexer;
mod names;
#[cfg(any(not(vela_bootstrap), test))]
use lexer::lex;
use lexer::Token;

#[derive(Debug, Default)]
pub struct Unit {
    pub imports: Vec<(Pos, String)>,
    pub funcs: Vec<Func>,
    pub records: Vec<Record>,
    pub consts: Vec<Const>,
    pub enums: Vec<Enum>,
}

// Offsets are unique across the full import graph. Lexer errors precede
// token rebasing in the seed. Stage 1 folds rebasing into token creation.
pub fn unit(source: &str, base: Pos) -> Res<Unit> {
    #[cfg(vela_bootstrap)]
    let tokens = lexer::lex_unit(source, base)?;
    #[cfg(not(vela_bootstrap))]
    let mut tokens = lex(source).map_err(|mut e| {
        e.pos += base;
        e
    })?;
    #[cfg(not(vela_bootstrap))]
    for token in &mut tokens {
        token.pos += base;
    }
    let parser = Parser {
        tokens,
        index: 0,
        in_closure: false,
        #[cfg(vela_bootstrap)]
        nodes: Vec::new(),
    };
    #[cfg(vela_bootstrap)]
    return declarations::parse(parser);
    #[cfg(not(vela_bootstrap))]
    parse_unit(parser)
}

// Error recovery reads the same tokens as the parser: offset, spelling and
// whether a line break precedes it. The last one is empty.
pub fn tokens(source: &str) -> Res<Vec<(Pos, &str, bool)>> {
    #[cfg(vela_bootstrap)]
    let tokens = lexer::lex_unit(source, 0)?;
    #[cfg(not(vela_bootstrap))]
    let tokens = lex(source)?;
    Ok(tokens.iter().map(|t| (t.pos, t.text, t.new_line)).collect())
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
    Ok(unit)
}

#[cfg(test)]
fn parse(source: &str) -> Res<Vec<Func>> {
    Ok(unit(source, 0)?.funcs)
}

struct Parser<'a> {
    tokens: Vec<Token<'a>>,
    index: usize,
    in_closure: bool,
    #[cfg(vela_bootstrap)]
    nodes: Vec<(usize, Expr)>,
}

impl<'a> Parser<'a> {
    fn peek(&self) -> Token<'a> {
        self.tokens[self.index]
    }

    fn take(&mut self, text: &str) -> bool {
        if self.peek().text == text {
            self.index += 1;
            true
        } else {
            false
        }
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

    fn need(&mut self, text: &str) -> Res<()> {
        if self.take(text) {
            Ok(())
        } else {
            self.expected(&format!("'{text}'"))
        }
    }

    fn name(&mut self) -> Res<String> {
        let word = self.peek().text;
        #[cfg(vela_bootstrap)]
        let invalid = !declarations::name_allowed(word);
        #[cfg(not(vela_bootstrap))]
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
        Ok(word.into())
    }

    #[cfg(not(vela_bootstrap))]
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
            Ok(Ty::F64)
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

    #[cfg(not(vela_bootstrap))]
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
    #[cfg(not(vela_bootstrap))]
    fn parameter_type(&mut self) -> Res<Ty> {
        let scoped = self.peek().text == "scoped" && self.tokens[self.index + 1].text == "fn";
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

    #[cfg(not(vela_bootstrap))]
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
            Vec::new()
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
            body,
        })
    }

    #[cfg(not(vela_bootstrap))]
    fn block(&mut self, depth: usize) -> Res<Vec<Stmt>> {
        self.need("{")?;
        let mut stmts = Vec::new();
        while !self.take("}") {
            if self.peek().text.is_empty() {
                return self.expected("'}'");
            }
            stmts.push(self.statement(depth)?);
            if !self.at_end_of_stmt() {
                return self.trailing();
            }
        }
        Ok(stmts)
    }

    #[cfg(not(vela_bootstrap))]
    fn at_end_of_stmt(&self) -> bool {
        let next = self.peek();
        next.new_line || matches!(next.text, "}" | "")
    }

    #[cfg(not(vela_bootstrap))]
    fn statement(&mut self, depth: usize) -> Res<Stmt> {
        let pos = self.peek().pos;
        if depth >= 48 {
            return err(pos, "nesting_limit", "Too many nested statements");
        }
        let stmt = if self.take("return") {
            if self.at_end_of_stmt() {
                S::Return(None)
            } else if self.take("move") {
                S::ReturnMove(self.name()?)
            } else {
                S::Return(Some(self.expr()?))
            }
        } else if self.take("if") {
            let cond = self.expr()?;
            let yes = self.block(depth + 1)?;
            let no = if !self.take("else") {
                Vec::new()
            } else if self.peek().text == "if" {
                vec![self.statement(depth + 1)?]
            } else {
                self.block(depth + 1)?
            };
            S::If(cond, yes, no)
        } else if self.take("while") {
            S::While(self.expr()?, self.block(depth + 1)?)
        } else if self.take("for") {
            let mutable = self.take("mut");
            self.for_body(pos, depth, mutable)?
        } else if self.starts_match() {
            self.index += 1;
            S::Match(self.expr()?, self.arms(depth + 1)?, Default::default())
        } else {
            self.expression_statement(pos)?
        };
        Ok(Stmt(pos, stmt))
    }

    #[cfg(not(vela_bootstrap))]
    fn for_body(&mut self, pos: Pos, depth: usize, mutable: bool) -> Res<S> {
        let name = self.name()?;
        self.need("in")?;
        let start = self.expr()?;
        if self.take("..") {
            if mutable {
                return err(pos, "mutable_range", "A range index is read-only");
            }
            Ok(S::Range(name, start, self.expr()?, self.block(depth + 1)?))
        } else if let E::Var(array) = start.1 {
            Ok(S::Each(name, mutable, array, self.block(depth + 1)?))
        } else {
            err(
                start.0,
                "invalid_loop",
                "Expected an array name or a start..end range",
            )
        }
    }

    #[cfg(not(vela_bootstrap))]
    fn expression_statement(&mut self, pos: Pos) -> Res<S> {
        let left = self.expr()?;
        Ok(if !self.peek().new_line && self.take("=") {
            match left.1 {
                E::Var(name) if self.take("move") => S::Move(name, self.name()?),
                E::Var(name) => S::Assign(name, self.expr()?),
                E::Index(name, index) => S::SetIndex(name, *index, self.expr()?),
                E::Field(name, field) => S::SetField(name, field, self.expr()?),
                _ => {
                    return err(
                        pos,
                        "invalid_assignment",
                        "Assign to a variable, field or buffer element",
                    )
                }
            }
        } else {
            S::Eval(left)
        })
    }
}

#[cfg(test)]
mod tests;
