use num_bigint::BigInt;
use num_traits::{FromPrimitive, Signed, ToPrimitive, Zero};
use std::cell::RefCell;
use std::collections::HashSet;
use std::fmt;
use std::rc::Rc;

/// Immediate / handle value. Heap objects live in `Heap`.
#[derive(Clone, Copy, Debug)]
pub enum Value {
    Null,
    Bool(bool),
    Int(i64),
    /// Integer outside the i64 range (heap id). Echo `int` is arbitrary precision.
    BigInt(u32),
    Float(f64),
    Function(u32),
    Builtin(Builtin),
    /// Prelude/host builtin resolved by name (heap string id).
    HostBuiltin(u32),
    Str(u32),
    List(u32),
    Hash(u32),
    Instance(u32),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Builtin {
    Say,
    Length,
    Type,
    AsInt,
    AsString,
    AsBool,
    AsFloat,
    Push,
    Slice,
    Clone,
    Fail,
    Keys,
    Values,
    Empty,
    Reverse,
    Join,
    Contains,
    Has,
    Ensure,
    Default,
}

pub enum HeapObject {
    Str(Rc<str>),
    BigInt(BigInt),
    List(RefCell<Vec<Value>>),
    Hash(RefCell<Vec<(Rc<str>, Value)>>),
    Instance {
        class_id: u32,
        fields: RefCell<Vec<Value>>,
    },
}

#[derive(Default)]
pub struct Heap {
    objects: Vec<HeapObject>,
    /// Lists, hashes and instances bound with `const`: in-place mutation aborts (E3203).
    frozen: HashSet<u32>,
}

impl Heap {
    pub fn alloc_str(&mut self, s: impl Into<Rc<str>>) -> Value {
        let id = self.objects.len() as u32;
        self.objects.push(HeapObject::Str(s.into()));
        Value::Str(id)
    }

    /// Store an integer, keeping it inline when it fits in i64.
    pub fn alloc_int(&mut self, value: BigInt) -> Value {
        if let Some(small) = value.to_i64() {
            return Value::Int(small);
        }
        let id = self.objects.len() as u32;
        self.objects.push(HeapObject::BigInt(value));
        Value::BigInt(id)
    }

    pub fn alloc_list(&mut self, items: Vec<Value>) -> Value {
        let id = self.objects.len() as u32;
        self.objects.push(HeapObject::List(RefCell::new(items)));
        Value::List(id)
    }

    pub fn alloc_hash(&mut self, pairs: Vec<(Rc<str>, Value)>) -> Value {
        let id = self.objects.len() as u32;
        self.objects.push(HeapObject::Hash(RefCell::new(pairs)));
        Value::Hash(id)
    }

    pub fn alloc_instance(&mut self, class_id: u32, fields: Vec<Value>) -> Value {
        let id = self.objects.len() as u32;
        self.objects.push(HeapObject::Instance {
            class_id,
            fields: RefCell::new(fields),
        });
        Value::Instance(id)
    }

    pub fn str(&self, id: u32) -> &str {
        match &self.objects[id as usize] {
            HeapObject::Str(s) => s,
            _ => panic!("bad str handle"),
        }
    }

    pub fn bigint(&self, id: u32) -> &BigInt {
        match &self.objects[id as usize] {
            HeapObject::BigInt(b) => b,
            _ => panic!("bad bigint handle"),
        }
    }

    pub fn list(&self, id: u32) -> &RefCell<Vec<Value>> {
        match &self.objects[id as usize] {
            HeapObject::List(xs) => xs,
            _ => panic!("bad list handle"),
        }
    }

    pub fn hash(&self, id: u32) -> &RefCell<Vec<(Rc<str>, Value)>> {
        match &self.objects[id as usize] {
            HeapObject::Hash(h) => h,
            _ => panic!("bad hash handle"),
        }
    }

    pub fn instance_class_id(&self, id: u32) -> u32 {
        match &self.objects[id as usize] {
            HeapObject::Instance { class_id, .. } => *class_id,
            _ => panic!("bad instance handle"),
        }
    }

    pub fn instance_fields(&self, id: u32) -> &RefCell<Vec<Value>> {
        match &self.objects[id as usize] {
            HeapObject::Instance { fields, .. } => fields,
            _ => panic!("bad instance handle"),
        }
    }

    /// Mark a list, hash or instance as frozen. Other values are already immutable.
    pub fn freeze(&mut self, value: Value) {
        if let Value::List(id) | Value::Hash(id) | Value::Instance(id) = value {
            self.frozen.insert(id);
        }
    }

