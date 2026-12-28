use super::lexer::{byte, number, string};
use super::*;

#[cfg(vela_bootstrap)]
#[path = "atoms.rs"]
mod atoms;

#[cfg(not(vela_bootstrap))]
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

impl Parser<'_> {
    pub(super) fn expr(&mut self) -> Res<Expr> {
        let mut height = 0;
        self.binary(0, 0, false, &mut height)
    }

    // Newlines inside delimiters or after operators continue the expression.
    // Bound both parsing recursion and the resulting tree. In a long left-
    // associative chain every operator adds one level to the entire left side.
    #[cfg(not(vela_bootstrap))]
    fn binary(
        &mut self,
        min: usize,
        depth: usize,
        multiline: bool,
        height: &mut usize,
    ) -> Res<Expr> {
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
            left = Expr(next.pos, E::Unary("?".into(), Box::new(left)));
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
            left = Expr(
                op.pos,
                E::Binary(op.text.into(), Box::new(left), Box::new(right)),
            );
        }
        *height = (*height).max(deepest);
        Ok(left)
    }

    // Called after the opening parenthesis of a function or constructor call.
    fn call(&mut self, name: String, depth: usize, height: &mut usize) -> Res<E> {
        let mut args = Vec::new();
        #[cfg(vela_bootstrap)]
        self.items(depth, height, b')', false, |m, e| args.push((m, e)))?;
        #[cfg(not(vela_bootstrap))]
        while !self.take(")") {
            let mutable = self.take("mut");
            args.push((mutable, self.binary(0, depth, true, height)?));
            if !self.take(",") {
                self.need(")")?;
                break;
            }
        }
        Ok(E::Call(name, args))
    }

    // Context supplies parameter and return types. Explicit captures prevent
    // accidentally holding a resource or an outer mutable borrow.
    #[cfg(not(vela_bootstrap))]
    fn closure(&mut self, pos: Pos) -> Res<E> {
        if self.in_closure {
            return err(pos, "nested_closure", "move the inner closure to a named function");
        }
        self.in_closure = true;
        self.need("fn")?;
        self.need("[")?;
        let mut captures = Vec::new();
        while !self.take("]") {
            captures.push((self.peek().pos, self.name()?));
            if !self.take(",") {
                self.need("]")?;
                break;
            }
        }
        self.need("(")?;
        let mut params = Vec::new();
        while !self.take(")") {
            let mutable = self.take("mut");
            params.push((self.peek().pos, mutable, self.name()?));
            if !self.take(",") {
                self.need(")")?;
                break;
            }
        }
        let body = self.block(0)?;
        self.in_closure = false;
        Ok(E::Closure(Box::new(Closure { captures, params, body })))
    }

    #[cfg(not(vela_bootstrap))]
    pub(super) fn atom(&mut self, depth: usize, multiline: bool, height: &mut usize) -> Res<Expr> {
        let t = self.peek();
        let value = match t.text {
            "fn" => self.closure(t.pos)?,
            "(" => {
                self.index += 1;
                let expr = self.binary(0, depth, true, height)?;
                self.need(")")?;
                return Ok(expr);
            }
            "[" => {
                self.index += 1;
                let mut items = Vec::new();
                while !self.take("]") {
                    items.push(self.binary(0, depth, true, height)?);
                    if !self.take(",") {
                        self.need("]")?;
                        break;
                    }
                }
                E::Array(items)
            }
            "!" | "~" | "-" => {
                self.index += 1;
                E::Unary(
                    t.text.into(),
                    Box::new(self.binary(11, depth, multiline, height)?),
                )
            }
            "true" | "false" => {
                self.index += 1;
                E::Bool(t.text == "true")
            }
            s if s.starts_with('"') => {
                self.index += 1;
                E::Str(string(t)?)
            }
            s if s.starts_with('\'') => {
                self.index += 1;
                E::Num(byte(t)?.into())
            }
            s if s.as_bytes().first().is_some_and(u8::is_ascii_digit) => {
                self.index += 1;
                number(t)?
            }
            "u64" | "i64" | "f64" | "dict" => {
                self.index += 1;
                self.need("(")?;
                self.call(t.text.into(), depth, height)?
            }
            _ if !matches!(
                t.text.as_bytes().first(),
                Some(b'a'..=b'z' | b'A'..=b'Z' | b'_')
            ) =>
            {
                return self.expected("an expression");
            }
            _ => {
                let name = self.name()?;
                if !multiline && self.peek().new_line {
                    E::Var(name)
                } else if self.take("(") {
                    self.call(name, depth, height)?
                } else if self.take("[") {
                    let index = self.binary(0, depth, true, height)?;
                    self.need("]")?;
                    E::Index(name, Box::new(index))
                } else if self.take(".") {
                    let member = self.name()?;
                    if (multiline || !self.peek().new_line) && self.take("(") {
                        self.call(format!("{name}.{member}"), depth, height)?
                    } else if member == "len" {
                        E::Len(name)
                    } else if (multiline || !self.peek().new_line) && self.take(".") {
                        E::Field(format!("{name}.{member}"), self.name()?)
                    } else {
                        E::Field(name, member)
                    }
                } else {
                    E::Var(name)
                }
            }
        };
        Ok(Expr(t.pos, value))
    }
}
