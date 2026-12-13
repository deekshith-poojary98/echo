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
            Value::Function(_) | Value::Builtin(_) | Value::HostBuiltin(_) => true,
            Value::Instance(_) => true,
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
            Value::Float(x) => {
                if x.fract() == 0.0 && x.is_finite() {
                    format!("{x:.1}")
                } else {
                    x.to_string()
                }
            }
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
                    .map(|f| f.name.as_str())
                    .unwrap_or("");
                if name.is_empty() {
                    format!("<fn#{idx}>")
                } else if name == "<lambda>" {
                    "<fn>".into()
                } else {
                    format!("<fn {name}>")
                }
            }
            Value::Builtin(b) => format!("<builtin {b:?}>"),
            Value::HostBuiltin(id) => format!("<host {}>", heap.str(id)),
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
        (Value::Float(x), Value::Float(y)) => Ok(x == y),
        (Value::Int(x), Value::Float(y)) => Ok(x as f64 == y),
        (Value::Float(x), Value::Int(y)) => Ok(x == y as f64),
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
}
