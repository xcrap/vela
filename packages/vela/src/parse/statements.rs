// Stage 1. Vela consumes the delimiters, checks statement boundaries and
// chooses statement forms. Rust owns each block and parses its children.
use super::spelling::Spelling;
use super::*;

struct Block<'p, 's> {
    parser: &'p mut Parser<'s>,
    depth: usize,
    statements: Vec<Stmt>,
    // A nested block has its own pending name and expression. No AST or
    // source storage crosses into Vela, even for an incomplete statement.
    binding: Option<String>,
    head: Option<Expr>,
    error: Option<Error>,
}

#[allow(improper_ctypes)]
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_block")]
    fn vela_parse_block(
        cursor: &mut Block,
        depth: usize,
        single: usize,
        at: extern "C" fn(&mut Block, Spelling) -> usize,
        take: extern "C" fn(&mut Block, Spelling) -> usize,
        newline: extern "C" fn(&mut Block) -> usize,
        position: extern "C" fn(&mut Block) -> usize,
        is_head: extern "C" fn(&mut Block, Spelling) -> usize,
        read: extern "C" fn(&mut Block, usize, Spelling) -> usize,
        ahead: extern "C" fn(&mut Block, usize) -> usize,
    ) -> usize;
}

extern "C" fn at(block: &mut Block, token: Spelling) -> usize {
    (block.parser.peek().text == token.text()) as usize
}

extern "C" fn take(block: &mut Block, token: Spelling) -> usize {
    block.parser.take(token.text()) as usize
}

extern "C" fn newline(block: &mut Block) -> usize {
    block.parser.peek().new_line as usize
}

extern "C" fn position(block: &mut Block) -> usize {
    block.parser.peek().pos
}

extern "C" fn is_head(block: &mut Block, kind: Spelling) -> usize {
    matches!(
        (&block.head, kind.text()),
        (Some(Expr(_, E::Var(_))), "variable")
            | (Some(Expr(_, E::Field(..))), "field")
            | (Some(Expr(_, E::Index(..))), "index")
    ) as usize
}

extern "C" fn read(block: &mut Block, pos: Pos, form: Spelling) -> usize {
    match block.append(pos, form.text()) {
        Ok(()) => 1,
        Err(error) => {
            block.error = Some(error);
            0
        }
    }
}

extern "C" fn ahead(block: &mut Block, distance: usize) -> usize {
    block.parser.lead(distance)
}

impl Block<'_, '_> {
    fn append(&mut self, pos: Pos, form: &str) -> Res<()> {
        let p = &mut self.parser;
        let child = self.depth + 1;
        let node = match form {
            "return" => S::Return(None),
            "return move" => S::ReturnMove(p.name()?),
            "return value" => S::Return(Some(p.expr()?)),
            "if" => S::If(p.expr()?, p.block(child)?, Vec::new()),
            "else" | "else if" => {
                let Some(Stmt(_, S::If(_, _, other))) = self.statements.last_mut() else {
                    return p.expected("an if statement");
                };
                *other = p.statements(child, form == "else if")?;
                return Ok(());
            }
            "while" => S::While(p.expr()?, p.block(child)?),
            "match" => S::Match(p.expr()?, p.arms(child)?, Default::default()),
            "binding" => {
                self.binding = Some(p.name()?);
                return Ok(());
            }
            "missing in" => return p.expected("'in'"),
            "head" => {
                self.head = Some(p.expr()?);
                return Ok(());
            }
            "mutable range" => return err(pos, "mutable_range", "A range index is read-only"),
            "invalid assignment" => {
                return err(
                    pos,
                    "invalid_assignment",
                    "Assign to a variable, field or buffer element",
                )
            }
            _ => self.finish(form)?,
        };
        self.statements.push(Stmt(pos, node));
        Ok(())
    }

    fn finish(&mut self, form: &str) -> Res<S> {
        let p = &mut self.parser;
        let child = self.depth + 1;
        let Some(head) = self.head.take() else {
            return p.expected("an expression");
        };
        Ok(match (form, self.binding.take(), head) {
            ("range", Some(name), start) => S::Range(name, start, p.expr()?, p.block(child)?),
            ("each" | "each mut", Some(name), Expr(_, E::Var(array))) => {
                S::Each(name, form == "each mut", array, p.block(child)?)
            }
            ("invalid loop", _, start) => {
                return err(
                    start.0,
                    "invalid_loop",
                    "Expected an array name or a start..end range",
                )
            }
            ("eval", None, expr) => S::Eval(expr),
            ("move", None, Expr(_, E::Var(name))) => S::Move(name, p.name()?),
            ("assign", None, Expr(_, E::Var(name))) => S::Assign(name, p.expr()?),
            ("set index", None, Expr(_, E::Index(name, index))) => {
                S::SetIndex(name, *index, p.expr()?)
            }
            ("set field", None, Expr(_, E::Field(name, field))) => {
                S::SetField(name, field, p.expr()?)
            }
            _ => return p.expected("a statement"),
        })
    }
}

impl Parser<'_> {
    pub(super) fn block(&mut self, depth: usize) -> Res<Vec<Stmt>> {
        self.statements(depth, false)
    }

    fn statements(&mut self, depth: usize, single: bool) -> Res<Vec<Stmt>> {
        let mut block = Block {
            parser: self,
            depth,
            statements: Vec::new(),
            binding: None,
            head: None,
            error: None,
        };
        // SAFETY: Vela forwards this opaque cursor only to these callbacks,
        // sequentially, with no references retained beyond the call.
        let status = unsafe {
            vela_parse_block(
                &mut block,
                depth,
                single as usize,
                at,
                take,
                newline,
                position,
                is_head,
                read,
                ahead,
            )
        };
        if let Some(error) = block.error {
            return Err(error);
        }
        match status {
            0 => Ok(block.statements),
            1 => self.expected("'{'"),
            2 => self.expected("'}'"),
            3 => err(
                self.peek().pos,
                "nesting_limit",
                "Too many nested statements",
            ),
            4 => self.trailing(),
            _ => self.expected("a statement"),
        }
    }
}
