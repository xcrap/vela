// The same lexical rules govern moves during lowering and diagnostic
// recovery. A block borrows its outer bindings and cannot consume them.
use super::*;

#[cfg(not(vela_bootstrap))]
pub(super) fn can_move(binding: &Binding, declared: usize, depth: usize) -> bool {
    use Binding::*;
    declared != 0
        && declared == depth
        && matches!(
            binding,
            Buffer(.., true)
                | Vector(.., true)
                | Rows(.., true)
                | Dict(_, true)
                | WordMap(_, true)
                | Socket(_, true)
                | Reactor(_, true)
        )
}

#[cfg(not(vela_bootstrap))]
fn iteration(binding: &Binding, write: bool) -> u8 {
    use Binding::*;
    match binding {
        Scalar(Ty::Str | Ty::Blob, ..) if write => b't',
        Vector(_, _, false) if write => b'v',
        Vector(Ty::StringVector, ..) if write => b's',
        Buffer(.., false) if write => b'b',
        Vector(..) | Buffer(..) if write => b'X',
        Vector(..) | Buffer(..) | Scalar(Ty::Str | Ty::Blob, ..) => b'S',
        _ => b'x',
    }
}

#[cfg(vela_bootstrap)]
pub(super) use super::ownership::stage::{can_move, iteration};

impl Ctx<'_> {
    pub(super) fn each(
        &mut self,
        p: Pos,
        name: &str,
        write: bool,
        source: &str,
        body: Block<'_>,
    ) -> Res<()> {
        use Binding::*;
        let binding = self.lookup(p, source)?;
        let exclusive = match iteration(&binding, write) {
            b'S' => false,
            b'X' => true,
            b't' => return err(p, "read_only", "strings and Blobs are immutable"),
            b'b' => {
                return err(
                    p,
                    "read_only",
                    format!("'{source}' is read-only here, a write requires mut"),
                )
            }
            b'v' => return err(p, "read_only", "vector mutation requires mut"),
            b's' => {
                return err(
                    p,
                    "read_only",
                    "replace a string by index outside iteration",
                )
            }
            b'x' => return err(p, "not_buffer", format!("'{source}' must be a u8[]")),
            _ => unreachable!("invalid Vela iteration decision"),
        };
        let (kind, base, len, shared) = match binding {
            Vector(ty, ptr, _) => {
                let kind = match ty {
                    Ty::StringVector => Ty::Str,
                    Ty::Vector => Ty::Words,
                    _ => Ty::Bytes,
                };
                let base = self.vector_slot(ptr, 0);
                let len = self.vector_slot(ptr, 1);
                (kind, base, len, Vector(ty, ptr, false))
            }
            Buffer(kind, base, len, _) => (kind.clone(), base, len, Buffer(kind, base, len, false)),
            Scalar(ty @ (Ty::Str | Ty::Blob), r, _) => {
                let len = self.reg();
                self.code.push(Length(len, Reg(r)));
                (Ty::Bytes, Reg(r), Reg(len), Scalar(ty, r, false))
            }
            _ => unreachable!("invalid loop source"),
        };
        // A shared loop permits reads only. An exclusive loop exposes the
        // element and hides the entire source until the loop body ends.
        let loan = if exclusive { Loaned } else { shared };
        let old = self.vars.insert(source.into(), loan).unwrap();
        self.loop_body(p, name, Imm(0), len, Some((kind, base, exclusive)), body)?;
        self.vars.insert(source.into(), old);
        Ok(())
    }
}
