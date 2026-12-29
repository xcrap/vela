// One vocabulary for fields, signatures and locals. The same type always
// has the same number even when it first appears in a callee's return type.
use super::*;

#[derive(Default)]
pub(in super::super) struct Catalog {
    declared: Vec<Ty>,
    numbered: HashMap<String, u64>,
    handlers: Vec<(Ty, u64)>,
    pub(super) fields: Vec<[u64; 16]>,
    pub(super) labels: String,
    pub(super) calls: Vec<u64>,
}

// Constructor headers refer to a field row or an enum case count. No
// parameter labels follow them. Bit 9 is reserved for inlineable functions.
const CONSTRUCTOR: u64 = 1 << 10;
const BUILTIN: u64 = 1 << 11;

impl Catalog {
    pub(in super::super) fn new<'a>(
        records: &Records,
        enums: impl ExactSizeIterator<Item = (&'a String, usize)>,
        functions: usize,
    ) -> Self {
        let mut table = Self::default();
        for name in records.keys() {
            table.declare(Ty::Struct((*name).into()), name, b'#');
        }
        let size = (functions + records.len() + enums.len()).next_power_of_two();
        table.calls.resize(size + 1, 0);
        table.calls[0] = size as u64;
        for (name, count) in enums {
            table.declare(Ty::Enum(name.clone()), name, b'e');
            table.header(name, table.numbered[name] | CONSTRUCTOR, count);
        }
        table.fields.resize(records.len(), [0; 16]);
        for (name, record) in records {
            let mut row = [0; 16];
            for (i, field) in record.fields.iter().enumerate() {
                row[2 * i] = table.store(&field.name);
                row[2 * i + 1] = table.word(&field.ty);
            }
            let ty = table.numbered[*name];
            table.fields[(ty >> 32) as usize] = row;
            // Some value constructors have the same spelling as a built-in.
            // In that case the built-in is looked up first by Ctx::call.
            if !is_builtin(name) {
                table.header(name, ty | CONSTRUCTOR, record.fields.len());
            }
        }
        table
    }

    fn declare(&mut self, ty: Ty, name: &str, tag: u8) {
        let word = u64::from(tag) | (self.declared.len() as u64) << 32;
        self.declared.push(ty);
        self.numbered.insert(name.into(), word);
    }

    fn store(&mut self, name: &str) -> u64 {
        let reference = Tree::span(self.labels.len(), name.len());
        self.labels.push_str(name);
        reference
    }

    pub(super) fn label(&self, span: u64) -> &str {
        let start = span as u32 as usize;
        &self.labels[start..start + (span >> 32) as usize]
    }

    fn header(&mut self, name: &str, mode: u64, count: usize) {
        let hash = hash(name);
        let bucket = 1 + (hash & (self.calls[0] - 1)) as usize;
        let prior = self.calls[bucket];
        self.calls[bucket] = self.calls.len() as u64;
        let reference = self.store(name);
        self.calls.extend([reference, mode, count as u64, hash << 32 | prior]);
    }

    // These built-ins use fixed signatures with value inputs and optional
    // named outputs. Keep loan tags out of the ordinary value vocabulary.
    pub(super) fn builtin_param(&self, ty: &Ty) -> u64 {
        match ty {
            Ty::Dict => b'd'.into(),
            Ty::Words => b'w'.into(),
            _ => self.word(ty),
        }
    }

    pub(in super::super) fn builtin(&mut self, name: &str, params: &[Ty], ret: &Ty) {
        let result = if *ret == Ty::Void { u64::from(b'v') } else { self.word(ret) };
        if result == 0 || params.iter().any(|ty| self.builtin_param(ty) == 0) {
            return;
        }
        self.header(name, result | BUILTIN, params.len());
        for ty in params {
            self.calls.extend([self.builtin_param(ty), 0]);
        }
    }

    // A handler has no global name. Store one unlinked signature for each
    // supported callback type, then point to it from the live scope entry.
    pub(super) fn handler(&self, ty: &Ty) -> u64 {
        self.handlers.iter().find(|(kind, _)| kind == ty).map_or(0, |row| row.1)
    }

    fn register_handler(&mut self, ty: &Ty) {
        let (Ty::Callback(inputs, ret) | Ty::Scoped(inputs, ret)) = ty else { return };
        let result = if **ret == Ty::Void { u64::from(b'v') } else { self.word(ret) };
        if result == 0 || self.handler(ty) != 0
            || inputs.iter().any(|(write, input)| *write || self.word(input) == 0)
        {
            return;
        }
        self.handlers.push((ty.clone(), self.calls.len() as u64));
        self.calls.extend([0, result, inputs.len() as u64, 0]);
        for (i, (_, input)) in inputs.iter().enumerate() {
            let label = self.store(&format!("#{}", i + 1));
            self.calls.extend([self.word(input), label]);
        }
    }

    // Same hash and four-word header as exprLookup. Parameter pairs follow
    // the header in evaluation order. Buffer loans and callbacks still need
    // the host's reservation checks, so never expose a partial signature.
    pub(in super::super) fn function(&mut self, name: &str, params: &[Param], ret: &Ty, inline: bool) {
        // Even a function with borrowed parameters can invoke value handlers.
        for param in params {
            self.register_handler(&param.ty);
        }
        let result = if *ret == Ty::Void { u64::from(b'v') } else { self.word(ret) };
        if result == 0 || params.iter().any(|p| p.mutable || self.word(&p.ty) == 0) {
            return;
        }
        let mode = result | (u64::from(inline) << 9);
        self.header(name, mode, params.len());
        for param in params {
            let label = self.store(&param.name);
            self.calls.extend([self.word(&param.ty), label]);
        }
    }

    // Zero for a type that no expression in the subset can have.
    pub(super) fn word(&self, ty: &Ty) -> u64 {
        let tag = match ty {
            Ty::U64 => b'u',
            Ty::I64 => b'i',
            Ty::F64 => b'f',
            Ty::Bool => b'b',
            Ty::Str => b's',
            Ty::Blob => b'B',
            Ty::Struct(name) | Ty::Enum(name) => return self.numbered.get(name).copied().unwrap_or(0),
            Ty::Result => return RESULT | u64::from(b's'),
            Ty::Checked(value) => {
                let payload = self.word(value);
                return if payload == 0 { 0 } else { RESULT | payload };
            }
            _ => return 0,
        };
        tag.into()
    }

    pub(in super::super) fn field_table(&self) -> (&[u64], &[u8]) {
        (self.fields.as_flattened(), self.labels.as_bytes())
    }

    pub(in super::super) fn ty(&self, word: u64) -> Ty {
        let value = match word as u8 {
            b'u' => Ty::U64,
            b'i' => Ty::I64,
            b'f' => Ty::F64,
            b'b' => Ty::Bool,
            b's' => Ty::Str,
            b'B' => Ty::Blob,
            b'#' | b'e' => self.declared[(word >> 32) as usize].clone(),
            _ => unreachable!("invalid Vela expression type"),
        };
        match (word & RESULT != 0, value) {
            (false, value) => value,
            (true, Ty::Str) => Ty::Result,
            (true, value) => Ty::Checked(Box::new(value)),
        }
    }
}
