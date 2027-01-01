use crate::value::{Builtin, Heap, Value};
use std::rc::Rc;

#[derive(Debug)]
pub struct Function {
    pub name: String,
    pub arity: u16,
    pub local_count: u16,
    pub code_offset: u32,
    pub code_len: u32,
    /// Arguments that must be supplied; `arity - required` params have defaults.
    pub required: u16,
    /// Last param collects extra positional args into a list.
    pub variadic: bool,
    /// Local slot `arity` receives the supplied argument count (for default prologues).
    pub has_argc: bool,
    /// Parameter names (version 2+), for missing-argument diagnostics.
    pub param_names: Vec<String>,
}

const FN_EXTENDED: u32 = 1 << 31;
const FN_VARIADIC: u32 = 1 << 16;
const FN_HAS_ARGC: u32 = 1 << 17;

/// Chunk format versions this VM decodes.
pub const SUPPORTED_VERSIONS: [u16; 4] = [1, 2, 3, 4];

#[derive(Debug, Clone)]
pub struct ClassInfo {
    pub name: String,
    pub field_names: Vec<String>,
}

pub struct Chunk {
    pub consts: Vec<Value>,
    pub functions: Vec<Function>,
    pub classes: Vec<ClassInfo>,
    pub code: Vec<u8>,
    pub lines: Vec<u32>,
    /// Source column per code byte (version 2+); empty when absent.
    pub columns: Vec<u32>,
    pub heap: Heap,
}

#[derive(Debug)]
pub struct DecodeError(pub String);

impl std::fmt::Display for DecodeError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.0)
    }
}

impl std::error::Error for DecodeError {}

pub fn decode(bytes: &[u8]) -> Result<Chunk, DecodeError> {
    let mut r = Reader { bytes, pos: 0 };
    let magic = r.read_bytes(4)?;
    if magic != b"ECHO" {
        return Err(DecodeError("bad chunk magic".into()));
    }
    let version = r.read_u16()?;
    let _flags = r.read_u16()?;
    if !SUPPORTED_VERSIONS.contains(&version) {
        return Err(DecodeError(format!("unsupported chunk version {version}")));
    }
    let mut heap = Heap::default();
    let const_count = r.read_u32()? as usize;
    let mut consts = Vec::with_capacity(const_count);
    for _ in 0..const_count {
        consts.push(r.read_const(&mut heap)?);
    }
    let func_count = r.read_u32()? as usize;
    let mut functions = Vec::with_capacity(func_count);
    for _ in 0..func_count {
        let name_len = r.read_u32()? as usize;
        let name = String::from_utf8(r.read_bytes(name_len)?.to_vec())
            .map_err(|_| DecodeError("function name utf-8".into()))?;
        let arity = r.read_u16()?;
        let local_count = r.read_u16()?;
        let code_offset = r.read_u32()?;
        let code_len = r.read_u32()?;
        let flags = r.read_u32()?;
        let extended = version >= 2 && flags & FN_EXTENDED != 0;
        let mut param_names = Vec::new();
        if version >= 2 {
            let count = r.read_u32()? as usize;
            for _ in 0..count {
                let len = r.read_u32()? as usize;
                let param = String::from_utf8(r.read_bytes(len)?.to_vec())
                    .map_err(|_| DecodeError("parameter name utf-8".into()))?;
                param_names.push(param);
            }
        }
        functions.push(Function {
            name,
            arity,
            local_count,
            code_offset,
            code_len,
            required: if extended {
                (flags & 0xFFFF) as u16
            } else {
                arity
            },
            variadic: extended && flags & FN_VARIADIC != 0,
            has_argc: extended && flags & FN_HAS_ARGC != 0,
            param_names,
        });
    }
    let class_count = r.read_u32()? as usize;
    let mut classes = Vec::with_capacity(class_count);
    for _ in 0..class_count {
        let name_len = r.read_u32()? as usize;
        let name = String::from_utf8(r.read_bytes(name_len)?.to_vec())
            .map_err(|_| DecodeError("class name utf-8".into()))?;
        let field_count = r.read_u32()? as usize;
        let mut field_names = Vec::with_capacity(field_count);
        for _ in 0..field_count {
            let field_len = r.read_u32()? as usize;
            let field = String::from_utf8(r.read_bytes(field_len)?.to_vec())
                .map_err(|_| DecodeError("class field name utf-8".into()))?;
            field_names.push(field);
        }
        classes.push(ClassInfo { name, field_names });
    }
    let code_len = r.read_u32()? as usize;
    let code = r.read_bytes(code_len)?.to_vec();
    let line_len = r.read_u32()? as usize;
    let mut lines = Vec::with_capacity(line_len);
    for _ in 0..line_len {
        lines.push(r.read_u32()?);
    }
    let mut columns = Vec::new();
    if version >= 2 {
        let column_len = r.read_u32()? as usize;
        columns.reserve(column_len);
        for _ in 0..column_len {
            columns.push(r.read_u32()?);
        }
    }
    Ok(Chunk {
        consts,
        functions,
        classes,
        code,
        lines,
        columns,
        heap,
    })
}

