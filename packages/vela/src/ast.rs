// Source locations are byte offsets. Rendering into line/column happens at the CLI.
pub type Pos = usize;

#[derive(Debug)]
pub struct Error {
    pub pos: Pos,
    pub code: &'static str,
    pub message: String,
}

pub type Res<T> = Result<T, Error>;
pub fn err<T>(pos: Pos, code: &'static str, message: impl Into<String>) -> Res<T> {
    Err(Error {
        pos,
        code,
        message: message.into(),
    })
}

#[derive(Clone, PartialEq, Eq, Debug)]
pub enum Ty {
    U64,
    I64,
    F64,
    Bool,
    Bytes,
    Words,
    Floats,
    Dict,
    WordMap,
    Socket,
    Reactor,
    Vector,
    ByteVector,
    StringVector,
    Vectors,
    ByteVectors,
    Result, // Canonical Result<string>, including the native ABI.
    Checked(Box<Ty>),
    Callback(Vec<(bool, Ty)>, Box<Ty>),
    Scoped(Vec<(bool, Ty)>, Box<Ty>),
    Str,
    Blob,
    Struct(String),
    // Name resolution turns the type name of an enum into this.
    Enum(String),
    Void,
}

impl Ty {
    #[cfg(vela_bootstrap)]
    pub(crate) fn payload_tag(&self) -> u64 {
        u64::from(match self {
            Self::Str => b'T',
            Self::Struct(_) => b'R',
            Self::Blob => b'B',
            Self::U64 => b'U',
            Self::I64 => b'I',
            Self::F64 => b'F',
            Self::Bool => b'L',
            Self::Enum(_) => b'E',
            _ => b'-',
        })
    }

    #[cfg(vela_bootstrap)]
    pub fn result(pos: Pos, value: Ty) -> Res<Self> {
        extern "C" {
            #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_result_kind")]
            fn vela_result_kind(kind: u64) -> u64;
        }
        // SAFETY: Vela receives only an integer type tag.
        match unsafe { vela_result_kind(value.payload_tag()) } {
            1 => Ok(Self::Result),
            2 => Ok(Self::Checked(Box::new(value))),
            0 => err(pos, "result_type", "a Result can carry text, a Blob, a number, a bool, an enum or a struct"),
            _ => unreachable!("invalid result shape"),
        }
    }

    #[cfg(not(vela_bootstrap))]
    pub fn result(pos: Pos, value: Ty) -> Res<Self> {
        match value {
            Self::Str => Ok(Self::Result),
            Self::U64 | Self::I64 | Self::F64 | Self::Bool | Self::Blob | Self::Struct(_) | Self::Enum(_) => {
                Ok(Self::Checked(Box::new(value)))
            }
            _ => err(pos, "result_type", "a Result can carry text, a Blob, a number, a bool, an enum or a struct"),
        }
    }

    pub fn payload(&self) -> Option<&Ty> {
        match self {
            Self::Result => Some(&Self::Str),
            Self::Checked(value) => Some(value),
            _ => None,
        }
    }
}

#[derive(Debug)]
pub struct Param {
    pub pos: Pos,
    pub name: String,
    pub ty: Ty,
    pub mutable: bool,
}

#[derive(Debug)]
pub struct Record {
    pub pos: Pos,
    pub name: String,
    pub fields: Vec<Param>,
}

// The value is an expression in the file's tree. Node numbers depend on the
// parser, so debug output leaves it out.
pub struct Const {
    pub pos: Pos,
    pub name: String,
    pub value: Id,
}

impl std::fmt::Debug for Const {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Const").field("pos", &self.pos).field("name", &self.name).finish()
    }
}

// A case's number is its index.
#[derive(Clone, Debug)]
pub struct Enum {
    pub pos: Pos,
    pub name: String,
    pub cases: Vec<(Pos, String)>,
}

pub struct Func {
    pub external: bool,
    pub imports: std::rc::Rc<[String]>,
    pub pos: Pos,
    pub name: String,
    pub params: Vec<Param>,
    pub ret: Ty,
    // Every function of a file shares that file's tree. body is a BLOCK
    // node, or 0 for an external declaration.
    pub tree: std::rc::Rc<Tree>,
    pub body: Id,
}

impl Func {
    pub fn body(&self) -> Block<'_> {
        Block::new(&self.tree, self.body)
    }
}

impl std::fmt::Debug for Func {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Func")
            .field("external", &self.external)
            .field("imports", &self.imports)
            .field("pos", &self.pos)
            .field("name", &self.name)
            .field("params", &self.params)
            .field("ret", &self.ret)
            .field("body", &self.body())
            .finish()
    }
}

// Operator tokens are one or two ASCII bytes. Retain the same spelling
// in both parsers without allocating a String for every AST node.
#[derive(Clone, Copy, PartialEq, Eq)]
pub struct Operator(pub [u8; 2]);

impl Operator {
    pub fn as_str(&self) -> &str {
        let n = if self.0[1] == 0 { 1 } else { 2 };
        std::str::from_utf8(&self.0[..n]).expect("ASCII operator")
    }
}

impl std::fmt::Debug for Operator {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{:?}", self.as_str())
    }
}

impl From<&str> for Operator {
    fn from(text: &str) -> Self {
        match text.as_bytes() {
            [a] => Self([*a, 0]),
            [a, b] => Self([*a, *b]),
            _ => unreachable!("invalid operator"),
        }
    }
}

impl PartialEq<str> for Operator {
    fn eq(&self, rhs: &str) -> bool {
        self.as_str() == rhs
    }
}

#[path = "tree.rs"]
mod tree;
pub use tree::*;
