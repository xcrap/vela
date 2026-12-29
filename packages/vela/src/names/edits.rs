// Changes to the tree of one file, collected while its views are borrowed.
use super::*;

#[derive(Default)]
pub(super) struct Edits {
    values: Vec<(Id, Literal)>,
    // String constants to bind on entry to a body.
    texts: Vec<Binding>,
}

struct Binding {
    pos: Pos,
    body: Id,
    name: String,
    text: Rc<str>,
}

impl Edits {
    pub(super) fn value(&mut self, id: Id, value: Literal) {
        self.values.push((id, value));
    }

    pub(super) fn text(&mut self, pos: Pos, body: Id, name: String, text: Rc<str>) {
        self.texts.push(Binding { pos, body, name, text });
    }

    // start is the position of the file, whose text can only grow so far.
    pub(super) fn apply(self, tree: &mut Tree, start: Pos) -> Res<()> {
        let mut shared = Shared { start, known: HashMap::new() };
        for (id, value) in self.values {
            shared.put(tree, id, &value)?;
        }
        // Each statement goes in front, so the last one added comes first.
        for Binding { pos, body, name, text } in self.texts.into_iter().rev() {
            let [name, text] = [shared.text(tree, &name.into())?, shared.text(tree, &text)?];
            let stmt = tree.push(kind::CONSTANT, 0, 0, pos, name, text);
            tree.prepend(body, stmt);
        }
        Ok(())
    }
}

// A long string constant can be used many times, so keep one copy per file.
struct Shared {
    start: Pos,
    known: HashMap<Rc<str>, u64>,
}

impl Shared {
    fn text(&mut self, tree: &mut Tree, text: &Rc<str>) -> Res<u64> {
        if let Some(&reference) = self.known.get(text) {
            return Ok(reference);
        }
        let Some(reference) = tree.copy(text) else {
            return err(self.start, "source_limit", "split this file, the constants it uses exceed 4 GiB");
        };
        self.known.insert(text.clone(), reference);
        Ok(reference)
    }

    fn put(&mut self, tree: &mut Tree, id: Id, value: &Literal) -> Res<()> {
        const NEGATE: u64 = kind::UNARY | (b'-' as u64) << 8;
        let pos = tree.expr(id).pos();
        let (tag, a, b) = match value {
            Literal::Number(n) => (kind::NUM, *n, 0),
            Literal::Float(x) => (kind::FLOAT, x.to_bits(), 0),
            Literal::Bool(b) => (kind::BOOL, (*b).into(), 0),
            Literal::Text(text) => (kind::STR, self.text(tree, text)?, 0),
            Literal::Case(owner, n, _) => (kind::CASE, self.text(tree, &owner.as_str().into())?, *n),
            Literal::Signed(n) => {
                let mut operand = tree.push(kind::NUM, 0, 0, pos, n.unsigned_abs(), 0);
                // A plain literal would be a u64 wherever no type is expected.
                if *n >= 0 {
                    operand = tree.push(NEGATE, 0, 0, pos, 0, operand.into());
                }
                (NEGATE, 0, operand.into())
            }
        };
        tree.replace(id, tag, a, b);
        Ok(())
    }
}