    /// The E3203 message when `value` is frozen, so the caller can abort the mutation.
    pub fn frozen_error(
        &self,
        value: Value,
        classes: &[crate::chunk::ClassInfo],
    ) -> Option<String> {
        let (id, kind) = match value {
            Value::List(id) => (id, "list".to_string()),
            Value::Hash(id) => (id, "hash".to_string()),
            Value::Instance(id) => (
                id,
                class_label(self.instance_class_id(id), Some(classes), None),
            ),
            _ => return None,
        };
        self.frozen
            .contains(&id)
            .then(|| format!("[E3203] Cannot mutate frozen {kind}"))
    }

    /// The integer value of `Int` / `BigInt`, or None for other values.
    pub fn int_value(&self, value: Value) -> Option<BigInt> {
        match value {
            Value::Int(i) => Some(BigInt::from(i)),
            Value::BigInt(id) => Some(self.bigint(id).clone()),
            _ => None,
        }
    }
}

fn quote_echo(value: &str) -> String {
    let escaped = value
        .replace('\\', "\\\\")
        .replace('"', "\\\"")
        .replace('\n', "\\n")
        .replace('\t', "\\t")
        .replace('\r', "\\r");
    format!("\"{escaped}\"")
}

fn class_label(
    class_id: u32,
    classes: Option<&[crate::chunk::ClassInfo]>,
    class_names: Option<&[String]>,
) -> String {
    if let Some(class) = classes.and_then(|items| items.get(class_id as usize)) {
        return class.name.clone();
    }
    class_names
        .and_then(|names| names.get(class_id as usize))
        .cloned()
        .unwrap_or_else(|| "Instance".into())
}

/// Function name as Echo shows it: `P::length` and `mod::f` display as `length` / `f`.
pub fn short_function_name(name: &str) -> &str {
    name.rsplit("::").next().unwrap_or(name)
}

/// Python float repr for finite and non-finite values.
fn render_float(x: f64) -> String {
    if x.is_nan() {
        return "nan".into();
    }
    if x.is_infinite() {
        return if x > 0.0 { "inf".into() } else { "-inf".into() };
    }
    if x == 0.0 {
        return if x.is_sign_negative() {
            "-0.0".into()
        } else {
            "0.0".into()
        };
    }
    // Shortest round-trip digits, laid out like Python's repr: exponent form when the
    // decimal exponent is below -4 or at least 16.
    let sci = format!("{x:e}");
    let (mantissa, exponent) = sci.split_once('e').unwrap_or((&sci, "0"));
    let exp10: i32 = exponent.parse().unwrap_or(0);
    let (sign, mantissa) = match mantissa.strip_prefix('-') {
        Some(rest) => ("-", rest),
        None => ("", mantissa),
    };
    let digits: String = mantissa.chars().filter(|c| *c != '.').collect();
    if !(-4..16).contains(&exp10) {
        let mut out = String::from(sign);
        out.push_str(&digits[..1]);
        if digits.len() > 1 {
            out.push('.');
            out.push_str(&digits[1..]);
        }
        out.push_str(&format!(
            "e{}{:02}",
            if exp10 < 0 { '-' } else { '+' },
            exp10.abs()
        ));
        return out;
    }
    if exp10 < 0 {
        return format!("{sign}0.{}{digits}", "0".repeat((-exp10 - 1) as usize));
    }
    let point = exp10 as usize + 1;
    if digits.len() <= point {
        format!("{sign}{digits}{}.0", "0".repeat(point - digits.len()))
    } else {
        format!("{sign}{}.{}", &digits[..point], &digits[point..])
    }
}

impl Value {
    pub fn is_truthy(self, heap: &Heap) -> bool {
        match self {
            Value::Null => false,
            Value::Bool(b) => b,
            Value::Int(0) => false,
            Value::Int(_) => true,
            Value::BigInt(_) => true,
            Value::Float(f) => f != 0.0,
            Value::Str(id) => !heap.str(id).is_empty(),
            Value::List(id) => !heap.list(id).borrow().is_empty(),
            Value::Hash(id) => !heap.hash(id).borrow().is_empty(),
            Value::Function(_) | Value::Builtin(_) | Value::HostBuiltin(_) => true,
            Value::Instance(_) => true,
        }
    }

    pub fn as_index(self) -> Result<usize, String> {
        match self {
            Value::Int(i) if i >= 0 => Ok(i as usize),
            Value::Int(_) | Value::BigInt(_) => Err("list index out of range".into()),
            _ => Err("list index must be int".into()),
        }
    }

