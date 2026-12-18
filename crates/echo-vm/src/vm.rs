use crate::chunk::{builtin_from_name, decode, Chunk};
use crate::value::{
    add, compare, div_trunc, equals, modulo, mul, neg, sub, Builtin, OrderingLike, Value,
};
use std::cell::Cell;
use std::collections::HashMap;
use std::rc::Rc;

thread_local! {
    pub static HOST_LINE: Cell<u32> = const { Cell::new(0) };
}

const OP_LOAD_CONST: u8 = 0x01;
const OP_LOAD_LOCAL: u8 = 0x02;
const OP_STORE_LOCAL: u8 = 0x03;
const OP_POP: u8 = 0x04;
const OP_DUP: u8 = 0x05;
const OP_ADD: u8 = 0x10;
const OP_SUB: u8 = 0x11;
const OP_MUL: u8 = 0x12;
const OP_DIV: u8 = 0x13;
const OP_MOD: u8 = 0x14;
const OP_NEG: u8 = 0x15;
const OP_NOT: u8 = 0x16;
const OP_EQ: u8 = 0x20;
const OP_NE: u8 = 0x21;
const OP_LT: u8 = 0x22;
const OP_LE: u8 = 0x23;
const OP_GT: u8 = 0x24;
const OP_GE: u8 = 0x25;
const OP_JUMP: u8 = 0x30;
const OP_JUMP_IF_FALSE: u8 = 0x31;
const OP_JUMP_IF_TRUE: u8 = 0x32;
const OP_CALL: u8 = 0x40;
const OP_RETURN: u8 = 0x41;
const OP_CALL_KNOWN: u8 = 0x42;
const OP_SAY: u8 = 0x50;
const OP_MAKE_LIST: u8 = 0x60;
const OP_MAKE_HASH: u8 = 0x61;
const OP_INDEX_GET: u8 = 0x62;
const OP_INDEX_SET: u8 = 0x63;
const OP_LEN: u8 = 0x64;
const OP_TO_STR: u8 = 0x65;
const OP_GET_GLOBAL: u8 = 0x70;
const OP_SET_GLOBAL: u8 = 0x71;
const OP_LOAD_BUILTIN: u8 = 0x72;
const OP_HOST_CALL: u8 = 0x73;
const OP_NEW: u8 = 0x80;
const OP_GET_FIELD: u8 = 0x81;
const OP_SET_FIELD: u8 = 0x82;
const OP_ABORT: u8 = 0x7F;

#[derive(Debug)]
pub struct VmError {
    pub message: String,
    pub line: u32,
}

impl std::fmt::Display for VmError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{} (line {})", self.message, self.line)
    }
}

impl std::error::Error for VmError {}

pub type VmResult = Result<i32, VmError>;

#[derive(Clone, Copy)]
struct Frame {
    func_index: u32,
    ip: u32,
    bp: u32,
    return_stack: u32,
}

#[derive(Clone, Copy)]
struct FuncMeta {
    arity: u16,
    local_count: u16,
    code_offset: u32,
    code_end: u32,
}

type SayHook = Box<dyn FnMut(&str)>;

pub struct Vm {
    pub output: String,
    /// When true, `say` only appends to `output` (no stdout). Used by tests.
    pub quiet: bool,
    /// Optional live printer invoked for each `say` line (Python stdout).
    pub say_hook: Option<SayHook>,
    pub classes: Vec<crate::chunk::ClassInfo>,
    pub functions: Vec<crate::chunk::Function>,
    pub host_line: u32,
}

impl Default for Vm {
    fn default() -> Self {
        Self::new()
    }
}

impl Vm {
    pub fn new() -> Self {
        Self {
            output: String::new(),
            quiet: false,
            say_hook: None,
            classes: Vec::new(),
            functions: Vec::new(),
            host_line: 0,
        }
    }

    pub fn execute_bytes(&mut self, bytes: &[u8]) -> VmResult {
        self.execute_bytes_with_host(
            bytes,
            None::<&mut fn(&str, Vec<Value>, &mut crate::value::Heap) -> Result<Value, String>>,
        )
    }

    pub fn execute_bytes_with_host<F>(&mut self, bytes: &[u8], host: Option<&mut F>) -> VmResult
    where
        F: FnMut(&str, Vec<Value>, &mut crate::value::Heap) -> Result<Value, String>,
    {
        let chunk = decode(bytes).map_err(|e| VmError {
            message: e.0,
            line: 1,
        })?;
        self.execute_with_host(chunk, host)
    }

    pub fn execute(&mut self, chunk: Chunk) -> VmResult {
        self.execute_with_host(
            chunk,
            None::<&mut fn(&str, Vec<Value>, &mut crate::value::Heap) -> Result<Value, String>>,
        )
    }

