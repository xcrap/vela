// The cold half of every runtime check. A check keeps its single conditional
// branch, now to a private stub. The stub's only instruction links to one
// shared reporter, so x30 names the site. A constant table then supplies the
// message, the source position and where the compared words were at the branch.
use super::*;
use crate::inspect::text::clean;
use std::rc::Rc;

// The file as the user would name it, with a one-based line and column.
pub type Origin = (Rc<str>, usize, usize);
pub type Locate<'a> = dyn FnMut(usize) -> Option<Origin> + 'a;

// What the two operands of the failed comparison mean to a reader.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Form {
    Plain = 0,
    Index = 1,
    Value = 2,
    // The limit was reduced by the eight bytes that one wide read covers.
    Window = 3,
    Length = 4,
    // One branch covers index - 1 and index. The next record is the second.
    Pair = 5,
}

struct Site {
    fault: Fault,
    form: Form,
    operands: [u16; 2],
}

// Operand codes below this are saved registers. Others select a constant.
const REGISTERS: u16 = 32;
const RECORD: usize = 20;
const SAVED: usize = 272; // x0..x29, then digits of one number
const LONGEST_NAME: usize = 1024;
// An upper bound on the reporter's length, checked below.
const REPORTER: usize = 128;
const TEXT_WORDS: usize = 1 << 18; // a signed imm19 spans ±1 MiB

#[derive(Default)]
pub(super) struct Faults {
    sites: Vec<Site>,
    words: Vec<u64>,
}

impl Faults {
    fn add(&mut self, fault: Fault, form: Form, operands: [u16; 2]) -> usize {
        self.sites.push(Site { fault, form, operands });
        self.sites.len() - 1
    }

    fn constant(&mut self, n: u64) -> Option<u16> {
        let i = self.words.iter().position(|&w| w == n).unwrap_or(self.words.len());
        let code = u16::try_from(i).ok()?.checked_add(REGISTERS)?;
        if i == self.words.len() {
            self.words.push(n);
        }
        Some(code)
    }
}

fn form(op: Op, why: &str) -> Form {
    match op {
        Ge if why.ends_with(" index out of bounds") => Form::Index,
        Gt if why == "64-bit read out of bounds" => Form::Window,
        Lt if why == "64-bit read out of bounds" => Form::Length,
        Gt if why == "byte exceeds 255" => Form::Value,
        _ => Form::Plain,
    }
}

impl Asm<'_> {
    // compare() reads a register operand first, into x0 when it has no
    // integer home, and the other one into x1. Neither is written again.
    pub(super) fn guard_site(&mut self, op: Op, a: Val, b: Val, fault: Fault) -> usize {
        // A runtime helper has no source expression to describe. Preserve
        // the short runtime diagnostic even for its internal index checks.
        if fault.pos == Fault::NOWHERE {
            return self.plain_site(fault);
        }
        let form = form(op, fault.why);
        if form == Form::Plain {
            return self.faults.add(fault, form, [0; 2]);
        }
        let swapped = matches!((a, b), (Imm(_), Reg(_)));
        let codes = [(a, swapped), (b, !swapped)].map(|(v, second)| match v {
            Imm(n) => self.faults.constant(n),
            Reg(r) => Some(match self.frame.homes[r] {
                Home::Cpu(x) => x.into(),
                Home::Fpu(_) | Home::Stack(_) => second.into(),
            }),
        });
        match codes {
            [Some(a), Some(b)] => self.faults.add(fault, form, [a, b]),
            _ => self.faults.add(fault, Form::Plain, [0; 2]),
        }
    }

    pub(super) fn plain_site(&mut self, fault: Fault) -> usize {
        self.faults.add(fault, Form::Plain, [0; 2])
    }

    // The branch tests only the higher index. Reserve both records.
    pub(super) fn pair_site(&mut self, faults: [Fault; 2], index: u8, len: u8) -> usize {
        let operands = [index.into(), len.into()];
        let first = self.faults.add(faults[0], Form::Pair, operands);
        self.faults.add(faults[1], Form::Index, operands);
        first
    }
}

// Constant bytes with no relocations. A record refers to text by offset.
#[derive(Default)]
struct Pool {
    bytes: Vec<u8>,
    offsets: BTreeMap<String, usize>,
}

