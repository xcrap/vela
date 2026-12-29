use super::lexer::{string, vela_scan_word};
use super::*;

#[test]
fn asm_word_matches_ascii_for_all_bytes() {
    for byte in 0..=u8::MAX {
        let bytes = [b'a', byte, b'Z'];
        for n in 0..=bytes.len() {
            let expected = bytes[..n]
                .iter()
                .take_while(|c| c.is_ascii_alphanumeric() || **c == b'_')
                .count();
            // SAFETY: n is bounded by the backing array, including n == 0.
            assert_eq!(unsafe { vela_scan_word(bytes.as_ptr(), n) }, expected);
        }
    }
}

#[test]
fn asm_trivia_handles_eof_unicode_and_division() {
    let tokens = lex("\t// café 🔥\r\nHello9/_42 // ends at EOF").unwrap();
    assert_eq!(
        tokens.iter().map(|t| t.text).collect::<Vec<_>>(),
        ["Hello9", "/", "_42", ""]
    );
    assert!(tokens[0].new_line);
    assert!(tokens[1..].iter().all(|t| !t.new_line));
    assert_eq!(lex(" /").unwrap()[0].text, "/");
    assert_eq!(lex("//").unwrap().len(), 1);
    assert_eq!(lex("").unwrap().len(), 1);
    assert_eq!(lex("a\rb").unwrap()[1].pos, 2);
}

#[test]
fn strings_are_utf8_and_preserve_slashes() {
    let raw = r#""São // \\ \" \t\r\n""#;
    assert_eq!(string(lex(raw).unwrap()[0]).unwrap(), "São // \\ \" \t\r\n");
    assert_eq!(lex("\"abc\n").unwrap_err().code, "unterminated_string");
    assert_eq!(
        parse(r#"fn f() { print("\q") }"#).unwrap_err().code,
        "invalid_escape"
    );
}

// Views borrow the tree, so keep the function that owns it.
#[derive(Debug)]
struct Returned(Func);

impl Returned {
    fn node(&self) -> E<'_> {
        let Some(S::Return(Some(e))) = self.0.body().iter().last().map(Stmt::node) else {
            panic!("expected return")
        };
        e.node()
    }
}

fn expression(src: &str) -> Res<Returned> {
    let src = format!("fn test() {{ return {src} }}");
    Ok(Returned(parse(&src)?.pop().unwrap()))
}

fn statement(function: &Func, index: usize) -> S<'_> {
    function.body().iter().nth(index).unwrap().node()
}

