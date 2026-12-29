// Stage 1. Vela reads each declaration up to its body from the token words
// and describes it in words of its own. Rust copies the names, builds the
// declaration and owns the diagnostics.
use super::types::{token, MUTABLE};
use super::*;

#[repr(C)]
struct Declaration {
    next: usize,
    problem: u64,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_declaration")]
    fn vela_parse_declaration(
        source: *const u8,
        len: usize,
        tokens: *const u64,
        words: usize,
        start: usize,
        imports: usize,
        out: *mut u64,
        capacity: usize,
    ) -> Declaration;
}

pub(super) fn parse(mut parser: Parser) -> Res<Unit> {
    let mut unit = Unit::default();
    // Large enough for one declaration that spans the whole file. Pages past
    // the longest one are never touched.
    let mut out = vec![0; parser.words().len() / 2 + 4];
    loop {
        let imports = unit.funcs.is_empty() && unit.records.is_empty()
            && unit.consts.is_empty() && unit.enums.is_empty();
        let (source, tokens) = (parser.source(), parser.words());
        // SAFETY: the three buffers do not overlap. Vela checks every index
        // against their lengths and retains no pointer.
        let end = unsafe {
            vela_parse_declaration(
                source.as_ptr(),
                source.len(),
                tokens.as_ptr(),
                tokens.len(),
                parser.index(),
                imports as usize,
                out.as_mut_ptr(),
                out.len(),
            )
        };
        parser.seek(end.next);
        if end.problem != 0 {
            return parser.problem(end.problem);
        }
        let mut words = out.iter().copied();
        match words.next() {
            Some(1) => unit.imports.push(parser.title(&mut words)),
            Some(2) => unit.records.push(parser.record(&mut words)?),
            Some(form @ (3 | 4)) => unit.funcs.push(parser.function(form == 4, &mut words)?),
            Some(5) => {
                let (pos, name) = parser.title(&mut words);
                unit.consts.push(Const { pos, name, value: parser.syntax(true)? });
            }
            Some(6) => {
                let (pos, name) = parser.title(&mut words);
                let count = words.next().expect("case count");
                let cases = (0..count).map(|_| parser.title(&mut words)).collect();
                unit.enums.push(Enum { pos, name, cases });
            }
            _ => break,
        }
    }
    unit.tree = parser.tree;
    Ok(unit)
}

impl Parser<'_> {
    // The position and spelling of the name that one word refers to.
    fn title(&self, words: &mut impl Iterator<Item = u64>) -> (Pos, String) {
        let name = self.tokens.at(token(words.next().expect("name")));
        (name.pos, name.text.into())
    }

    fn params(&self, words: &mut impl Iterator<Item = u64>) -> Res<Vec<Param>> {
        let count = words.next().expect("parameter count");
        (0..count)
            .map(|_| {
                let word = words.next().expect("parameter");
                let name = self.tokens.at(token(word));
                Ok(Param {
                    pos: name.pos,
                    name: name.text.into(),
                    ty: self.ty(words)?,
                    mutable: word & MUTABLE != 0,
                })
            })
            .collect()
    }

    fn record(&self, words: &mut impl Iterator<Item = u64>) -> Res<Record> {
        let (pos, name) = self.title(words);
        Ok(Record { pos, name, fields: self.params(words)? })
    }

    fn function(&mut self, external: bool, words: &mut impl Iterator<Item = u64>) -> Res<Func> {
        let (pos, name) = self.title(words);
        Ok(Func {
            external,
            imports: Default::default(),
            pos,
            name,
            params: self.params(words)?,
            ret: self.ty(words)?,
            tree: Default::default(),
            body: if external { 0 } else { self.syntax(false)? },
        })
    }

    // Vela stops at the first problem, with the parser at the token to blame.
    #[cold]
    fn problem<T>(&self, problem: u64) -> Res<T> {
        let what = match problem {
            1 => "a name",
            2 => "a module name on the same line",
            3 => "a newline after the module name",
            4 => return err(self.peek().pos, "import_order", "put imports before any declarations"),
            5 => names::DECLARATION,
            6 => return self.reserved_name(),
            7 => "a comma, newline or '}' after the field",
            8 => "a newline after the external declaration",
            9 => return err(self.peek().pos, "result_type", "nested Result types are unsupported"),
            // Building the type explains which payloads it accepts.
            10 => return Err(Ty::result(self.peek().pos, Ty::Void).expect_err("invalid payload")),
            11 => names::SEPARATOR,
            missing => {
                let bytes = missing.to_le_bytes();
                let word = std::str::from_utf8(&bytes).expect("ASCII spelling");
                return self.expected(&format!("'{}'", word.trim_end_matches('\0')));
            }
        };
        self.expected(what)
    }
}
