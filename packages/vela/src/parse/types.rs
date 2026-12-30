// Stage 1. Vela checks the type grammar and describes each type in words.
// types.vel lists the kinds and the bits.
use super::*;

const RESULT: u64 = 1 << 8;
const QUALIFIED: u64 = 1 << 9;
pub(super) const MUTABLE: u64 = 1 << 10;

// The token of a name, or the number of inputs of a callback.
pub(super) fn token(word: u64) -> usize {
    (word >> 32) as usize
}

impl Parser<'_> {
    pub(super) fn ty(&self, words: &mut impl Iterator<Item = u64>) -> Res<Ty> {
        let word = words.next().expect("type");
        let ty = match word & 255 {
            1 => Ty::U64,
            2 => Ty::I64,
            3 => Ty::F64,
            4 => Ty::Bool,
            5 => Ty::Str,
            6 => Ty::Blob,
            7 => Ty::Struct(self.record_name(word)),
            8 => Ty::Words,
            23 => Ty::Floats,
            24..=27 => return err(self.peek().pos, "unsupported_type",
                "u32 and f32 require the standalone compiler"),
            9 => Ty::Bytes,
            10 => Ty::Dict,
            11 => Ty::Vector,
            12 => Ty::ByteVector,
            13 => Ty::StringVector,
            14 => Ty::Vectors,
            15 => Ty::ByteVectors,
            16 => Ty::WordMap,
            17 => Ty::Socket,
            18 => Ty::Reactor,
            19 => Ty::Result,
            20 => Ty::Void,
            kind @ (21 | 22) => {
                // An input cannot be a callback, so this recurses only once.
                let inputs = (0..token(word))
                    .map(|_| {
                        let mutable = words.next().expect("callback input");
                        let mut input = std::iter::once(mutable);
                        Ok((mutable & MUTABLE != 0, self.ty(&mut input)?))
                    })
                    .collect::<Res<_>>()?;
                let output = Box::new(self.ty(words)?);
                if kind == 21 { Ty::Callback(inputs, output) } else { Ty::Scoped(inputs, output) }
            }
            kind => unreachable!("unknown type kind {kind}"),
        };
        if word & RESULT == 0 {
            return Ok(ty);
        }
        Ty::result(self.peek().pos, ty)
    }

    // The two parts of lib.Row can have spaces and comments around the dot.
    fn record_name(&self, word: u64) -> String {
        let first = token(word);
        let name = self.tokens.at(first).text;
        if word & QUALIFIED == 0 {
            return name.into();
        }
        format!("{name}.{}", self.tokens.at(first + 2).text)
    }
}
