use crate::chunk::{builtin_from_name, builtin_name, decode, Chunk, ClassInfo, Function};
use crate::value::{
    add, compare, div_trunc, equals, modulo, mul, neg, short_function_name, sub, Builtin, Heap,
    OrderingLike, Value,
};
use num_bigint::BigInt;
use num_traits::{FromPrimitive, ToPrimitive};
use std::collections::HashMap;
use std::rc::Rc;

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
const OP_CHECK_TYPE: u8 = 0x83;
const OP_CHECK_LEN: u8 = 0x84;
const OP_GET_KEY: u8 = 0x85;
const OP_CHECK_LOCAL: u8 = 0x86;
const OP_FREEZE: u8 = 0x87;
const OP_ITER_SNAPSHOT: u8 = 0x88;
const OP_CALL_METHOD: u8 = 0x89;
const OP_ABORT: u8 = 0x7F;

const TYPE_INT: u8 = 1;
const TYPE_FLOAT: u8 = 2;
const TYPE_STR: u8 = 4;
const TYPE_BOOL: u8 = 8;
const TYPE_LIST: u8 = 16;
const TYPE_HASH: u8 = 32;
const TYPE_FN: u8 = 64;
const TYPE_NULL: u8 = 128;
const NO_CONST: u32 = u32::MAX;

const STACK_SIZE: usize = 1 << 22;
/// Room kept above a frame's locals for expression temporaries.
const STACK_HEADROOM: usize = 1 << 18;
const MAX_FRAMES: usize = 250_000;
const TOO_DEEP: &str = "[E2797] Call stack nested too deeply";

#[derive(Debug, Clone)]
pub struct VmError {
    pub message: String,
    pub line: u32,
    pub column: u32,
    /// Echo diagnostic code (`E2715`) when the failing operation has one.
    pub code: Option<String>,
}

impl VmError {
    /// Messages may carry their Echo code as a `[Exxxx] ` prefix.
    pub fn new(message: &str, line: u32, column: u32) -> Self {
        let (code, text) = split_code(message);
        VmError {
            message: text.to_string(),
            line,
            column,
            code: code.map(str::to_string),
        }
    }
}

pub fn split_code(message: &str) -> (Option<&str>, &str) {
    let b = message.as_bytes();
    if b.len() >= 8
        && b[0] == b'['
        && b[1] == b'E'
        && b[2..6].iter().all(u8::is_ascii_digit)
        && b[6] == b']'
        && b[7] == b' '
    {
        (Some(&message[1..6]), &message[8..])
    } else {
        (None, message)
    }
}

impl std::fmt::Display for VmError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        if let Some(code) = &self.code {
            write!(f, "[{code}] ")?;
        }
        write!(f, "{} (line {})", self.message, self.line)
    }
}

impl std::error::Error for VmError {}

pub type VmResult = Result<i32, VmError>;

/// Why `Vm::run` stopped.
pub enum Exit {
    /// The call started by `begin_call` / `begin_main` returned.
    Done(Value),
    /// A builtin must run on the host; push its result and `run` again.
    Host {
        name: String,
        args: Vec<Value>,
        line: u32,
        column: u32,
    },
}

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
    required: u16,
    local_count: u16,
    code_offset: u32,
    code_end: u32,
    variadic: bool,
    has_argc: bool,
    /// Exactly `arity` positional args, no defaults, variadic or argc slot.
    simple: bool,
}

#[derive(Default)]
struct Program {
    code: Vec<u8>,
    consts: Vec<Value>,
    lines: Vec<u32>,
    columns: Vec<u32>,
    functions: Vec<Function>,
    classes: Vec<ClassInfo>,
    metas: Vec<FuncMeta>,
    main_index: usize,
}

#[derive(Default)]
struct Globals {
    index: HashMap<String, u32>,
    values: Vec<Value>,
    /// Const index of a global's name -> slot in `values` (NO_CONST = unresolved).
    by_const: Vec<u32>,
}

impl Globals {
    fn slot(&mut self, name: &str) -> u32 {
        if let Some(slot) = self.index.get(name) {
            return *slot;
        }
        let slot = self.values.len() as u32;
        self.values.push(Value::Null);
        self.index.insert(name.to_string(), slot);
        slot
    }
}

type SayHook = Box<dyn FnMut(&str)>;