    /// Echo type name, matching the tree-walker's `type()`.
    pub fn type_name(self, heap: &Heap, classes: &[crate::chunk::ClassInfo]) -> String {
        match self {
            Value::Null => "dynamic".into(),
            Value::Bool(_) => "bool".into(),
            Value::Int(_) | Value::BigInt(_) => "int".into(),
            Value::Float(_) => "float".into(),
            Value::Str(_) => "str".into(),
            Value::List(_) => "list".into(),
            Value::Hash(_) => "hash".into(),
            Value::Function(_) | Value::Builtin(_) | Value::HostBuiltin(_) => "fn".into(),
            Value::Instance(id) => class_label(heap.instance_class_id(id), Some(classes), None),
        }
    }

    pub fn display(self, heap: &Heap) -> String {
        self.display_with_classes(heap, None)
    }

    pub fn display_with_classes(self, heap: &Heap, class_names: Option<&[String]>) -> String {
        self.render(heap, false, &mut Vec::new(), None, class_names, None)
    }

    pub fn display_styled(
        self,
        heap: &Heap,
        classes: Option<&[crate::chunk::ClassInfo]>,
        functions: Option<&[crate::chunk::Function]>,
    ) -> String {
        self.render(heap, false, &mut Vec::new(), classes, None, functions)
    }

    fn render(
        self,
        heap: &Heap,
        nested: bool,
        seen: &mut Vec<(u8, u32)>,
        classes: Option<&[crate::chunk::ClassInfo]>,
        class_names: Option<&[String]>,
        functions: Option<&[crate::chunk::Function]>,
    ) -> String {
        match self {
            Value::Null => "null".into(),
            Value::Bool(b) => if b { "true" } else { "false" }.into(),
            Value::Int(i) => i.to_string(),
            Value::BigInt(id) => heap.bigint(id).to_string(),
            Value::Float(x) => render_float(x),
            Value::Str(id) => {
                let text = heap.str(id);
                if nested {
                    quote_echo(text)
                } else {
                    text.to_string()
                }
            }
            Value::List(id) => {
                if seen.contains(&(1, id)) {
                    return "[...]".into();
                }
                seen.push((1, id));
                let xs = heap.list(id).borrow();
                let parts: Vec<_> = xs
                    .iter()
                    .map(|v| v.render(heap, true, seen, classes, class_names, functions))
                    .collect();
                seen.pop();
                format!("[{}]", parts.join(", "))
            }
            Value::Hash(id) => {
                if seen.contains(&(2, id)) {
                    return "{...}".into();
                }
                seen.push((2, id));
                let h = heap.hash(id).borrow();
                let parts: Vec<_> = h
                    .iter()
                    .map(|(k, v)| {
                        format!(
                            "{}: {}",
                            quote_echo(k),
                            v.render(heap, true, seen, classes, class_names, functions)
                        )
                    })
                    .collect();
                seen.pop();
                format!("{{{}}}", parts.join(", "))
            }
            Value::Function(idx) => {
                let name = functions
                    .and_then(|items| items.get(idx as usize))
                    .map(|f| short_function_name(&f.name))
                    .unwrap_or("");
                if name.is_empty() {
                    format!("<fn#{idx}>")
                } else if name == "<lambda>" {
                    "<fn>".into()
                } else {
                    format!("<fn {name}>")
                }
            }
            Value::Builtin(b) => format!("<fn {}>", crate::chunk::builtin_name(b)),
            Value::HostBuiltin(id) => format!("<fn {}>", heap.str(id)),
            Value::Instance(id) => {
                let class_id = heap.instance_class_id(id);
                if seen.contains(&(3, id)) {
                    let name = class_label(class_id, classes, class_names);
                    return format!("{name} {{...}}");
                }
                seen.push((3, id));
                let fields = heap.instance_fields(id);
                let name = class_label(class_id, classes, class_names);
                let borrowed = fields.borrow();
                let field_names = classes
                    .and_then(|items| items.get(class_id as usize))
                    .map(|c| c.field_names.clone())
                    .unwrap_or_default();
                let parts: Vec<_> = borrowed
                    .iter()
                    .enumerate()
                    .map(|(i, v)| {
                        let rendered = v.render(heap, true, seen, classes, class_names, functions);
                        if let Some(field) = field_names.get(i) {
                            format!("{field}: {rendered}")
                        } else {
                            rendered
                        }
                    })
                    .collect();
                seen.pop();
                format!("{name} {{{}}}", parts.join(", "))
            }
        }
    }
}

impl fmt::Display for Value {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        // Without heap context; debug-ish.
        match self {
            Value::Null => write!(f, "null"),
            Value::Bool(b) => write!(f, "{b}"),
            Value::Int(i) => write!(f, "{i}"),
            Value::BigInt(id) => write!(f, "<int#{id}>"),
            Value::Float(x) => write!(f, "{x}"),
            Value::Str(id) => write!(f, "<str#{id}>"),
            Value::List(id) => write!(f, "<list#{id}>"),
            Value::Hash(id) => write!(f, "<hash#{id}>"),
            Value::Function(idx) => write!(f, "<fn#{idx}>"),
            Value::Builtin(b) => write!(f, "<builtin {b:?}>"),
            Value::HostBuiltin(id) => write!(f, "<host#{id}>"),
            Value::Instance(id) => write!(f, "<instance#{id}>"),
        }
    }
}

