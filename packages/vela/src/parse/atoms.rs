// Stage 1. Vela consumes suffix punctuation and chooses a node. Rust owns
// the names, token text, child expressions and diagnostic storage.
use super::*;
use super::super::spelling::Spelling;

struct Atom<'p, 's> {
    parser: &'p mut Parser<'s>,
    token: Token<'s>,
    depth: usize,
    height: &'p mut usize,
    name: String,
    member: String,
    value: Option<Res<E>>,
}

#[allow(improper_ctypes)]
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_atom")]
    fn vela_parse_atom(
        cursor: &mut Atom,
        first: usize,
        multiline: usize,
        at: extern "C" fn(&mut Atom, Spelling) -> usize,
        take: extern "C" fn(&mut Atom, Spelling) -> usize,
        newline: extern "C" fn(&mut Atom) -> usize,
        name: extern "C" fn(&mut Atom) -> usize,
        emit: extern "C" fn(&mut Atom, Spelling),
    );
}

extern "C" fn at(c: &mut Atom, token: Spelling) -> usize {
    (c.parser.peek().text == token.text()) as usize
}

extern "C" fn take(c: &mut Atom, token: Spelling) -> usize {
    c.parser.take(token.text()) as usize
}

extern "C" fn newline(c: &mut Atom) -> usize {
    c.parser.peek().new_line as usize
}

extern "C" fn name(c: &mut Atom) -> usize {
    match c.parser.name() {
        Ok(word) => {
            if c.name.is_empty() {
                c.name = word;
            } else {
                if !c.member.is_empty() {
                    c.name.push('.');
                    c.name.push_str(&c.member);
                }
                c.member = word;
            }
            1
        }
        Err(error) => {
            c.value = Some(Err(error));
            0
        }
    }
}

extern "C" fn emit(c: &mut Atom, kind: Spelling) {
    c.value = Some(c.node(kind.text().as_bytes()));
}

impl Atom<'_, '_> {
    fn node(&mut self, form: &[u8]) -> Res<E> {
        let p = &mut self.parser;
        let mut name = std::mem::take(&mut self.name);
        let member = std::mem::take(&mut self.member);
        let depth = self.depth;
        let height = &mut *self.height;
        Ok(match form {
            b"true" => E::Bool(true),
            b"false" => E::Bool(false),
            b"closure" => p.closure(self.token.pos)?,
            b"variable" => E::Var(name),
            b"length" => E::Len(name),
            b"field" => E::Field(name, member),
            b"array" => {
                let mut values = Vec::new();
                p.items(depth, height, b']', false, |_, e| values.push(e))?;
                E::Array(values)
            }
            b"index" => {
                let mut item = None;
                p.items(depth, height, b']', true, |_, e| item = Some(e))?;
                let Some(value) = item else {
                    return p.expected("an expression");
                };
                E::Index(name, Box::new(value))
            }
            b"missing (" => return p.expected("'('"),
            b"constructor" => p.call(self.token.text.into(), depth, height)?,
            b"call" => p.call(name, depth, height)?,
            b"method" => {
                name.push('.');
                name.push_str(&member);
                p.call(name, depth, height)?
            }
            _ => return p.expected("an expression"),
        })
    }
}

impl Parser<'_> {
    // A leaf has no child cursor or suffix. Vela assigns each tag.
    pub(in crate::parse) fn leaf(&mut self, kind: usize) -> Res<Expr> {
        let token = self.peek();
        if kind == 4 {
            return Ok(Expr(token.pos, E::Var(self.name()?)));
        }
        self.index += 1;
        let value = match kind {
            1 => E::Str(string(token)?),
            2 => E::Num(byte(token)?.into()),
            3 => number(token)?,
            _ => unreachable!("invalid leaf kind"),
        };
        Ok(Expr(token.pos, value))
    }

    pub(in crate::parse) fn atom(
        &mut self,
        depth: usize,
        multiline: bool,
        height: &mut usize,
    ) -> Res<Expr> {
        let token = self.peek();
        let first = token.text.as_bytes().first().copied().unwrap_or(0);
        let mut atom = Atom {
            parser: self,
            token,
            depth,
            height,
            name: String::new(),
            member: String::new(),
            value: None,
        };
        // SAFETY: the current atom is lent only to synchronous callbacks.
        unsafe {
            vela_parse_atom(
                &mut atom,
                first.into(),
                multiline as usize,
                at,
                take,
                newline,
                name,
                emit,
            )
        }
        match atom.value {
            Some(value) => Ok(Expr(token.pos, value?)),
            None => self.expected("an expression"),
        }
    }
}