pub struct Vm {
    pub output: String,
    /// When true, `say` only appends to `output` (no stdout). Used by tests.
    pub quiet: bool,
    /// Optional live printer invoked for each `say` line (Python stdout).
    pub say_hook: Option<SayHook>,
    /// When a Rust builtin fails, retry it on the host so the host's
    /// diagnostic (code, message) is the one reported.
    pub has_host: bool,
    pub heap: Heap,
    program: Rc<Program>,
    stack: Vec<Value>,
    sp: usize,
    frames: Vec<Frame>,
    globals: Globals,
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
            has_host: false,
            heap: Heap::default(),
            program: Rc::new(Program::default()),
            stack: Vec::new(),
            sp: 0,
            frames: Vec::new(),
            globals: Globals::default(),
        }
    }

    pub fn load_bytes(&mut self, bytes: &[u8]) -> Result<(), VmError> {
        let chunk = decode(bytes).map_err(|e| VmError::new(&e.0, 1, 0))?;
        self.load(chunk)
    }

    pub fn load(&mut self, mut chunk: Chunk) -> Result<(), VmError> {
        if chunk.functions.is_empty() {
            return Err(VmError::new("chunk has no functions", 1, 0));
        }
        let metas = chunk
            .functions
            .iter()
            .map(|f| {
                let simple = !f.variadic && !f.has_argc && f.required == f.arity;
                FuncMeta {
                    arity: f.arity,
                    required: f.required,
                    local_count: f.local_count.max(f.arity + u16::from(f.has_argc)),
                    code_offset: f.code_offset,
                    code_end: f.code_offset + f.code_len,
                    variadic: f.variadic,
                    has_argc: f.has_argc,
                    simple,
                }
            })
            .collect();
        let main_index = chunk
            .functions
            .iter()
            .position(|f| f.name == "<main>")
            .unwrap_or(chunk.functions.len() - 1);
        self.heap = std::mem::take(&mut chunk.heap);
        self.globals = Globals {
            by_const: vec![NO_CONST; chunk.consts.len()],
            ..Globals::default()
        };
        self.program = Rc::new(Program {
            code: std::mem::take(&mut chunk.code),
            consts: std::mem::take(&mut chunk.consts),
            lines: std::mem::take(&mut chunk.lines),
            columns: std::mem::take(&mut chunk.columns),
            functions: std::mem::take(&mut chunk.functions),
            classes: std::mem::take(&mut chunk.classes),
            metas,
            main_index,
        });
        self.stack = vec![Value::Null; STACK_SIZE];
        self.sp = 0;
        self.frames = Vec::with_capacity(1024);
        Ok(())
    }

    /// Start `<main>`. Returns the frame depth to pass to `run`.
    pub fn begin_main(&mut self) -> Result<usize, VmError> {
        let main = self.program.main_index as u32;
        self.begin_call(main, &[])
    }

    /// Push a call to function `func` with positional `args`. Returns the
    /// frame depth to pass to `run`; `run` yields `Exit::Done` when it returns.
    pub fn begin_call(&mut self, func: u32, args: &[Value]) -> Result<usize, VmError> {
        let base = self.frames.len();
        let mark = self.sp;
        let prog = Rc::clone(&self.program);
        if func as usize >= prog.metas.len() {
            return Err(VmError::new(&format!("unknown function #{func}"), 0, 0));
        }
        if self.sp + args.len() + STACK_HEADROOM > self.stack.len() {
            return Err(VmError::new(TOO_DEEP, 0, 0));
        }
        for arg in args {
            self.stack[self.sp] = *arg;
            self.sp += 1;
        }
        if let Err(message) = enter_function(
            &prog,
            func,
            args.len(),
            &mut self.stack,
            &mut self.sp,
            &mut self.frames,
            &mut self.heap,
        ) {
            self.sp = mark;
            return Err(VmError::new(&message, 0, 0));
        }
        Ok(base)
    }

    pub fn push_value(&mut self, value: Value) {
        self.stack[self.sp] = value;
        self.sp += 1;
    }

    /// Current stack height; pass to `abandon` to unwind a failed call.
    pub fn stack_mark(&self) -> usize {
        self.sp
    }

    pub fn abandon(&mut self, base: usize, mark: usize) {
        self.frames.truncate(base);
        self.sp = mark;
    }

    pub fn function_count(&self) -> usize {
        self.program.functions.len()
    }

    /// Display name (`length` for `P::length`), arity, required args, variadic.
    pub fn function_signature(&self, idx: u32) -> Option<(String, u16, u16, bool)> {
        let f = self.program.functions.get(idx as usize)?;
        Some((
            short_function_name(&f.name).to_string(),
            f.arity,
            f.required,
            f.variadic,
        ))
    }

    pub fn function_index(&self, name: &str) -> Option<u32> {
        self.program
            .functions
            .iter()
            .position(|f| f.name == name)
            .map(|i| i as u32)
    }

    pub fn class_name_of(&self, instance_id: u32) -> String {
        Value::Instance(instance_id).type_name(&self.heap, &self.program.classes)
    }

    pub fn render(&self, value: Value) -> String {
        render_value(value, &self.heap, &self.program)
    }

    pub fn type_name(&self, value: Value) -> String {
        value.type_name(&self.heap, &self.program.classes)
    }

    pub fn execute_bytes(&mut self, bytes: &[u8]) -> VmResult {
        self.execute_bytes_with_host(
            bytes,
            None::<&mut fn(&str, Vec<Value>, &mut Heap) -> Result<Value, String>>,
        )
    }

    pub fn execute_bytes_with_host<F>(&mut self, bytes: &[u8], host: Option<&mut F>) -> VmResult
    where
        F: FnMut(&str, Vec<Value>, &mut Heap) -> Result<Value, String>,
    {
        let chunk = decode(bytes).map_err(|e| VmError::new(&e.0, 1, 0))?;
        self.execute_with_host(chunk, host)
    }

    pub fn execute(&mut self, chunk: Chunk) -> VmResult {
        self.execute_with_host(
            chunk,
            None::<&mut fn(&str, Vec<Value>, &mut Heap) -> Result<Value, String>>,
        )
    }

    /// Run `<main>` to completion with a simple (non re-entrant) host.
    pub fn execute_with_host<F>(&mut self, chunk: Chunk, mut host: Option<&mut F>) -> VmResult
    where
        F: FnMut(&str, Vec<Value>, &mut Heap) -> Result<Value, String>,
    {
        self.has_host = host.is_some();
        self.load(chunk)?;
        let base = self.begin_main()?;
        loop {
            match self.run(base)? {
                Exit::Done(_) => return Ok(0),
                Exit::Host {
                    name,
                    args,
                    line,
                    column,
                } => {
                    let result = match host.as_mut() {
                        Some(h) => h(&name, args, &mut self.heap),
                        None => Err(format!("unknown host builtin '{name}'")),
                    };
                    match result {
                        Ok(value) => self.push_value(value),
                        Err(message) => return Err(VmError::new(&message, line, column)),
                    }
                }
            }
        }
    }

    /// Execute until the call at frame depth `base` returns or a host builtin
    /// is needed. On error the caller should `abandon` the call.
    pub fn run(&mut self, base: usize) -> Result<Exit, VmError> {
        if self.frames.len() <= base {
            return Err(VmError::new("no active call", 0, 0));
        }
        let prog = Rc::clone(&self.program);
        let mut stack = std::mem::take(&mut self.stack);
        let mut frames = std::mem::take(&mut self.frames);
        let mut heap = std::mem::take(&mut self.heap);
        let mut globals = std::mem::take(&mut self.globals);
        let mut sp = self.sp;
        let result = self.run_loop(
            &prog,
            &mut stack,
            &mut frames,
            &mut heap,
            &mut globals,
            &mut sp,
            base,
        );
        self.stack = stack;
        self.frames = frames;
        self.heap = heap;
        self.globals = globals;
        self.sp = sp;
        result
    }

    #[allow(clippy::too_many_arguments)]
    fn run_loop(
        &mut self,
        prog: &Program,
        stack: &mut [Value],
        frames: &mut Vec<Frame>,
        heap: &mut Heap,
        globals: &mut Globals,
        sp_out: &mut usize,
        base: usize,
    ) -> Result<Exit, VmError> {
        let code = prog.code.as_slice();
        let consts = prog.consts.as_slice();
        let metas = prog.metas.as_slice();
        let classes = prog.classes.as_slice();
        let err = |message: &str, at: usize| -> VmError {
            VmError::new(
                message,
                line_at(&prog.lines, at),
                column_at(&prog.columns, at),
            )
        };

        let mut frame_idx = frames.len() - 1;
        let top = frames[frame_idx];
        let mut ip = top.ip as usize;
        let mut bp = top.bp as usize;
        let mut func_end = metas[top.func_index as usize].code_end as usize;
        let mut sp = *sp_out;

        // Shared by CALL / CALL_KNOWN once the frame has been pushed.
        macro_rules! enter {
            ($idx:expr, $argc:expr, $op_ip:expr) => {{
                frames[frame_idx].ip = ip as u32;
                enter_function(prog, $idx, $argc, stack, &mut sp, frames, heap)
                    .map_err(|m| err(&m, $op_ip))?;
                frame_idx = frames.len() - 1;
                let meta = metas[$idx as usize];
                ip = meta.code_offset as usize;
                bp = frames[frame_idx].bp as usize;
                func_end = meta.code_end as usize;
            }};
        }

        // Rust builtin first; on failure (or unknown name) hand off to the host.
        macro_rules! named_call {
            ($builtin:expr, $name:expr, $argc:expr, $op_ip:expr) => {{
                let start = sp - $argc;
                let mut handled = false;
                if let Some(b) = $builtin {
                    match self.invoke_builtin(b, &stack[start..sp], heap, prog) {
                        Ok(value) => {
                            sp = start;
                            stack[sp] = value;
                            sp += 1;
                            handled = true;
                        }
                        Err(message) => {
                            if !self.has_host {
                                return Err(err(&message, $op_ip));
                            }
                        }
                    }
                }
                if !handled {
                    let args = stack[start..sp].to_vec();
                    sp = start;
                    frames[frame_idx].ip = ip as u32;
                    *sp_out = sp;
                    return Ok(Exit::Host {
                        name: $name,
                        args,
                        line: line_at(&prog.lines, $op_ip),
                        column: column_at(&prog.columns, $op_ip),
                    });
                }
            }};
        }

        loop {
            if ip >= func_end || ip >= code.len() {
                return Err(err("ip out of range", ip));
            }
            let op = unsafe { *code.get_unchecked(ip) };
            let op_ip = ip;
            ip += 1;

            match op {
                0x00 => {}
                OP_LOAD_CONST => {
                    let idx = read_u32_fast(code, &mut ip) as usize;
                    stack[sp] = consts[idx];
                    sp += 1;
                }
                // Frames reserve `local_count + STACK_HEADROOM` slots on entry, so
                // locals and the operand stack below `sp` are always in bounds.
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
                    let (a, b) =
                        unsafe { (*stack.get_unchecked(sp - 1), *stack.get_unchecked(sp)) };
                    let r = match (a, b) {
                        (Value::Int(x), Value::Int(y)) => match x.checked_add(y) {
                            Some(v) => Value::Int(v),
                            None => add(a, b, heap).map_err(|m| err(&m, op_ip))?,
                        },
                        _ => add(a, b, heap).map_err(|m| err(&m, op_ip))?,
                    };
                    unsafe { *stack.get_unchecked_mut(sp - 1) = r };
                }
                OP_SUB => {
                    sp -= 1;
                    let (a, b) =
                        unsafe { (*stack.get_unchecked(sp - 1), *stack.get_unchecked(sp)) };
                    let r = match (a, b) {
                        (Value::Int(x), Value::Int(y)) => match x.checked_sub(y) {
                            Some(v) => Value::Int(v),
                            None => sub(a, b, heap).map_err(|m| err(&m, op_ip))?,
                        },
                        _ => sub(a, b, heap).map_err(|m| err(&m, op_ip))?,
                    };
                    unsafe { *stack.get_unchecked_mut(sp - 1) = r };
                }
                OP_MUL => {
                    sp -= 1;
                    let (a, b) =
                        unsafe { (*stack.get_unchecked(sp - 1), *stack.get_unchecked(sp)) };
                    let r = match (a, b) {
                        (Value::Int(x), Value::Int(y)) => match x.checked_mul(y) {
                            Some(v) => Value::Int(v),
                            None => mul(a, b, heap).map_err(|m| err(&m, op_ip))?,
                        },
                        _ => mul(a, b, heap).map_err(|m| err(&m, op_ip))?,
                    };
                    unsafe { *stack.get_unchecked_mut(sp - 1) = r };
                }
                OP_DIV => {
                    sp -= 1;
                    let (a, b) =
                        unsafe { (*stack.get_unchecked(sp - 1), *stack.get_unchecked(sp)) };
                    let r = div_trunc(a, b, heap).map_err(|m| err(&m, op_ip))?;
                    unsafe { *stack.get_unchecked_mut(sp - 1) = r };
                }
                OP_MOD => {
                    sp -= 1;
                    let (a, b) =
                        unsafe { (*stack.get_unchecked(sp - 1), *stack.get_unchecked(sp)) };
                    let r = match (a, b) {
                        (Value::Int(x), Value::Int(y)) if y > 0 && x >= 0 => Value::Int(x % y),
                        _ => modulo(a, b, heap).map_err(|m| err(&m, op_ip))?,
                    };
                    unsafe { *stack.get_unchecked_mut(sp - 1) = r };
                }
                OP_NEG => {
                    let a = stack[sp - 1];
                    stack[sp - 1] = match a {
                        Value::Int(x) if x != i64::MIN => Value::Int(-x),
                        _ => neg(a, heap).map_err(|m| err(&m, op_ip))?,
                    };
                }
                OP_NOT => {
                    let a = stack[sp - 1];
                    stack[sp - 1] = Value::Bool(!fast_truthy(a, heap));
                }
                OP_EQ | OP_NE | OP_LT | OP_LE | OP_GT | OP_GE => {
                    sp -= 2;
                    let (a, b) =
                        unsafe { (*stack.get_unchecked(sp), *stack.get_unchecked(sp + 1)) };
                    let result = match (op, a, b) {
                        (OP_EQ, Value::Int(x), Value::Int(y)) => x == y,
                        (OP_NE, Value::Int(x), Value::Int(y)) => x != y,
                        (OP_LT, Value::Int(x), Value::Int(y)) => x < y,
                        (OP_LE, Value::Int(x), Value::Int(y)) => x <= y,
                        (OP_GT, Value::Int(x), Value::Int(y)) => x > y,
                        (OP_GE, Value::Int(x), Value::Int(y)) => x >= y,
                        (OP_EQ, _, _) => equals(a, b, heap).map_err(|m| err(&m, op_ip))?,
                        (OP_NE, _, _) => !equals(a, b, heap).map_err(|m| err(&m, op_ip))?,
                        _ => {
                            let ord = compare(a, b, heap).map_err(|m| err(&m, op_ip))?;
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
                    ip = (ip as i64 + rel as i64) as usize;
                }
                OP_JUMP_IF_FALSE => {
                    let rel = read_i32_fast(code, &mut ip);
                    sp -= 1;
                    if !fast_truthy(unsafe { *stack.get_unchecked(sp) }, heap) {
                        ip = (ip as i64 + rel as i64) as usize;
                    }
                }
                OP_JUMP_IF_TRUE => {
                    let rel = read_i32_fast(code, &mut ip);
                    sp -= 1;
                    if fast_truthy(unsafe { *stack.get_unchecked(sp) }, heap) {
                        ip = (ip as i64 + rel as i64) as usize;
                    }
                }
                OP_CALL_KNOWN => {
                    let argc = read_u16_fast(code, &mut ip) as usize;
                    let idx = read_u32_fast(code, &mut ip);
                    enter!(idx, argc, op_ip);
                }
                OP_CALL => {
                    let argc = read_u16_fast(code, &mut ip) as usize;
                    sp -= 1;
                    let callee = stack[sp];
                    match callee {
                        Value::Function(idx) => enter!(idx, argc, op_ip),
                        Value::Builtin(b) => {
                            named_call!(Some(b), builtin_name(b).to_string(), argc, op_ip)
                        }
                        Value::HostBuiltin(name_id) => {
                            let name = heap.str(name_id);
                            let builtin = builtin_from_name(name);
                            let name = name.to_string();
                            named_call!(builtin, name, argc, op_ip)
                        }
                        other => {
                            let message = format!(
                                "[E2705] Expected a function value, got {}",
                                other.type_name(heap, classes)
                            );
                            return Err(err(&message, op_ip));
                        }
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
                    sp = finished.return_stack as usize;
                    if frames.len() == base {
                        *sp_out = sp;
                        return Ok(Exit::Done(value));
                    }
                    frame_idx = frames.len() - 1;
                    let caller = frames[frame_idx];
                    ip = caller.ip as usize;
                    bp = caller.bp as usize;
                    func_end = metas[caller.func_index as usize].code_end as usize;
                    stack[sp] = value;
                    sp += 1;
                }
                OP_SAY => {
                    let argc = read_u16_fast(code, &mut ip) as usize;
                    let start = sp - argc;
                    self.say_values(&stack[start..sp], heap, prog);
                    sp = start;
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
                    let mut pairs: Vec<(Rc<str>, Value)> = Vec::with_capacity(n);
                    for i in 0..n {
                        let key = match stack[start + 2 * i] {
                            Value::Str(id) => Rc::<str>::from(heap.str(id)),
                            other => Rc::<str>::from(other.display(heap)),
                        };
                        let value = stack[start + 2 * i + 1];
                        if let Some(pair) = pairs.iter_mut().find(|(k, _)| *k == key) {
                            pair.1 = value;
                        } else {
                            pairs.push((key, value));
                        }
                    }
                    sp = start;
                    stack[sp] = heap.alloc_hash(pairs);
                    sp += 1;
                }
                OP_INDEX_GET => {
                    sp -= 1;
                    let idx = stack[sp];
                    let obj = stack[sp - 1];
                    stack[sp - 1] =
                        index_get(obj, idx, heap, classes).map_err(|m| err(&m, op_ip))?;
                }
                OP_INDEX_SET => {
                    sp -= 1;
                    let val = stack[sp];
                    sp -= 1;
                    let idx = stack[sp];
                    let obj = stack[sp - 1];
                    if let Some(message) = heap.frozen_error(obj, classes) {
                        return Err(err(&message, op_ip));
                    }
                    index_set(obj, idx, val, heap, classes).map_err(|m| err(&m, op_ip))?;
                }
                OP_LEN => {
                    let obj = stack[sp - 1];
                    let n = match obj {
                        Value::List(id) => heap.list(id).borrow().len() as i64,
                        Value::Str(id) => heap.str(id).chars().count() as i64,
                        Value::Hash(id) => heap.hash(id).borrow().len() as i64,
                        _ => return Err(err("len() requires list/str/hash", op_ip)),
                    };
                    stack[sp - 1] = Value::Int(n);
                }
                OP_TO_STR => {
                    let obj = stack[sp - 1];
                    if !matches!(obj, Value::Str(_)) {
                        let text = render_value(obj, heap, prog);
                        stack[sp - 1] = heap.alloc_str(text);
                    }
                }
                OP_GET_GLOBAL => {
                    let cidx = read_u32_fast(code, &mut ip) as usize;
                    let slot = globals.by_const[cidx];
                    let value = if slot != NO_CONST {
                        globals.values[slot as usize]
                    } else {
                        let Value::Str(id) = consts[cidx] else {
                            return Err(err("global name const", op_ip));
                        };
                        let name = heap.str(id);
                        if let Some(slot) = globals.index.get(name).copied() {
                            globals.by_const[cidx] = slot;
                            globals.values[slot as usize]
                        } else if let Some(b) = builtin_from_name(name) {
                            Value::Builtin(b)
                        } else if let Some(fi) = prog.functions.iter().position(|f| f.name == name)
                        {
                            Value::Function(fi as u32)
                        } else {
                            let message = format!("[E2002] Variable '{name}' is not defined");
                            return Err(err(&message, op_ip));
                        }
                    };
                    stack[sp] = value;
                    sp += 1;
                }
                OP_SET_GLOBAL => {
                    let cidx = read_u32_fast(code, &mut ip) as usize;
                    let mut slot = globals.by_const[cidx];
                    if slot == NO_CONST {
                        let Value::Str(id) = consts[cidx] else {
                            return Err(err("global name const", op_ip));
                        };
                        slot = globals.slot(heap.str(id));
                        globals.by_const[cidx] = slot;
                    }
                    sp -= 1;
                    globals.values[slot as usize] = stack[sp];
                }
                OP_LOAD_BUILTIN => {
                    let idx = read_u32_fast(code, &mut ip) as usize;
                    let Value::Str(id) = consts[idx] else {
                        return Err(err("builtin name const", op_ip));
                    };
                    stack[sp] = match builtin_from_name(heap.str(id)) {
                        Some(b) => Value::Builtin(b),
                        None => Value::HostBuiltin(id),
                    };
                    sp += 1;
                }
                OP_HOST_CALL => {
                    let argc = read_u16_fast(code, &mut ip) as usize;
                    let name_idx = read_u32_fast(code, &mut ip) as usize;
                    let Value::Str(name_id) = consts[name_idx] else {
                        return Err(err("host call name const", op_ip));
                    };
                    let builtin = builtin_from_name(heap.str(name_id));
                    named_call!(builtin, heap.str(name_id).to_string(), argc, op_ip);
                }
                OP_CALL_METHOD => {
                    let argc = read_u16_fast(code, &mut ip) as usize;
                    let name_idx = read_u32_fast(code, &mut ip) as usize;
                    let Value::Str(name_id) = consts[name_idx] else {
                        return Err(err("method name const", op_ip));
                    };
                    let method = heap.str(name_id).to_string();
                    let receiver = stack[sp - argc];
                    if let Value::Instance(id) = receiver {
                        let class_id = heap.instance_class_id(id);
                        if let Some(class) = classes.get(class_id as usize) {
                            let qualified = format!("{}::{method}", class.name);
                            if let Some(idx) =
                                prog.functions.iter().position(|f| f.name == qualified)
                            {
                                let is_this = prog.functions[idx]
                                    .param_names
                                    .first()
                                    .is_some_and(|p| p == "this");
                                if is_this {
                                    enter!(idx as u32, argc, op_ip);
                                    continue;
                                }
                            }
                        }
                    }
                    let builtin = builtin_from_name(&method);
                    named_call!(builtin, method, argc, op_ip);
                }
                OP_NEW => {
                    let class_id = read_u32_fast(code, &mut ip);
                    let class = classes
                        .get(class_id as usize)
                        .ok_or_else(|| err(&format!("unknown class id {class_id}"), op_ip))?;
                    let n = class.field_names.len();
                    let start = sp - n;
                    let field_vals = stack[start..sp].to_vec();
                    sp = start;
                    stack[sp] = heap.alloc_instance(class_id, field_vals);
                    sp += 1;
                }
                OP_GET_FIELD => {
                    let name_idx = read_u32_fast(code, &mut ip) as usize;
                    let Value::Str(name_id) = consts[name_idx] else {
                        return Err(err("field name const", op_ip));
                    };
                    let obj = stack[sp - 1];
                    let Value::Instance(id) = obj else {
                        let message = format!(
                            "[E2704] Cannot read field on type {}",
                            obj.type_name(heap, classes)
                        );
                        return Err(err(&message, op_ip));
                    };
                    let field_idx = field_index(heap, classes, id, heap.str(name_id))
                        .map_err(|m| err(&m, op_ip))?;
                    let val = heap
                        .instance_fields(id)
                        .borrow()
                        .get(field_idx)
                        .copied()
                        .unwrap_or(Value::Null);
                    stack[sp - 1] = val;
                }
                OP_SET_FIELD => {
                    let name_idx = read_u32_fast(code, &mut ip) as usize;
                    let Value::Str(name_id) = consts[name_idx] else {
                        return Err(err("field name const", op_ip));
                    };
                    sp -= 1;
                    let val = stack[sp];
                    let obj = stack[sp - 1];
                    let Value::Instance(id) = obj else {
                        let message = format!(
                            "Cannot assign field on type {}",
                            obj.type_name(heap, classes)
                        );
                        return Err(err(&message, op_ip));
                    };
                    if let Some(message) = heap.frozen_error(obj, classes) {
                        return Err(err(&message, op_ip));
                    }
                    let field_idx = field_index(heap, classes, id, heap.str(name_id))
                        .map_err(|m| err(&m, op_ip))?;
                    let mut fields = heap.instance_fields(id).borrow_mut();
                    if field_idx >= fields.len() {
                        fields.resize(field_idx + 1, Value::Null);
                    }
                    fields[field_idx] = val;
                }
                OP_FREEZE => {
                    heap.freeze(stack[sp - 1]);
                }
                OP_ITER_SNAPSHOT => {
                    // foreach walks a copy: a list's items, or a hash's keys.
                    stack[sp - 1] = match stack[sp - 1] {
                        Value::List(id) => {
                            let items = heap.list(id).borrow().clone();
                            heap.alloc_list(items)
                        }
                        Value::Hash(id) => {
                            let names: Vec<Rc<str>> = heap
                                .hash(id)
                                .borrow()
                                .iter()
                                .map(|(k, _)| k.clone())
                                .collect();
                            let keys: Vec<Value> =
                                names.into_iter().map(|k| heap.alloc_str(k)).collect();
                            heap.alloc_list(keys)
                        }
                        other => {
                            let message = format!(
                                "[E2703] foreach iterable must be a list or hash, got {}",
                                other.type_name(heap, classes)
                            );
                            return Err(err(&message, op_ip));
                        }
                    };
                }
                OP_CHECK_TYPE | OP_CHECK_LOCAL => {
                    let value = if op == OP_CHECK_LOCAL {
                        stack[bp + read_u16_fast(code, &mut ip) as usize]
                    } else {
                        stack[sp - 1]
                    };
                    let mask = code[ip];
                    ip += 1;
                    let class_idx = read_u32_fast(code, &mut ip);
                    let message_idx = read_u32_fast(code, &mut ip) as usize;
                    if !type_matches(value, mask, class_idx, consts, heap, classes) {
                        let Value::Str(template) = consts[message_idx] else {
                            return Err(err("type check message const", op_ip));
                        };
                        let actual = value.type_name(heap, classes);
                        let message = heap.str(template).replacen("{}", &actual, 1);
                        return Err(err(&message, call_site(&prog.lines, frames, op_ip)));
                    }
                }
                OP_CHECK_LEN => {
                    let want = read_u16_fast(code, &mut ip) as usize;
                    let at_least = code[ip] != 0;
                    ip += 1;
                    let value = stack[sp - 1];
                    let Value::List(id) = value else {
                        let message = format!(
                            "[E3206] List destructuring expected a list, got {}",
                            value.type_name(heap, classes)
                        );
                        return Err(err(&message, call_site(&prog.lines, frames, op_ip)));
                    };
                    let got = heap.list(id).borrow().len();
                    if at_least && got < want {
                        let message = format!(
                            "[E3205] List destructuring expected at least {want} element(s), got {got}"
                        );
                        return Err(err(&message, call_site(&prog.lines, frames, op_ip)));
                    }
                    if !at_least && got != want {
                        let message = format!(
                            "[E3205] List destructuring expected {want} element(s), got {got}"
                        );
                        return Err(err(&message, call_site(&prog.lines, frames, op_ip)));
                    }
                }
                OP_GET_KEY => {
                    let key_idx = read_u32_fast(code, &mut ip) as usize;
                    let Value::Str(key_id) = consts[key_idx] else {
                        return Err(err("key const", op_ip));
                    };
                    let obj = stack[sp - 1];
                    let key = heap.str(key_id);
                    let found = match obj {
                        Value::Hash(id) => heap
                            .hash(id)
                            .borrow()
                            .iter()
                            .find(|(k, _)| k.as_ref() == key)
                            .map(|(_, v)| *v),
                        Value::Instance(id) => {
                            let class_id = heap.instance_class_id(id);
                            classes
                                .get(class_id as usize)
                                .and_then(|c| c.field_names.iter().position(|n| n == key))
                                .and_then(|i| heap.instance_fields(id).borrow().get(i).copied())
                        }
                        other => {
                            let message = format!(
                                "[E3207] Hash destructuring expected a hash, got {}",
                                other.type_name(heap, classes)
                            );
                            return Err(err(&message, call_site(&prog.lines, frames, op_ip)));
                        }
                    };
                    let Some(value) = found else {
                        let message = format!("[E2711] Key '{key}' not found in hash");
                        return Err(err(&message, call_site(&prog.lines, frames, op_ip)));
                    };
                    stack[sp - 1] = value;
                }
                OP_ABORT => {
                    sp -= 1;
                    let msg = stack[sp];
                    return Err(err(&msg.display(heap), op_ip));
                }
                other => {
                    return Err(err(&format!("unknown opcode {other:#x}"), op_ip));
                }
            }
        }
    }

    fn say_values(&mut self, args: &[Value], heap: &Heap, prog: &Program) {
        let text = args
            .iter()
            .map(|v| render_value(*v, heap, prog))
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
        args: &[Value],
        heap: &mut Heap,
        prog: &Program,
    ) -> Result<Value, String> {
        let first = args.first().copied().unwrap_or(Value::Null);
        let nth = |i: usize| args.get(i).copied().unwrap_or(Value::Null);
        if matches!(
            b,
            Builtin::Push | Builtin::Empty | Builtin::Reverse | Builtin::Ensure
        ) {
            if let Some(message) = heap.frozen_error(first, &prog.classes) {
                return Err(message);
            }
        }
        match b {
            Builtin::Say => {
                self.say_values(args, heap, prog);
                Ok(Value::Null)
            }
            Builtin::Length => {
                let n = match first {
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
                let name = first.type_name(heap, &prog.classes);
                Ok(heap.alloc_str(name))
            }
            Builtin::AsInt => as_int_value(first, heap),
            Builtin::AsString => {
                let text = render_value(first, heap, prog);
                Ok(heap.alloc_str(text))
            }
            Builtin::AsBool => Ok(Value::Bool(first.is_truthy(heap))),
            Builtin::AsFloat => as_float_value(first, heap),
            Builtin::Push => {
                let Value::List(id) = first else {
                    return Err("push() can only be called on lists".into());
                };
                heap.list(id).borrow_mut().push(nth(1));
                Ok(Value::List(id))
            }
            Builtin::Slice => slice_value(first, nth(1), nth(2), heap),
            Builtin::Clone => clone_value(first, heap),
            Builtin::Fail => {
                let Value::Str(id) = first else {
                    return Err("fail() message must be a string".into());
                };
                Err(format!("[E2825] {}", heap.str(id)))
            }
            Builtin::Keys => {
                let Value::Hash(id) = first else {
                    return Err("keys() can only be called on hashes".into());
                };
                let key_names: Vec<Rc<str>> = heap
                    .hash(id)
                    .borrow()
                    .iter()
                    .map(|(k, _)| k.clone())
                    .collect();
                let keys: Vec<Value> = key_names.into_iter().map(|k| heap.alloc_str(k)).collect();
                Ok(heap.alloc_list(keys))
            }
            Builtin::Values => {
                let Value::Hash(id) = first else {
                    return Err("values() can only be called on hashes".into());
                };
                let vals: Vec<Value> = heap.hash(id).borrow().iter().map(|(_, v)| *v).collect();
                Ok(heap.alloc_list(vals))
            }
            Builtin::Empty => match first {
                Value::List(id) => {
                    heap.list(id).borrow_mut().clear();
                    Ok(Value::List(id))
                }
                _ => Err("empty() can only be called on lists".into()),
            },
            Builtin::Reverse => match first {
                Value::List(id) => {
                    heap.list(id).borrow_mut().reverse();
                    Ok(Value::List(id))
                }
                Value::Str(id) => {
                    let reversed: String = heap.str(id).chars().rev().collect();
                    Ok(heap.alloc_str(reversed))
                }
                _ => Err("reverse() can only be called on strings or lists".into()),
            },
            Builtin::Join => {
                let Value::List(id) = first else {
                    return Err("join() can only be called on lists".into());
                };
                let Value::Str(sep_id) = nth(1) else {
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
                let joined = parts.join(separator);
                Ok(heap.alloc_str(joined))
            }
            Builtin::Contains => {
                let part = nth(1);
                match first {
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
                let Value::Hash(id) = first else {
                    return Err("has() can only be called on hashes".into());
                };
                let Value::Str(sid) = nth(1) else {
                    return Err("has() key must be a string".into());
                };
                let key = heap.str(sid);
                let found = heap
                    .hash(id)
                    .borrow()
                    .iter()
                    .any(|(k, _)| k.as_ref() == key);
                Ok(Value::Bool(found))
            }
            Builtin::Ensure => {
                let default = nth(2);
                let Value::Hash(id) = first else {
                    return Err("ensure() can only be called on hashes".into());
                };
                let key_str = match nth(1) {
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
                let fallback = nth(1);
                Ok(if first.is_truthy(heap) {
                    first
                } else {
                    fallback
                })
            }
        }
    }
}

/// Push a frame for function `idx` whose `argc` arguments are on the stack.
#[inline(always)]
fn enter_function(
    prog: &Program,
    idx: u32,
    argc: usize,
    stack: &mut [Value],
    sp: &mut usize,
    frames: &mut Vec<Frame>,
    heap: &mut Heap,
) -> Result<(), String> {
    let f = prog.metas[idx as usize];
    if frames.len() >= MAX_FRAMES {
        return Err(TOO_DEEP.into());
    }
    let bp = *sp - argc;
    let need = f.local_count as usize;
    if bp + need + STACK_HEADROOM > stack.len() {
        return Err(TOO_DEEP.into());
    }
    if !(f.simple && argc == f.arity as usize) {
        bind_arguments(prog, idx, &f, argc, bp, stack, heap)?;
    }
    *sp = bp + need;
    frames.push(Frame {
        func_index: idx,
        ip: f.code_offset,
        bp: bp as u32,
        return_stack: bp as u32,
    });
    Ok(())
}

/// Arity check, missing defaults (null until the prologue fills them),
/// variadic packing and the supplied-argument count slot.
#[cold]
fn bind_arguments(
    prog: &Program,
    idx: u32,
    f: &FuncMeta,
    argc: usize,
    bp: usize,
    stack: &mut [Value],
    heap: &mut Heap,
) -> Result<(), String> {
    let func = &prog.functions[idx as usize];
    let name = short_function_name(&func.name);
    let arity = f.arity as usize;
    let fixed = if f.variadic { arity - 1 } else { arity };
    // Methods count `this`; Echo reports arity without it.
    let receiver = usize::from(func.param_names.first().is_some_and(|p| p == "this"));
    if !f.variadic && argc > arity {
        let expected = arity - receiver;
        let noun = if expected == 1 {
            "argument"
        } else {
            "arguments"
        };
        return Err(format!(
            "[E2202] Function '{name}' expected at most {expected} {noun}, got {}",
            argc - receiver
        ));
    }
    if argc < f.required as usize {
        let label = match func.param_names.get(argc) {
            Some(p) if p.starts_with('#') => "destructuring parameter".to_string(),
            Some(p) => format!("parameter '{p}'"),
            None => "parameter".to_string(),
        };
        return Err(format!(
            "[E2205] Missing argument for {label} in function '{name}'"
        ));
    }
    if f.variadic {
        let extras = if argc > fixed {
            stack[bp + fixed..bp + argc].to_vec()
        } else {
            Vec::new()
        };
        for slot in stack.iter_mut().take(bp + fixed).skip(bp + argc) {
            *slot = Value::Null;
        }
        stack[bp + fixed] = heap.alloc_list(extras);
    } else {
        for slot in stack.iter_mut().take(bp + arity).skip(bp + argc) {
            *slot = Value::Null;
        }
    }
    if f.has_argc {
        stack[bp + arity] = Value::Int(argc.min(fixed) as i64);
    }
    Ok(())
}

fn type_matches(
    value: Value,
    mask: u8,
    class_idx: u32,
    consts: &[Value],
    heap: &Heap,
    classes: &[ClassInfo],
) -> bool {
    let bit = match value {
        Value::Null => TYPE_NULL,
        Value::Bool(_) => TYPE_BOOL,
        Value::Int(_) | Value::BigInt(_) => TYPE_INT,
        Value::Float(_) => TYPE_FLOAT,
        Value::Str(_) => TYPE_STR,
        Value::List(_) => TYPE_LIST,
        Value::Hash(_) => TYPE_HASH,
        Value::Function(_) | Value::Builtin(_) | Value::HostBuiltin(_) => TYPE_FN,
        Value::Instance(id) => {
            if class_idx == NO_CONST {
                return false;
            }
            let Some(Value::Str(name_id)) = consts.get(class_idx as usize) else {
                return false;
            };
            let class_id = heap.instance_class_id(id);
            return classes
                .get(class_id as usize)
                .is_some_and(|c| c.name == heap.str(*name_id));
        }
    };
    mask & bit != 0
}

fn field_index(heap: &Heap, classes: &[ClassInfo], id: u32, name: &str) -> Result<usize, String> {
    let class_id = heap.instance_class_id(id);
    let class = classes
        .get(class_id as usize)
        .ok_or_else(|| format!("unknown class id {class_id}"))?;
    class
        .field_names
        .iter()
        .position(|n| n == name)
        .ok_or_else(|| format!("unknown field '{name}'"))
}

fn render_value(value: Value, heap: &Heap, prog: &Program) -> String {
    value.display_styled(heap, Some(&prog.classes), Some(&prog.functions))
}

fn index_get(
    obj: Value,
    idx: Value,
    heap: &mut Heap,
    classes: &[ClassInfo],
) -> Result<Value, String> {
    match obj {
        Value::List(id) => {
            let i = list_index(idx, heap, classes, "List")?;
            let found = i.and_then(|i| heap.list(id).borrow().get(i).copied());
            found.ok_or_else(|| format!("[E2715] List index {} out of range", idx.display(heap)))
        }
        Value::Hash(id) => {
            let Value::Str(sid) = idx else {
                return Err(format!(
                    "[E2710] Hash key must be a string, got {}",
                    idx.type_name(heap, classes)
                ));
            };
            let key = heap.str(sid);
            let found = heap
                .hash(id)
                .borrow()
                .iter()
                .find(|(k, _)| k.as_ref() == key)
                .map(|(_, v)| *v);
            found.ok_or_else(|| format!("[E2711] Key '{key}' not found in hash"))
        }
        Value::Str(id) => {
            let i = list_index(idx, heap, classes, "String")?;
            let ch = i.and_then(|i| heap.str(id).chars().nth(i));
            match ch {
                Some(ch) => Ok(heap.alloc_str(ch.to_string())),
                None => Err(format!(
                    "[E2713] String index {} out of range",
                    idx.display(heap)
                )),
            }
        }
        other => Err(format!(
            "[E2716] Cannot index type {}",
            other.type_name(heap, classes)
        )),
    }
}

fn index_set(
    obj: Value,
    idx: Value,
    val: Value,
    heap: &mut Heap,
    classes: &[ClassInfo],
) -> Result<(), String> {
    match obj {
        Value::List(id) => {
            let i = list_index(idx, heap, classes, "List")?;
            let mut xs = heap.list(id).borrow_mut();
            match i {
                Some(i) if i < xs.len() => {
                    xs[i] = val;
                    Ok(())
                }
                _ => {
                    drop(xs);
                    Err(format!(
                        "[E2715] List index {} out of range",
                        idx.display(heap)
                    ))
                }
            }
        }
        Value::Hash(id) => {
            let Value::Str(sid) = idx else {
                return Err(format!(
                    "[E2710] Hash key must be a string, got {}",
                    idx.type_name(heap, classes)
                ));
            };
            let key = Rc::<str>::from(heap.str(sid));
            let mut h = heap.hash(id).borrow_mut();
            if let Some(pair) = h.iter_mut().find(|(k, _)| *k == key) {
                pair.1 = val;
            } else {
                h.push((key, val));
            }
            Ok(())
        }
        other => Err(format!(
            "[E2716] Cannot index type {}",
            other.type_name(heap, classes)
        )),
    }
}

/// Integer index -> Some(position), None when negative or too large.
fn list_index(
    idx: Value,
    heap: &Heap,
    classes: &[ClassInfo],
    kind: &str,
) -> Result<Option<usize>, String> {
    match idx {
        Value::Int(i) if i >= 0 => Ok(Some(i as usize)),
        Value::Int(_) | Value::BigInt(_) => Ok(None),
        other => {
            let code = if kind == "List" { "E2714" } else { "E2712" };
            Err(format!(
                "[{code}] {kind} index must be an integer, got {}",
                other.type_name(heap, classes)
            ))
        }
    }
}

fn as_int_value(v: Value, heap: &mut Heap) -> Result<Value, String> {
    match v {
        Value::Bool(_) => Err("Cannot convert bool to int".into()),
        Value::Int(_) | Value::BigInt(_) => Ok(v),
        Value::Float(f) => {
            if !f.is_finite() {
                return Err(format!("Cannot convert value to int: {}", v.display(heap)));
            }
            if f.abs() < 9.0e18 {
                return Ok(Value::Int(f as i64));
            }
            let big = BigInt::from_f64(f.trunc())
                .ok_or_else(|| format!("Cannot convert value to int: {}", v.display(heap)))?;
            Ok(heap.alloc_int(big))
        }
        Value::Str(id) => {
            let text = heap.str(id).trim();
            let signed = text.starts_with('+') || text.starts_with('-');
            let digits = if signed { &text[1..] } else { text };
            if digits.is_empty() || !digits.chars().all(|c| c.is_ascii_digit()) {
                return Err(format!("Cannot convert value to int: {}", v.display(heap)));
            }
            if let Ok(i) = text.parse::<i64>() {
                return Ok(Value::Int(i));
            }
            let big = text
                .parse::<BigInt>()
                .map_err(|_| format!("Cannot convert value to int: {}", v.display(heap)))?;
            Ok(heap.alloc_int(big))
        }
        _ => Err(format!("Cannot convert value to int: {}", v.display(heap))),
    }
}

fn as_float_value(v: Value, heap: &Heap) -> Result<Value, String> {
    let fail = || format!("Cannot convert value to float: {}", v.display(heap));
    match v {
        Value::Bool(_) => Err("Cannot convert bool to float".into()),
        Value::Int(i) => Ok(Value::Float(i as f64)),
        Value::BigInt(id) => heap
            .bigint(id)
            .to_f64()
            .filter(|f| f.is_finite())
            .map(Value::Float)
            .ok_or_else(fail),
        Value::Float(f) if f.is_finite() => Ok(Value::Float(f)),
        Value::Str(id) => {
            let f: f64 = heap.str(id).trim().parse().map_err(|_| fail())?;
            if f.is_finite() {
                Ok(Value::Float(f))
            } else {
                Err(fail())
            }
        }
        _ => Err(fail()),
    }
}

fn slice_value(v: Value, start: Value, end: Value, heap: &mut Heap) -> Result<Value, String> {
    let begin = slice_bound(start)?;
    let finish = slice_bound(end)?;
    let check = |length: usize| -> Result<(), String> {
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
        Ok(())
    };
    match v {
        Value::List(id) => {
            let segment = {
                let xs = heap.list(id).borrow();
                check(xs.len())?;
                xs[begin..finish].to_vec()
            };
            Ok(heap.alloc_list(segment))
        }
        Value::Str(id) => {
            let chars: Vec<char> = heap.str(id).chars().collect();
            check(chars.len())?;
            Ok(heap.alloc_str(chars[begin..finish].iter().collect::<String>()))
        }
        _ => Err("slice() can only be called on lists or strings".into()),
    }
}

fn slice_bound(v: Value) -> Result<usize, String> {
    match v {
        Value::Int(i) if i >= 0 => Ok(i as usize),
        Value::Int(_) | Value::BigInt(_) => Err("slice() bound out of range".into()),
        _ => Err("slice() start must be an integer".into()),
    }
}

fn clone_value(v: Value, heap: &mut Heap) -> Result<Value, String> {
    clone_rec(v, heap, &mut HashMap::new(), 0)
}

fn clone_rec(
    v: Value,
    heap: &mut Heap,
    memo: &mut HashMap<(u8, u32), Value>,
    depth: u32,
) -> Result<Value, String> {
    if depth > 200 {
        return Err("[E2609] Cannot clone a value nested too deeply".into());
    }
    let key = match v {
        Value::List(id) => Some((1u8, id)),
        Value::Hash(id) => Some((2u8, id)),
        Value::Instance(id) => Some((3u8, id)),
        _ => None,
    };
    if let Some(key) = key {
        if let Some(existing) = memo.get(&key) {
            return Ok(*existing);
        }
    }
    match v {
        Value::Null
        | Value::Bool(_)
        | Value::Int(_)
        | Value::BigInt(_)
        | Value::Float(_)
        | Value::Function(_)
        | Value::Builtin(_)
        | Value::HostBuiltin(_)
        | Value::Str(_) => Ok(v),
        Value::List(id) => {
            let cloned = heap.alloc_list(Vec::new());
            memo.insert((1, id), cloned);
            let items = heap.list(id).borrow().clone();
            let mut out = Vec::with_capacity(items.len());
            for item in items {
                out.push(clone_rec(item, heap, memo, depth + 1)?);
            }
            let Value::List(cid) = cloned else {
                unreachable!("alloc_list")
            };
            *heap.list(cid).borrow_mut() = out;
            Ok(cloned)
        }
        Value::Hash(id) => {
            let cloned = heap.alloc_hash(Vec::new());
            memo.insert((2, id), cloned);
            let pairs = heap.hash(id).borrow().clone();
            let mut out = Vec::with_capacity(pairs.len());
            for (k, val) in pairs {
                out.push((k, clone_rec(val, heap, memo, depth + 1)?));
            }
            let Value::Hash(cid) = cloned else {
                unreachable!("alloc_hash")
            };
            *heap.hash(cid).borrow_mut() = out;
            Ok(cloned)
        }
        Value::Instance(id) => {
            let class_id = heap.instance_class_id(id);
            let cloned = heap.alloc_instance(class_id, Vec::new());
            memo.insert((3, id), cloned);
            let items = heap.instance_fields(id).borrow().clone();
            let mut out = Vec::with_capacity(items.len());
            for item in items {
                out.push(clone_rec(item, heap, memo, depth + 1)?);
            }
            let Value::Instance(cid) = cloned else {
                unreachable!("alloc_instance")
            };
            *heap.instance_fields(cid).borrow_mut() = out;
            Ok(cloned)
        }
    }
}

#[inline(always)]
fn fast_truthy(v: Value, heap: &Heap) -> bool {
    match v {
        Value::Bool(b) => b,
        Value::Int(0) => false,
        Value::Int(_) => true,
        Value::Null => false,
        other => other.is_truthy(heap),
    }
}

/// Checks compiled at line 0 (parameter prologues) report the caller's call site.
fn call_site(lines: &[u32], frames: &[Frame], at: usize) -> usize {
    if line_at(lines, at) == 0 && frames.len() >= 2 {
        (frames[frames.len() - 2].ip as usize).saturating_sub(1)
    } else {
        at
    }
}

fn line_at(lines: &[u32], ip: usize) -> u32 {
    lines.get(ip).copied().unwrap_or(1)
}

fn column_at(columns: &[u32], ip: usize) -> u32 {
    columns.get(ip).copied().unwrap_or(0)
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn error_codes_are_split_from_messages() {
        let e = VmError::new("[E2715] List index 5 out of range", 3, 5);
        assert_eq!(e.code.as_deref(), Some("E2715"));
        assert_eq!(e.message, "List index 5 out of range");
        let plain = VmError::new("boom", 1, 1);
        assert_eq!(plain.code, None);
        assert_eq!(plain.message, "boom");
    }
}