    pub fn execute_with_host<F>(&mut self, mut chunk: Chunk, mut host: Option<&mut F>) -> VmResult
    where
        F: FnMut(&str, Vec<Value>, &mut crate::value::Heap) -> Result<Value, String>,
    {
        if chunk.functions.is_empty() {
            return Err(VmError {
                message: "chunk has no functions".into(),
                line: 1,
            });
        }
        let metas: Vec<FuncMeta> = chunk
            .functions
            .iter()
            .map(|f| FuncMeta {
                arity: f.arity,
                local_count: f.local_count,
                code_offset: f.code_offset,
                code_end: f.code_offset + f.code_len,
            })
            .collect();
        let main_index = chunk
            .functions
            .iter()
            .position(|f| f.name == "<main>")
            .unwrap_or(chunk.functions.len() - 1);
        let main = metas[main_index];

        // Flat stack buffer + sp. Locals live at [bp .. bp+local_count).
        let mut stack = vec![Value::Null; 1 << 22];
        let mut sp: usize = main.local_count as usize;
        let mut frames = Vec::with_capacity(4096);
        frames.push(Frame {
            func_index: main_index as u32,
            ip: main.code_offset,
            bp: 0,
            return_stack: 0,
        });
        let mut globals: HashMap<String, Value> = HashMap::new();
        // Split heap so we can mutate it while reading code/consts/lines.
        let mut heap = std::mem::take(&mut chunk.heap);
        let code = chunk.code.as_slice();
        let consts = chunk.consts.as_slice();
        let lines = chunk.lines.as_slice();
        let functions = chunk.functions.as_slice();
        self.classes = chunk.classes.clone();
        self.functions = chunk
            .functions
            .iter()
            .map(|f| crate::chunk::Function {
                name: f.name.clone(),
                arity: f.arity,
                local_count: f.local_count,
                code_offset: f.code_offset,
                code_len: f.code_len,
            })
            .collect();
        let classes = chunk.classes.as_slice();
        let class_names: Vec<String> = classes.iter().map(|c| c.name.clone()).collect();

        let mut ip = main.code_offset as usize;
        let mut bp: usize = 0;
        let mut func_end = main.code_end as usize;
        let mut frame_idx = 0usize;

        loop {
            if ip >= func_end || ip >= code.len() {
                return Err(VmError {
                    message: "ip out of range".into(),
                    line: line_at(lines, ip),
                });
            }
            let op = unsafe { *code.get_unchecked(ip) };
            let op_ip = ip;
            ip += 1;

            match op {
                0x00 => {}
                OP_LOAD_CONST => {
                    let idx = read_u32_fast(code, &mut ip) as usize;
                    stack[sp] = unsafe { *consts.get_unchecked(idx) };
                    sp += 1;
                }
                OP_LOAD_LOCAL => {
                    let slot = read_u16_fast(code, &mut ip) as usize;
                    stack[sp] = unsafe { *stack.get_unchecked(bp + slot) };
                    sp += 1;
                }
                OP_STORE_LOCAL => {
                    let slot = read_u16_fast(code, &mut ip) as usize;
                    sp -= 1;
                    unsafe {
                        *stack.get_unchecked_mut(bp + slot) = *stack.get_unchecked(sp);
                    }
                }
                OP_POP => {
                    sp -= 1;
                }
                OP_DUP => {
                    stack[sp] = unsafe { *stack.get_unchecked(sp - 1) };
                    sp += 1;
                }
                OP_ADD => {
                    sp -= 1;
                    let b = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let a = unsafe { *stack.get_unchecked(sp) };
                    let r = match (a, b) {
                        (Value::Int(x), Value::Int(y)) => match x.checked_add(y) {
                            Some(v) => Value::Int(v),
                            None => Value::Float(x as f64 + y as f64),
                        },
                        _ => add(a, b, &mut heap).map_err(|m| e(&m, lines, op_ip))?,
                    };
                    stack[sp] = r;
                    sp += 1;
                }
                OP_SUB => {
                    sp -= 1;
                    let b = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let a = unsafe { *stack.get_unchecked(sp) };
                    let r = match (a, b) {
                        (Value::Int(x), Value::Int(y)) => match x.checked_sub(y) {
                            Some(v) => Value::Int(v),
                            None => Value::Float(x as f64 - y as f64),
                        },
                        _ => sub(a, b).map_err(|m| e(&m, lines, op_ip))?,
                    };
                    stack[sp] = r;
                    sp += 1;
                }
                OP_MUL => {
                    sp -= 1;
                    let b = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let a = unsafe { *stack.get_unchecked(sp) };
                    let r = match (a, b) {
                        (Value::Int(x), Value::Int(y)) => match x.checked_mul(y) {
                            Some(v) => Value::Int(v),
                            None => Value::Float(x as f64 * y as f64),
                        },
                        _ => mul(a, b).map_err(|m| e(&m, lines, op_ip))?,
                    };
                    stack[sp] = r;
                    sp += 1;
                }
                OP_DIV => {
                    sp -= 1;
                    let b = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let a = unsafe { *stack.get_unchecked(sp) };
                    let r = match (a, b) {
                        (Value::Int(x), Value::Int(y)) if y != 0 => Value::Int(x / y),
                        _ => div_trunc(a, b).map_err(|m| e(&m, lines, op_ip))?,
                    };
                    stack[sp] = r;
                    sp += 1;
                }
                OP_MOD => {
                    sp -= 1;
                    let b = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let a = unsafe { *stack.get_unchecked(sp) };
                    let r = match (a, b) {
                        (Value::Int(x), Value::Int(y)) if y != 0 => Value::Int(x % y),
                        _ => modulo(a, b).map_err(|m| e(&m, lines, op_ip))?,
                    };
                    stack[sp] = r;
                    sp += 1;
                }
                OP_NEG => {
                    sp -= 1;
                    let a = unsafe { *stack.get_unchecked(sp) };
                    stack[sp] = match a {
                        Value::Int(x) => Value::Int(-x),
                        _ => neg(a).map_err(|m| e(&m, lines, op_ip))?,
                    };
                    sp += 1;
                }
                OP_NOT => {
                    sp -= 1;
                    let a = unsafe { *stack.get_unchecked(sp) };
                    stack[sp] = Value::Bool(!fast_truthy(a, &heap));
                    sp += 1;
                }
                OP_EQ | OP_NE | OP_LT | OP_LE | OP_GT | OP_GE => {
                    sp -= 1;
                    let b = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let a = unsafe { *stack.get_unchecked(sp) };
                    let result = match (op, a, b) {
                        (OP_EQ, Value::Int(x), Value::Int(y)) => x == y,
                        (OP_NE, Value::Int(x), Value::Int(y)) => x != y,
                        (OP_LT, Value::Int(x), Value::Int(y)) => x < y,
                        (OP_LE, Value::Int(x), Value::Int(y)) => x <= y,
                        (OP_GT, Value::Int(x), Value::Int(y)) => x > y,
                        (OP_GE, Value::Int(x), Value::Int(y)) => x >= y,
                        (OP_EQ, _, _) => equals(a, b, &heap).map_err(|m| e(&m, lines, op_ip))?,
                        (OP_NE, _, _) => !equals(a, b, &heap).map_err(|m| e(&m, lines, op_ip))?,
                        _ => {
                            let ord = compare(a, b, &heap).map_err(|m| e(&m, lines, op_ip))?;
                            matches!(
                                (op, ord),
                                (OP_LT, OrderingLike::Less)
                                    | (OP_LE, OrderingLike::Less | OrderingLike::Equal)
                                    | (OP_GT, OrderingLike::Greater)
                                    | (OP_GE, OrderingLike::Greater | OrderingLike::Equal)
                            )
                        }
                    };
                    stack[sp] = Value::Bool(result);
                    sp += 1;
                }
                OP_JUMP => {
                    let rel = read_i32_fast(code, &mut ip);
                    ip = (ip as i32 + rel) as usize;
                }
                OP_JUMP_IF_FALSE => {
                    let rel = read_i32_fast(code, &mut ip);
                    sp -= 1;
                    let cond = unsafe { *stack.get_unchecked(sp) };
                    if !fast_truthy(cond, &heap) {
                        ip = (ip as i32 + rel) as usize;
                    }
                }
                OP_JUMP_IF_TRUE => {
                    let rel = read_i32_fast(code, &mut ip);
                    sp -= 1;
                    let cond = unsafe { *stack.get_unchecked(sp) };
                    if fast_truthy(cond, &heap) {
                        ip = (ip as i32 + rel) as usize;
                    }
                }
                OP_CALL_KNOWN => {
                    let arity = read_u16_fast(code, &mut ip) as usize;
                    let idx = read_u32_fast(code, &mut ip) as usize;
                    let f = unsafe { *metas.get_unchecked(idx) };
                    debug_assert_eq!(arity, f.arity as usize);
                    if frames.len() > 250_000 {
                        return Err(e("Call stack nested too deeply", lines, op_ip));
                    }
                    frames[frame_idx].ip = ip as u32;
                    let bp_new = (sp - arity) as u32;
                    let need = f.local_count as usize;
                    if need > arity {
                        sp += need - arity;
                    }
                    frames.push(Frame {
                        func_index: idx as u32,
                        ip: f.code_offset,
                        bp: bp_new,
                        return_stack: bp_new,
                    });
                    frame_idx = frames.len() - 1;
                    ip = f.code_offset as usize;
                    bp = bp_new as usize;
                    func_end = f.code_end as usize;
                }
                OP_CALL => {
                    let arity = read_u16_fast(code, &mut ip) as usize;
                    sp -= 1;
                    let callee = unsafe { *stack.get_unchecked(sp) };
                    match callee {
                        Value::Function(idx) => {
                            let f = unsafe { *metas.get_unchecked(idx as usize) };
                            if arity != f.arity as usize {
                                return Err(e(
                                    &format!("expected {} args, got {arity}", f.arity),
                                    lines,
                                    op_ip,
                                ));
                            }
                            if frames.len() > 250_000 {
                                return Err(e("Call stack nested too deeply", lines, op_ip));
                            }
                            let bp_new = (sp - arity) as u32;
                            let need = f.local_count as usize;
                            if need > arity {
                                sp += need - arity;
                            }
                            frames[frame_idx].ip = ip as u32;
                            frames.push(Frame {
                                func_index: idx,
                                ip: f.code_offset,
                                bp: bp_new,
                                return_stack: bp_new,
                            });
                            frame_idx = frames.len() - 1;
                            ip = f.code_offset as usize;
                            bp = bp_new as usize;
                            func_end = f.code_end as usize;
                        }
                        Value::Builtin(b) => {
                            let start = sp - arity;
                            let args = stack[start..sp].to_vec();
                            sp = start;
                            let result = self
                                .invoke_builtin(b, args, &mut heap, &class_names)
                                .map_err(|m| e(&m, lines, op_ip))?;
                            stack[sp] = result;
                            sp += 1;
                        }
                        Value::HostBuiltin(name_id) => {
                            let start = sp - arity;
                            let args = stack[start..sp].to_vec();
                            sp = start;
                            let name = heap.str(name_id).to_string();
                            let result = dispatch_named_call(
                                self,
                                &name,
                                args,
                                &mut heap,
                                &class_names,
                                &mut host,
                            )
                            .map_err(|m| e(&m, lines, op_ip))?;
                            stack[sp] = result;
                            sp += 1;
                        }
                        _ => return Err(e("callee is not a function", lines, op_ip)),
                    }
                }
                OP_RETURN => {
                    let value = if sp > bp {
                        sp -= 1;
                        unsafe { *stack.get_unchecked(sp) }
                    } else {
                        Value::Null
                    };
                    let finished = frames.pop().unwrap();
                    if frames.is_empty() {
                        return Ok(0);
                    }
                    frame_idx = frames.len() - 1;
                    let caller = frames[frame_idx];
                    ip = caller.ip as usize;
                    bp = caller.bp as usize;
                    func_end = metas[caller.func_index as usize].code_end as usize;
                    sp = finished.return_stack as usize;
                    stack[sp] = value;
                    sp += 1;
                }
                OP_SAY => {
                    let arity = read_u16_fast(code, &mut ip) as usize;
                    let start = sp - arity;
                    let args = stack[start..sp].to_vec();
                    sp = start;
                    self.say_values(&args, &heap);
                    stack[sp] = Value::Null;
                    sp += 1;
                }
                OP_MAKE_LIST => {
                    let n = read_u16_fast(code, &mut ip) as usize;
                    let start = sp - n;
                    let elems = stack[start..sp].to_vec();
                    sp = start;
                    stack[sp] = heap.alloc_list(elems);
                    sp += 1;
                }
                OP_MAKE_HASH => {
                    let n = read_u16_fast(code, &mut ip) as usize;
                    let start = sp - n * 2;
                    let vals = stack[start..sp].to_vec();
                    sp = start;
                    let mut pairs = Vec::with_capacity(n);
                    for pair in vals.chunks(2) {
                        let key = match pair[0] {
                            Value::Str(id) => Rc::<str>::from(heap.str(id)),
                            other => Rc::<str>::from(other.display(&heap)),
                        };
                        pairs.push((key, pair[1]));
                    }
                    stack[sp] = heap.alloc_hash(pairs);
                    sp += 1;
                }
                OP_INDEX_GET => {
                    sp -= 1;
                    let idx = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let obj = unsafe { *stack.get_unchecked(sp) };
                    let v = match obj {
                        Value::List(id) => {
                            let i = idx.as_index().map_err(|m| e(&m, lines, op_ip))?;
                            heap.list(id)
                                .borrow()
                                .get(i)
                                .copied()
                                .ok_or_else(|| e("list index out of range", lines, op_ip))?
                        }
                        Value::Hash(id) => {
                            let key = match idx {
                                Value::Str(sid) => heap.str(sid).to_string(),
                                other => other.display(&heap),
                            };
                            heap.hash(id)
                                .borrow()
                                .iter()
                                .find(|(k, _)| k.as_ref() == key)
                                .map(|(_, v)| *v)
                                .ok_or_else(|| {
                                    e(&format!("Key '{key}' not found in hash"), lines, op_ip)
                                })?
                        }
                        Value::Str(id) => {
                            let i = idx.as_index().map_err(|m| e(&m, lines, op_ip))?;
                            let ch = heap
                                .str(id)
                                .chars()
                                .nth(i)
                                .ok_or_else(|| e("string index out of range", lines, op_ip))?;
                            heap.alloc_str(ch.to_string())
                        }
                        _ => return Err(e("value is not indexable", lines, op_ip)),
                    };
                    stack[sp] = v;
                    sp += 1;
                }
                OP_INDEX_SET => {
                    sp -= 1;
                    let val = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let idx = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let obj = unsafe { *stack.get_unchecked(sp) };
                    match obj {
                        Value::List(id) => {
                            let i = idx.as_index().map_err(|m| e(&m, lines, op_ip))?;
                            {
                                let mut xs = heap.list(id).borrow_mut();
                                if i >= xs.len() {
                                    return Err(e("list index out of range", lines, op_ip));
                                }
                                xs[i] = val;
                            }
                            stack[sp] = Value::List(id);
                            sp += 1;
                        }
                        Value::Hash(id) => {
                            let key = match idx {
                                Value::Str(sid) => Rc::<str>::from(heap.str(sid)),
                                other => Rc::<str>::from(other.display(&heap)),
                            };
                            {
                                let mut h = heap.hash(id).borrow_mut();
                                if let Some(pair) =
                                    h.iter_mut().find(|(k, _)| k.as_ref() == key.as_ref())
                                {
                                    pair.1 = val;
                                } else {
                                    h.push((key, val));
                                }
                            }
                            stack[sp] = Value::Hash(id);
                            sp += 1;
                        }
                        _ => return Err(e("index set requires list or hash", lines, op_ip)),
                    }
                }
                OP_LEN => {
                    sp -= 1;
                    let obj = unsafe { *stack.get_unchecked(sp) };
                    let n = match obj {
                        Value::List(id) => heap.list(id).borrow().len() as i64,
                        Value::Str(id) => heap.str(id).chars().count() as i64,
                        Value::Hash(id) => heap.hash(id).borrow().len() as i64,
                        _ => return Err(e("len() requires list/str/hash", lines, op_ip)),
                    };
                    stack[sp] = Value::Int(n);
                    sp += 1;
                }
                OP_TO_STR => {
                    sp -= 1;
                    let obj = unsafe { *stack.get_unchecked(sp) };
                    let text = self.render_value(obj, &heap);
                    stack[sp] = heap.alloc_str(text);
                    sp += 1;
                }
                OP_GET_GLOBAL => {
                    let idx = read_u32_fast(code, &mut ip) as usize;
                    let name = match consts[idx] {
                        Value::Str(id) => heap.str(id).to_string(),
                        _ => return Err(e("global name const", lines, op_ip)),
                    };
                    let v = if let Some(v) = globals.get(&name) {
                        *v
                    } else if let Some(b) = builtin_from_name(&name) {
                        Value::Builtin(b)
                    } else if let Some(fi) = functions.iter().position(|f| f.name == name) {
                        Value::Function(fi as u32)
                    } else {
                        let id = match consts[idx] {
                            Value::Str(id) => id,
                            _ => return Err(e("global name const", lines, op_ip)),
                        };
                        Value::HostBuiltin(id)
                    };
                    stack[sp] = v;
                    sp += 1;
                }
                OP_SET_GLOBAL => {
                    let idx = read_u32_fast(code, &mut ip) as usize;
                    let name = match consts[idx] {
                        Value::Str(id) => heap.str(id).to_string(),
                        _ => return Err(e("global name const", lines, op_ip)),
                    };
                    sp -= 1;
                    let v = unsafe { *stack.get_unchecked(sp) };
                    globals.insert(name, v);
                }
                OP_LOAD_BUILTIN => {
                    let idx = read_u32_fast(code, &mut ip) as usize;
                    let name = match consts[idx] {
                        Value::Str(id) => heap.str(id),
                        _ => return Err(e("builtin name const", lines, op_ip)),
                    };
                    stack[sp] = if let Some(b) = builtin_from_name(name) {
                        Value::Builtin(b)
                    } else {
                        let id = match consts[idx] {
                            Value::Str(id) => id,
                            _ => return Err(e("builtin name const", lines, op_ip)),
                        };
                        Value::HostBuiltin(id)
                    };
                    sp += 1;
                }
                OP_HOST_CALL => {
                    let arity = read_u16_fast(code, &mut ip) as usize;
                    let name_idx = read_u32_fast(code, &mut ip) as usize;
                    let name = match consts[name_idx] {
                        Value::Str(id) => heap.str(id).to_string(),
                        _ => return Err(e("host call name const", lines, op_ip)),
                    };
                    let start = sp - arity;
                    let args = stack[start..sp].to_vec();
                    sp = start;
                    self.host_line = line_at(lines, op_ip);
                    HOST_LINE.with(|cell| cell.set(self.host_line));
                    let result = if name == "order" {
                        self.order_with_comparator(
                            args,
                            &mut heap,
                            &mut globals,
                            code,
                            consts,
                            lines,
                            functions,
                            classes,
                            &metas,
                            &class_names,
                            &mut host,
                        )
                    } else {
                        dispatch_named_call(self, &name, args, &mut heap, &class_names, &mut host)
                    }
                    .map_err(|m| e(&m, lines, op_ip))?;
                    stack[sp] = result;
                    sp += 1;
                }
                OP_NEW => {
                    let class_id = read_u32_fast(code, &mut ip);
                    let class = classes
                        .get(class_id as usize)
                        .ok_or_else(|| e(&format!("unknown class id {class_id}"), lines, op_ip))?;
                    let n = class.field_names.len();
                    if sp < n {
                        return Err(e("stack underflow for NEW", lines, op_ip));
                    }
                    let start = sp - n;
                    let field_vals = stack[start..sp].to_vec();
                    sp = start;
                    stack[sp] = heap.alloc_instance(class_id, field_vals);
                    sp += 1;
                }
                OP_GET_FIELD => {
                    let name_idx = read_u32_fast(code, &mut ip) as usize;
                    let field_name = match consts.get(name_idx) {
                        Some(Value::Str(id)) => heap.str(*id),
                        _ => return Err(e("field name const", lines, op_ip)),
                    };
                    sp -= 1;
                    let obj = unsafe { *stack.get_unchecked(sp) };
                    let Value::Instance(id) = obj else {
                        return Err(e("field read requires instance", lines, op_ip));
                    };
                    let class_id = heap.instance_class_id(id);
                    let class = classes
                        .get(class_id as usize)
                        .ok_or_else(|| e(&format!("unknown class id {class_id}"), lines, op_ip))?;
                    let field_idx = class
                        .field_names
                        .iter()
                        .position(|n| n == field_name)
                        .ok_or_else(|| e(&format!("unknown field '{field_name}'"), lines, op_ip))?;
                    let fields = heap.instance_fields(id).borrow();
                    let val = fields.get(field_idx).copied().unwrap_or(Value::Null);
                    stack[sp] = val;
                    sp += 1;
                }
                OP_SET_FIELD => {
                    let name_idx = read_u32_fast(code, &mut ip) as usize;
                    let field_name = match consts.get(name_idx) {
                        Some(Value::Str(id)) => heap.str(*id),
                        _ => return Err(e("field name const", lines, op_ip)),
                    };
                    sp -= 1;
                    let val = unsafe { *stack.get_unchecked(sp) };
                    sp -= 1;
                    let obj = unsafe { *stack.get_unchecked(sp) };
                    let Value::Instance(id) = obj else {
                        return Err(e("field write requires instance", lines, op_ip));
                    };
                    let class_id = heap.instance_class_id(id);
                    let class = classes
                        .get(class_id as usize)
                        .ok_or_else(|| e(&format!("unknown class id {class_id}"), lines, op_ip))?;
                    let field_idx = class
                        .field_names
                        .iter()
                        .position(|n| n == field_name)
                        .ok_or_else(|| e(&format!("unknown field '{field_name}'"), lines, op_ip))?;
                    {
                        let mut fields = heap.instance_fields(id).borrow_mut();
                        if field_idx >= fields.len() {
                            fields.resize(field_idx + 1, Value::Null);
                        }
                        fields[field_idx] = val;
                    }
                    stack[sp] = Value::Instance(id);
                    sp += 1;
                }
                OP_ABORT => {
                    sp -= 1;
                    let msg = unsafe { *stack.get_unchecked(sp) };
                    return Err(e(&msg.display(&heap), lines, op_ip));
                }
                other => {
                    return Err(e(&format!("unknown opcode {other:#x}"), lines, op_ip));
                }
            }
        }
    }

