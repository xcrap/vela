// When a name can only be a slip for another one, and which names a program
// already uses. A wrong guess that still checks would change the program.
use super::words::Close;
use std::collections::{HashMap, HashSet};

// Most names one or two letters apart are two names, such as startX and
// startY, encode and decode or next and text. What remains is two inner
// letters in the wrong order, an inner letter doubled or left single, and
// upper or lower case after the first letter.
fn slip(wrong: &str, right: &str) -> bool {
    let (a, b) = (wrong.as_bytes(), right.as_bytes());
    if a.len().min(b.len()) < 6 || a[0] != b[0] {
        return false;
    }
    if wrong.eq_ignore_ascii_case(right) {
        return true;
    }
    let Some(at) = a.iter().zip(b).position(|(x, y)| x != y) else { return false };
    let inner = |s: &[u8]| s.len() > 2 && s[..2].iter().all(u8::is_ascii_lowercase);
    let (x, y) = (&a[at..], &b[at..]);
    match a.len().abs_diff(b.len()) {
        0 => inner(x) && x[0] == y[1] && x[1] == y[0] && x[2..] == y[2..],
        1 => {
            // The longer name repeats the letter before the difference.
            let (long, short) = if a.len() > b.len() { (x, y) } else { (y, x) };
            inner(long) && long[0] == a[at - 1] && long[1..] == *short
        }
        _ => false,
    }
}

#[derive(Clone, Default)]
pub struct Names {
    seen: HashMap<String, usize>,
    declared: HashSet<String>,
}

impl Names {
    // Reads the original text, since recovery may have blanked a declaration.
    pub fn read(&mut self, source: &str) {
        let bytes = source.as_bytes();
        let (mut i, mut plain) = (0, 0);
        let (mut before, mut cases) = ("", false);
        while i < bytes.len() {
            if i >= plain {
                if let Some((_, end)) = region(bytes, i) {
                    plain = end;
                }
            }
            let b = bytes[i];
            if !(b.is_ascii_alphabetic() || b == b'_') {
                // A digit takes the letters of its number along.
                let number = b.is_ascii_digit();
                i += 1 + if number { word(&bytes[i + 1..]) } else { 0 };
                if !b.is_ascii_whitespace() {
                    before = "";
                }
                cases &= b != b'}';
                continue;
            }
            let end = i + word(&bytes[i..]);
            let name = &source[i..end];
            *self.seen.entry(name.into()).or_default() += 1;
            if i >= plain {
                let rest = source[end..].trim_start_matches([' ', '\t']);
                let named = matches!(before, "fn" | "struct" | "enum" | "const" | "import");
                let bound = rest.starts_with(':') && !rest.starts_with("::")
                    || rest.starts_with('=') && !rest.starts_with("==") && !rest.starts_with("=>")
                    || rest.starts_with("in ");
                if named || bound || cases {
                    self.declared.insert(name.into());
                }
                cases |= before == "enum";
                before = name;
            }
            i = end;
        }
    }

    // A local, field, function, type, case, constant or import anywhere.
    pub fn declares(&self, name: &str) -> bool {
        self.declared.contains(name)
    }

    // The correction, if it is certain. A name written twice is a name, also
    // where it is used in another way.
    pub fn certain(&self, wrong: &str, near: &Close, builtin: impl Fn(&str) -> bool) -> Option<String> {
        let Close::One(best) = near else { return None };
        let once = self.seen.get(wrong).is_none_or(|&n| n == 1);
        (once && slip(wrong, best) && !builtin(best)).then(|| best.clone())
    }
}

fn word(bytes: &[u8]) -> usize {
    bytes.iter().take_while(|b| b.is_ascii_alphanumeric() || **b == b'_').count()
}

#[derive(Clone, Copy, PartialEq)]
pub enum Region {
    Line,
    Block,
    Quoted,
}

// The comment, string or byte that starts here, and its end. A quote without
// its partner takes the rest of the line. A block without its end is code.
fn region(bytes: &[u8], at: usize) -> Option<(Region, usize)> {
    let line = || bytes[at..].iter().position(|&b| b == b'\n').map_or(bytes.len(), |n| at + n);
    match bytes[at..] {
        [b'/', b'/', ..] => Some((Region::Line, line())),
        [b'/', b'*', ..] => {
            let end = bytes[at + 2..].windows(2).position(|w| w == b"*/")?;
            Some((Region::Block, at + 2 + end + 2))
        }
        [quote @ (b'"' | b'\''), ..] => {
            let end = line();
            let mut i = at + 1;
            while i < end && bytes[i] != quote {
                i += 1 + usize::from(bytes[i] == b'\\');
            }
            Some((Region::Quoted, (i + 1).min(end)))
        }
        _ => None,
    }
}

pub fn regions(source: &str) -> impl Iterator<Item = (Region, usize, usize)> + '_ {
    let bytes = source.as_bytes();
    let mut i = 0;
    std::iter::from_fn(move || {
        while i < bytes.len() {
            let at = i;
            match region(bytes, at) {
                Some((kind, end)) => {
                    i = end;
                    return Some((kind, at, end));
                }
                None => i += 1,
            }
        }
        None
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_slips_are_certain() {
        for (wrong, right) in [
            ("conuter", "counter"), ("counetr", "counter"), ("adddress", "address"), ("adress", "address"),
            ("rowcount", "rowCount"), ("improt", "import"), ("retrun", "return"),
        ] {
            assert!(slip(wrong, right), "{wrong} {right}");
        }
        for (wrong, right) in [
            ("startX", "startY"), ("start1", "start2"), ("encode", "decode"), ("rowSum", "rowNum"), ("next", "text"),
            ("cuont", "count"), ("inputs", "input"), ("swapxy", "swapyx"), ("swapXYZ", "swapYXZ"), ("Counter", "counter"),
            ("indexx", "indexxx"), ("minValue", "maxValue"), ("parseUint", "parseInt"), ("counter", "counter1"), ("aabbcc", "aabbcc1"),
        ] {
            assert!(!slip(wrong, right) && !slip(right, wrong), "{wrong} {right}");
        }
    }

    #[test]
    fn names_in_use() {
        let mut names = Names::default();
        names.read("import json\nenum Tone { Low, High }\nfn f(a: u64) { b = a == c // d = 1\n for x in e { print(\"g = \\\" h\", 0x1f) } }\n");
        for name in ["json", "Tone", "Low", "High", "f", "a", "b", "x"] {
            assert!(names.declares(name), "{name}");
        }
        for name in ["c", "d", "e", "g", "h", "x1f", "print", "u64"] {
            assert!(!names.declares(name), "{name}");
        }
        assert_eq!((names.seen["a"], names.seen["g"], names.seen.get("x1f")), (2, 1, None));
    }

    #[test]
    fn comments_and_quotes() {
        let source = "a // \" /* b\n\"/* \\\" c\" '\"' /* d; ' */ 'e /*\nf /* g";
        let found: Vec<_> = regions(source).filter(|r| r.0 == Region::Block).map(|r| &source[r.1..r.2]).collect();
        assert_eq!(found, ["/* d; ' */"]);
    }
}
