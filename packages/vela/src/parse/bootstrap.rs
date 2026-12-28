// Stage 1. Vela drives precedence, grouping and item lists. Rust owns
// source lifetimes, diagnostics and the syntax tree.
use super::*;

struct Cursor<'p, 's> {
    parser: &'p mut Parser<'s>,
    error: Option<Error>,
}

// Vela receives one opaque machine word. Only these synchronous callbacks
// ever access Cursor. Its internal layout is deliberately private to Rust.
#[allow(improper_ctypes)]
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_expression")]
    fn vela_parse_expression(
        cursor: &mut Cursor,
        minimum: usize,
        depth: usize,
        multiline: usize,
        peek: extern "C" fn(&mut Cursor, usize) -> usize,
        take: extern "C" fn(&mut Cursor) -> usize,
        reduce: extern "C" fn(&mut Cursor, usize, usize),
        atom: extern "C" fn(&mut Cursor, usize, usize) -> usize,
        close: extern "C" fn(&mut Cursor) -> usize,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_items")]
    fn vela_parse_items(
        cursor: &mut Items,
        closing: usize,
        single: usize,
        take_mark: extern "C" fn(&mut Items, usize) -> usize,
        take_mutable: extern "C" fn(&mut Items) -> usize,
        read_item: extern "C" fn(&mut Items, usize) -> usize,
    ) -> usize;
}

extern "C" fn peek(cursor: &mut Cursor, multiline: usize) -> usize {
    let token = cursor.parser.peek();
    if multiline == 0 && token.new_line {
        return 0;
    }
    match token.text.as_bytes() {
        [first] => *first as usize,
        [first, second] => u16::from_le_bytes([*first, *second]) as usize,
        _ => 0,
    }
}

extern "C" fn take(cursor: &mut Cursor) -> usize {
    let index = cursor.parser.index;
    cursor.parser.index += 1;
    index
}

extern "C" fn reduce(cursor: &mut Cursor, index: usize, inputs: usize) {
    let token = cursor.parser.tokens[index];
    let right = Box::new(
        cursor
            .parser
            .operands
            .pop()
            .expect("operator needs an operand"),
    );
    let node = if inputs == 1 {
        E::Unary(token.text.into(), right)
    } else {
        let left = Box::new(
            cursor
                .parser
                .operands
                .pop()
                .expect("binary operator needs a left operand"),
        );
        E::Binary(token.text.into(), left, right)
    };
    cursor.parser.operands.push(Expr(token.pos, node));
}

extern "C" fn atom(cursor: &mut Cursor, depth: usize, multiline: usize) -> usize {
    let mut height = depth;
    match cursor.parser.atom(depth, multiline != 0, &mut height) {
        Ok(expr) => {
            cursor.parser.operands.push(expr);
            height
        }
        Err(error) => {
            cursor.error = Some(error);
            0
        }
    }
}

extern "C" fn close(cursor: &mut Cursor) -> usize {
    match cursor.parser.need(")") {
        Ok(()) => 1,
        Err(error) => {
            cursor.error = Some(error);
            0
        }
    }
}

impl Parser<'_> {
    pub(super) fn binary(
        &mut self,
        min: usize,
        depth: usize,
        multiline: bool,
        height: &mut usize,
    ) -> Res<Expr> {
        // Reuse storage across expressions. Arguments, indices and closures
        // can re-enter binary while the caller still has pending operands.
        let base = self.operands.len();
        let mut cursor = Cursor {
            parser: self,
            error: None,
        };
        // SAFETY: the linked Vela function forwards the opaque cursor only
        // to the callbacks above. Calls are sequential and nothing escapes.
        // ARM64 uses one word for each argument, including function pointers.
        let deepest = unsafe {
            vela_parse_expression(
                &mut cursor,
                min,
                depth,
                multiline as usize,
                peek,
                take,
                reduce,
                atom,
                close,
            )
        };
        if let Some(error) = cursor.error {
            cursor.parser.operands.truncate(base);
            return Err(error);
        }
        if deepest == 0 {
            cursor.parser.operands.truncate(base);
            return err(
                cursor.parser.peek().pos,
                "nesting_limit",
                "Split this expression into smaller steps",
            );
        }
        *height = (*height).max(deepest);
        assert_eq!(cursor.parser.operands.len(), base + 1);
        Ok(cursor.parser.operands.pop().unwrap())
    }
}

// Stream parsed children into the caller's AST container. An index needs no
// temporary vector and a long list does not grow the operator stack.
struct Items<'p, 's> {
    parser: &'p mut Parser<'s>,
    read: &'p mut dyn FnMut(&mut Parser<'s>, bool) -> Res<()>,
    error: Option<Error>,
}

extern "C" fn take_mark(items: &mut Items, mark: usize) -> usize {
    if items.parser.peek().text.as_bytes() != [mark as u8] {
        return 0;
    }
    items.parser.index += 1;
    1
}

extern "C" fn take_mutable(items: &mut Items) -> usize {
    items.parser.take("mut") as usize
}

extern "C" fn read_item(items: &mut Items, mutable: usize) -> usize {
    match (items.read)(items.parser, mutable != 0) {
        Ok(()) => 1,
        Err(error) => {
            items.error = Some(error);
            0
        }
    }
}

impl Parser<'_> {
    pub(super) fn items(
        &mut self,
        depth: usize,
        height: &mut usize,
        closing: u8,
        single: bool,
        mut append: impl FnMut(bool, Expr),
    ) -> Res<()> {
        self.item_list(closing, single, |p, mutable| {
            append(mutable, p.binary(0, depth, true, height)?);
            Ok(())
        })
    }

    pub(super) fn item_list(
        &mut self,
        closing: u8,
        single: bool,
        mut read: impl FnMut(&mut Parser<'_>, bool) -> Res<()>,
    ) -> Res<()> {
        let mut items = Items {
            parser: self,
            read: &mut read,
            error: None,
        };
        // SAFETY: the parser only lends this cursor to the synchronous
        // callbacks above. No reference survives the call.
        let closed = unsafe {
            vela_parse_items(
                &mut items,
                closing.into(),
                single as usize,
                take_mark,
                take_mutable,
                read_item,
            )
        };
        if let Some(error) = items.error {
            return Err(error);
        }
        if closed == 0 {
            return self.expected(&format!("'{}'", char::from(closing)));
        }
        Ok(())
    }
}
