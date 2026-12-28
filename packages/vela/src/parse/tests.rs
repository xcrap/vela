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

fn expression(src: &str) -> Res<Expr> {
    let src = format!("fn test() {{ return {src} }}");
    let body = &mut parse(&src)?.pop().unwrap().body;
    let Stmt(_, S::Return(Some(e))) = body.pop().unwrap() else {
        panic!("expected return")
    };
    Ok(e)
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
        assert!(matches!(expression(spelling).unwrap().1, E::Num(n) if n == expected));
    }
    for expected in 0..=255 {
        for spelling in [
            format!(r"'\x{expected:02x}'"),
            format!(r"'\x{expected:02X}'"),
        ] {
            assert!(matches!(expression(&spelling).unwrap().1, E::Num(n) if n == expected));
        }
    }
    assert!(matches!(expression(r#""it's text""#).unwrap().1, E::Str(s) if s == "it's text"));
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
    assert_eq!(unit(src, 55).unwrap_err().pos, 55 + src.find('\\').unwrap());
}

#[test]
fn accepts_complete_literals_only() {
    assert!(matches!(expression("0xF_F").unwrap().1, E::Num(255)));
    assert!(matches!(
        expression("18_446_744_073_709_551_615").unwrap().1,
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
    let Expr(_, E::Binary(eq, mask, _)) = expression("x >> 2 + 3 * 5 & 1 == 0").unwrap() else {
        panic!()
    };
    let E::Binary(and, shift, _) = mask.1 else {
        panic!()
    };
    let E::Binary(shr, _, add) = shift.1 else {
        panic!()
    };
    let E::Binary(plus, _, mul) = add.1 else {
        panic!()
    };
    let E::Binary(times, _, _) = mul.1 else {
        panic!()
    };
    assert_eq!([eq, and, shr, plus, times].each_ref().map(|op| op.as_str()), ["==", "&", ">>", "+", "*"]);
    let Expr(_, E::Binary(_, left, _)) = expression("3 - 2 - 1").unwrap() else {
        panic!()
    };
    assert!(matches!(left.1, E::Binary(_, _, _)));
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
    assert!(matches!(funcs[0].body[0].1, S::Each(_, true, _, _)));
    let S::Eval(Expr(_, E::Call(_, args))) = &funcs[1].body[1].1 else {
        panic!()
    };
    assert!(args[0].0);
    assert!(matches!(funcs[1].body[2].1, S::Range(..)));
}

#[test]
fn declarations_use_global_offsets_and_named_types() {
    let source = "import lib\nstruct User { name: string, active: bool }\nfn show(p: lib.Point) -> User { return User(p.name, true) }";
    let parsed = unit(source, 200).unwrap();
    assert_eq!(parsed.imports, vec![(207, "lib".to_owned())]);
    assert_eq!(parsed.records[0].fields[0].ty, Ty::Str);
    assert_eq!(parsed.records[0].pos, 200 + source.find("User").unwrap());
    assert_eq!(parsed.funcs[0].params[0].ty, Ty::Struct("lib.Point".into()));
    assert_eq!(parsed.funcs[0].ret, Ty::Struct("User".into()));
    assert_eq!(unit("// á\n@", 200).unwrap_err().pos, 206);
}

#[test]
fn field_access_and_qualified_calls_are_distinct() {
    let parsed = parse("fn f() { p.x = m.len(p.name) }").unwrap();
    let Stmt(_, S::SetField(receiver, field, Expr(_, E::Call(name, args)))) = &parsed[0].body[0]
    else {
        panic!("expected field assignment")
    };
    assert_eq!(
        (receiver.as_str(), field.as_str(), name.as_str()),
        ("p", "x", "m.len")
    );
    assert!(matches!(&args[0].1.1,E::Field(base,member) if base=="p" && member=="name"));
    assert!(matches!(expression("p.len").unwrap().1, E::Len(_)));
    assert_eq!(
        unit("struct X { len: u64 }", 0).unwrap_err().code,
        "reserved_field"
    );
    assert_eq!(
        unit("struct X { a: bool b: u64 }", 0).unwrap_err().code,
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