    fn render_value(&self, value: Value, heap: &crate::value::Heap) -> String {
        value.display_styled(
            heap,
            Some(self.classes.as_slice()),
            Some(self.functions.as_slice()),
        )
    }

    fn say_values(&mut self, args: &[Value], heap: &crate::value::Heap) {
        let text = args
            .iter()
            .map(|v| self.render_value(*v, heap))
            .collect::<Vec<_>>()
            .join(" ");
        let line = format!("{text}\n");
        self.output.push_str(&line);
        if let Some(hook) = self.say_hook.as_mut() {
            hook(&line);
        } else if !self.quiet {
            println!("{text}");
        }
    }

    fn invoke_builtin(
        &mut self,
        b: Builtin,
        args: Vec<Value>,
        heap: &mut crate::value::Heap,
        class_names: &[String],
    ) -> Result<Value, String> {
        let first = |args: &[Value]| args.first().copied().unwrap_or(Value::Null);
        let nth = |args: &[Value], i: usize| args.get(i).copied().unwrap_or(Value::Null);
        match b {
            Builtin::Say => {
                self.say_values(&args, heap);
                Ok(Value::Null)
            }
            Builtin::Length => {
                let v = first(&args);
                let n = match v {
                    Value::List(id) => heap.list(id).borrow().len() as i64,
                    Value::Str(id) => heap.str(id).chars().count() as i64,
                    Value::Hash(id) => heap.hash(id).borrow().len() as i64,
                    _ => {
                        return Err("length() can only be used on strings, lists, or hashes".into())
                    }
                };
                Ok(Value::Int(n))
            }
            Builtin::Type => {
                let v = first(&args);
                let name = match v {
                    Value::Null => "dynamic",
                    Value::Bool(_) => "bool",
                    Value::Int(_) => "int",
                    Value::Float(_) => "float",
                    Value::Str(_) => "str",
                    Value::List(_) => "list",
                    Value::Hash(_) => "hash",
                    Value::Function(_) => "fn",
                    Value::Builtin(_) | Value::HostBuiltin(_) => "dynamic",
                    Value::Instance(id) => {
                        let class_id = heap.instance_class_id(id);
                        return Ok(heap.alloc_str(
                            class_names
                                .get(class_id as usize)
                                .map(|s| s.as_str())
                                .unwrap_or("Instance"),
                        ));
                    }
                };
                Ok(heap.alloc_str(name))
            }
            Builtin::AsInt => as_int_value(first(&args), heap),
            Builtin::AsString => Ok(heap.alloc_str(self.render_value(first(&args), heap))),
            Builtin::AsBool => Ok(Value::Bool(as_bool_value(first(&args), heap))),
            Builtin::AsFloat => as_float_value(first(&args), heap),
            Builtin::Push => {
                let target = first(&args);
                let val = nth(&args, 1);
                let Value::List(id) = target else {
                    return Err("push() can only be called on lists".into());
                };
                heap.list(id).borrow_mut().push(val);
                Ok(Value::List(id))
            }
            Builtin::Slice => {
                let v = first(&args);
                let start = nth(&args, 1);
                let end = nth(&args, 2);
                slice_value(v, start, end, heap)
            }
            Builtin::Clone => Ok(clone_value(first(&args), heap)),
            Builtin::Fail => {
                let msg = first(&args);
                let Value::Str(id) = msg else {
                    return Err("fail() message must be a string".into());
                };
                Err(heap.str(id).to_string())
            }
            Builtin::Keys => {
                let v = first(&args);
                let Value::Hash(id) = v else {
                    return Err("keys() can only be called on hashes".into());
                };
                let key_names: Vec<String> = heap
                    .hash(id)
                    .borrow()
                    .iter()
                    .map(|(k, _)| k.as_ref().to_string())
                    .collect();
                let keys: Vec<Value> = key_names
                    .iter()
                    .map(|k| heap.alloc_str(k.as_str()))
                    .collect();
                Ok(heap.alloc_list(keys))
            }
            Builtin::Values => {
                let v = first(&args);
                let Value::Hash(id) = v else {
                    return Err("values() can only be called on hashes".into());
                };
                let vals: Vec<Value> = heap.hash(id).borrow().iter().map(|(_, v)| *v).collect();
                Ok(heap.alloc_list(vals))
            }
            Builtin::Empty => {
                let v = first(&args);
                match v {
                    Value::List(id) => {
                        heap.list(id).borrow_mut().clear();
                        Ok(Value::List(id))
                    }
                    Value::Hash(id) => {
                        heap.hash(id).borrow_mut().clear();
                        Ok(Value::Hash(id))
                    }
                    Value::Str(_) => Ok(heap.alloc_str("")),
                    _ => Err("empty() can only be called on lists, hashes, or strings".into()),
                }
            }
            Builtin::Reverse => {
                let v = first(&args);
                match v {
                    Value::List(id) => {
                        heap.list(id).borrow_mut().reverse();
                        Ok(Value::List(id))
                    }
                    Value::Str(id) => {
                        let reversed: String = heap.str(id).chars().rev().collect();
                        Ok(heap.alloc_str(reversed))
                    }
                    _ => Err("reverse() can only be called on strings or lists".into()),
                }
            }
            Builtin::Join => {
                let v = first(&args);
                let sep = nth(&args, 1);
                let Value::List(id) = v else {
                    return Err("join() can only be called on lists".into());
                };
                let Value::Str(sep_id) = sep else {
                    return Err("join() separator must be a string".into());
                };
                let separator = heap.str(sep_id);
                let mut parts = Vec::new();
                for item in heap.list(id).borrow().iter() {
                    let Value::Str(sid) = item else {
                        return Err("join() requires a list of strings".into());
                    };
                    parts.push(heap.str(*sid));
                }
                Ok(heap.alloc_str(parts.join(separator)))
            }
            Builtin::Contains => {
                let v = first(&args);
                let part = nth(&args, 1);
                match v {
                    Value::Str(id) => {
                        let Value::Str(part_id) = part else {
                            return Err("contains() on a string requires a string".into());
                        };
                        Ok(Value::Bool(heap.str(id).contains(heap.str(part_id))))
                    }
                    Value::List(id) => {
                        let items = heap.list(id).borrow().clone();
                        for item in items {
                            if equals(item, part, heap)? {
                                return Ok(Value::Bool(true));
                            }
                        }
                        Ok(Value::Bool(false))
                    }
                    _ => Err("contains() can only be called on lists or strings".into()),
                }
            }
            Builtin::Has => {
                let v = first(&args);
                let key = nth(&args, 1);
                let Value::Hash(id) = v else {
                    return Err("has() can only be called on hashes".into());
                };
                let key_str = match key {
                    Value::Str(sid) => heap.str(sid).to_string(),
                    _ => return Err("has() key must be a string".into()),
                };
                let found = heap
                    .hash(id)
                    .borrow()
                    .iter()
                    .any(|(k, _)| k.as_ref() == key_str);
                Ok(Value::Bool(found))
            }
            Builtin::Ensure => {
                let v = first(&args);
                let key = nth(&args, 1);
                let default = nth(&args, 2);
                let Value::Hash(id) = v else {
                    return Err("ensure() can only be called on hashes".into());
                };
                let key_str = match key {
                    Value::Str(sid) => Rc::<str>::from(heap.str(sid)),
                    _ => return Err("ensure() key must be a string".into()),
                };
                let mut h = heap.hash(id).borrow_mut();
                if let Some(pair) = h.iter_mut().find(|(k, _)| k.as_ref() == key_str.as_ref()) {
                    Ok(pair.1)
                } else {
                    h.push((key_str, default));
                    Ok(default)
                }
            }
            Builtin::Default => {
                let value = first(&args);
                let fallback = nth(&args, 1);
                Ok(if echo_truthy(value, heap) {
                    value
                } else {
                    fallback
                })
            }
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn order_with_comparator<F>(
        &mut self,
        args: Vec<Value>,
        heap: &mut crate::value::Heap,
        globals: &mut HashMap<String, Value>,
        code: &[u8],
        consts: &[Value],
        lines: &[u32],
        functions: &[crate::chunk::Function],
        classes: &[crate::chunk::ClassInfo],
        metas: &[FuncMeta],
        class_names: &[String],
        host: &mut Option<&mut F>,
    ) -> Result<Value, String>
    where
        F: FnMut(&str, Vec<Value>, &mut crate::value::Heap) -> Result<Value, String>,
    {
        let comparator = args.get(1).copied();
        let func_index = match comparator {
            Some(Value::Function(idx)) => Some(idx),
            Some(Value::Str(id)) => {
                let name = heap.str(id).to_string();
                functions
                    .iter()
                    .position(|f| f.name == name)
                    .map(|i| i as u32)
            }
            _ => None,
        };
        let Some(idx) = func_index else {
            return dispatch_named_call(self, "order", args, heap, class_names, host);
        };
        let Some(Value::List(list_id)) = args.first().copied() else {
            return Err("order() target must be a list".into());
        };
        if metas
            .get(idx as usize)
            .map(|f| f.arity != 2)
            .unwrap_or(true)
        {
            return Err("Comparator function must take exactly two arguments".into());
        }
        let mut items = heap.list(list_id).borrow().clone();
        let mut error: Option<String> = None;
        // Stable insertion sort keeps equal elements in their original order.
        for i in 1..items.len() {
            let mut j = i;
            while j > 0 {
                if error.is_some() {
                    break;
                }
                let right = items[j];
                let left = items[j - 1];
                match self.call_echo_function(
                    idx,
                    &[left, right],
                    heap,
                    globals,
                    code,
                    consts,
                    lines,
                    functions,
                    classes,
                    metas,
                    class_names,
                    host,
                ) {
                    Ok(Value::Int(n)) => {
                        if n > 0 {
                            items.swap(j, j - 1);
                            j -= 1;
                        } else {
                            break;
                        }
                    }
                    Ok(_) => {
                        error = Some("Comparator function must return int".into());
                        break;
                    }
                    Err(message) => {
                        error = Some(message);
                        break;
                    }
                }
            }
        }
        if let Some(message) = error {
            return Err(message);
        }
        *heap.list(list_id).borrow_mut() = items;
        Ok(Value::List(list_id))
    }

    #[allow(clippy::too_many_arguments)]
    fn call_echo_function<F>(
        &mut self,
        idx: u32,
        args: &[Value],
        heap: &mut crate::value::Heap,
        globals: &mut HashMap<String, Value>,
        code: &[u8],
        consts: &[Value],
        lines: &[u32],
        functions: &[crate::chunk::Function],
        classes: &[crate::chunk::ClassInfo],
        metas: &[FuncMeta],
        class_names: &[String],
        host: &mut Option<&mut F>,
    ) -> Result<Value, String>
    where
        F: FnMut(&str, Vec<Value>, &mut crate::value::Heap) -> Result<Value, String>,
    {
        let meta = *metas
            .get(idx as usize)
            .ok_or_else(|| "unknown function".to_string())?;
        if args.len() != meta.arity as usize {
            return Err(format!("expected {} args, got {}", meta.arity, args.len()));
        }
        let mut stack = vec![Value::Null; meta.local_count.max(meta.arity) as usize];
        for (i, arg) in args.iter().enumerate() {
            stack[i] = *arg;
        }
        let mut frames = vec![Frame {
            func_index: idx,
            ip: meta.code_offset,
            bp: 0,
            return_stack: 0,
        }];
        let mut frame_idx = 0usize;
        let mut ip = meta.code_offset as usize;
        let mut bp = 0usize;
        let mut sp = meta.local_count as usize;
        let mut func_end = meta.code_offset as usize + functions[idx as usize].code_len as usize;
        stack.resize(stack.len().max(sp), Value::Null);

        loop {
            if ip >= code.len() {
                return Err("ip out of range".into());
            }
            if stack.len() < sp + 8 {
                stack.resize(sp + 64, Value::Null);
            }
            let op = code[ip];
            let op_ip = ip;
            ip += 1;
            let _ = (op_ip, func_end, lines);
            match op {
                0x00 => {}
                OP_LOAD_CONST => {
                    let cidx = read_u32_fast(code, &mut ip) as usize;
                    if sp >= stack.len() {
                        stack.push(Value::Null);
                    }
                    stack[sp] = consts[cidx];
                    sp += 1;
                }
                OP_LOAD_LOCAL => {
                    let slot = read_u16_fast(code, &mut ip) as usize;
                    let value = stack[bp + slot];
                    if sp >= stack.len() {
                        stack.push(Value::Null);
                    }
                    stack[sp] = value;
                    sp += 1;
                }
                OP_STORE_LOCAL => {
                    let slot = read_u16_fast(code, &mut ip) as usize;
                    sp -= 1;
                    let value = stack[sp];
                    stack[bp + slot] = value;
                }
                OP_POP => sp -= 1,
                OP_DUP => {
                    let value = stack[sp - 1];
                    if sp >= stack.len() {
                        stack.push(Value::Null);
                    }
                    stack[sp] = value;
                    sp += 1;
                }
                OP_ADD => {
                    sp -= 1;
                    let b = stack[sp];
                    sp -= 1;
                    let a = stack[sp];
                    stack[sp] = add(a, b, heap)?;
                    sp += 1;
                }
                OP_SUB => {
                    sp -= 1;
                    let b = stack[sp];
                    sp -= 1;
                    let a = stack[sp];
                    stack[sp] = match (a, b) {
                        (Value::Int(x), Value::Int(y)) => Value::Int(x.wrapping_sub(y)),
                        _ => sub(a, b)?,
                    };
                    sp += 1;
                }
                OP_MUL => {
                    sp -= 1;
                    let b = stack[sp];
                    sp -= 1;
                    let a = stack[sp];
                    stack[sp] = match (a, b) {
                        (Value::Int(x), Value::Int(y)) => Value::Int(x.wrapping_mul(y)),
                        _ => mul(a, b)?,
                    };
                    sp += 1;
                }
                OP_DIV => {
                    sp -= 1;
                    let b = stack[sp];
                    sp -= 1;
                    let a = stack[sp];
                    stack[sp] = div_trunc(a, b)?;
                    sp += 1;
                }
                OP_MOD => {
                    sp -= 1;
                    let b = stack[sp];
                    sp -= 1;
                    let a = stack[sp];
                    stack[sp] = modulo(a, b)?;
                    sp += 1;
                }
                OP_NEG => {
                    sp -= 1;
                    let a = stack[sp];
                    stack[sp] = neg(a)?;
                    sp += 1;
                }
                OP_NOT => {
                    sp -= 1;
                    stack[sp] = Value::Bool(!fast_truthy(stack[sp], heap));
                    sp += 1;
                }
                OP_EQ | OP_NE | OP_LT | OP_LE | OP_GT | OP_GE => {
                    sp -= 1;
                    let b = stack[sp];
                    sp -= 1;
                    let a = stack[sp];
                    let result = match op {
                        OP_EQ => equals(a, b, heap)?,
                        OP_NE => !equals(a, b, heap)?,
                        _ => {
                            let ord = compare(a, b, heap)?;
                            matches!(
                                (op, ord),
                                (OP_LT, OrderingLike::Less)
                                    | (OP_LE, OrderingLike::Less | OrderingLike::Equal)
                                    | (OP_GT, OrderingLike::Greater)
                                    | (OP_GE, OrderingLike::Greater | OrderingLike::Equal)
                            )
                        }
                    };
                    stack[sp] = Value::Bool(result);
                    sp += 1;
                }
                OP_JUMP => {
                    let rel = read_i32_fast(code, &mut ip);
                    ip = (ip as i32 + rel) as usize;
                }
                OP_JUMP_IF_FALSE => {
                    let rel = read_i32_fast(code, &mut ip);
                    sp -= 1;
                    if !fast_truthy(stack[sp], heap) {
                        ip = (ip as i32 + rel) as usize;
                    }
                }
                OP_JUMP_IF_TRUE => {
                    let rel = read_i32_fast(code, &mut ip);
                    sp -= 1;
                    if fast_truthy(stack[sp], heap) {
                        ip = (ip as i32 + rel) as usize;
                    }
                }
                OP_CALL_KNOWN => {
                    let arity = read_u16_fast(code, &mut ip) as usize;
                    let fidx = read_u32_fast(code, &mut ip) as usize;
                    let f = metas[fidx];
                    frames[frame_idx].ip = ip as u32;
                    let bp_new = sp - arity;
                    let need = f.local_count as usize;
                    if need > arity {
                        sp += need - arity;
                    }
                    if stack.len() < sp + 8 {
                        stack.resize(sp + 64, Value::Null);
                    }
                    for slot in arity..need {
                        stack[bp_new + slot] = Value::Null;
                    }
                    frames.push(Frame {
                        func_index: fidx as u32,
                        ip: f.code_offset,
                        bp: bp_new as u32,
                        return_stack: bp_new as u32,
                    });
                    frame_idx = frames.len() - 1;
                    ip = f.code_offset as usize;
                    bp = bp_new;
                    func_end = f.code_end as usize;
                }
                OP_CALL => {
                    let arity = read_u16_fast(code, &mut ip) as usize;
                    sp -= 1;
                    let callee = stack[sp];
                    match callee {
                        Value::Function(fidx) => {
                            let f = metas[fidx as usize];
                            let bp_new = sp - arity;
                            let need = f.local_count as usize;
                            if need > arity {
                                sp += need - arity;
                            }
                            if stack.len() < sp + 8 {
                                stack.resize(sp + 64, Value::Null);
                            }
                            frames[frame_idx].ip = ip as u32;
                            frames.push(Frame {
                                func_index: fidx,
                                ip: f.code_offset,
                                bp: bp_new as u32,
                                return_stack: bp_new as u32,
                            });
                            frame_idx = frames.len() - 1;
                            ip = f.code_offset as usize;
                            bp = bp_new;
                            func_end = f.code_end as usize;
                        }
                        Value::Builtin(b) => {
                            let start = sp - arity;
                            let call_args = stack[start..sp].to_vec();
                            sp = start;
                            let result = self.invoke_builtin(b, call_args, heap, class_names)?;
                            if sp >= stack.len() {
                                stack.push(Value::Null);
                            }
                            stack[sp] = result;
                            sp += 1;
                        }
                        Value::HostBuiltin(name_id) => {
                            let start = sp - arity;
                            let call_args = stack[start..sp].to_vec();
                            sp = start;
                            let name = heap.str(name_id).to_string();
                            let result = dispatch_named_call(
                                self,
                                &name,
                                call_args,
                                heap,
                                class_names,
                                host,
                            )?;
                            if sp >= stack.len() {
                                stack.push(Value::Null);
                            }
                            stack[sp] = result;
                            sp += 1;
                        }
                        _ => return Err("callee is not a function".into()),
                    }
                }
                OP_RETURN => {
                    let value = if sp > bp {
                        sp -= 1;
                        stack[sp]
                    } else {
                        Value::Null
                    };
                    let finished = frames.pop().unwrap();
                    if frames.is_empty() {
                        return Ok(value);
                    }
                    frame_idx = frames.len() - 1;
                    let caller = frames[frame_idx];
                    ip = caller.ip as usize;
                    bp = caller.bp as usize;
                    func_end = metas[caller.func_index as usize].code_end as usize;
                    sp = finished.return_stack as usize;
                    if sp >= stack.len() {
                        stack.resize(sp + 1, Value::Null);
                    }
                    stack[sp] = value;
                    sp += 1;
                }
                OP_SAY => {
                    let arity = read_u16_fast(code, &mut ip) as usize;
                    let start = sp - arity;
                    let say_args = stack[start..sp].to_vec();
                    sp = start;
                    self.say_values(&say_args, heap);
                    stack[sp] = Value::Null;
                    sp += 1;
                }
                OP_GET_GLOBAL => {
                    let cidx = read_u32_fast(code, &mut ip) as usize;
                    let name = match consts[cidx] {
                        Value::Str(id) => heap.str(id).to_string(),
                        _ => return Err("global name const".into()),
                    };
                    let value = if let Some(v) = globals.get(&name) {
                        *v
                    } else if let Some(b) = builtin_from_name(&name) {
                        Value::Builtin(b)
                    } else if let Some(fi) = functions.iter().position(|f| f.name == name) {
                        Value::Function(fi as u32)
                    } else {
                        match consts[cidx] {
                            Value::Str(id) => Value::HostBuiltin(id),
                            _ => return Err("global name const".into()),
                        }
                    };
                    if sp >= stack.len() {
                        stack.push(Value::Null);
                    }
                    stack[sp] = value;
                    sp += 1;
                }
                OP_SET_GLOBAL => {
                    let cidx = read_u32_fast(code, &mut ip) as usize;
                    let name = match consts[cidx] {
                        Value::Str(id) => heap.str(id).to_string(),
                        _ => return Err("global name const".into()),
                    };
                    sp -= 1;
                    globals.insert(name, stack[sp]);
                }
                OP_LOAD_BUILTIN => {
                    let cidx = read_u32_fast(code, &mut ip) as usize;
                    let name = match consts[cidx] {
                        Value::Str(id) => heap.str(id),
                        _ => return Err("builtin name const".into()),
                    };
                    let value = if let Some(b) = builtin_from_name(name) {
                        Value::Builtin(b)
                    } else {
                        match consts[cidx] {
                            Value::Str(id) => Value::HostBuiltin(id),
                            _ => return Err("builtin name const".into()),
                        }
                    };
                    if sp >= stack.len() {
                        stack.push(Value::Null);
                    }
                    stack[sp] = value;
                    sp += 1;
                }
                OP_HOST_CALL => {
                    let arity = read_u16_fast(code, &mut ip) as usize;
                    let name_idx = read_u32_fast(code, &mut ip) as usize;
                    let name = match consts[name_idx] {
                        Value::Str(id) => heap.str(id).to_string(),
                        _ => return Err("host call name const".into()),
                    };
                    let start = sp - arity;
                    let call_args = stack[start..sp].to_vec();
                    sp = start;
                    let result = if name == "order" {
                        self.order_with_comparator(
                            call_args,
                            heap,
                            globals,
                            code,
                            consts,
                            lines,
                            functions,
                            classes,
                            metas,
                            class_names,
                            host,
                        )?
                    } else {
                        dispatch_named_call(self, &name, call_args, heap, class_names, host)?
                    };
                    if sp >= stack.len() {
                        stack.push(Value::Null);
                    }
                    stack[sp] = result;
                    sp += 1;
                }
                OP_LEN => {
                    sp -= 1;
                    let obj = stack[sp];
                    let n = match obj {
                        Value::List(id) => heap.list(id).borrow().len() as i64,
                        Value::Str(id) => heap.str(id).chars().count() as i64,
                        Value::Hash(id) => heap.hash(id).borrow().len() as i64,
                        _ => return Err("len() requires list/str/hash".into()),
                    };
                    stack[sp] = Value::Int(n);
                    sp += 1;
                }
                OP_INDEX_GET => {
                    sp -= 1;
                    let index = stack[sp];
                    sp -= 1;
                    let obj = stack[sp];
                    let value = match obj {
                        Value::List(id) => {
                            let i = index.as_index()?;
                            heap.list(id)
                                .borrow()
                                .get(i)
                                .copied()
                                .ok_or_else(|| "list index out of range".to_string())?
                        }
                        _ => return Err("value is not indexable".into()),
                    };
                    stack[sp] = value;
                    sp += 1;
                }
                OP_TO_STR => {
                    sp -= 1;
                    let text = self.render_value(stack[sp], heap);
                    stack[sp] = heap.alloc_str(text);
                    sp += 1;
                }
                OP_ABORT => {
                    sp -= 1;
                    return Err(self.render_value(stack[sp], heap));
                }
                other => return Err(format!("unsupported opcode {other:#x} in comparator")),
            }
        }
    }
}

fn dispatch_named_call<F>(
    vm: &mut Vm,
    name: &str,
    args: Vec<Value>,
    heap: &mut crate::value::Heap,
    class_names: &[String],
    host: &mut Option<&mut F>,
) -> Result<Value, String>
where
    F: FnMut(&str, Vec<Value>, &mut crate::value::Heap) -> Result<Value, String>,
{
    if let Some(b) = builtin_from_name(name) {
        vm.invoke_builtin(b, args, heap, class_names)
    } else if let Some(h) = host.as_mut() {
        h(name, args, heap)
    } else {
        Err(format!("unknown host builtin '{name}'"))
    }
}

fn echo_truthy(v: Value, heap: &crate::value::Heap) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => b,
        Value::Int(0) => false,
        Value::Int(_) => true,
        Value::Float(f) => f != 0.0,
        Value::Str(id) => !heap.str(id).is_empty(),
        Value::List(id) => !heap.list(id).borrow().is_empty(),
        Value::Hash(id) => !heap.hash(id).borrow().is_empty(),
        _ => true,
    }
}