/// Integer -> float for mixed arithmetic. Python raises OverflowError here.
fn int_to_f64(value: Value, heap: &Heap) -> Result<f64, String> {
    match value {
        Value::Int(i) => Ok(i as f64),
        Value::BigInt(id) => heap
            .bigint(id)
            .to_f64()
            .filter(|f| f.is_finite())
            .ok_or_else(|| {
                "[E2108] Numeric operator cannot convert an integer that is too large for float"
                    .to_string()
            }),
        Value::Float(f) => Ok(f),
        _ => Err("not a number".into()),
    }
}

fn is_int(value: Value) -> bool {
    matches!(value, Value::Int(_) | Value::BigInt(_))
}

fn is_number(value: Value) -> bool {
    matches!(value, Value::Int(_) | Value::BigInt(_) | Value::Float(_))
}

fn big_pair(a: Value, b: Value, heap: &Heap) -> Option<(BigInt, BigInt)> {
    Some((heap.int_value(a)?, heap.int_value(b)?))
}

#[inline(always)]
pub fn add(a: Value, b: Value, heap: &mut Heap) -> Result<Value, String> {
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => Ok(match x.checked_add(y) {
            Some(v) => Value::Int(v),
            None => heap.alloc_int(BigInt::from(x) + y),
        }),
        (Value::Float(x), Value::Float(y)) => Ok(Value::Float(x + y)),
        (Value::Str(x), Value::Str(y)) => {
            let s = format!("{}{}", heap.str(x), heap.str(y));
            Ok(heap.alloc_str(s))
        }
        (Value::List(x), Value::List(y)) => {
            let mut items = heap.list(x).borrow().clone();
            items.extend(heap.list(y).borrow().iter().copied());
            Ok(heap.alloc_list(items))
        }
        _ if is_int(a) && is_int(b) => {
            let (x, y) = big_pair(a, b, heap).unwrap();
            Ok(heap.alloc_int(x + y))
        }
        _ if is_number(a) && is_number(b) => {
            Ok(Value::Float(int_to_f64(a, heap)? + int_to_f64(b, heap)?))
        }
        _ => Err(format!("cannot add {a} and {b}")),
    }
}

#[inline(always)]
pub fn sub(a: Value, b: Value, heap: &mut Heap) -> Result<Value, String> {
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => Ok(match x.checked_sub(y) {
            Some(v) => Value::Int(v),
            None => heap.alloc_int(BigInt::from(x) - y),
        }),
        (Value::Float(x), Value::Float(y)) => Ok(Value::Float(x - y)),
        _ if is_int(a) && is_int(b) => {
            let (x, y) = big_pair(a, b, heap).unwrap();
            Ok(heap.alloc_int(x - y))
        }
        _ if is_number(a) && is_number(b) => {
            Ok(Value::Float(int_to_f64(a, heap)? - int_to_f64(b, heap)?))
        }
        _ => Err(format!("cannot subtract {a} and {b}")),
    }
}

#[inline(always)]
pub fn mul(a: Value, b: Value, heap: &mut Heap) -> Result<Value, String> {
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => Ok(match x.checked_mul(y) {
            Some(v) => Value::Int(v),
            None => heap.alloc_int(BigInt::from(x) * y),
        }),
        (Value::Float(x), Value::Float(y)) => Ok(Value::Float(x * y)),
        _ if is_int(a) && is_int(b) => {
            let (x, y) = big_pair(a, b, heap).unwrap();
            Ok(heap.alloc_int(x * y))
        }
        _ if is_number(a) && is_number(b) => {
            Ok(Value::Float(int_to_f64(a, heap)? * int_to_f64(b, heap)?))
        }
        _ => Err(format!("cannot multiply {a} and {b}")),
    }
}

