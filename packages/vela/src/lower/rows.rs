use super::*;

impl Ctx<'_> {
    pub(super) fn new_rows(
        &mut self,
        p: Pos,
        name: &str,
        f: &str,
        args: Args,
    ) -> Res<()> {
        if self.vars.contains_key(name) {
            return err(p, "buffer_rebind", "use a fresh name for a row table");
        }
        let Some([(false, count)]) = args.exact() else {
            return err(p, "arity", format!("{f} expects a row count"));
        };
        let ty = if f == "vectors" {
            Ty::Vectors
        } else {
            Ty::ByteVectors
        };
        let n = self.value(count, Ty::U64)?;
        let ptr = self.native("vx_rows_new", vec![n]);
        self.vars
            .insert(name.to_owned(), Binding::Rows(ty, ptr, true));
        self.owners.insert(name.to_owned());
        self.drops.push(DropAction::Rows(ptr));
        Ok(())
    }

    // Only the header address crosses a call. It stays valid if a later
    // argument resizes or swaps a row. The outer table has fixed length.
    pub(super) fn row(
        &mut self,
        p: Pos,
        name: &str,
        index: Expr,
        mutable: bool,
    ) -> Res<(Ty, Val)> {
        let Binding::Rows(ty, ptr, write) = self.lookup(p, name)? else {
            return err(
                p,
                "buffer_argument",
                "expected a row of vectors or byteVectors",
            );
        };
        if mutable && !write {
            return err(p, "read_only", "row mutation requires mut");
        }
        let i = self.value(index, Ty::U64)?;
        let len = self.vector_slot(ptr, 0);
        self.guard(index.pos(), Ge, i, len, "row index out of bounds")?;
        // vx_rows_new bounds the complete allocation, including its length word.
        let offset = self.binary(Mul, i, Imm(24));
        let offset = self.binary(Add, offset, Imm(8));
        let address = self.binary(Add, ptr, offset);
        Ok((
            if ty == Ty::Vectors {
                Ty::Vector
            } else {
                Ty::ByteVector
            },
            address,
        ))
    }

    pub(super) fn swap_row(&mut self, p: Pos, args: Args) -> Res<()> {
        let usage = || {
            err(
                p,
                "borrow_mode",
                "use swapRow(mut rows[index], mut vectorName)",
            )
        };
        let Some([(true, left), (true, right)]) = args.exact() else {
            return usage();
        };
        let (E::Index(name, i), E::Var(other)) = (left.node(), right.node()) else {
            return usage();
        };
        let (ty, row) = self.row(left.pos(), name, i, true)?;
        let at = right.pos();
        let Binding::Vector(kind, ptr, write) = self.lookup(at, other)? else {
            return err(at, "type_mismatch", format!("expected {ty}"));
        };
        expect(at, ty, kind)?;
        if !write {
            return err(at, "read_only", "vector mutation requires mut");
        }
        self.code
            .push(Call(None, "vx_rows_swap".into(), vec![row, ptr]));
        Ok(())
    }
}
