use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_view")]
    fn vela_view(
        nodes: *const u64, node_words: usize,
        source: *const u8, source_len: usize,
        names: *const u8, names_len: usize,
        scope: *const u64, scope_len: usize,
        id: u64, write: u64,
    ) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_view_field")]
    fn vela_view_field(ty: u64) -> u64;
}

impl Ctx<'_> {
    pub(super) fn view_loan<'e>(
        &mut self, e: Expr<'e>, args: Args<'e>, mutable: bool,
    ) -> Res<Loan<'e>> {
        let tree = e.tree;
        let (names, scope) = self.vars.names.words();
        // SAFETY: all four slices are live and immutable during this call.
        let code = unsafe {
            vela_view(
                tree.words.as_ptr(), tree.words.len(),
                tree.source.as_ptr(), tree.source.len(),
                names.as_ptr(), names.len(), scope.as_ptr(), scope.len(),
                e.id.into(), mutable.into(),
            )
        };
        let code = u8::try_from(code).expect("invalid view plan");
        if code == b'R' {
            return err(e.pos(), "read_only", "a byte view is read-only, pass the whole buffer with mut");
        }
        if code == b'A' {
            return err(e.pos(), "arity", "use view(data, start, count) with a named u8[] or Blob");
        }
        let [(_, source), (_, start), (_, count)] = args.exact().expect("checked view arguments");
        let p = source.pos();
        let var = match source.node() {
            E::Var(name) => Some(name),
            _ => None,
        };
        let base = match code {
            b'B' => {
                let (base, len) = self.buffer(p, var.unwrap(), false)?;
                return Ok((var, base, len, start, count));
            }
            b'S' => {
                let Binding::Scalar(_, r, _) = self.lookup(p, var.unwrap())? else { unreachable!() };
                Reg(r)
            }
            b'F' => {
                let (ty, base) = self.expr(source)?;
                // SAFETY: the field type is a scalar word.
                if unsafe { vela_view_field(self.vars.names.word(&ty)) } != u64::from(b'S') {
                    return err(p, "buffer_argument", "view needs a named u8[] or Blob");
                }
                base
            }
            b'L' => {
                self.lookup(p, var.unwrap())?;
                unreachable!("view lookup expected an unavailable name")
            }
            b'T' => {
                let Binding::Buffer(ty, ..) = self.lookup(p, var.unwrap())? else { unreachable!() };
                return err(p, "type_mismatch", format!("expected u8[], found {ty}"));
            }
            b'N' => return err(p, "not_buffer", "view needs a u8[] or Blob"),
            b'X' => return err(p, "buffer_argument", "view needs a named u8[] or Blob"),
            _ => unreachable!("invalid Vela view plan"),
        };
        let len = self.reg();
        self.code.push(Length(len, base));
        Ok((var, base, Reg(len), start, count))
    }
}