/// `/`: ints truncate toward zero; any float operand gives a float.
#[inline(always)]
pub fn div_trunc(a: Value, b: Value, heap: &mut Heap) -> Result<Value, String> {
    if is_int(a) && is_int(b) {
        if let (Value::Int(x), Value::Int(y)) = (a, b) {
            if y == 0 {
                return Err("[E2102] integer division by zero".into());
            }
            if let Some(v) = x.checked_div(y) {
                return Ok(Value::Int(v));
            }
        }
        let (x, y) = big_pair(a, b, heap).unwrap();
        if y.is_zero() {
            return Err("[E2102] integer division by zero".into());
        }
        return Ok(heap.alloc_int(x / y));
    }
    if is_number(a) && is_number(b) {
        let divisor = int_to_f64(b, heap)?;
        if divisor == 0.0 {
            return Err("[E2102] division by zero".into());
        }
        return Ok(Value::Float(int_to_f64(a, heap)? / divisor));
    }
    Err(format!("cannot divide {a} and {b}"))
}

/// `%`: ints use the truncated remainder (sign of the dividend), floats use
/// Python's floored modulo (sign of the divisor), like the tree-walker.
#[inline(always)]
pub fn modulo(a: Value, b: Value, heap: &mut Heap) -> Result<Value, String> {
    if is_int(a) && is_int(b) {
        if let (Value::Int(x), Value::Int(y)) = (a, b) {
            if y == 0 {
                return Err("[E2103] integer modulo by zero".into());
            }
            return Ok(Value::Int(x.checked_rem(y).unwrap_or(0)));
        }
        let (x, y) = big_pair(a, b, heap).unwrap();
        if y.is_zero() {
            return Err("[E2103] integer modulo by zero".into());
        }
        return Ok(heap.alloc_int(x % y));
    }
    if is_number(a) && is_number(b) {
        let x = int_to_f64(a, heap)?;
        let y = int_to_f64(b, heap)?;
        if y == 0.0 {
            return Err("[E2103] modulo by zero".into());
        }
        // Truncating remainder (C `fmod`): the result takes the dividend's sign, like int `%`.
        return Ok(Value::Float(x % y));
    }
    Err(format!("cannot modulo {a} and {b}"))
}

#[inline(always)]
pub fn neg(a: Value, heap: &mut Heap) -> Result<Value, String> {
    match a {
        Value::Int(x) => Ok(match x.checked_neg() {
            Some(v) => Value::Int(v),
            None => heap.alloc_int(-BigInt::from(x)),
        }),
        Value::BigInt(id) => {
            let negated = -heap.bigint(id).clone();
            Ok(heap.alloc_int(negated))
        }
        Value::Float(x) => Ok(Value::Float(-x)),
        _ => Err(format!("cannot negate {a}")),
    }
}

pub fn equals(a: Value, b: Value, heap: &Heap) -> Result<bool, String> {
    equals_rec(a, b, heap, &mut Vec::new(), 0)
}

