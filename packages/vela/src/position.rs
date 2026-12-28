// Project::location resolves module boundaries first. Each cursor is local
// to one source file, with one-based lines and Unicode scalar columns.
#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Position {
    line: usize,
    column: usize,
}

#[cfg(vela_bootstrap)]
const ORIGIN: Position = Position { line: 1, column: 1 };

#[cfg(any(not(vela_bootstrap), test))]
fn seed(source: &str, offset: usize) -> Option<Position> {
    let before = source.get(..offset)?;
    Some(Position {
        line: before.matches('\n').count() + 1,
        column: before.rsplit('\n').next().unwrap().chars().count() + 1,
    })
}

#[cfg(not(vela_bootstrap))]
pub fn diagnostic(source: &str, offset: usize) -> (usize, usize) {
    let p = seed(source, offset).expect("invalid source position");
    (p.line, p.column)
}

// The seed retains its independent line index for map.
#[cfg(not(vela_bootstrap))]
#[derive(Default)]
pub struct Lines(Vec<usize>);

#[cfg(not(vela_bootstrap))]
impl Lines {
    pub fn at(&mut self, source: &str, offset: usize) -> (usize, usize) {
        if self.0.is_empty() {
            self.0.push(0);
            self.0
                .extend(source.match_indices('\n').map(|(i, _)| i + 1));
        }
        let line = self.0.partition_point(|&i| i <= offset);
        let column = source[self.0[line - 1]..offset].chars().count() + 1;
        (line, column)
    }
}

#[cfg(vela_bootstrap)]
fn advance(source: &str, start: usize, end: usize, from: Position) -> Option<Position> {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_position")]
        fn vela_position(
            src: *const u8,
            len: usize,
            start: usize,
            end: usize,
            line: usize,
            column: usize,
        ) -> Position;
    }
    // SAFETY: the UTF-8 slice is live for this call and does not escape.
    // The returned record is two machine words on both ARM64 targets.
    let p = unsafe {
        vela_position(
            source.as_ptr(),
            source.len(),
            start,
            end,
            from.line,
            from.column,
        )
    };
    (p.line != 0 && p.column != 0).then_some(p)
}

#[cfg(vela_bootstrap)]
pub fn diagnostic(source: &str, offset: usize) -> (usize, usize) {
    Lines::default().at(source, offset)
}

#[cfg(vela_bootstrap)]
pub struct Lines {
    offset: usize,
    position: Position,
}

#[cfg(vela_bootstrap)]
impl Default for Lines {
    fn default() -> Self {
        Self {
            offset: 0,
            position: ORIGIN,
        }
    }
}

#[cfg(vela_bootstrap)]
impl Lines {
    pub fn at(&mut self, source: &str, offset: usize) -> (usize, usize) {
        if offset < self.offset {
            *self = Self::default();
        }
        self.position =
            advance(source, self.offset, offset, self.position).expect("invalid source position");
        self.offset = offset;
        (self.position.line, self.position.column)
    }
}

#[cfg(all(test, vela_bootstrap))]
#[path = "../bootstrap/position_tests.rs"]
mod tests;