fn as_bool_value(v: Value, heap: &crate::value::Heap) -> bool {
    match v {
        Value::Str(id) => !heap.str(id).is_empty(),
        Value::List(id) => !heap.list(id).borrow().is_empty(),
        Value::Hash(id) => !heap.hash(id).borrow().is_empty(),
        _ => echo_truthy(v, heap),
    }
}

fn as_int_value(v: Value, heap: &crate::value::Heap) -> Result<Value, String> {
    match v {
        Value::Bool(_) => Err("Cannot convert bool to int".into()),
        Value::Int(i) => Ok(Value::Int(i)),
        Value::Float(f) => {
            if !f.is_finite() {
                return Err(format!("Cannot convert value to int: {}", v.display(heap)));
            }
            Ok(Value::Int(f as i64))
        }
        Value::Str(id) => {
            let text = heap.str(id).trim();
            if text.is_empty() {
                return Err(format!("Cannot convert value to int: {}", v.display(heap)));
            }
            let signed = text.starts_with('+') || text.starts_with('-');
            let digits = if signed { &text[1..] } else { text };
            if digits.is_empty() || !digits.chars().all(|c| c.is_ascii_digit()) {
                return Err(format!("Cannot convert value to int: {}", v.display(heap)));
            }
            text.parse::<i64>()
                .map(Value::Int)
                .map_err(|_| format!("Cannot convert value to int: {}", v.display(heap)))
        }
        _ => Err(format!("Cannot convert value to int: {}", v.display(heap))),
    }
}

