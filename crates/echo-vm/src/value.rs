use std::cell::RefCell;
use std::fmt;
use std::rc::Rc;

/// Immediate / handle value. Heap objects live in `Heap`.
#[derive(Clone, Copy, Debug)]
pub enum Value {
    Null,
    Bool(bool),
    Int(i64),
    Float(f64),
    Function(u32),
    Builtin(Builtin),
    Str(u32),
    List(u32),
    Hash(u32),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Builtin {
    Say,
}

pub enum HeapObject {
    Str(Rc<str>),
    List(RefCell<Vec<Value>>),
    Hash(RefCell<Vec<(Rc<str>, Value)>>),
}

#[derive(Default)]
pub struct Heap {
    objects: Vec<HeapObject>,
}

impl Heap {
    pub fn alloc_str(&mut self, s: impl Into<Rc<str>>) -> Value {
        let id = self.objects.len() as u32;
        self.objects.push(HeapObject::Str(s.into()));
        Value::Str(id)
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

    pub fn str(&self, id: u32) -> &str {
        match &self.objects[id as usize] {
            HeapObject::Str(s) => s,
            _ => panic!("bad str handle"),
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
}

impl Value {
    pub fn is_truthy(self, heap: &Heap) -> bool {
        match self {
            Value::Null => false,
            Value::Bool(b) => b,
            Value::Int(0) => false,
            Value::Int(_) => true,
            Value::Float(f) => f != 0.0,
            Value::Str(id) => !heap.str(id).is_empty(),
            Value::List(id) => !heap.list(id).borrow().is_empty(),
            Value::Hash(id) => !heap.hash(id).borrow().is_empty(),
            Value::Function(_) | Value::Builtin(_) => true,
        }
    }

    pub fn as_index(self) -> Result<usize, String> {
        match self {
            Value::Int(i) if i >= 0 => Ok(i as usize),
            Value::Int(_) => Err("list index out of range".into()),
            _ => Err("list index must be int".into()),
        }
    }

    pub fn display(self, heap: &Heap) -> String {
        match self {
            Value::Null => "null".into(),
            Value::Bool(b) => if b { "true" } else { "false" }.into(),
            Value::Int(i) => i.to_string(),
            Value::Float(x) => {
                if x.fract() == 0.0 && x.is_finite() {
                    format!("{x:.1}")
                } else {
                    x.to_string()
                }
            }
            Value::Str(id) => heap.str(id).to_string(),
            Value::List(id) => {
                let xs = heap.list(id).borrow();
                let parts: Vec<_> = xs.iter().map(|v| v.display(heap)).collect();
                format!("[{}]", parts.join(", "))
            }
            Value::Hash(id) => {
                let h = heap.hash(id).borrow();
                let parts: Vec<_> = h
                    .iter()
                    .map(|(k, v)| format!("{k}: {}", v.display(heap)))
                    .collect();
                format!("{{{}}}", parts.join(", "))
            }
            Value::Function(idx) => format!("<fn#{idx}>"),
            Value::Builtin(b) => format!("<builtin {b:?}>"),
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
            Value::Float(x) => write!(f, "{x}"),
            Value::Str(id) => write!(f, "<str#{id}>"),
            Value::List(id) => write!(f, "<list#{id}>"),
            Value::Hash(id) => write!(f, "<hash#{id}>"),
            Value::Function(idx) => write!(f, "<fn#{idx}>"),
            Value::Builtin(b) => write!(f, "<builtin {b:?}>"),
        }
    }
}

#[inline(always)]
pub fn add(a: Value, b: Value, heap: &mut Heap) -> Result<Value, String> {
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => Ok(match x.checked_add(y) {
            Some(v) => Value::Int(v),
            None => Value::Float(x as f64 + y as f64),
        }),
        (Value::Float(x), Value::Float(y)) => Ok(Value::Float(x + y)),
        (Value::Int(x), Value::Float(y)) => Ok(Value::Float(x as f64 + y)),
        (Value::Float(x), Value::Int(y)) => Ok(Value::Float(x + y as f64)),
        (Value::Str(x), Value::Str(y)) => {
            let s = format!("{}{}", heap.str(x), heap.str(y));
            Ok(heap.alloc_str(s))
        }
        _ => Err(format!("cannot add {a} and {b}")),
    }
}

#[inline(always)]
pub fn sub(a: Value, b: Value) -> Result<Value, String> {
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => Ok(match x.checked_sub(y) {
            Some(v) => Value::Int(v),
            None => Value::Float(x as f64 - y as f64),
        }),
        (Value::Float(x), Value::Float(y)) => Ok(Value::Float(x - y)),
        (Value::Int(x), Value::Float(y)) => Ok(Value::Float(x as f64 - y)),
        (Value::Float(x), Value::Int(y)) => Ok(Value::Float(x - y as f64)),
        _ => Err(format!("cannot subtract {a} and {b}")),
    }
}

#[inline(always)]
pub fn mul(a: Value, b: Value) -> Result<Value, String> {
    match (a, b) {
        (Value::Int(x), Value::Int(y)) => Ok(match x.checked_mul(y) {
            Some(v) => Value::Int(v),
            None => Value::Float(x as f64 * y as f64),
        }),
        (Value::Float(x), Value::Float(y)) => Ok(Value::Float(x * y)),
        (Value::Int(x), Value::Float(y)) => Ok(Value::Float(x as f64 * y)),
        (Value::Float(x), Value::Int(y)) => Ok(Value::Float(x * y as f64)),
        _ => Err(format!("cannot multiply {a} and {b}")),
    }
}

#[inline(always)]
pub fn div_trunc(a: Value, b: Value) -> Result<Value, String> {
    match (a, b) {
        (Value::Int(_), Value::Int(0)) => Err("division by zero".into()),
        (Value::Int(x), Value::Int(y)) => Ok(Value::Int(x / y)),
        (Value::Float(x), Value::Float(y)) => Ok(Value::Float(x / y)),
        (Value::Int(x), Value::Float(y)) => Ok(Value::Float(x as f64 / y)),
        (Value::Float(x), Value::Int(y)) => Ok(Value::Float(x / y as f64)),
        _ => Err(format!("cannot divide {a} and {b}")),
    }
}

#[inline(always)]
pub fn modulo(a: Value, b: Value) -> Result<Value, String> {
    match (a, b) {
        (Value::Int(_), Value::Int(0)) => Err("modulo by zero".into()),
        (Value::Int(x), Value::Int(y)) => Ok(Value::Int(x % y)),
        _ => Err(format!("cannot modulo {a} and {b}")),
    }
}

#[inline(always)]
pub fn neg(a: Value) -> Result<Value, String> {
    match a {
        Value::Int(x) => Ok(Value::Int(-x)),
        Value::Float(x) => Ok(Value::Float(-x)),
        _ => Err(format!("cannot negate {a}")),
    }
}

#[inline(always)]
pub fn equals(a: Value, b: Value, heap: &Heap) -> bool {
    match (a, b) {
        (Value::Null, Value::Null) => true,
        (Value::Bool(x), Value::Bool(y)) => x == y,
        (Value::Int(x), Value::Int(y)) => x == y,
        (Value::Float(x), Value::Float(y)) => x == y,
        (Value::Int(x), Value::Float(y)) => x as f64 == y,
        (Value::Float(x), Value::Int(y)) => x == y as f64,
        (Value::Str(x), Value::Str(y)) => heap.str(x) == heap.str(y),
        (Value::Function(x), Value::Function(y)) => x == y,
        (Value::Builtin(x), Value::Builtin(y)) => x == y,
        _ => false,
    }
}

#[derive(Clone, Copy)]
pub enum OrderingLike {
    Less,
    Equal,
    Greater,
}

#[inline(always)]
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
        (Value::Int(x), Value::Float(y)) => Ok(cmp_f64(x as f64, y)),
        (Value::Float(x), Value::Int(y)) => Ok(cmp_f64(x, y as f64)),
        (Value::Str(x), Value::Str(y)) => Ok(if heap.str(x) < heap.str(y) {
            OrderingLike::Less
        } else if heap.str(x) > heap.str(y) {
            OrderingLike::Greater
        } else {
            OrderingLike::Equal
        }),
        _ => Err(format!("cannot compare {a} and {b}")),
    }
}

fn cmp_f64(a: f64, b: f64) -> OrderingLike {
    if a < b {
        OrderingLike::Less
    } else if a > b {
        OrderingLike::Greater
    } else {
        OrderingLike::Equal
    }
}
