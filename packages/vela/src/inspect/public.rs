// What an importer should see of a module. Vela has no visibility keyword.
// A module can name its public declarations in a comment, optionally grouped:
//
//   // Public client: get, post, Request,
//   //   send
//
// Without such a comment every declaration is public. Operations supplied by
// the compiler have no declaration, so natives.txt lists their signatures.

pub type Groups = Vec<(String, Vec<String>)>;

// Labelled names in source order. A repeated label extends its first group.
pub fn groups(source: &str) -> Groups {
    let mut groups = Groups::new();
    let mut open = None;
    for line in source.lines() {
        let names = if let Some((label, names)) = heading(line) {
            let known = groups.iter().position(|(name, _)| name == label);
            open = known.or_else(|| {
                groups.push((label.into(), Vec::new()));
                Some(groups.len() - 1)
            });
            names
        } else if let (Some(_), Some(names)) = (open, line.strip_prefix("//   ")) {
            names
        } else {
            open = None;
            continue;
        };
        if let Some(i) = open {
            groups[i].1.extend(names.split(',').map(str::trim).filter(|n| is_name(n)).map(String::from));
        }
    }
    groups
}

// A sentence that starts with the same word is an ordinary comment.
fn heading(line: &str) -> Option<(&str, &str)> {
    let (label, names) = line.strip_prefix("// Public")?.split_once(':')?;
    let label = if label.is_empty() { label } else { label.strip_prefix(' ')? };
    let mut parts = names.split(',').map(str::trim);
    parts.all(|n| n.is_empty() || is_name(n)).then_some((label, names))
}

fn is_name(text: &str) -> bool {
    !text.is_empty() && text.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
}

// The first line of the comment directly above a declaration. A sentence that
// runs past the line is completed unless an earlier one ends on it.
pub fn comment(source: &str, offset: usize) -> Option<String> {
    let start = source[..offset].rfind('\n')?;
    let mut lines: Vec<&str> = source[..start]
        .rsplit('\n')
        .map_while(|line| line.strip_prefix("//"))
        .map(str::trim)
        .collect();
    if lines.iter().any(|line| heading(&format!("// {line}")).is_some()) { return None; }
    lines.reverse();
    let mut text = String::new();
    for line in lines {
        if !text.is_empty() { text.push(' '); }
        text.push_str(line);
        if text.ends_with(['.', '!', '?', ':']) || text.len() > 160 { break; }
        if let Some(end) = text.find(". ") {
            text.truncate(end + 1);
            break;
        }
    }
    (!text.is_empty()).then(|| super::text::clean(&text, super::text::COMMENT))
}

pub struct Native {
    pub name: &'static str,
    pub signature: &'static str,
    pub comment: Option<&'static str>,
}

pub fn natives(module: &str) -> impl Iterator<Item = Native> + '_ {
    include_str!("natives.txt").lines().filter_map(move |line| {
        let name = &line[..line.find('(')?];
        let (owner, _) = name.split_once('.')?;
        let (signature, comment) = match line.split_once("  // ") {
            Some((signature, comment)) => (signature, Some(comment)),
            None => (line, None),
        };
        (owner == module).then_some(Native { name, signature, comment })
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::ast::Ty;

    #[test]
    fn natives_match_the_checker() {
        let mut listed = Vec::new();
        for module in ["hex", "net", "scan", "sqlite"] {
            for native in natives(module) {
                listed.push(native.name);
                if module == "sqlite" { continue; }
                let (_, inputs, output) = crate::lower::native_signature(native.name)
                    .unwrap_or_else(|| panic!("{} is not a built-in", native.name));
                let (inside, result) = split(&native.signature[native.name.len()..]);
                let types: Vec<_> = inside.iter().map(|p| p.split_once(": ").unwrap().1).collect();
                assert_eq!(types.len(), inputs.len(), "{}", native.name);
                for (text, ty) in types.iter().zip(inputs) {
                    // The checker marks a callback slot with Void.
                    assert!(if *ty == Ty::Void { text.starts_with("fn(") } else { *text == ty.to_string() },
                        "{}: {text} is not {ty}", native.name);
                }
                assert_eq!(result.unwrap_or("void"), output.to_string(), "{}", native.name);
            }
        }
        // Every name the checker matches must appear in the list.
        let tables = concat!(include_str!("../lower/builtins.rs"), include_str!("../lower/network.rs"));
        for part in tables.split('"').skip(1).step_by(2) {
            let dotted = part.split_once('.').is_some_and(|(a, b)| is_name(a) && is_name(b));
            if dotted && crate::lower::native_signature(part).is_some() {
                assert!(listed.contains(&part), "natives.txt omits {part}");
            }
        }
        assert!(listed.is_sorted(), "keep natives.txt in order");
    }

    // Parameters contain callback types with their own commas and arrows.
    fn split(text: &str) -> (Vec<&str>, Option<&str>) {
        let (mut depth, mut start, mut parts) = (0, 1, Vec::new());
        for (i, c) in text.char_indices() {
            match c {
                '(' => depth += 1,
                ')' => depth -= 1,
                _ => {}
            }
            if (c == ',' && depth == 1) || depth == 0 {
                if i > start { parts.push(text[start..i].trim()); }
                start = i + 1;
            }
            if depth == 0 { return (parts, text[i + 1..].strip_prefix(" -> ")); }
        }
        unreachable!("unbalanced signature {text}")
    }

    #[test]
    fn groups_and_comments() {
        let source = "// Public: a, b,\n//   c\n// Public words: d\n\n// Public wording is prose: not a list.\n// Public: e\nfn a() {}\n";
        let want = [("", vec!["a", "b", "c", "e"]), ("words", vec!["d"])];
        let got = groups(source);
        assert_eq!(got.len(), 2);
        for ((label, names), (l, n)) in got.iter().zip(&want) {
            assert_eq!((label.as_str(), names), (*l, &n.iter().map(|s| s.to_string()).collect()));
        }
        let at = |s: &str| comment(s, s.find("fn").unwrap());
        assert_eq!(at("// One. Two\n// three\nfn f() {}").as_deref(), Some("One."));
        assert_eq!(at("// runs\n// on. More\nfn f() {}").as_deref(), Some("runs on."));
        assert_eq!(at("// far\n\nfn f() {}"), None);
        assert_eq!(at("fn f() {}"), None);
        // One line can be longer than the file it is meant to describe.
        let long = at(&format!("// \u{1b}[2J{}\nfn f() {{}}", "word ".repeat(9000))).unwrap();
        assert!(long.starts_with("\u{fffd}[2Jword word ") && long.len() < 300, "{long}");
    }
}
