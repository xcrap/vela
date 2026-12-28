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
    Enum(String), // One word. Name resolution replaces Struct when an enum is declared.
    Void,
}

impl Ty {
    #[cfg(vela_bootstrap)]
    pub(crate) fn payload_tag(&self) -> u64 {
        u64::from(match self {
            Self::Str => b'T',
            Self::Struct(_) => b'R',
            Self::Enum(_) => b'E',
            Self::Blob => b'B',
            Self::U64 => b'U',
            Self::I64 => b'I',
            Self::F64 => b'F',
            Self::Bool => b'L',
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

#[derive(Debug)]
pub struct Const {
    pub pos: Pos,
    pub name: String,
    pub value: Expr,
}

// A case's number is its index.
#[derive(Debug)]
pub struct Enum {
    pub pos: Pos,
    pub name: String,
    pub cases: Vec<(Pos, String)>,
}

// An empty case list is the else arm.
#[derive(Debug)]
pub struct Arm {
    pub pos: Pos,
    pub cases: Vec<(Pos, String)>,
    pub body: Vec<Stmt>,
}

#[derive(Debug)]
pub struct Func {
    pub external: bool,
    pub imports: std::rc::Rc<[String]>,
    pub pos: Pos,
    pub name: String,
    pub params: Vec<Param>,
    pub ret: Ty,
    pub body: Vec<Stmt>,
}

#[derive(Debug)]
pub struct Stmt(pub Pos, pub S);
#[derive(Debug)]
pub enum S {
    Assign(String, Expr),
    Move(String, String),
    SetIndex(String, Expr, Expr),
    SetField(String, String, Expr),
    Eval(Expr),
    Return(Option<Expr>),
    ReturnMove(String),
    If(Expr, Vec<Stmt>, Vec<Stmt>),
    While(Expr, Vec<Stmt>),
    Range(String, Expr, Expr, Vec<Stmt>),
    Each(String, bool, String, Vec<Stmt>),
    // The checker records the subject's enum for the project map.
    Match(Expr, Vec<Arm>, std::cell::OnceCell<String>),
    // Name resolution binds a string constant used by name, as in digits[i].
    Constant(String, String),
}

#[derive(Debug)]
pub struct Closure {
    pub captures: Vec<(Pos, String)>,
    pub params: Vec<(Pos, bool, String)>,
    pub body: Vec<Stmt>,
}

// Operator tokens are one or two ASCII bytes. Retain the same spelling
// in both parsers without allocating a String for every AST node.
#[derive(Clone, Copy, Debug)]
pub struct Operator(pub [u8; 2]);

impl Operator {
    pub fn as_str(&self) -> &str {
        let n = if self.0[1] == 0 { 1 } else { 2 };
        std::str::from_utf8(&self.0[..n]).expect("ASCII operator")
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

#[derive(Debug)]
pub struct Expr(pub Pos, pub E);
#[derive(Debug)]
pub enum E {
    Num(u64),
    Float(f64),
    Bool(bool),
    Str(String),
    Var(String),
    Array(Vec<Expr>),
    Closure(Box<Closure>),
    Index(String, Box<Expr>),
    Len(String),
    // The base of module.Enum.Case keeps its period.
    Field(String, String),
    // Name resolution replaces Enum.Case with its qualified enum and number.
    Case(String, u64),
    // Arguments keep their explicit mut marker at the call site.
    Call(String, Vec<(bool, Expr)>),
    Unary(Operator, Box<Expr>),
    Binary(Operator, Box<Expr>, Box<Expr>),
}
