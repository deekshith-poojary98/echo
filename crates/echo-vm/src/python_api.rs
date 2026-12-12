use crate::value::{Heap, Value};
use crate::vm::Vm;
use pyo3::exceptions::{PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyBytes, PyDict, PyFloat, PyList, PyString, PyTuple};
use pyo3::IntoPyObject;
use std::cell::RefCell;
use std::rc::Rc;

#[pyfunction]
#[pyo3(signature = (chunk, *, quiet=false, host_call=None, on_say=None))]
fn execute(
    py: Python<'_>,
    chunk: &Bound<'_, PyBytes>,
    quiet: bool,
    host_call: Option<Bound<'_, PyAny>>,
    on_say: Option<Bound<'_, PyAny>>,
) -> PyResult<(i32, String)> {
    let mut vm = Vm::new();
    vm.quiet = quiet;
    if let Some(callback) = on_say {
        let callback = callback.unbind();
        vm.say_hook = Some(Box::new(move |line: &str| {
            Python::with_gil(|py| {
                let _ = callback.bind(py).call1((line,));
            });
        }));
    }
    let host_line = Rc::new(RefCell::new(0u32));
    let bytes = chunk.as_bytes();
    if let Some(callable) = host_call {
        let line_cell = Rc::clone(&host_line);
        let mut host_fn = |name: &str, args: Vec<Value>, heap: &mut Heap| {
            let _ = &line_cell;
            call_python_host(
                py,
                &callable,
                name,
                args,
                heap,
                crate::vm::HOST_LINE.with(|cell| cell.get()),
            )
        };
        match vm.execute_bytes_with_host(bytes, Some(&mut host_fn)) {
            Ok(code) => Ok((code, vm.output)),
            Err(e) => {
                if let Some(code) = echo_exit_code(&e.message) {
                    Ok((code, vm.output))
                } else {
                    Err(PyRuntimeError::new_err(e.to_string()))
                }
            }
        }
    } else {
        match vm.execute_bytes(bytes) {
            Ok(code) => Ok((code, vm.output)),
            Err(e) => {
                if let Some(code) = echo_exit_code(&e.message) {
                    Ok((code, vm.output))
                } else {
                    Err(PyRuntimeError::new_err(e.to_string()))
                }
            }
        }
    }
}

const ECHO_EXIT_MARKER: &str = "ECHO_EXIT:";

fn echo_exit_code(message: &str) -> Option<i32> {
    let idx = message.find(ECHO_EXIT_MARKER)?;
    let rest = &message[idx + ECHO_EXIT_MARKER.len()..];
    let token: String = rest
        .chars()
        .take_while(|c| *c == '-' || c.is_ascii_digit())
        .collect();
    if token.is_empty() || token == "-" {
        return None;
    }
    token.parse().ok()
}

#[pyfunction]
fn execute_quiet(py: Python<'_>, chunk: &Bound<'_, PyBytes>) -> PyResult<(i32, String)> {
    execute(py, chunk, true, None, None)
}

const MUTATING_HOST: &[&str] = &[
    "push",
    "empty",
    "merge",
    "insertAt",
    "pull",
    "removeValue",
    "order",
    "wipe",
    "take",
    "take_last",
    "ensure",
    "reverse",
];

fn call_python_host(
    py: Python<'_>,
    callable: &Bound<'_, PyAny>,
    name: &str,
    args: Vec<Value>,
    heap: &mut Heap,
    line: u32,
) -> Result<Value, String> {
    let py_name = PyString::new(py, name);
    let py_args = PyList::empty(py);
    for value in &args {
        let py_val =
            value_to_py(py, *value, heap).map_err(|e| format!("host arg marshalling: {e}"))?;
        py_args
            .append(py_val)
            .map_err(|e| format!("host arg marshalling: {e}"))?;
    }
    let result = callable
        .call1((py_name, &py_args, line))
        .map_err(|e| format!("host call failed: {e}"))?;

    // Mutating builtins change the Python copy of lists/hashes — write back.
    if MUTATING_HOST.contains(&name) {
        if let Some(Value::List(id)) = args.first().copied() {
            if let Ok(obj) = py_args.get_item(0) {
                if let Ok(list) = obj.downcast::<PyList>() {
                    let mut items = Vec::with_capacity(list.len());
                    for item in list.iter() {
                        items.push(
                            py_to_value(&item, heap)
                                .map_err(|e| format!("host mutate writeback: {e}"))?,
                        );
                    }
                    *heap.list(id).borrow_mut() = items;
                }
            }
        } else if let Some(Value::Hash(id)) = args.first().copied() {
            if let Ok(obj) = py_args.get_item(0) {
                if let Ok(dict) = obj.downcast::<PyDict>() {
                    let mut pairs = Vec::with_capacity(dict.len());
                    for (key_obj, val_obj) in dict.iter() {
                        let key_str = if let Ok(s) = key_obj.downcast::<PyString>() {
                            s.to_string()
                        } else {
                            return Err("host mutate writeback: hash key".into());
                        };
                        pairs.push((
                            key_str.into(),
                            py_to_value(&val_obj, heap)
                                .map_err(|e| format!("host mutate writeback: {e}"))?,
                        ));
                    }
                    *heap.hash(id).borrow_mut() = pairs;
                }
            }
        }
    }

    py_to_value(&result, heap).map_err(|e| format!("host return marshalling: {e}"))
}