fn equals_rec(
    a: Value,
    b: Value,
    heap: &Heap,
    seen: &mut Vec<(u8, u32, u8, u32)>,
    depth: u32,
) -> Result<bool, String> {
    if depth > 200 {
        return Err("Cannot compare values nested too deeply".into());
    }
    match (a, b) {
        (Value::List(x), Value::List(y)) if x == y => return Ok(true),
        (Value::Hash(x), Value::Hash(y)) if x == y => return Ok(true),
        (Value::Instance(x), Value::Instance(y)) if x == y => return Ok(true),
        (Value::Str(x), Value::Str(y)) if x == y => return Ok(true),
        _ => {}
    }
    match (a, b) {
        (Value::Null, Value::Null) => Ok(true),
        (Value::Bool(x), Value::Bool(y)) => Ok(x == y),
        (Value::Int(x), Value::Int(y)) => Ok(x == y),
        (Value::Float(x), Value::Float(y)) => Ok(x == y || (x.is_nan() && y.is_nan())),
        _ if is_int(a) && is_int(b) => {
            let (x, y) = big_pair(a, b, heap).unwrap();
            Ok(x == y)
        }
        _ if is_number(a) && is_number(b) => Ok(cmp_numbers(a, b, heap) == OrderingLike::Equal),
        (Value::Str(x), Value::Str(y)) => Ok(heap.str(x) == heap.str(y)),
        (Value::Function(x), Value::Function(y)) => Ok(x == y),
        (Value::Builtin(x), Value::Builtin(y)) => Ok(x == y),
        (Value::HostBuiltin(x), Value::HostBuiltin(y)) => Ok(heap.str(x) == heap.str(y)),
        (Value::List(x), Value::List(y)) => {
            let pair = (1u8, x, 1u8, y);
            if seen.contains(&pair) {
                return Ok(true);
            }
            let (left, right) = {
                let xs = heap.list(x).borrow();
                let ys = heap.list(y).borrow();
                if xs.len() != ys.len() {
                    return Ok(false);
                }
                (xs.clone(), ys.clone())
            };
            seen.push(pair);
            for (left_item, right_item) in left.iter().zip(right.iter()) {
                if !equals_rec(*left_item, *right_item, heap, seen, depth + 1)? {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        (Value::Hash(x), Value::Hash(y)) => {
            let pair = (2u8, x, 2u8, y);
            if seen.contains(&pair) {
                return Ok(true);
            }
            let (left, right) = {
                let xs = heap.hash(x).borrow();
                let ys = heap.hash(y).borrow();
                if xs.len() != ys.len() {
                    return Ok(false);
                }
                (xs.clone(), ys.clone())
            };
            seen.push(pair);
            for (key, left_val) in &left {
                let Some((_, right_val)) = right.iter().find(|(k, _)| k.as_ref() == key.as_ref())
                else {
                    return Ok(false);
                };
                if !equals_rec(*left_val, *right_val, heap, seen, depth + 1)? {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        (Value::Instance(x), Value::Instance(y)) => {
            if heap.instance_class_id(x) != heap.instance_class_id(y) {
                return Ok(false);
            }
            let pair = (3u8, x, 3u8, y);
            if seen.contains(&pair) {
                return Ok(true);
            }
            let (left, right) = {
                let xs = heap.instance_fields(x).borrow();
                let ys = heap.instance_fields(y).borrow();
                if xs.len() != ys.len() {
                    return Ok(false);
                }
                (xs.clone(), ys.clone())
            };
            seen.push(pair);
            for (left_item, right_item) in left.iter().zip(right.iter()) {
                if !equals_rec(*left_item, *right_item, heap, seen, depth + 1)? {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        _ => Ok(false),
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum OrderingLike {
    Less,
    Equal,
    Greater,
    Unordered,
}

impl OrderingLike {
    fn reverse(self) -> Self {
        match self {
            OrderingLike::Less => OrderingLike::Greater,
            OrderingLike::Greater => OrderingLike::Less,
            other => other,
        }
    }
}

fn cmp_numbers(a: Value, b: Value, heap: &Heap) -> OrderingLike {
    if let Some((x, y)) = big_pair(a, b, heap) {
        return match x.cmp(&y) {
            std::cmp::Ordering::Less => OrderingLike::Less,
            std::cmp::Ordering::Equal => OrderingLike::Equal,
            std::cmp::Ordering::Greater => OrderingLike::Greater,
        };
    }
    match (a, b) {
        (Value::Float(f), other) if is_int(other) => {
            cmp_int_float(&heap.int_value(other).expect("int"), f).reverse()
        }
        (other, Value::Float(f)) if is_int(other) => {
            cmp_int_float(&heap.int_value(other).expect("int"), f)
        }
        _ => {
            let as_f64 = |v: Value| match v {
                Value::Int(i) => i as f64,
                Value::BigInt(id) => {
                    let big = heap.bigint(id);
                    big.to_f64().unwrap_or(if big.is_negative() {
                        f64::NEG_INFINITY
                    } else {
                        f64::INFINITY
                    })
                }
                Value::Float(f) => f,
                _ => f64::NAN,
            };
            cmp_f64(as_f64(a), as_f64(b))
        }
    }
}

/// Exact int-vs-float compare. Casting the int to `f64` collapses values
/// above 2^53, so `9007199254740993 == 9007199254740992.0` would be true.
fn cmp_int_float(i: &BigInt, f: f64) -> OrderingLike {
    if f.is_nan() {
        return OrderingLike::Unordered;
    }
    if f == f64::INFINITY {
        return OrderingLike::Less;
    }
    if f == f64::NEG_INFINITY {
        return OrderingLike::Greater;
    }
    let truncated = match BigInt::from_f64(f.trunc()) {
        Some(n) => n,
        None => {
            return if f > 0.0 {
                OrderingLike::Less
            } else {
                OrderingLike::Greater
            };
        }
    };
    match i.cmp(&truncated) {
        std::cmp::Ordering::Less => OrderingLike::Less,
        std::cmp::Ordering::Greater => OrderingLike::Greater,
        std::cmp::Ordering::Equal => {
            if f.fract() == 0.0 {
                OrderingLike::Equal
            } else if f > 0.0 {
                OrderingLike::Less
            } else {
                OrderingLike::Greater
            }
        }
    }
}

pub fn compare(a: Value, b: Value, heap: &Heap) -> Result<OrderingLike, String> {
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => Ok(if x < y {
            OrderingLike::Less
        } else if x > y {
            OrderingLike::Greater
        } else {
            OrderingLike::Equal
        }),
        (Value::Float(x), Value::Float(y)) => Ok(cmp_f64(x, y)),
        _ if is_number(a) && is_number(b) => Ok(cmp_numbers(a, b, heap)),
        (Value::Str(x), Value::Str(y)) => Ok(if heap.str(x) < heap.str(y) {
            OrderingLike::Less
        } else if heap.str(x) > heap.str(y) {
            OrderingLike::Greater
        } else {
            OrderingLike::Equal
        }),
        (Value::Bool(x), Value::Bool(y)) => Ok(match x.cmp(&y) {
            std::cmp::Ordering::Less => OrderingLike::Less,
            std::cmp::Ordering::Equal => OrderingLike::Equal,
            std::cmp::Ordering::Greater => OrderingLike::Greater,
        }),
        _ => Err(format!("cannot compare {a} and {b}")),
    }
}

fn cmp_f64(a: f64, b: f64) -> OrderingLike {
    if a < b {
        OrderingLike::Less
    } else if a > b {
        OrderingLike::Greater
    } else if a == b {
        OrderingLike::Equal
    } else {
        OrderingLike::Unordered
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lists_and_hashes_compare_structurally() {
        let mut heap = Heap::default();
        let left = heap.alloc_list(vec![Value::Int(1), Value::Int(2)]);
        let right = heap.alloc_list(vec![Value::Int(1), Value::Int(2)]);
        let other = heap.alloc_list(vec![Value::Int(1)]);
        assert_eq!(equals(left, right, &heap), Ok(true));
        assert_eq!(equals(left, left, &heap), Ok(true));
        assert_eq!(equals(left, other, &heap), Ok(false));

        let key = heap.alloc_str("a");
        let Value::Str(key_id) = key else {
            panic!("str")
        };
        let h1 = heap.alloc_hash(vec![(Rc::<str>::from(heap.str(key_id)), Value::Int(1))]);
        let h2 = heap.alloc_hash(vec![(Rc::<str>::from("a"), Value::Int(1))]);
        let h3 = heap.alloc_hash(vec![(Rc::<str>::from("a"), Value::Int(2))]);
        assert_eq!(equals(h1, h2, &heap), Ok(true));
        assert_eq!(equals(h1, h3, &heap), Ok(false));
    }

    #[test]
    fn nested_true_is_not_equal_to_nested_one() {
        let mut heap = Heap::default();
        let left = heap.alloc_list(vec![Value::Bool(true)]);
        let right = heap.alloc_list(vec![Value::Int(1)]);
        assert_eq!(equals(left, right, &heap), Ok(false));
    }

    #[test]
    fn cyclic_lists_compare_without_stack_overflow() {
        let mut heap = Heap::default();
        let left = heap.alloc_list(vec![]);
        let right = heap.alloc_list(vec![]);
        let Value::List(left_id) = left else {
            panic!("list")
        };
        let Value::List(right_id) = right else {
            panic!("list")
        };
        heap.list(left_id).borrow_mut().push(left);
        heap.list(right_id).borrow_mut().push(right);
        assert_eq!(equals(left, left, &heap), Ok(true));
        assert_eq!(equals(left, right, &heap), Ok(true));

        let mixed = heap.alloc_list(vec![Value::Bool(true)]);
        let other = heap.alloc_list(vec![Value::Int(1)]);
        let Value::List(mixed_id) = mixed else {
            panic!("list")
        };
        let Value::List(other_id) = other else {
            panic!("list")
        };
        heap.list(mixed_id).borrow_mut().push(mixed);
        heap.list(other_id).borrow_mut().push(other);
        assert_eq!(equals(mixed, other, &heap), Ok(false));
    }

    #[test]
    fn instances_compare_fieldwise_within_class() {
        let mut heap = Heap::default();
        let a = heap.alloc_instance(0, vec![Value::Int(3), Value::Int(4)]);
        let b = heap.alloc_instance(0, vec![Value::Int(3), Value::Int(4)]);
        let c = heap.alloc_instance(0, vec![Value::Int(3), Value::Int(5)]);
        let d = heap.alloc_instance(1, vec![Value::Int(3), Value::Int(4)]);
        assert_eq!(equals(a, b, &heap), Ok(true));
        assert_eq!(equals(a, c, &heap), Ok(false));
        assert_eq!(equals(a, d, &heap), Ok(false));
    }

    #[test]
    fn int_overflow_promotes_to_bigint() {
        let mut heap = Heap::default();
        let big = add(Value::Int(i64::MAX), Value::Int(1), &mut heap).unwrap();
        assert!(matches!(big, Value::BigInt(_)));
        assert_eq!(big.display(&heap), "9223372036854775808");
        let back = sub(big, Value::Int(1), &mut heap).unwrap();
        assert!(matches!(back, Value::Int(i64::MAX)));
        let product = mul(Value::Int(i64::MAX), Value::Int(3), &mut heap).unwrap();
        assert_eq!(product.display(&heap), "27670116110564327421");
        let min = neg(Value::Int(i64::MIN), &mut heap).unwrap();
        assert_eq!(min.display(&heap), "9223372036854775808");
        let quotient = div_trunc(Value::Int(i64::MIN), Value::Int(-1), &mut heap).unwrap();
        assert_eq!(quotient.display(&heap), "9223372036854775808");
    }

    #[test]
    fn float_division_and_modulo_by_zero_abort() {
        let mut heap = Heap::default();
        let err = div_trunc(Value::Float(1.5), Value::Float(0.0), &mut heap).unwrap_err();
        assert_eq!(err, "[E2102] division by zero");
        let err = div_trunc(Value::Float(1.5), Value::Int(0), &mut heap).unwrap_err();
        assert_eq!(err, "[E2102] division by zero");
        let err = modulo(Value::Float(1.5), Value::Float(0.0), &mut heap).unwrap_err();
        assert_eq!(err, "[E2103] modulo by zero");
    }

    #[test]
    fn float_modulo_truncates_like_int_modulo() {
        let mut heap = Heap::default();
        let r = modulo(Value::Float(-7.0), Value::Float(3.0), &mut heap).unwrap();
        assert!(matches!(r, Value::Float(x) if x == -1.0));
        let r = modulo(Value::Float(7.0), Value::Float(-2.0), &mut heap).unwrap();
        assert!(matches!(r, Value::Float(x) if x == 1.0));
        let r = modulo(Value::Int(-7), Value::Int(3), &mut heap).unwrap();
        assert!(matches!(r, Value::Int(-1)));
    }

    #[test]
    fn mixed_int_float_compare_is_exact() {
        let heap = Heap::default();
        let big = Value::Int(9007199254740993);
        let f = Value::Float(9007199254740992.0);
        assert_eq!(equals(big, f, &heap), Ok(false));
        assert_eq!(compare(big, f, &heap).unwrap(), OrderingLike::Greater);
        assert_eq!(compare(f, big, &heap).unwrap(), OrderingLike::Less);
        assert_eq!(equals(Value::Int(3), Value::Float(3.0), &heap), Ok(true));
        assert_eq!(
            compare(Value::Int(1), Value::Float(1.5), &heap).unwrap(),
            OrderingLike::Less
        );
        assert_eq!(
            compare(Value::Int(-1), Value::Float(-1.5), &heap).unwrap(),
            OrderingLike::Greater
        );
    }

    #[test]
    fn nan_is_unordered_but_equals_nan() {
        let mut heap = Heap::default();
        let nan = modulo(Value::Float(f64::INFINITY), Value::Float(1.0), &mut heap).unwrap();
        let Value::Float(n) = nan else {
            panic!("nan");
        };
        assert!(n.is_nan());
        assert_eq!(equals(nan, nan, &heap), Ok(true));
        assert_eq!(
            compare(nan, Value::Float(0.0), &heap).unwrap(),
            OrderingLike::Unordered
        );
        assert_eq!(
            compare(Value::Float(0.0), nan, &heap).unwrap(),
            OrderingLike::Unordered
        );
        assert_eq!(
            compare(Value::Float(1.0), Value::Float(2.0), &heap).unwrap(),
            OrderingLike::Less
        );
    }

    #[test]
    fn floats_render_like_python_repr() {
        let cases: [(f64, &str); 14] = [
            (1.5e20, "1.5e+20"),
            (1e-7, "1e-07"),
            (1e17, "1e+17"),
            (1e21, "1e+21"),
            (1e16, "1e+16"),
            (1e15, "1000000000000000.0"),
            (0.0001, "0.0001"),
            (0.00001, "1e-05"),
            (2.0, "2.0"),
            (-2.5, "-2.5"),
            (0.30000000000000004, "0.30000000000000004"),
            (-1.5e-10, "-1.5e-10"),
            (123456789.125, "123456789.125"),
            (-0.0, "-0.0"),
        ];
        for (value, expected) in cases {
            assert_eq!(render_float(value), expected, "{value:e}");
        }
    }
}
