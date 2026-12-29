// The seed and stage 1 agree on the ABI, not on how to compute layouts.
use super::*;

#[cfg(vela_bootstrap)]
#[path = "layout_stage.rs"]
mod policy;
#[cfg(not(vela_bootstrap))]
mod policy {
    use super::*;

    pub(crate) fn record(fields: &[Param]) -> Result<Layout, usize> {
        let mut managed = 0;
        for (i, field) in fields.iter().enumerate() {
            match field.ty {
                Ty::Blob | Ty::Str => managed |= 1 << i,
                Ty::U64 | Ty::Bool | Ty::I64 | Ty::F64 | Ty::Enum(_) => {}
                _ => return Err(i),
            }
        }
        Ok(Layout {
            words: fields.len(),
            managed,
        })
    }

    pub(crate) fn of(ty: &Ty, records: &Records) -> Layout {
        let (words, managed) = match ty {
            Ty::Struct(name) => return records[name.as_str()].layout,
            Ty::Checked(value) => {
                let payload = of(value, records);
                (payload.words + 1, payload.managed | (1 << payload.words))
            }
            Ty::Str | Ty::Blob => (1, 1),
            Ty::Result => (2, 3),
            Ty::Bytes | Ty::Words | Ty::Floats | Ty::Scoped(..) => (2, 0),
            Ty::Void => (0, 0),
            _ => (1, 0),
        };
        Layout { words, managed }
    }

    pub(crate) fn native(ty: &Ty, output: bool) -> bool {
        if output {
            matches!(
                ty,
                Ty::Void | Ty::U64 | Ty::I64 | Ty::Str | Ty::Result | Ty::Bytes
            ) || matches!(ty, Ty::Checked(t) if **t == Ty::U64)
        } else {
            matches!(ty, Ty::U64 | Ty::I64 | Ty::Str | Ty::Bytes | Ty::Words | Ty::Socket)
        }
    }

    pub(crate) fn collection(ty: &Ty) -> bool {
        matches!(
            ty,
            Ty::Reactor
                | Ty::Socket
                | Ty::Bytes
                | Ty::Words
                | Ty::Floats
                | Ty::Dict
                | Ty::WordMap
                | Ty::Vector
                | Ty::ByteVector
                | Ty::StringVector
                | Ty::Vectors
                | Ty::ByteVectors
        )
    }
}
#[cfg(vela_bootstrap)]
pub(super) use policy::{nested, tag};
pub(super) use policy::{native, of, record};

impl Ty {
    pub(super) fn collection(&self) -> bool {
        policy::collection(self)
    }
}

#[derive(Clone, Copy)]
pub(super) struct RecordInfo<'a> {
    pub fields: &'a [Param],
    pub layout: Layout,
}

#[derive(Clone, Copy)]
#[repr(C)]
pub(super) struct Layout {
    pub words: usize,
    pub(super) managed: u64,
}

impl Layout {
    pub fn tracked(self, index: usize) -> bool {
        self.managed & (1 << index) != 0
    }

    // Multiword values occupy consecutive registers. Never allocate a
    // temporary vector just to visit them or append to an argument list.
    pub fn parts(self, value: Val) -> impl ExactSizeIterator<Item = Val> {
        (0..self.words).map(move |i| match value {
            Reg(first) => Reg(first + i),
            _ => value,
        })
    }
}