fn value_to_py<'py>(py: Python<'py>, value: Value, heap: &Heap) -> PyResult<Bound<'py, PyAny>> {
    match value {
        Value::Null => Ok(py.None().into_bound(py)),
        Value::Bool(b) => Ok(PyBool::new(py, b).to_owned().into_any()),
        Value::Int(i) => Ok(i.into_pyobject(py)?.into_any()),
        Value::Float(f) => Ok(PyFloat::new(py, f).to_owned().into_any()),
        Value::Str(id) => Ok(PyString::new(py, heap.str(id)).into_any()),
        Value::List(id) => {
            let list = PyList::empty(py);
            for item in heap.list(id).borrow().iter() {
                list.append(value_to_py(py, *item, heap)?)?;
            }
            Ok(list.into_any())
        }
        Value::Hash(id) => {
            let dict = PyDict::new(py);
            for (key, val) in heap.hash(id).borrow().iter() {
                dict.set_item(key.as_ref(), value_to_py(py, *val, heap)?)?;
            }
            Ok(dict.into_any())
        }
        Value::Function(idx) => Ok(PyString::new(py, &format!("<fn#{idx}>")).into_any()),
        Value::Builtin(b) => Ok(PyString::new(py, &format!("<builtin {b:?}>")).into_any()),
        Value::HostBuiltin(id) => {
            Ok(PyString::new(py, &format!("<host {}>", heap.str(id))).into_any())
        }
        Value::Instance(id) => Ok(PyString::new(py, &format!("<instance#{id}>")).into_any()),
    }
}

fn py_to_value(obj: &Bound<'_, PyAny>, heap: &mut Heap) -> PyResult<Value> {
    if obj.is_none() {
        return Ok(Value::Null);
    }
    if obj.is_instance_of::<PyBool>() {
        return Ok(Value::Bool(obj.extract()?));
    }
    if let Ok(i) = obj.extract::<i64>() {
        return Ok(Value::Int(i));
    }
    if let Ok(f) = obj.extract::<f64>() {
        return Ok(Value::Float(f));
    }
    if let Ok(s) = obj.downcast::<PyString>() {
        return Ok(heap.alloc_str(s.to_string()));
    }
    if let Ok(list) = obj.downcast::<PyList>() {
        let mut items = Vec::with_capacity(list.len());
        for item in list.iter() {
            items.push(py_to_value(&item, heap)?);
        }
        return Ok(heap.alloc_list(items));
    }
    if let Ok(tuple) = obj.downcast::<PyTuple>() {
        let mut items = Vec::with_capacity(tuple.len());
        for item in tuple.iter() {
            items.push(py_to_value(&item, heap)?);
        }
        return Ok(heap.alloc_list(items));
    }
    if let Ok(dict) = obj.downcast::<PyDict>() {
        let mut pairs = Vec::with_capacity(dict.len());
        for (key_obj, val_obj) in dict.iter() {
            let key_str = if let Ok(s) = key_obj.downcast::<PyString>() {
                s.to_string()
            } else {
                return Err(PyTypeError::new_err(
                    "hash keys marshalled to Python must be strings",
                ));
            };
            pairs.push((key_str.into(), py_to_value(&val_obj, heap)?));
        }
        return Ok(heap.alloc_hash(pairs));
    }
    Err(PyValueError::new_err(format!(
        "cannot marshal Python value to Echo: {}",
        obj.repr()?
    )))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(execute, m)?)?;
    m.add_function(wrap_pyfunction!(execute_quiet, m)?)?;
    m.add("__version__", "3.0.0")?;
    Ok(())
}
