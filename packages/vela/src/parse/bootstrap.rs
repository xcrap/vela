// Stage 1. Vela constructs operator trees with stable child IDs and source
// positions. This bridge converts the pages to the shared lowering AST.
use super::*;

struct Cursor<'p, 's> {
    parser: &'p mut Parser<'s>,
    base: usize,
    error: Option<Error>,
}

#[repr(C)]
struct Tree {
    root: usize,
    height: usize,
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
        page: *mut usize,
        capacity: usize,
        peek: extern "C" fn(&mut Cursor, usize) -> usize,
        take: extern "C" fn(&mut Cursor) -> usize,
        store: extern "C" fn(&mut Cursor, *const usize, usize),
        atom: extern "C" fn(&mut Cursor, usize, usize, usize) -> usize,
        close: extern "C" fn(&mut Cursor) -> usize,
    ) -> Tree;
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
    if multiline == 2 {
        // Low byte identifies the token. The next byte is the following
        // token's lead, bit 16 marks a newline and bit 17 a multi-byte current token.
        let first = token.text.as_bytes().first().copied().unwrap_or(0);
        let mut word = first as usize | (usize::from(token.text.len() > 1) << 17);
        if first.is_ascii_alphabetic() || first == b'_' {
            let next = cursor.parser.tokens[cursor.parser.index + 1];
            word |= (next.text.as_bytes().first().copied().unwrap_or(0) as usize) << 8;
            word |= (next.new_line as usize) << 16;
        }
        return word;
    }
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
    let pos = cursor.parser.peek().pos;
    cursor.parser.index += 1;
    pos
}

impl Cursor<'_, '_> {
    // Keep only live children. At most one page of atoms can precede
    // the operators that consume them, plus the pending left operands
    // on the depth-limited parse path. A wide tree needs no sparse table.
    fn insert(&mut self, id: usize, value: Expr) {
        debug_assert!((1..=self.parser.tokens.len()).contains(&id));
        self.parser.nodes.push((id, value));
    }

    fn remove(&mut self, id: usize) -> Expr {
        let nodes = &mut self.parser.nodes;
        let slot = nodes[self.base..]
            .iter()
            .rposition(|(key, _)| *key == id)
            .expect("missing tree node");
        nodes.swap_remove(self.base + slot).1
    }
}

extern "C" fn store(cursor: &mut Cursor, page: *const usize, capacity: usize) {
    // SAFETY: Vela lends the caller's page with its original word count,
    // synchronously and without writing during this callback.
    let page = unsafe { std::slice::from_raw_parts(page, capacity) };
    let used = page[0];
    assert_eq!(used % 5, 0);
    for node in page[1..=used].chunks_exact(5) {
        let [id, pos, packed, left, right] = node else {
            unreachable!()
        };
        let op = Operator((*packed as u16).to_le_bytes());
        let rhs = Box::new(cursor.remove(*right));
        let value = if *left == 0 {
            E::Unary(op, rhs)
        } else {
            E::Binary(op, Box::new(cursor.remove(*left)), rhs)
        };
        cursor.insert(*id, Expr(*pos, value));
    }
}

extern "C" fn atom(cursor: &mut Cursor, depth: usize, multiline: usize, id: usize) -> usize {
    let mut height = depth;
    let (kind, multiline) = (multiline >> 1, multiline & 1);
    let found = if kind != 0 {
        cursor.parser.leaf(kind)
    } else {
        cursor.parser.atom(depth, multiline != 0, &mut height)
    };
    match found {
        Ok(expr) => {
            cursor.insert(id, expr);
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
        // Reentrant calls for arguments, indices and closures get their
        // own page. Only the Vela parser recurses through the operators.
        let mut page = [0usize; 1 + 16 * 5];
        let base = self.nodes.len();
        let mut cursor = Cursor {
            parser: self,
            base,
            error: None,
        };
        // SAFETY: the linked Vela function forwards the opaque cursor only
        // to the callbacks above. Calls are sequential and nothing escapes.
        // ARM64 returns the two-word Tree in x0 and x1.
        let tree = unsafe {
            vela_parse_expression(
                &mut cursor,
                min,
                depth,
                multiline as usize,
                page.as_mut_ptr(),
                page.len(),
                peek,
                take,
                store,
                atom,
                close,
            )
        };
        let result = if let Some(error) = cursor.error {
            Err(error)
        } else if tree.height == 0 {
            err(
                cursor.parser.peek().pos,
                "nesting_limit",
                "Split this expression into smaller steps",
            )
        } else {
            *height = (*height).max(tree.height);
            assert_eq!(cursor.parser.nodes.len(), base + 1);
            Ok(cursor.remove(tree.root))
        };
        self.nodes.truncate(base);
        result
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
