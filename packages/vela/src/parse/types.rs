// Stage 1. Vela consumes the type grammar. Rust owns the token text,
// callback signatures, AST and diagnostics.
use super::*;
use super::spelling::Spelling;

struct Cursor<'p, 's> {
    parser: &'p mut Parser<'s>,
    name: Option<String>,
    inputs: Vec<(bool, Ty)>,
    callback: Option<Ty>,
    error: Option<Error>,
}

#[allow(improper_ctypes)]
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_type")]
    fn vela_parse_type(
        cursor: &mut Cursor,
        parameter: usize,
        at: extern "C" fn(&mut Cursor, usize, Spelling) -> usize,
        take: extern "C" fn(&mut Cursor, Spelling) -> usize,
        need: extern "C" fn(&mut Cursor, Spelling) -> usize,
        name: extern "C" fn(&mut Cursor) -> usize,
        argument: extern "C" fn(&mut Cursor, usize) -> usize,
        callback: extern "C" fn(&mut Cursor, usize, usize) -> usize,
    ) -> usize;
}

impl Cursor<'_, '_> {
    fn check(&mut self, step: impl FnOnce(&mut Self) -> Res<()>) -> usize {
        match step(self) {
            Ok(()) => 1,
            Err(error) => {
                self.error = Some(error);
                0
            }
        }
    }
}

extern "C" fn at(c: &mut Cursor, ahead: usize, text: Spelling) -> usize {
    let bytes = text.text().as_bytes();
    c.parser
        .tokens
        .get(c.parser.index + ahead)
        .is_some_and(|t| t.text.as_bytes() == bytes) as usize
}

extern "C" fn take(c: &mut Cursor, text: Spelling) -> usize {
    let count = at(c, 0, text);
    c.parser.index += count;
    count
}

extern "C" fn need(c: &mut Cursor, text: Spelling) -> usize {
    let word = text.text();
    c.check(|c| c.parser.need(word))
}

extern "C" fn name(c: &mut Cursor) -> usize {
    c.check(|c| {
        let part = c.parser.name()?;
        if let Some(full) = &mut c.name {
            full.push('.');
            full.push_str(&part);
        } else {
            c.name = Some(part);
        }
        Ok(())
    })
}

extern "C" fn argument(c: &mut Cursor, mutable: usize) -> usize {
    c.check(|c| {
        c.inputs.push((mutable != 0, c.parser.ty()?));
        Ok(())
    })
}

extern "C" fn callback(c: &mut Cursor, scoped: usize, output: usize) -> usize {
    c.check(|c| {
        let result = Box::new(if output != 0 {
            c.parser.ty()?
        } else {
            Ty::Void
        });
        let inputs = std::mem::take(&mut c.inputs);
        c.callback = Some(if scoped != 0 {
            Ty::Scoped(inputs, result)
        } else {
            Ty::Callback(inputs, result)
        });
        Ok(())
    })
}

impl Parser<'_> {
    pub(super) fn ty(&mut self) -> Res<Ty> {
        self.parse_type(false)
    }

    pub(super) fn parameter_type(&mut self) -> Res<Ty> {
        self.parse_type(true)
    }

    fn parse_type(&mut self, parameter: bool) -> Res<Ty> {
        let start = self.index;
        let mut c = Cursor {
            parser: self,
            inputs: Vec::new(),
            name: None,
            callback: None,
            error: None,
        };
        // SAFETY: Vela borrows the opaque cursor for synchronous callbacks
        // only. No pointer outlives this call. All arguments occupy one word.
        let ok = unsafe {
            vela_parse_type(
                &mut c,
                parameter as usize,
                at,
                take,
                need,
                name,
                argument,
                callback,
            )
        };
        if let Some(error) = c.error {
            return Err(error);
        }
        if ok == 0 {
            return err(
                c.parser.peek().pos,
                "result_type",
                "nested Result types are unsupported",
            );
        }
        if let Some(ty) = c.callback {
            return Ok(ty);
        }
        let span = &c.parser.tokens[start..c.parser.index];
        let wrapped = span[0].text == "Result" && span.len() > 1;
        let inner = if wrapped {
            &span[2..span.len() - 1]
        } else {
            span
        };
        let ty = match inner[0].text {
            "u64" if inner.len() > 1 => Ty::Words,
            "u64" => Ty::U64,
            "i64" => Ty::I64,
            "f64" => Ty::F64,
            "bool" => Ty::Bool,
            "u8" => Ty::Bytes,
            "string" => Ty::Str,
            "Blob" => Ty::Blob,
            "dict" => Ty::Dict,
            "vector" => Ty::Vector,
            "byteVector" => Ty::ByteVector,
            "stringVector" => Ty::StringVector,
            "vectors" => Ty::Vectors,
            "byteVectors" => Ty::ByteVectors,
            "wordMap" => Ty::WordMap,
            "Socket" => Ty::Socket,
            "Reactor" => Ty::Reactor,
            "Result" => Ty::Result,
            _ => Ty::Struct(c.name.expect("record type without a name")),
        };
        if wrapped {
            Ty::result(inner[0].pos, ty)
        } else {
            Ok(ty)
        }
    }
}