impl Pool {
    fn add(&mut self, text: &str) -> usize {
        if let Some(&at) = self.offsets.get(text) {
            return at;
        }
        let at = self.bytes.len();
        self.bytes.extend(text.bytes());
        self.bytes.push(0);
        self.offsets.insert(text.into(), at);
        at
    }
}

fn shorten(name: &str) -> &str {
    let mut start = name.len().saturating_sub(LONGEST_NAME);
    while !name.is_char_boundary(start) {
        start += 1;
    }
    &name[start..]
}

impl Faults {
    // Match the original limit exactly, before any site gained a stub. The
    // choice between near and far branches shapes every hot instruction.
    pub(super) fn needs_long_branches(&self, code: &str, functions: usize, bare: bool) -> bool {
        let shared = self.messages().len() * if bare { 11 } else { 9 };
        // Every line has at least one byte. Skip the count in small programs.
        code.len() + shared + 2 * functions >= TEXT_WORDS
            && lines(code) + shared + 2 * functions >= TEXT_WORDS
    }

    fn messages(&self) -> BTreeMap<&'static str, Vec<usize>> {
        let mut out = BTreeMap::<_, Vec<_>>::new();
        for (id, site) in self.sites.iter().enumerate() {
            out.entry(site.fault.why).or_default().push(id);
        }
        out
    }

    // Where the stubs go, given the end of each function. In a narrow band of
    // program sizes the last of them would be past the range of a near branch.
    // Between two functions in the middle, every branch still reaches them and
    // no hot instruction changes.
    fn place(&self, code: &str, ends: &[usize]) -> Option<usize> {
        let cold = self.sites.len() + REPORTER + 3 * ends.len();
        let near = |code: &str| {
            code.len() + cold < TEXT_WORDS || lines(code) + cold < TEXT_WORDS || words(code) + cold < TEXT_WORDS
        };
        if near(code) {
            return Some(code.len());
        }
        let middle = *ends.get(ends.partition_point(|&end| end < code.len() / 2))?;
        (near(&code[..middle]) && near(&code[middle..])).then_some(middle)
    }

    // Add the stubs and the reporter, and return the constant tables. The
    // caller places those after the program's own literals.
    pub(super) fn emit(
        &self,
        out: &mut String,
        data: &mut Vec<String>,
        target: Target,
        far: bool,
        ends: &[usize],
        locate: &mut Locate,
    ) -> String {
        let mut tables = String::new();
        if self.sites.is_empty() {
            return tables;
        }
        let place = if far { Some(out.len()) } else { self.place(out, ends) };
        let Some(place) = place else {
            self.emit_shared(out, data, target);
            return tables;
        };
        let rest = out.split_off(place);
        let mut positions: Vec<_> = self.sites.iter().map(|s| s.fault.pos).collect();
        positions.sort_unstable();
        positions.dedup();
        // Ascending offsets let the resolver walk each source file once.
        let origins: Vec<_> = positions
            .iter()
            .map(|&pos| if pos == Fault::NOWHERE { None } else { locate(pos) })
            .collect();

        // The literals come first, so offset zero never names a file.
        let mut pool = Pool::default();
        let [at, colon, index, length, value, only, close] =
            [" at ", ":", " (index ", ", length ", " (value ", " (length ", ")"]
                .map(|s| pool.add(s));
        let messages: BTreeMap<_, _> = self
            .messages()
            .into_keys()
            .map(|why| (why, pool.add(&format!("runtime error: {why}"))))
            .collect();
        assert!(pool.bytes.len() <= 1 << 16, "too many distinct runtime messages");
        let widest = messages.keys().map(|why| why.len()).max().unwrap_or(0);
        let mut longest = 0;
        let bare = target == Target::Freestanding;
        section(&mut tables, bare, "Lfaults");
        tables.push_str(".p2align 2\nLfaults:\n");
        for site in &self.sites {
            let message = messages[site.fault.why];
            let found = positions.binary_search(&site.fault.pos).expect("collected position");
            let (file, line, column) = match &origins[found] {
                Some((name, line, column)) => {
                    // Replacements are longer, so the limit comes second.
                    let name = clean(name, usize::MAX);
                    let name = shorten(&name);
                    longest = longest.max(name.len());
                    (pool.add(name), *line, *column)
                }
                None => (0, 0, 0),
            };
            let [a, b] = site.operands.map(usize::from);
            writeln!(
                tables,
                "    .long {line},{column},{file},{},{}",
                message | (site.form as usize) << 16,
                a | b << 16
            )
            .unwrap();
        }
        if !self.words.is_empty() {
            tables.push_str(".p2align 3\nLfault_words:\n");
            for n in &self.words {
                writeln!(tables, "    .quad {n}").unwrap();
            }
        }
        tables.push_str("Lfault_text:\n");
        data::emit(&mut tables, &pool.bytes);

        if bare {
            out.push_str(".section .text.Ltraps,\"ax\",@progbits\n");
        }
        out.push_str(".p2align 2\nLtraps:\n");
        for id in 0..self.sites.len() {
            writeln!(out, "Ltrap{id}:\n    bl Lfault").unwrap();
        }
        // One line holds a message, a name, at most four numbers of twenty
        // digits, and less than 48 bytes of fixed text.
        let frame = (SAVED + widest + longest + 4 * 20 + 48).next_multiple_of(16);
        assert!(frame < 4096, "the longest runtime message needs a larger frame");
        writeln!(out, "Lfault:\n    sub sp, sp, #{frame}").unwrap();
        for r in (0..30).step_by(2) {
            writeln!(out, "    stp x{r}, x{}, [sp, #{}]", r + 1, r * 8).unwrap();
        }
        target.address(out, 9, "Ltraps");
        target.address(out, 19, "Lfaults");
        target.address(out, 21, "Lfault_text");
        write!(
            out,
            "    sub x9, x30, x9
    lsr x9, x9, #2
    sub x9, x9, #1
    mov x10, #{RECORD}
    madd x19, x9, x10, x19
    add x20, sp, #{SAVED}
    ldrh w0, [x19, #16]
    bl Lfault_operand
    mov x22, x0
    ldrh w0, [x19, #18]
    bl Lfault_operand
    mov x23, x0
    ldrh w24, [x19, #14]
    cmp w24, #{pair}
    b.ne 2f
    mov w24, #{index_form}
    cmp x22, x23
    b.eq 1f
    sub x22, x22, #1
    b 2f
1:  add x19, x19, #{RECORD}
2:  cmp w24, #{window}
    b.ne 3f
    add x23, x23, #8
3:  ldrh w1, [x19, #12]
    bl Lfault_copy
    ldr w1, [x19, #8]
    cbz w1, 4f
    mov w1, #{at}
    bl Lfault_copy
    ldr w1, [x19, #8]
    bl Lfault_copy
    mov w1, #{colon}
    bl Lfault_copy
    ldr w0, [x19]
    bl Lfault_number
    mov w1, #{colon}
    bl Lfault_copy
    ldr w0, [x19, #4]
    bl Lfault_number
4:  cbz w24, 8f
    mov w1, #{value}
    cmp w24, #{value_form}
    b.eq 6f
    mov w1, #{only}
    cmp w24, #{length_form}
    b.eq 6f
    mov w1, #{index}
    bl Lfault_copy
    mov x0, x22
    bl Lfault_number
    mov w1, #{length}
    mov x22, x23
6:  bl Lfault_copy
    mov x0, x22
    bl Lfault_number
    mov w1, #{close}
    bl Lfault_copy
8:  mov w2, #10
    strb w2, [x20], #1
    add x1, sp, #{SAVED}
    sub x2, x20, x1
    mov x0, #2
    bl _write
    mov x0, #70
    bl _exit
    brk #0
Lfault_copy:
    add x1, x21, w1, uxtw
1:  ldrb w2, [x1], #1
    cbz w2, 2f
    strb w2, [x20], #1
    b 1b
2:  ret
Lfault_number:
    add x1, sp, #{SAVED}
    mov x2, #10
1:  udiv x3, x0, x2
    msub x4, x3, x2, x0
    add w4, w4, #48
    strb w4, [x1, #-1]!
    mov x0, x3
    cbnz x0, 1b
    add x3, sp, #{SAVED}
2:  ldrb w4, [x1], #1
    strb w4, [x20], #1
    cmp x1, x3
    b.ne 2b
    ret
Lfault_operand:
",
            pair = Form::Pair as usize,
            index_form = Form::Index as usize,
            window = Form::Window as usize,
            value_form = Form::Value as usize,
            length_form = Form::Length as usize,
        )
        .unwrap();
        if !self.words.is_empty() {
            writeln!(out, "    subs w1, w0, #{REGISTERS}\n    b.lo 1f").unwrap();
            target.address(out, 2, "Lfault_words");
            out.push_str("    ldr x0, [x2, w1, uxtw #3]\n    ret\n1:\n");
        }
        out.push_str("    ldr x0, [sp, w0, uxtw #3]\n    ret\n");
        out.push_str(&rest);
        tables
    }

    // One reporter per message, with every site's label on it.
    fn emit_shared(&self, out: &mut String, data: &mut Vec<String>, target: Target) {
        for (message, ids) in self.messages() {
            for id in ids {
                writeln!(out, "Ltrap{id}:").unwrap();
            }
            let text = format!("runtime error: {message}\n");
            out.push_str("    mov x0, #2\n");
            target.address(out, 1, format_args!("Lstr{}", data.len()));
            writeln!(out, "    mov x2, #{}\n    bl _write\n    mov x0, #70\n    bl _exit\n    brk #0", text.len()).unwrap();
            data.push(text);
        }
    }
}

fn section(out: &mut String, bare: bool, name: &str) {
    if bare {
        writeln!(out, ".section .rodata.{name},\"a\",@progbits").unwrap();
    } else {
        out.push_str(".section __TEXT,__const\n");
    }
}

fn lines(code: &str) -> usize {
    code.as_bytes().iter().filter(|&&b| b == b'\n').count()
}

// Machine words, where lines() also counts labels and directives. Count the
// worst padding of an alignment, though functions are added separately.
fn words(code: &str) -> usize {
    code.lines()
        .map(|line| {
            let line = line.trim();
            if let Some(n) = line.strip_prefix(".p2align ") {
                return (1usize << n.trim().parse::<u32>().unwrap_or(6)) / 4;
            }
            usize::from(!line.is_empty() && !line.starts_with('.') && !line.ends_with(':'))
        })
        .sum()
}

#[test]
fn stubs_never_lengthen_hot_branches() {
    let emit = |lines: usize, functions: usize, far: bool| {
        let mut faults = Faults::default();
        for n in 0..500 {
            faults.add(Fault::new(["first", "second"][n % 2], n), Form::Plain, [0; 2]);
        }
        let mut out = "    nop\n".repeat(lines);
        let hot = out.clone();
        let ends: Vec<_> = (1..=functions).map(|n| lines * n / functions * 8).collect();
        let mut data = vec!["text".into()];
        // The program was already too large, or it stays exactly as it was.
        let long = faults.needs_long_branches(&out, functions, false);
        let tables = faults.emit(&mut out, &mut data, Target::Darwin, far, &ends, &mut |n| {
            Some(("a.vel".into(), n + 1, 1))
        });
        let first = out.find("Ltrap").unwrap_or(0);
        let last = out.rfind("    nop\n").unwrap_or(0);
        assert_eq!(out.replace("    nop\n", "").len(), out.len() - hot.len());
        let detailed = out.contains("\nLfault:\n");
        (long, tables, data.len(), out.matches("Ltrap499:\n").count(), detailed, first < last)
    };
    let limit = TEXT_WORDS - 2 - 2 * 9;
    // Room for every stub.
    let (long, tables, texts, labels, detailed, between) = emit(limit - 1000, 1, false);
    assert!(!long && detailed && !between && tables.contains("Lfaults:") && (texts, labels) == (1, 1));
    // No room at the end, but between two functions there is.
    let (long, tables, texts, labels, detailed, between) = emit(limit - 7, 3, false);
    assert!(!long && detailed && between && tables.contains("Lfaults:") && (texts, labels) == (1, 1));
    // One function without a middle leaves room for the shared reports only.
    // The generator uses far branches long before a function is so large.
    let (long, tables, texts, labels, detailed, _) = emit(limit - 1, 1, false);
    assert!(!long && !detailed && tables.is_empty() && (texts, labels) == (3, 1));
    // Past the old limit the generator starts again with far branches.
    assert!(emit(limit, 1, false).0);
    assert!(emit(limit, 1, true).4);
}

#[test]
fn long_names_keep_their_end() {
    assert_eq!(shorten("a.vel"), "a.vel");
    let name = "é".repeat(LONGEST_NAME) + ".vel";
    let short = shorten(&name);
    assert!(short.len() <= LONGEST_NAME && short.len() + 1 >= LONGEST_NAME && short.ends_with("é.vel"));
}