fn as_float_value(v: Value, heap: &crate::value::Heap) -> Result<Value, String> {
    match v {
        Value::Bool(_) => Err("Cannot convert bool to float".into()),
        Value::Int(i) => Ok(Value::Float(i as f64)),
        Value::Float(f) => {
            if !f.is_finite() {
                return Err(format!(
                    "Cannot convert value to float: {}",
                    v.display(heap)
                ));
            }
            Ok(Value::Float(f))
        }
        Value::Str(id) => {
            let text = heap.str(id).trim();
            if text.is_empty() {
                return Err(format!(
                    "Cannot convert value to float: {}",
                    v.display(heap)
                ));
            }
            let f: f64 = text
                .parse()
                .map_err(|_| format!("Cannot convert value to float: {}", v.display(heap)))?;
            if !f.is_finite() {
                return Err(format!(
                    "Cannot convert value to float: {}",
                    v.display(heap)
                ));
            }
            Ok(Value::Float(f))
        }
        _ => Err(format!(
            "Cannot convert value to float: {}",
            v.display(heap)
        )),
    }
}

fn slice_value(
    v: Value,
    start: Value,
    end: Value,
    heap: &mut crate::value::Heap,
) -> Result<Value, String> {
    let begin = slice_bound(start)?;
    let finish = slice_bound(end)?;
    match v {
        Value::List(id) => {
            let segment = {
                let xs = heap.list(id).borrow();
                let length = xs.len();
                if begin > length {
                    return Err(format!(
                        "slice() start {begin} out of range for length {length}"
                    ));
                }
                if finish < begin || finish > length {
                    return Err(format!(
                        "slice() end {finish} out of range for length {length}"
                    ));
                }
                xs[begin..finish].to_vec()
            };
            Ok(heap.alloc_list(segment))
        }
        Value::Str(id) => {
            let chars: Vec<char> = heap.str(id).chars().collect();
            let length = chars.len();
            if begin > length {
                return Err(format!(
                    "slice() start {begin} out of range for length {length}"
                ));
            }
            if finish < begin || finish > length {
                return Err(format!(
                    "slice() end {finish} out of range for length {length}"
                ));
            }
            Ok(heap.alloc_str(chars[begin..finish].iter().collect::<String>()))
        }
        _ => Err("slice() can only be called on lists or strings".into()),
    }
}

