use super::*;

impl Parser<'_> {
    pub(in crate::parse) fn constant(&mut self) -> Res<Const> {
        self.need("const")?;
        if self.peek().text == "len" {
            return self.reserved_name();
        }
        let pos = self.peek().pos;
        let name = self.name()?;
        self.need("=")?;
        let value = self.expr()?;
        if !self.peek().new_line && !self.peek().text.is_empty() {
            return self.expected(NEWLINE);
        }
        Ok(Const { pos, name, value })
    }

    pub(in crate::parse) fn variants(&mut self) -> Res<Enum> {
        self.need("enum")?;
        let pos = self.peek().pos;
        let name = self.name()?;
        self.need("{")?;
        let mut cases = Vec::new();
        while !self.take("}") {
            if self.peek().text == "len" {
                return self.reserved_name();
            }
            cases.push((self.peek().pos, self.name()?));
            if !self.take(",") && !self.peek().new_line && self.peek().text != "}" {
                return self.expected(SEPARATOR);
            }
        }
        Ok(Enum { pos, name, cases })
    }

    // The first byte of a later token, plus 256 when it starts a line.
    // Zero is the end of the file.
    fn lead(&self, distance: usize) -> usize {
        let index = (self.index + distance).min(self.tokens.len() - 1);
        let token = self.tokens.at(index);
        token.text.as_bytes().first().map_or(0, |&b| usize::from(b) | usize::from(token.new_line) << 8)
    }

    // match stays an ordinary name. A word or literal after it on the same
    // line was never valid before, nor was a block after a call's arguments.
    pub(in crate::parse) fn starts_match(&self) -> bool {
        if self.peek().text != "match" {
            return false;
        }
        let first = self.lead(1);
        if first == usize::from(b'(') {
            let (mut open, mut next) = (1, 2);
            while open != 0 {
                match self.lead(next) as u8 {
                    0 => return false,
                    b'(' => open += 1,
                    b')' => open -= 1,
                    _ => {}
                }
                next += 1;
            }
            return self.lead(next) == usize::from(b'{');
        }
        u8::try_from(first).is_ok_and(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'"' | b'\''))
    }

    pub(in crate::parse) fn arms(&mut self, depth: usize) -> Res<List> {
        self.need("{")?;
        let mut arms = List::default();
        while !self.take("}") {
            if self.peek().text.is_empty() {
                return self.expected("'}'");
            }
            let pos = self.peek().pos;
            let mut cases = List::default();
            let rest = self.take("else");
            let mut more = !rest;
            while more {
                let at = self.peek().pos;
                let name = self.label()?;
                let case = self.node(kind::CASE_NAME, at, name, 0);
                cases.push(&mut self.tree, case);
                if self.peek().text == "." {
                    return self.qualified_arm();
                }
                more = self.take(",");
            }
            let body = self.block(depth)?;
            let arm = self.tree.push(kind::ARM, 0, cases.len, pos, cases.first.into(), body.into());
            arms.push(&mut self.tree, arm);
            if !self.at_end_of_stmt() {
                return self.expected(ARM_END);
            }
            if rest && self.peek().text != "}" {
                return self.expected(LAST_ARM);
            }
        }
        Ok(arms)
    }
}
