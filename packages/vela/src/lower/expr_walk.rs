// Stage 1. Vela types a whole expression before the host emits any of it. Its
// diagnostics and constants are final. The host still emits the code and needs
// no second opinion on the operands inside a tree that Vela has accepted.
use super::expr_stage::{check, Catalog, Outcome};
use super::*;

// Each lowered function borrows the same signatures. Stage 1 also exposes
// an immutable word table to the Vela walk, built once for the whole program.
#[derive(Default)]
pub(super) struct Sigs<'a> {
    functions: HashMap<&'a str, &'a Func>,
    pub(super) catalog: std::rc::Rc<Catalog>,
}

impl<'a> std::ops::Deref for Sigs<'a> {
    type Target = HashMap<&'a str, &'a Func>;

    fn deref(&self) -> &Self::Target { &self.functions }
}

impl<'a> Sigs<'a> {
    pub(super) fn new() -> Self { Self::default() }

    pub(super) fn from_checked(
        functions: HashMap<&'a str, &'a Func>,
        records: &Records,
        names: &Names,
    ) -> Self {
        let enums = names.enums.iter().map(|(name, decl)| (name, decl.cases.len()));
        // These built-ins have fixed value inputs and optional mutable
        // outputs. Files and SQLite have variable arity.
        let builtins = [
            "home", "arg", "readFile", "readBlob", "writeFile", "writeBlob", "failure",
            "fail", "slice", "escapeHtml", "jsonQuote", "jsonUnquote", "jsonScan",
            "scan.words", "scan.integer", "scan.asBytes",
            "internKey", "resetDict", "jsonEvents", "jsonFields", "jsonRows", "jsonNumericRows",
        ];
        let mut catalog = Catalog::new(records, enums, functions.len() + builtins.len());
        for name in builtins {
            let (_, params, ret) = builtins::signature(name).unwrap();
            catalog.builtin(name, params, &ret);
        }
        for &f in functions.values() {
            if f.name == "main" || is_builtin(&f.name) || names.enums.contains_key(&f.name) {
                continue;
            }
            catalog.function(&f.name, &f.params, &f.ret, inline::may_inline(f));
        }
        Self { functions, catalog: catalog.into() }
    }
}

// How much of the expression being emitted Vela has already read.
#[derive(Clone, Copy, Default, PartialEq)]
pub(super) enum Walk {
    #[default]
    Unread,
    Whole,
    // Valid up to this node. Emission follows the order of the walk, so any
    // other node met before this one was read or contains it.
    Until(Id),
}

impl Ctx<'_> {
    pub(super) fn typed(&mut self, e: Expr, want: Option<Ty>) -> Res<(Ty, Val)> {
        match self.walk {
            Walk::Unread => {}
            // Its operands and whatever follows it have not been read yet.
            Walk::Until(node) if node == e.id => {
                self.walk = Walk::Unread;
                return self.emit(e, want);
            }
            _ => return self.emit(e, want),
        }
        let propagates = self.entry || self.ret.payload().is_some();
        let found = match check(e, want.as_ref(), propagates, &self.vars.names) {
            Outcome::Failed(error) => return Err(error),
            Outcome::Constant(ty, bits) => return Ok((ty, Imm(bits))),
            Outcome::Open(node) if node == e.id => return self.emit(e, want),
            Outcome::Open(node) => {
                self.walk = Walk::Until(node);
                None
            }
            Outcome::Type(ty) => {
                self.walk = Walk::Whole;
                Some(ty)
            }
        };
        let result = self.emit(e, want);
        self.walk = Walk::Unread;
        if let (Some(found), Ok((ty, _))) = (found, &result) {
            assert!(found == *ty, "Vela typed an expression as {found} instead of {ty}");
        }
        result
    }

    fn emit(&mut self, e: Expr, want: Option<Ty>) -> Res<(Ty, Val)> {
        let result = match &want {
            Some(ty) => self.lower_value(e, ty.clone()).map(|value| (ty.clone(), value)),
            None => self.lower_expr(e),
        };
        if let Err(error) = &result {
            self.expect_unread(e, want, error);
        }
        result
    }

    // Vela decides every name and literal unless the wanted type is one it does
    // not know. Without this check the host would quietly find the same error
    // itself, and no comparison could tell that a walk was skipped.
    #[cold]
    fn expect_unread(&mut self, e: Expr, want: Option<Ty>, error: &Error) {
        // While recovering, Vela leaves names with an unknown type to the host.
        if error.code == recover::SILENT {
            return;
        }
        let leaf = matches!(
            e.node(),
            E::Num(_) | E::Float(_) | E::Bool(_) | E::Str(_) | E::Var(_) | E::Len(_)
                | E::Array(_) | E::Closure(_)
        );
        let known = want.is_none_or(|ty| self.vars.names.word(&ty) != 0);
        assert!(!(leaf && known), "the host found {} in an operand that Vela should have read", error.code);
    }
}
