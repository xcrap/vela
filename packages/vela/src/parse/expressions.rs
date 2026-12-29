use super::lexer::{byte, number, string};
use super::*;

fn precedence(op: &str) -> Option<usize> {
    Some(match op {
        "||" => 1,
        "&&" => 2,
        "==" | "!=" => 3,
        "<" | ">" | "<=" | ">=" => 4,
        "|" => 5,
        "^" => 6,
        "&" => 7,
        "<<" | ">>" => 8,
        "+" | "-" => 9,
        "*" | "/" | "%" => 10,
        _ => return None,
    })
}

fn operator(text: &str) -> u64 {
    u64::from(u16::from_le_bytes(Operator::from(text).0)) << 8
}

impl Parser<'_> {
    pub(super) fn expr(&mut self) -> Res<Id> {
        let mut height = 0;
        self.binary(0, 0, false, &mut height)
    }

    // Newlines inside delimiters or after operators continue the expression.
    // Bound both parsing recursion and the resulting tree. In a long left-
    // associative chain every operator adds one level to the entire left side.
    fn binary(
        &mut self,
        min: usize,
        depth: usize,
        multiline: bool,
        height: &mut usize,
    ) -> Res<Id> {
        const LIMIT: usize = 64;
        if depth >= LIMIT {
            return err(
                self.peek().pos,
                "nesting_limit",
                "Split this expression into smaller steps",
            );
        }
        let mut deepest = depth + 1;
        let mut left = self.atom(depth + 1, multiline, &mut deepest)?;
        let next = self.peek();
        if (multiline || !next.new_line) && self.take("?") {
            if deepest >= LIMIT {
                return err(
                    next.pos,
                    "nesting_limit",
                    "Split this expression into smaller steps",
                );
            }
            deepest += 1;
            left = self.tree.push(kind::UNARY, operator("?"), 0, next.pos, 0, left.into());
        }
        loop {
            let op = self.peek();
            if op.new_line && !multiline {
                break;
            }
            let Some(level) = precedence(op.text) else {
                break;
            };
            if level < min {
                break;
            }
            if deepest >= LIMIT {
                return err(
                    op.pos,
                    "nesting_limit",
                    "Split this expression into smaller steps",
                );
            }
            self.index += 1;
            deepest += 1;
            let right = self.binary(level + 1, depth + 1, multiline, &mut deepest)?;
            let marks = operator(op.text);
            left = self.tree.push(kind::BINARY, marks, 0, op.pos, left.into(), right.into());
        }
        *height = (*height).max(deepest);
        Ok(left)
    }

    // Called after the opening parenthesis of a function or constructor call.
    fn call(&mut self, pos: Pos, name: u64, depth: usize, height: &mut usize) -> Res<Id> {
        let mut args = List::default();
        while !self.take(")") {
            let mutable = self.take("mut");
            let value = self.binary(0, depth, true, height)?;
            if mutable {
                self.tree.mark_mutable(value);
            }
            args.push(&mut self.tree, value);
            if !self.take(",") {
                self.need(")")?;
                break;
            }
        }
        Ok(self.list(kind::CALL, pos, name, args))
    }

    // Context supplies parameter and return types. Explicit captures prevent
    // accidentally holding a resource or an outer mutable borrow.
    fn closure(&mut self, pos: Pos) -> Res<Id> {
        if self.in_closure {
            return err(pos, "nested_closure", "move the inner closure to a named function");
        }
        self.in_closure = true;
        self.need("fn")?;
        self.need("[")?;
        let mut bindings = List::default();
        while !self.take("]") {
            self.binding(&mut bindings, false)?;
            if !self.take(",") {
                self.need("]")?;
                break;
            }
        }
        let captures = bindings.len;
        self.need("(")?;
        while !self.take(")") {
            let mutable = self.take("mut");
            self.binding(&mut bindings, mutable)?;
            if !self.take(",") {
                self.need(")")?;
                break;
            }
        }
        let body = self.block(0)?;
        self.in_closure = false;
        let first = bindings.first.into();
        Ok(self.tree.push(kind::CLOSURE, 0, captures, pos, first, body.into()))
    }

    fn binding(&mut self, bindings: &mut List, mutable: bool) -> Res<()> {
        let word = self.word()?;
        let marks = if mutable { MUTABLE } else { 0 };
        let name = self.span(word);
        let node = self.tree.push(kind::BINDING, marks, 0, word.pos, name, 0);
        bindings.push(&mut self.tree, node);
        Ok(())
    }

    pub(super) fn atom(&mut self, depth: usize, multiline: bool, height: &mut usize) -> Res<Id> {
        let t = self.peek();
        Ok(match t.text {
            "fn" => self.closure(t.pos)?,
            "(" => {
                self.index += 1;
                let expr = self.binary(0, depth, true, height)?;
                self.need(")")?;
                expr
            }
            "[" => {
                self.index += 1;
                let mut items = List::default();
                while !self.take("]") {
                    let item = self.binary(0, depth, true, height)?;
                    items.push(&mut self.tree, item);
                    if !self.take(",") {
                        self.need("]")?;
                        break;
                    }
                }
                self.list(kind::ARRAY, t.pos, 0, items)
            }
            "!" | "~" | "-" => {
                self.index += 1;
                let value = self.binary(11, depth, multiline, height)?;
                self.tree.push(kind::UNARY, operator(t.text), 0, t.pos, 0, value.into())
            }
            "true" | "false" => {
                self.index += 1;
                self.node(kind::BOOL, t.pos, (t.text == "true").into(), 0)
            }
            s if s.starts_with('"') => {
                self.index += 1;
                let text = if s.contains('\\') {
                    self.tree.intern(&[&string(t)?])
                } else {
                    Tree::span(t.pos - self.base + 1, s.len() - 2)
                };
                self.node(kind::STR, t.pos, text, 0)
            }
            s if s.starts_with('\'') => {
                self.index += 1;
                self.node(kind::NUM, t.pos, byte(t)?.into(), 0)
            }
            s if s.as_bytes().first().is_some_and(u8::is_ascii_digit) => {
                self.index += 1;
                match number(t)? {
                    E::Num(value) => self.node(kind::NUM, t.pos, value, 0),
                    E::Float(value) => self.node(kind::FLOAT, t.pos, value.to_bits(), 0),
                    _ => unreachable!("a number token has a numeric value"),
                }
            }
            "u64" | "i64" | "f64" | "dict" => {
                self.index += 1;
                self.need("(")?;
                self.call(t.pos, self.span(t), depth, height)?
            }
            _ if !matches!(
                t.text.as_bytes().first(),
                Some(b'a'..=b'z' | b'A'..=b'Z' | b'_')
            ) =>
            {
                return self.expected("an expression");
            }
            _ => {
                let name = self.label()?;
                if !multiline && self.peek().new_line {
                    self.node(kind::VAR, t.pos, name, 0)
                } else if self.take("(") {
                    self.call(t.pos, name, depth, height)?
                } else if self.take("[") {
                    let index = self.binary(0, depth, true, height)?;
                    self.need("]")?;
                    self.node(kind::INDEX, t.pos, name, index.into())
                } else if self.take(".") {
                    let member = self.word()?;
                    if (multiline || !self.peek().new_line) && self.take("(") {
                        let name = self.tree.intern(&[t.text, ".", member.text]);
                        self.call(t.pos, name, depth, height)?
                    } else if member.text == "len" {
                        self.node(kind::LEN, t.pos, name, 0)
                    } else if (multiline || !self.peek().new_line) && self.take(".") {
                        let base = self.tree.intern(&[t.text, ".", member.text]);
                        let case = self.label()?;
                        self.node(kind::FIELD, t.pos, base, case)
                    } else {
                        self.node(kind::FIELD, t.pos, name, self.span(member))
                    }
                } else {
                    self.node(kind::VAR, t.pos, name, 0)
                }
            }
        })
    }
}
