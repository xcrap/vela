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
    Void,
}

impl Ty {
    pub fn result(pos: Pos, value: Ty) -> Res<Self> {
        match value {
            Self::Str => Ok(Self::Result),
            Self::U64 | Self::I64 | Self::F64 | Self::Bool | Self::Blob | Self::Struct(_) => {
                Ok(Self::Checked(Box::new(value)))
            }
            _ => err(pos, "result_type", "a Result can carry text, a Blob, a number, a bool or a struct"),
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
}

#[derive(Debug)]
pub struct Closure {
    pub captures: Vec<(Pos, String)>,
    pub params: Vec<(Pos, bool, String)>,
    pub body: Vec<Stmt>,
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
    Field(String, String),
    // Arguments keep their explicit mut marker at the call site.
    Call(String, Vec<(bool, Expr)>),
    Unary(String, Box<Expr>),
    Binary(String, Box<Expr>, Box<Expr>),
}
