// Stage 1. One Vela call parses a function body, or the value of a constant,
// from the token words into the shared tree. Rust reserves the buffers,
// converts decimal literals and owns the diagnostics.
use super::lexer::{byte, number, string};
use super::*;

// The parser's registers, one word each. See bootstrap/syntax.vel.
#[repr(C)]
struct State {
    token: usize,
    node: usize,
    text: usize,
    base: Pos,
    closure: usize,
    problem: u64,
    detail: u64,
    decimal: u64,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_syntax")]
    fn vela_parse_syntax(
        source: *const u8,
        len: usize,
        tokens: *const u64,
        words: usize,
        nodes: *mut u64,
        room: usize,
        text: *mut u8,
        capacity: usize,
        state: *mut u64,
        registers: usize,
        constant: usize,
    ) -> u64;
}

impl Parser<'_> {
    pub(super) fn syntax(&mut self, constant: bool) -> Res<Id> {
        let source = self.source();
        let (tokens, count) = (self.words().as_ptr(), self.words().len());
        let remaining = count / 2 - self.index();
        let start = self.peek().pos - self.base;
        let mut state = State {
            token: self.index(),
            node: self.tree.len(),
            text: self.tree.text.len(),
            base: self.base,
            closure: 0,
            problem: 0,
            detail: 0,
            decimal: 0,
        };

        // syntax.vel explains why this is always enough. The first body
        // reserves for the whole file and later ones find their room there.
        // Pages that no node reaches are never touched.
        let nodes = &mut self.tree.words;
        nodes.reserve_exact(2 * remaining * WORDS);
        // SAFETY: only complete UTF-8 is added below.
        let text = unsafe { self.tree.text.as_mut_vec() };
        text.reserve_exact(source.len() - start);
        // SAFETY: the five buffers do not overlap. Vela checks every index
        // against their lengths, reads no node before writing it and retains
        // no pointer. State has one word per field.
        let root = unsafe {
            vela_parse_syntax(
                source.as_ptr(),
                source.len(),
                tokens,
                count,
                nodes.as_mut_ptr(),
                nodes.capacity(),
                text.as_mut_ptr(),
                text.capacity(),
                std::ptr::from_mut(&mut state).cast(),
                std::mem::size_of::<State>() / 8,
                constant.into(),
            )
        };
        assert!(state.node * WORDS <= nodes.capacity() && state.text <= text.capacity());
        let copied = text.len();
        // SAFETY: Vela initialized every node and byte that it counted.
        unsafe {
            nodes.set_len(state.node * WORDS);
            text.set_len(state.text);
        }
        std::str::from_utf8(&text[copied..]).expect("names and decoded escapes are UTF-8");
        self.seek(state.token);

        self.decimals(state.decimal as Id)?;
        if root == 0 {
            return self.rejected(state.problem, state.detail);
        }
        Ok(root as Id)
    }

    // Each decimal node still names its token and the literal before it. The
    // seed stops at the first bad one, ahead of any later syntax error.
    fn decimals(&mut self, mut node: Id) -> Res<()> {
        let mut result = Ok(());
        while node != 0 {
            let previous = self.tree.word(node, 3);
            match number(self.tokens.at(self.tree.word(node, 2) as usize)) {
                Ok(E::Float(value)) => self.tree.set(node, 2, value.to_bits()),
                Ok(_) => unreachable!("a decimal literal is a float"),
                Err(error) => result = Err(error),
            }
            self.tree.set(node, 3, 0);
            node = previous as Id;
        }
        result
    }

    // Vela stops at the first problem, with the parser at the token to blame.
    #[cold]
    fn rejected(&self, problem: u64, detail: u64) -> Res<Id> {
        let token = self.peek();
        let what = match problem {
            1 => {
                let symbol = detail.to_le_bytes();
                let symbol = std::str::from_utf8(&symbol).expect("ASCII symbol");
                return self.expected(&format!("'{}'", symbol.trim_end_matches('\0')));
            }
            2 => "a name",
            3 => "an expression",
            4 => return self.trailing(),
            5 => return err(token.pos, "nesting_limit", "Too many nested statements"),
            6 => return err(token.pos, "nesting_limit", "Split this expression into smaller steps"),
            7 => {
                return err(token.pos, "nested_closure", "move the inner closure to a named function")
            }
            8 => return err(token.pos, "mutable_range", "A range index is read-only"),
            9 => {
                return err(
                    detail as Pos,
                    "invalid_loop",
                    "Expected an array name or a start..end range",
                )
            }
            10 => {
                return err(
                    token.pos,
                    "invalid_assignment",
                    "Assign to a variable, field or buffer element",
                )
            }
            // The decoder of each literal explains what is wrong with it.
            11 => {
                let error = match token.text.as_bytes()[0] {
                    b'"' => string(token).err(),
                    b'\'' => byte(token).err(),
                    _ => number(token).err(),
                };
                return Err(error.expect("malformed literal"));
            }
            13 => names::ARM_END,
            14 => names::LAST_ARM,
            15 => return self.qualified_arm(),
            16 => names::NEWLINE,
            _ => unreachable!("parser buffers do not fit"),
        };
        self.expected(what)
    }
}
