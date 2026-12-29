use super::*;

fn calls(source: &str) -> Tree {
    parse::unit(&source.into(), 0).unwrap().tree
}

fn names(tree: &Tree) -> Vec<&str> {
    let ids = (1..tree.len() as Id).filter(|&id| tree.kind(id) == kind::CALL);
    ids.map(|id| tree.text(tree.word(id, 2))).collect()
}

#[test]
fn a_qualified_name_is_stored_once() {
    let imports = ["net".to_owned(), "tls".to_owned()];
    let mut tree = calls(&format!("fn f() {{ s = \"\\t\"\n{} }}", "f()\ng()\ntls . open()\nprint(1)\nnet.get()\n".repeat(500)));
    assert_eq!(qualify_calls(&mut tree, "http.module.", &imports), Some(0));
    let expected = ["http.module.f", "http.module.g", "http.tls.open", "print", "net.get"];
    assert!(names(&tree).chunks(5).all(|names| names == expected));
    // The dotted names came from the parser, one copy per call.
    let parsed = "\t".len() + 500 * "tls.opennet.get".len();
    assert_eq!(&tree.text[parsed..], expected[..3].concat());
}

// Leave this many bytes of the text that references can reach. Zeroed memory
// costs nothing until it is touched, and the vector already has its final
// capacity, so that adding a name does not copy it.
fn fill(tree: &mut Tree, room: usize) {
    let mut text = vec![0; u32::MAX as usize];
    text[..tree.text.len()].copy_from_slice(tree.text.as_bytes());
    text.truncate(u32::MAX as usize - room);
    // SAFETY: a string and zeros after it are valid UTF-8.
    tree.text = unsafe { String::from_utf8_unchecked(text) };
}

#[test]
fn names_that_do_not_fit_are_refused() {
    for (room, fits) in [("m.fm.long".len(), true), ("m.fm.lon".len(), false), (0, false)] {
        let mut tree = calls("fn f() { f()\nlong()\nf() }");
        fill(&mut tree, room);
        assert_eq!(qualify_calls(&mut tree, "m.", &[]), fits.then_some(0), "{room} bytes");
        if fits {
            assert_eq!(names(&tree), ["m.f", "m.long", "m.f"]);
        }
    }
    // An unknown module is the more useful error, wherever it stands.
    for source in ["fn f() { f()\ntls.open() }", "fn f() { tls.open()\nf() }"] {
        let mut tree = calls(source);
        fill(&mut tree, 0);
        assert!(qualify_calls(&mut tree, "m.", &[]).is_some_and(|id| id != 0));
    }
}