#[test]
fn single_quoted_bytes_are_numeric_literals() {
    for (spelling, expected) in [
        ("'A'", 65),
        ("' '", 32),
        ("'/'", 47),
        ("'\"'", 34),
        (r"'\n'", 10),
        (r"'\t'", 9),
        (r"'\r'", 13),
        (r"'\0'", 0),
        (r"'\\'", 92),
        (r"'\''", 39),
        (r#"'\"'"#, 34),
    ] {
        assert!(matches!(expression(spelling).unwrap().node(), E::Num(n) if n == expected));
    }
    for expected in 0..=255 {
        for spelling in [
            format!(r"'\x{expected:02x}'"),
            format!(r"'\x{expected:02X}'"),
        ] {
            assert!(matches!(expression(&spelling).unwrap().node(), E::Num(n) if n == expected));
        }
    }
    assert!(matches!(expression(r#""it's text""#).unwrap().node(), E::Str(s) if s == "it's text"));
}

#[test]
fn invalid_bytes_have_specific_errors_and_offsets() {
    for bad in ["''", "'ab'", "'é'", "'🌊'", "'\t'", "'\0'"] {
        assert_eq!(expression(bad).unwrap_err().code, "invalid_byte", "{bad:?}");
    }
    for bad in [r"'\x'", r"'\xF'", r"'\xFFF'", r"'\xg1'", r"'\q'"] {
        assert_eq!(expression(bad).unwrap_err().code, "invalid_escape", "{bad}");
    }
    for bad in ["'A", "'\r'", "'\n'", "'\\'"] {
        assert_eq!(expression(bad).unwrap_err().code, "unterminated_byte");
    }
    let src = r#"fn f() { print("é" + '\xZZ') }"#;
    assert_eq!(unit(&src.into(), 55).unwrap_err().pos, 55 + src.find('\\').unwrap());
}

#[test]
fn accepts_complete_literals_only() {
    assert!(matches!(expression("0xF_F").unwrap().node(), E::Num(255)));
    assert!(matches!(
        expression("18_446_744_073_709_551_615").unwrap().node(),
        E::Num(u64::MAX)
    ));
    for bad in ["12foo", "0x", "0x_1", "1__2", "1_", "0xFG"] {
        assert_eq!(expression(bad).unwrap_err().code, "invalid_integer");
    }
    assert_eq!(
        expression("18446744073709551616").unwrap_err().code,
        "integer_overflow"
    );
}

#[test]
fn arithmetic_shift_mask_compare_in_order() {
    let parsed = expression("x >> 2 + 3 * 5 & 1 == 0").unwrap();
    let E::Binary(eq, mask, _) = parsed.node() else {
        panic!()
    };
    let E::Binary(and, shift, _) = mask.node() else {
        panic!()
    };
    let E::Binary(shr, _, add) = shift.node() else {
        panic!()
    };
    let E::Binary(plus, _, mul) = add.node() else {
        panic!()
    };
    let E::Binary(times, _, _) = mul.node() else {
        panic!()
    };
    assert_eq!([eq, and, shr, plus, times].each_ref().map(|op| op.as_str()), ["==", "&", ">>", "+", "*"]);
    let parsed = expression("3 - 2 - 1").unwrap();
    let E::Binary(_, left, _) = parsed.node() else {
        panic!()
    };
    assert!(matches!(left.node(), E::Binary(_, _, _)));
}

#[test]
fn borrows_and_iteration_keep_mut_marker() {
    let funcs = parse(
        r#"
        fn invert(mut pixels: u8[]) {
            for mut pixel in pixels {
                pixel = 255 -
                    pixel
            }
        }
        fn main() {
            pixels = [0, 1, 2,]
            invert(mut pixels)
            for i in 0..pixels.len {
                pixels[i] = (pixels[i]
                    + 1)
            }
        }"#,
    )
    .unwrap();
    assert!(funcs[0].params[0].mutable);
    assert!(matches!(statement(&funcs[0], 0), S::Each(_, true, _, _)));
    let S::Eval(call) = statement(&funcs[1], 1) else {
        panic!()
    };
    let E::Call(_, args) = call.node() else {
        panic!()
    };
    assert!(args.first().unwrap().0);
    assert!(matches!(statement(&funcs[1], 2), S::Range(..)));
}

#[test]
fn declarations_use_global_offsets_and_named_types() {
    let source = "import lib\nstruct User { name: string, active: bool }\nfn show(p: lib.Point) -> User { return User(p.name, true) }";
    let parsed = unit(&source.into(), 200).unwrap();
    assert_eq!(parsed.imports, vec![(207, "lib".to_owned())]);
    assert_eq!(parsed.records[0].fields[0].ty, Ty::Str);
    assert_eq!(parsed.records[0].pos, 200 + source.find("User").unwrap());
    assert_eq!(parsed.funcs[0].params[0].ty, Ty::Struct("lib.Point".into()));
    assert_eq!(parsed.funcs[0].ret, Ty::Struct("User".into()));
    assert_eq!(unit(&"// á\n@".into(), 200).unwrap_err().pos, 206);
}

#[test]
fn field_access_and_qualified_calls_are_distinct() {
    let parsed = parse("fn f() { p.x = m.len(p.name) }").unwrap();
    let S::SetField(receiver, field, value) = statement(&parsed[0], 0) else {
        panic!("expected field assignment")
    };
    let E::Call(name, args) = value.node() else {
        panic!("expected a call")
    };
    assert_eq!((receiver, field, name), ("p", "x", "m.len"));
    let (_, argument) = args.first().unwrap();
    assert!(matches!(argument.node(), E::Field("p", "name")));
    assert!(matches!(expression("p.len").unwrap().node(), E::Len(_)));
    assert_eq!(
        unit(&"struct X { len: u64 }".into(), 0).unwrap_err().code,
        "reserved_field"
    );
    assert_eq!(
        unit(&"struct X { a: bool b: u64 }".into(), 0).unwrap_err().code,
        "syntax_error"
    );
}

#[test]
fn incomplete_or_adjacent_statements_are_rejected() {
    for bad in [
        "fn",
        "fn f(",
        "fn f() {",
        "fn f() { x = 1 y = 2 }",
        "fn f() { x = 1; }",
        "fn f() { x = f( }",
        "fn f() { if true {} else }",
        "fn f() { for mut i in 0..1 {} }",
    ] {
        assert!(parse(bad).is_err(), "{bad}");
    }
}

#[test]
fn recursion_and_long_left_chains_are_bounded() {
    for bad in [
        "!".repeat(512) + "true",
        "1+".repeat(512) + "1",
        format!("({}1){}", "1+".repeat(36), "+1".repeat(36)),
    ] {
        assert_eq!(expression(&bad).unwrap_err().code, "nesting_limit");
    }
    let deep = format!("fn f() {{ {} }}", "if true { ".repeat(512));
    assert_eq!(parse(&deep).unwrap_err().code, "nesting_limit");
}

const EVERY_FORM: &str = r#"
extern fn hash(data: u8[]) -> u64
fn f(mut a: u8[], b: u8[]) -> u64 {
    x = 1
    (x) = -a[0]? + 2.5
    y = move x
    a[1] = 'c'
    p.name = "caf\te"
    lib.run(mut a, ["plain", f64(2),], fn[x, y](mut q, r) { return r })
    if x == 1 { return } else if !true { g() } else { }
    while p.len < 3 { z = p.size }
    for i in 0..3 { }
    for mut v in (a) { v }
    return move a
}
"#;

// Read the raw links, so a wrong view cannot hide a wrong layout.
fn children(tree: &Tree, id: Id) -> Vec<Id> {
    let chain = |word| {
        let first = tree.word(id, word) as Id;
        std::iter::successors((first != 0).then_some(first), |&id| {
            Some(tree.word(id, 4) as Id).filter(|&next| next != 0)
        })
        .collect::<Vec<_>>()
    };
    match tree.kind(id) {
        kind::NUM | kind::FLOAT | kind::BOOL | kind::STR | kind::VAR | kind::LEN | kind::FIELD
        | kind::BINDING | kind::MOVE | kind::RETURN_MOVE | kind::FIELD_NAME | kind::SOURCE_NAME => Vec::new(),
        kind::CLOSURE | kind::BINARY => [chain(2), chain(3)].concat(),
        _ => chain(3),
    }
}

#[test]
fn every_node_has_one_parent() {
    let mut parsed = unit(&EVERY_FORM.into(), 1000).unwrap();
    parsed.seal();
    let [external, function] = &parsed.funcs[..] else { panic!() };
    assert!(Rc::ptr_eq(&external.tree, &function.tree));
    assert_eq!((external.body, external.body().is_empty()), (0, true));
    let tree = &function.tree;
    let mut parents = vec![0; tree.len()];
    let mut kinds = std::collections::HashSet::new();
    let mut open = vec![function.body];
    while let Some(id) = open.pop() {
        parents[id as usize] += 1;
        kinds.insert(tree.kind(id));
        let below = children(tree, id);
        if matches!(tree.kind(id), kind::BLOCK | kind::CALL | kind::ARRAY) {
            assert_eq!(tree.word(id, 0) >> 32, below.len() as u64);
        }
        open.extend(below);
    }
    assert_eq!(kinds.len(), 28, "a kind is missing from the program");
    assert!(parents.iter().all(|&n| n <= 1));
    // Node 0 is reserved. The seed leaves nothing else unreachable.
    #[cfg(not(vela_bootstrap))]
    assert_eq!(parents.iter().filter(|&&n| n == 0).count(), 1);
}

#[test]
fn positions_include_the_base_and_text_stays_in_the_source() {
    let mut parsed = unit(&EVERY_FORM.into(), 1000).unwrap();
    parsed.seal();
    let function = &parsed.funcs[1];
    let at = |text: &str| 1000 + EVERY_FORM.find(text).unwrap();
    // Only a decoded string and a qualified call need a copy.
    assert_eq!(function.tree.text, "caf\telib.run");
    assert_eq!(function.tree.word(function.body, 1) as Pos, at("{\n    x = 1"));
    let target = function.body().iter().nth(1).unwrap();
    assert_eq!(target.pos(), at("(x) = "));
    assert!(matches!(target.node(), S::Assign("x", _)));
    let branch = function.body().iter().nth(6).unwrap();
    let [_, _, other] = children(&function.tree, branch.id)[..] else { panic!() };
    assert_eq!(function.tree.word(other, 1) as Pos, at("if !true"));
    let S::Each("v", true, "a", body) = statement(function, 9) else { panic!() };
    assert_eq!(body.iter().count(), 1);
}
