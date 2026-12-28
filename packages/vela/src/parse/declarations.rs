// The Vela grammar drives sequential callbacks on one live reader.
use super::*;
use super::spelling::Spelling;

struct Reader<'p, 's, T> {
    parser: &'p mut Parser<'s>,
    out: T,
    pending: Option<(Pos, String)>,
    error: Option<Error>,
}
impl<'p, 's, T> Reader<'p, 's, T> {
    fn new(parser: &'p mut Parser<'s>, out: T) -> Self {
        Self { parser, out, pending: None, error: None }
    }
    fn read(&mut self, f: impl FnOnce(&mut Parser, &mut T) -> Res<()>) -> usize {
        match f(self.parser, &mut self.out) {
            Ok(()) => 1,
            Err(e) => {
                self.error = Some(e);
                0
            }
        }
    }
    fn finish(self) -> Res<T> {
        self.error.map_or(Ok(self.out), Err)
    }
}

#[path = "names_stage.rs"]
mod names_stage;

type Test<T> = extern "C" fn(&mut Reader<T>, Spelling) -> usize;
type Step<T> = extern "C" fn(&mut Reader<T>) -> usize;
type Flag<T> = extern "C" fn(&mut Reader<T>, usize) -> usize;

// Only opaque pointers cross the ABI. A Vela boolean occupies one word.
#[allow(improper_ctypes)]
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_name_allowed")]
    fn vela_name_allowed(bytes: *const u8, len: usize) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_unit")]
    fn vela_parse_unit(
        r: &mut Reader<Unit>,
        at: Test<Unit>,
        take: Test<Unit>,
        newline: Step<Unit>,
        module: Step<Unit>,
        procedure: Step<Unit>,
        record: Step<Unit>,
        constant: Step<Unit>,
        variants: Step<Unit>,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_fields")]
    fn vela_parse_fields(
        r: &mut Reader<Record>,
        at: Test<Record>,
        take: Test<Record>,
        require: Test<Record>,
        newline: Step<Record>,
        begin: Step<Record>,
        name: Step<Record>,
        field: Step<Record>,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_function")]
    fn vela_parse_function(
        r: &mut Reader<Func>,
        at: Test<Func>,
        take: Test<Func>,
        require: Test<Func>,
        newline: Step<Func>,
        begin: Flag<Func>,
        name: Step<Func>,
        parameter: Flag<Func>,
        output: Step<Func>,
        body: Step<Func>,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_closure")]
    fn vela_parse_closure(
        r: &mut Reader<Closure>,
        nested: usize,
        require: Test<Closure>,
        read: Test<Closure>,
    ) -> usize;
}

pub(super) fn name_allowed(word: &str) -> bool {
    // SAFETY: this checked slice stays borrowed for the call.
    unsafe { vela_name_allowed(word.as_ptr(), word.len()) != 0 }
}

extern "C" fn at<T>(r: &mut Reader<T>, keyword: Spelling) -> usize {
    (r.parser.peek().text == keyword.text()) as usize
}

extern "C" fn take<T>(r: &mut Reader<T>, keyword: Spelling) -> usize {
    r.parser.take(keyword.text()) as usize
}

extern "C" fn require<T>(r: &mut Reader<T>, token: Spelling) -> usize {
    r.read(|p, _| p.need(token.text()))
}

// A field or parameter keeps its name and location until its type is read.
extern "C" fn name<T>(r: &mut Reader<T>) -> usize {
    let pos = r.parser.peek().pos;
    match r.parser.name() {
        Ok(word) => {
            r.pending = Some((pos, word));
            1
        }
        Err(e) => {
            r.error = Some(e);
            0
        }
    }
}

extern "C" fn newline<T>(r: &mut Reader<T>) -> usize {
    r.parser.peek().new_line as usize
}

extern "C" fn module(r: &mut Reader<Unit>) -> usize {
    r.read(|p, u| {
        u.imports.push((p.peek().pos, p.name()?));
        Ok(())
    })
}

extern "C" fn procedure(r: &mut Reader<Unit>) -> usize {
    r.read(|p, u| {
        u.funcs.push(p.function()?);
        Ok(())
    })
}

extern "C" fn record(r: &mut Reader<Unit>) -> usize {
    r.read(|p, u| {
        u.records.push(p.record()?);
        Ok(())
    })
}

pub(super) fn parse(mut parser: Parser) -> Res<Unit> {
    let mut r = Reader::new(&mut parser, Unit::default());
    // SAFETY: sequential callbacks cannot escape the live reader.
    match unsafe { vela_parse_unit(&mut r, at, take, newline, module, procedure, record,
        names_stage::constant, names_stage::variants) } {
        0 => r.finish(),
        1 => parser.expected("a module name on the same line"),
        2 => parser.expected("a newline after the module name"),
        3 => err(parser.peek().pos, "import_order", "put imports before any declarations"),
        _ => parser.expected(names::DECLARATION),
    }
}

extern "C" fn record_name(r: &mut Reader<Record>) -> usize {
    r.read(|p, record| {
        record.pos = p.peek().pos;
        record.name = p.name()?;
        Ok(())
    })
}

extern "C" fn field(r: &mut Reader<Record>) -> usize {
    let pending = r.pending.take();
    r.read(|p, record| {
        let Some((pos, name)) = pending else { return p.expected("a name") };
        record.fields.push(Param { pos, name, ty: p.ty()?, mutable: false });
        Ok(())
    })
}

extern "C" fn begin(r: &mut Reader<Func>, external: usize) -> usize {
    r.read(|p, f| {
        f.external = external != 0;
        f.pos = p.peek().pos;
        f.name = p.name()?;
        Ok(())
    })
}

extern "C" fn parameter(r: &mut Reader<Func>, mutable: usize) -> usize {
    let pending = r.pending.take();
    r.read(|p, f| {
        let Some((pos, name)) = pending else { return p.expected("a name") };
        f.params.push(Param { pos, name, ty: p.parameter_type()?, mutable: mutable != 0 });
        Ok(())
    })
}

extern "C" fn output(r: &mut Reader<Func>) -> usize {
    r.read(|p, f| {
        f.ret = p.ty()?;
        Ok(())
    })
}

extern "C" fn body(r: &mut Reader<Func>) -> usize {
    r.read(|p, f| {
        f.body = p.block(0)?;
        Ok(())
    })
}

extern "C" fn closure_part(r: &mut Reader<Closure>, part: Spelling) -> usize {
    r.read(|p, closure| match part.text() {
        "captures" => p.item_list(b']', false, |p, _| {
            closure.captures.push((p.peek().pos, p.name()?));
            Ok(())
        }),
        "parameters" => p.item_list(b')', false, |p, mutable| {
            closure.params.push((p.peek().pos, mutable, p.name()?));
            Ok(())
        }),
        "body" => {
            closure.body = p.block(0)?;
            Ok(())
        }
        _ => p.expected("a closure"),
    })
}

impl Parser<'_> {
    pub(super) fn closure(&mut self, pos: Pos) -> Res<E> {
        let nested = std::mem::replace(&mut self.in_closure, true);
        let mut r = Reader::new(self, Closure {
            captures: Vec::new(), params: Vec::new(), body: Vec::new(),
        });
        // SAFETY: the parser and unfinished closure outlive all callbacks.
        let status = unsafe { vela_parse_closure(&mut r, nested as usize, require, closure_part) };
        r.parser.in_closure = nested;
        if status != 0 {
            return err(pos, "nested_closure", "move the inner closure to a named function");
        }
        Ok(E::Closure(Box::new(r.finish()?)))
    }

    fn record(&mut self) -> Res<Record> {
        let mut r = Reader::new(self, Record { pos: 0, name: String::new(), fields: Vec::new() });
        // SAFETY: the parser and unfinished record outlive all callbacks.
        match unsafe { vela_parse_fields(&mut r, at, take, require, newline, record_name, name, field) } {
            0 => r.finish(),
            1 => err(self.peek().pos, "reserved_field", "'len' is reserved for byte lengths"),
            _ => self.expected("a comma, newline or '}' after the field"),
        }
    }

    fn function(&mut self) -> Res<Func> {
        let mut r = Reader::new(
            self,
            Func {
                external: false,
                imports: Default::default(),
                pos: 0,
                name: String::new(),
                params: Vec::new(),
                ret: Ty::Void,
                body: Vec::new(),
            },
        );
        // SAFETY: the parser and unfinished function outlive all callbacks.
        match unsafe {
            vela_parse_function(&mut r, at, take, require, newline, begin, name, parameter, output, body)
        } {
            0 => r.finish(),
            _ => self.expected("a newline after the external declaration"),
        }
    }
}