struct Reader<'a> {
    bytes: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    fn read_bytes(&mut self, n: usize) -> Result<&'a [u8], DecodeError> {
        if self.pos + n > self.bytes.len() {
            return Err(DecodeError("truncated chunk".into()));
        }
        let slice = &self.bytes[self.pos..self.pos + n];
        self.pos += n;
        Ok(slice)
    }

    fn read_u8(&mut self) -> Result<u8, DecodeError> {
        Ok(self.read_bytes(1)?[0])
    }

    fn read_u16(&mut self) -> Result<u16, DecodeError> {
        let b = self.read_bytes(2)?;
        Ok(u16::from_le_bytes([b[0], b[1]]))
    }

    fn read_u32(&mut self) -> Result<u32, DecodeError> {
        let b = self.read_bytes(4)?;
        Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    fn read_i64(&mut self) -> Result<i64, DecodeError> {
        let b = self.read_bytes(8)?;
        Ok(i64::from_le_bytes(b.try_into().unwrap()))
    }

    fn read_f64(&mut self) -> Result<f64, DecodeError> {
        let b = self.read_bytes(8)?;
        Ok(f64::from_le_bytes(b.try_into().unwrap()))
    }

    fn read_const(&mut self, heap: &mut Heap) -> Result<Value, DecodeError> {
        match self.read_u8()? {
            0 => Ok(Value::Null),
            1 => Ok(Value::Bool(self.read_u8()? != 0)),
            2 => Ok(Value::Int(self.read_i64()?)),
            3 => Ok(Value::Float(self.read_f64()?)),
            4 => {
                let n = self.read_u32()? as usize;
                let s = std::str::from_utf8(self.read_bytes(n)?)
                    .map_err(|_| DecodeError("string utf-8".into()))?;
                Ok(heap.alloc_str(Rc::<str>::from(s)))
            }
            5 => {
                let n = self.read_u32()? as usize;
                let s = std::str::from_utf8(self.read_bytes(n)?)
                    .map_err(|_| DecodeError("bigint utf-8".into()))?;
                let value = s
                    .parse::<num_bigint::BigInt>()
                    .map_err(|_| DecodeError(format!("bad bigint const {s:?}")))?;
                Ok(heap.alloc_int(value))
            }
            6 => Ok(Value::Function(self.read_u32()?)),
            tag => Err(DecodeError(format!("unknown const tag {tag}"))),
        }
    }
}

pub fn builtin_from_name(name: &str) -> Option<Builtin> {
    match name {
        "say" => Some(Builtin::Say),
        "length" => Some(Builtin::Length),
        "type" => Some(Builtin::Type),
        "asInt" => Some(Builtin::AsInt),
        "asString" => Some(Builtin::AsString),
        "asBool" => Some(Builtin::AsBool),
        "asFloat" => Some(Builtin::AsFloat),
        "push" => Some(Builtin::Push),
        "slice" => Some(Builtin::Slice),
        "clone" => Some(Builtin::Clone),
        "fail" => Some(Builtin::Fail),
        "keys" => Some(Builtin::Keys),
        "values" => Some(Builtin::Values),
        "empty" => Some(Builtin::Empty),
        "reverse" => Some(Builtin::Reverse),
        "join" => Some(Builtin::Join),
        "contains" => Some(Builtin::Contains),
        "has" => Some(Builtin::Has),
        "ensure" => Some(Builtin::Ensure),
        "default" => Some(Builtin::Default),
        _ => None,
    }
}

pub fn builtin_name(builtin: Builtin) -> &'static str {
    match builtin {
        Builtin::Say => "say",
        Builtin::Length => "length",
        Builtin::Type => "type",
        Builtin::AsInt => "asInt",
        Builtin::AsString => "asString",
        Builtin::AsBool => "asBool",
        Builtin::AsFloat => "asFloat",
        Builtin::Push => "push",
        Builtin::Slice => "slice",
        Builtin::Clone => "clone",
        Builtin::Fail => "fail",
        Builtin::Keys => "keys",
        Builtin::Values => "values",
        Builtin::Empty => "empty",
        Builtin::Reverse => "reverse",
        Builtin::Join => "join",
        Builtin::Contains => "contains",
        Builtin::Has => "has",
        Builtin::Ensure => "ensure",
        Builtin::Default => "default",
    }
}