fn slice_bound(v: Value) -> Result<usize, String> {
    match v {
        Value::Int(i) if i >= 0 => Ok(i as usize),
        Value::Int(_) => Err("slice() bound out of range".into()),
        _ => Err("slice() start must be an integer".into()),
    }
}

fn clone_value(v: Value, heap: &mut crate::value::Heap) -> Value {
    match v {
        Value::Null
        | Value::Bool(_)
        | Value::Int(_)
        | Value::Float(_)
        | Value::Function(_)
        | Value::Builtin(_)
        | Value::HostBuiltin(_) => v,
        Value::Str(id) => heap.alloc_str(heap.str(id).to_string()),
        Value::List(id) => {
            let items: Vec<Value> = heap.list(id).borrow().iter().copied().collect();
            let cloned: Vec<Value> = items.iter().map(|item| clone_value(*item, heap)).collect();
            heap.alloc_list(cloned)
        }
        Value::Hash(id) => {
            let pairs: Vec<(Rc<str>, Value)> = heap
                .hash(id)
                .borrow()
                .iter()
                .map(|(k, v)| (Rc::<str>::from(k.as_ref()), *v))
                .collect();
            let cloned: Vec<(Rc<str>, Value)> = pairs
                .iter()
                .map(|(k, val)| (Rc::<str>::from(k.as_ref()), clone_value(*val, heap)))
                .collect();
            heap.alloc_hash(cloned)
        }
        Value::Instance(id) => {
            let class_id = heap.instance_class_id(id);
            let items: Vec<Value> = heap.instance_fields(id).borrow().iter().copied().collect();
            let cloned: Vec<Value> = items.iter().map(|item| clone_value(*item, heap)).collect();
            heap.alloc_instance(class_id, cloned)
        }
    }
}

#[inline(always)]
fn fast_truthy(v: Value, heap: &crate::value::Heap) -> bool {
    match v {
        Value::Bool(b) => b,
        Value::Int(0) => false,
        Value::Int(_) => true,
        Value::Null => false,
        other => other.is_truthy(heap),
    }
}

fn e(message: &str, lines: &[u32], ip: usize) -> VmError {
    VmError {
        message: message.to_string(),
        line: line_at(lines, ip),
    }
}

fn line_at(lines: &[u32], ip: usize) -> u32 {
    lines.get(ip).copied().unwrap_or(1)
}

#[inline(always)]
fn read_u16_fast(code: &[u8], ip: &mut usize) -> u16 {
    let v = u16::from_le_bytes([code[*ip], code[*ip + 1]]);
    *ip += 2;
    v
}

#[inline(always)]
fn read_u32_fast(code: &[u8], ip: &mut usize) -> u32 {
    let v = u32::from_le_bytes([code[*ip], code[*ip + 1], code[*ip + 2], code[*ip + 3]]);
    *ip += 4;
    v
}

#[inline(always)]
fn read_i32_fast(code: &[u8], ip: &mut usize) -> i32 {
    read_u32_fast(code, ip) as i32
}
