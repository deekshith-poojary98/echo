use crate::chunk::{builtin_from_name, builtin_name, SUPPORTED_VERSIONS};
use crate::value::Value;
use crate::vm::{Exit, Vm, VmError};
use num_bigint::BigInt;
use pyo3::exceptions::{PyRuntimeError, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyBytes, PyDict, PyFloat, PyInt, PyList, PyString, PyTuple};
use std::cell::RefCell;
use std::collections::HashMap;
use std::rc::{Rc, Weak};

/// Maps Echo heap objects to the Python objects they became (and back) so
/// host calls keep nested identity and do not recurse forever on cycles.
#[derive(Default)]
struct Marshal {
    echo_to_py: HashMap<(u8, u32), Py<PyAny>>,
    py_to_echo: HashMap<usize, Value>,
}

impl Marshal {
    fn clear(&mut self) {
        self.echo_to_py.clear();
        self.py_to_echo.clear();
    }
}

/// One VM run shared with the Python objects (callbacks, instances) it hands out.
struct Ctx {
    vm: RefCell<Vm>,
    host: Option<Py<PyAny>>,
    /// First error raised inside a nested `NativeFunction` call. The host
    /// builtin that called it fails too; the outer driver reports this one.
    pending: RefCell<Option<VmError>>,
    echo_builtin: Option<Py<PyAny>>,
    marshal: RefCell<Marshal>,
    marshal_depth: RefCell<u32>,
}

/// Keep one marshal table for a host call and any Echo callbacks it makes.
struct MarshalScope<'a> {
    ctx: &'a Ctx,
}

impl<'a> MarshalScope<'a> {
    fn enter(ctx: &'a Ctx) -> Self {
        let mut depth = ctx.marshal_depth.borrow_mut();
        if *depth == 0 {
            ctx.marshal.borrow_mut().clear();
        }
        *depth += 1;
        Self { ctx }
    }
}

impl Drop for MarshalScope<'_> {
    fn drop(&mut self) {
        let mut depth = self.ctx.marshal_depth.borrow_mut();
        *depth = depth.saturating_sub(1);
        if *depth == 0 {
            self.ctx.marshal.borrow_mut().clear();
        }
    }
}

/// An Echo function value passed to a host builtin (map, filter, order, ...).
#[pyclass(unsendable, module = "echo_vm")]
pub struct NativeFunction {
    ctx: Weak<Ctx>,
    #[pyo3(get)]
    index: u32,
    #[pyo3(get)]
    name: String,
    #[pyo3(get)]
    arity: u16,
    #[pyo3(get)]
    required: u16,
    #[pyo3(get)]
    variadic: bool,
}

#[pymethods]
impl NativeFunction {
    #[pyo3(signature = (*args))]
    fn __call__(&self, py: Python<'_>, args: &Bound<'_, PyTuple>) -> PyResult<Py<PyAny>> {
        let ctx = self
            .ctx
            .upgrade()
            .ok_or_else(|| PyRuntimeError::new_err("native VM is no longer running"))?;
        let (base, mark) = {
            let mut vm = ctx
                .vm
                .try_borrow_mut()
                .map_err(|_| PyRuntimeError::new_err("native VM is busy"))?;
            let mut values = Vec::with_capacity(args.len());
            for item in args.iter() {
                values.push(py_to_value(&item, &ctx, &mut vm)?);
            }
            let mark = vm.stack_mark();
            let base = vm
                .begin_call(self.index, &values)
                .map_err(|e| fail_nested(&ctx, e))?;
            (base, mark)
        };
        match drive(py, &ctx, base, mark) {
            Ok(value) => {
                let vm = ctx.vm.borrow();
                Ok(value_to_py(py, &ctx, &vm, value)?.unbind())
            }
            Err(e) => Err(fail_nested(&ctx, e)),
        }
    }

    fn __repr__(&self) -> String {
        if self.name == "<lambda>" {
            "<fn>".into()
        } else {
            format!("<fn {}>", self.name)
        }
    }

    fn __eq__(&self, other: &Bound<'_, PyAny>) -> bool {
        other
            .cast::<NativeFunction>()
            .map(|o| o.borrow().index == self.index && o.borrow().ctx.ptr_eq(&self.ctx))
            .unwrap_or(false)
    }

    fn __hash__(&self) -> u64 {
        u64::from(self.index)
    }
}

/// An Echo class instance passed to a host builtin. Opaque to Python except
/// for its class name and display text.
#[pyclass(unsendable, module = "echo_vm")]
pub struct NativeInstance {
    ctx: Weak<Ctx>,
    #[pyo3(get)]
    id: u32,
    #[pyo3(get)]
    class_name: String,
}

#[pymethods]
impl NativeInstance {
    fn __str__(&self) -> String {
        self.ctx
            .upgrade()
            .and_then(|ctx| {
                ctx.vm
                    .try_borrow()
                    .ok()
                    .map(|vm| vm.render(Value::Instance(self.id)))
            })
            .unwrap_or_else(|| format!("{} {{...}}", self.class_name))
    }

    fn __repr__(&self) -> String {
        self.__str__()
    }

    fn __eq__(&self, other: &Bound<'_, PyAny>) -> bool {
        other
            .cast::<NativeInstance>()
            .map(|o| o.borrow().id == self.id && o.borrow().ctx.ptr_eq(&self.ctx))
            .unwrap_or(false)
    }

    fn __hash__(&self) -> u64 {
        u64::from(self.id)
    }
}

fn fail_nested(ctx: &Ctx, e: VmError) -> PyErr {
    let err = vm_error_to_py(&e);
    let mut pending = ctx.pending.borrow_mut();
    if pending.is_none() {
        *pending = Some(e);
    }
    err
}

fn vm_error_to_py(e: &VmError) -> PyErr {
    PyRuntimeError::new_err((
        e.to_string(),
        e.message.clone(),
        e.line,
        e.column,
        e.code.clone(),
    ))
}

/// Run the call at depth `base` to completion, servicing host calls. No VM
/// borrow is held while Python runs, so host builtins can call back in.
fn drive(py: Python<'_>, ctx: &Rc<Ctx>, base: usize, mark: usize) -> Result<Value, VmError> {
    loop {
        let exit = ctx.vm.borrow_mut().run(base);
        match exit {
            Ok(Exit::Done(value)) => return Ok(value),
            Ok(Exit::Host {
                name,
                args,
                line,
                column,
            }) => match call_host(py, ctx, &name, &args, line, column) {
                Ok(value) => ctx.vm.borrow_mut().push_value(value),
                Err(e) => {
                    ctx.vm.borrow_mut().abandon(base, mark);
                    return Err(e);
                }
            },
            Err(e) => {
                ctx.vm.borrow_mut().abandon(base, mark);
                return Err(e);
            }
        }
    }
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

fn call_host(
    py: Python<'_>,
    ctx: &Rc<Ctx>,
    name: &str,
    args: &[Value],
    line: u32,
    column: u32,
) -> Result<Value, VmError> {
    let fail = |message: String| VmError::new(&message, line, column);
    let Some(host) = ctx.host.as_ref() else {
        return Err(fail(format!("unknown host builtin '{name}'")));
    };
    if MUTATING_HOST.contains(&name) {
        if let Some(first) = args.first() {
            if let Some(message) = ctx.vm.borrow().heap.frozen_error(*first, &[]) {
                return Err(fail(message));
            }
        }
    }
    let _scope = MarshalScope::enter(ctx);
    let py_args = PyList::empty(py);
    {
        let vm = ctx.vm.borrow();
        for value in args {
            let item = value_to_py(py, ctx, &vm, *value)
                .map_err(|e| fail(format!("host arg marshalling: {e}")))?;
            py_args
                .append(item)
                .map_err(|e| fail(format!("host arg marshalling: {e}")))?;
        }
    }
    let result = match host.bind(py).call1((name, &py_args, line, column)) {
        Ok(result) => {
            ctx.pending.borrow_mut().take();
            result
        }
        Err(e) => {
            if let Some(nested) = ctx.pending.borrow_mut().take() {
                return Err(nested);
            }
            return Err(fail(format!("host call failed: {e}")));
        }
    };

    let mut vm = ctx.vm.borrow_mut();
    // Mutating builtins change the Python copy of lists/hashes — write back
    // into the original heap objects, keeping nested identities.
    if MUTATING_HOST.contains(&name) {
        if let Ok(obj) = py_args.get_item(0) {
            match args.first().copied() {
                Some(Value::List(id)) => {
                    sync_list_from_py(&obj, id, ctx, &mut vm)
                        .map_err(|e| fail(format!("host mutate writeback: {e}")))?;
                }
                Some(Value::Hash(id)) => {
                    sync_hash_from_py(&obj, id, ctx, &mut vm)
                        .map_err(|e| fail(format!("host mutate writeback: {e}")))?;
                }
                _ => {}
            }
        }
    }
    py_to_value(&result, ctx, &mut vm).map_err(|e| fail(format!("host return marshalling: {e}")))
}

/// PyO3's `num-bigint` feature targets 0.4, and 0.5 is a different type.
/// Decimal text is the stable bridge for integers that do not fit in `i64`.
fn bigint_to_py<'py>(py: Python<'py>, value: &BigInt) -> PyResult<Bound<'py, PyAny>> {
    py.get_type::<PyInt>().call1((value.to_string(),))
}

fn bigint_from_py(obj: &Bound<'_, PyAny>) -> PyResult<BigInt> {
    let text: String = obj.str()?.extract()?;
    text.parse::<BigInt>()
        .map_err(|_| PyValueError::new_err("invalid integer"))
}

fn value_to_py<'py>(
    py: Python<'py>,
    ctx: &Rc<Ctx>,
    vm: &Vm,
    value: Value,
) -> PyResult<Bound<'py, PyAny>> {
    let mut marshal = ctx.marshal.borrow_mut();
    value_to_py_cached(py, ctx, vm, value, &mut marshal)
}

fn value_to_py_cached<'py>(
    py: Python<'py>,
    ctx: &Rc<Ctx>,
    vm: &Vm,
    value: Value,
    marshal: &mut Marshal,
) -> PyResult<Bound<'py, PyAny>> {
    let heap = &vm.heap;
    match value {
        Value::Null => Ok(py.None().into_bound(py)),
        Value::Bool(b) => Ok(PyBool::new(py, b).to_owned().into_any()),
        Value::Int(i) => Ok(i.into_pyobject(py)?.into_any()),
        Value::BigInt(id) => bigint_to_py(py, heap.bigint(id)),
        Value::Float(f) => Ok(PyFloat::new(py, f).into_any()),
        Value::Str(id) => Ok(PyString::new(py, heap.str(id)).into_any()),
        Value::List(id) => {
            if let Some(existing) = marshal.echo_to_py.get(&(1, id)) {
                return Ok(existing.bind(py).clone());
            }
            let list = PyList::empty(py);
            let any = list.as_any().clone();
            marshal.echo_to_py.insert((1, id), any.clone().unbind());
            marshal
                .py_to_echo
                .insert(list.as_ptr() as usize, Value::List(id));
            let items = heap.list(id).borrow().clone();
            for item in items {
                list.append(value_to_py_cached(py, ctx, vm, item, marshal)?)?;
            }
            Ok(any)
        }
        Value::Hash(id) => {
            if let Some(existing) = marshal.echo_to_py.get(&(2, id)) {
                return Ok(existing.bind(py).clone());
            }
            let dict = PyDict::new(py);
            let any = dict.as_any().clone();
            marshal.echo_to_py.insert((2, id), any.clone().unbind());
            marshal
                .py_to_echo
                .insert(dict.as_ptr() as usize, Value::Hash(id));
            let pairs = heap.hash(id).borrow().clone();
            for (key, val) in pairs {
                dict.set_item(key.as_ref(), value_to_py_cached(py, ctx, vm, val, marshal)?)?;
            }
            Ok(any)
        }
        Value::Function(index) => {
            let (name, arity, required, variadic) = vm
                .function_signature(index)
                .ok_or_else(|| PyValueError::new_err(format!("unknown function #{index}")))?;
            let function = NativeFunction {
                ctx: Rc::downgrade(ctx),
                index,
                name,
                arity,
                required,
                variadic,
            };
            Ok(Bound::new(py, function)?.into_any())
        }
        Value::Builtin(b) => echo_builtin(py, ctx, builtin_name(b)),
        Value::HostBuiltin(id) => echo_builtin(py, ctx, heap.str(id)),
        Value::Instance(id) => {
            let instance = NativeInstance {
                ctx: Rc::downgrade(ctx),
                id,
                class_name: vm.class_name_of(id),
            };
            Ok(Bound::new(py, instance)?.into_any())
        }
    }
}

/// Builtins travel as the walker's `EchoBuiltin(name)` so host code treats them alike.
fn echo_builtin<'py>(py: Python<'py>, ctx: &Ctx, name: &str) -> PyResult<Bound<'py, PyAny>> {
    match ctx.echo_builtin.as_ref() {
        Some(cls) => cls.bind(py).call1((name,)),
        None => Ok(PyString::new(py, &format!("<fn {name}>")).into_any()),
    }
}

fn py_to_value(obj: &Bound<'_, PyAny>, ctx: &Rc<Ctx>, vm: &mut Vm) -> PyResult<Value> {
    let mut marshal = ctx.marshal.borrow_mut();
    py_to_value_cached(obj, ctx, vm, &mut marshal)
}

fn sync_list_from_py(obj: &Bound<'_, PyAny>, id: u32, ctx: &Rc<Ctx>, vm: &mut Vm) -> PyResult<()> {
    let Ok(list) = obj.cast::<PyList>() else {
        return Ok(());
    };
    let mut marshal = ctx.marshal.borrow_mut();
    let mut items = Vec::with_capacity(list.len());
    for item in list.iter() {
        items.push(py_to_value_cached(&item, ctx, vm, &mut marshal)?);
    }
    *vm.heap.list(id).borrow_mut() = items;
    Ok(())
}

fn sync_hash_from_py(obj: &Bound<'_, PyAny>, id: u32, ctx: &Rc<Ctx>, vm: &mut Vm) -> PyResult<()> {
    let Ok(dict) = obj.cast::<PyDict>() else {
        return Ok(());
    };
    let mut marshal = ctx.marshal.borrow_mut();
    let mut pairs = Vec::with_capacity(dict.len());
    for (key_obj, val_obj) in dict.iter() {
        let Ok(key) = key_obj.cast::<PyString>() else {
            return Err(PyTypeError::new_err("host mutate writeback: hash key"));
        };
        pairs.push((
            key.to_string().into(),
            py_to_value_cached(&val_obj, ctx, vm, &mut marshal)?,
        ));
    }
    *vm.heap.hash(id).borrow_mut() = pairs;
    Ok(())
}

fn py_to_value_cached(
    obj: &Bound<'_, PyAny>,
    ctx: &Rc<Ctx>,
    vm: &mut Vm,
    marshal: &mut Marshal,
) -> PyResult<Value> {
    let ptr = obj.as_ptr() as usize;
    if let Some(value) = marshal.py_to_echo.get(&ptr) {
        return Ok(*value);
    }
    if obj.is_none() {
        return Ok(Value::Null);
    }
    if obj.is_instance_of::<PyBool>() {
        return Ok(Value::Bool(obj.extract()?));
    }
    if obj.is_instance_of::<PyInt>() {
        if let Ok(i) = obj.extract::<i64>() {
            return Ok(Value::Int(i));
        }
        return Ok(vm.heap.alloc_int(bigint_from_py(obj)?));
    }
    if let Ok(f) = obj.cast::<PyFloat>() {
        return Ok(Value::Float(f.value()));
    }
    if let Ok(s) = obj.cast::<PyString>() {
        return Ok(vm.heap.alloc_str(s.to_string()));
    }
    if let Ok(list) = obj.cast::<PyList>() {
        let value = vm.heap.alloc_list(Vec::new());
        marshal.py_to_echo.insert(ptr, value);
        if let Value::List(id) = value {
            marshal.echo_to_py.insert((1, id), obj.clone().unbind());
            let mut items = Vec::with_capacity(list.len());
            for item in list.iter() {
                items.push(py_to_value_cached(&item, ctx, vm, marshal)?);
            }
            *vm.heap.list(id).borrow_mut() = items;
        }
        return Ok(value);
    }
    if let Ok(tuple) = obj.cast::<PyTuple>() {
        let mut items = Vec::with_capacity(tuple.len());
        for item in tuple.iter() {
            items.push(py_to_value_cached(&item, ctx, vm, marshal)?);
        }
        return Ok(vm.heap.alloc_list(items));
    }
    if let Ok(dict) = obj.cast::<PyDict>() {
        let value = vm.heap.alloc_hash(Vec::new());
        marshal.py_to_echo.insert(ptr, value);
        if let Value::Hash(id) = value {
            marshal.echo_to_py.insert((2, id), obj.clone().unbind());
            let mut pairs = Vec::with_capacity(dict.len());
            for (key_obj, val_obj) in dict.iter() {
                let Ok(key) = key_obj.cast::<PyString>() else {
                    return Err(PyTypeError::new_err(
                        "hash keys marshalled to Python must be strings",
                    ));
                };
                pairs.push((
                    key.to_string().into(),
                    py_to_value_cached(&val_obj, ctx, vm, marshal)?,
                ));
            }
            *vm.heap.hash(id).borrow_mut() = pairs;
        }
        return Ok(value);
    }
    let same_run = |other: &Weak<Ctx>| other.upgrade().is_some_and(|c| Rc::ptr_eq(&c, ctx));
    if let Ok(function) = obj.cast::<NativeFunction>() {
        let function = function.borrow();
        if same_run(&function.ctx) {
            return Ok(Value::Function(function.index));
        }
    }
    if let Ok(instance) = obj.cast::<NativeInstance>() {
        let instance = instance.borrow();
        if same_run(&instance.ctx) {
            return Ok(Value::Instance(instance.id));
        }
    }
    if let Some(cls) = ctx.echo_builtin.as_ref() {
        if obj.is_instance(cls.bind(obj.py()))? {
            let name: String = obj.getattr("name")?.extract()?;
            return Ok(match builtin_from_name(&name) {
                Some(b) => Value::Builtin(b),
                None => match vm.heap.alloc_str(name) {
                    Value::Str(id) => Value::HostBuiltin(id),
                    _ => unreachable!(),
                },
            });
        }
    }
    Err(PyValueError::new_err(format!(
        "cannot marshal Python value to Echo: {}",
        obj.repr()?
    )))
}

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
    vm.has_host = host_call.is_some();
    if let Some(callback) = on_say {
        let callback = callback.unbind();
        vm.say_hook = Some(Box::new(move |line: &str| {
            Python::attach(|py| {
                let _ = callback.bind(py).call1((line,));
            });
        }));
    }
    vm.load_bytes(chunk.as_bytes())
        .map_err(|e| vm_error_to_py(&e))?;
    let echo_builtin = if host_call.is_some() {
        py.import("echo.runtime.functions")
            .and_then(|m| m.getattr("EchoBuiltin"))
            .ok()
            .map(Bound::unbind)
    } else {
        None
    };
    let ctx = Rc::new(Ctx {
        vm: RefCell::new(vm),
        host: host_call.map(Bound::unbind),
        pending: RefCell::new(None),
        echo_builtin,
        marshal: RefCell::new(Marshal::default()),
        marshal_depth: RefCell::new(0),
    });
    let (base, mark) = {
        let mut vm = ctx.vm.borrow_mut();
        let mark = vm.stack_mark();
        (vm.begin_main().map_err(|e| vm_error_to_py(&e))?, mark)
    };
    let result = drive(py, &ctx, base, mark);
    let output = std::mem::take(&mut ctx.vm.borrow_mut().output);
    match result {
        Ok(_) => Ok((0, output)),
        Err(e) => match echo_exit_code(&e.message) {
            Some(code) => Ok((code, output)),
            None => Err(vm_error_to_py(&e)),
        },
    }
}

const ECHO_EXIT_MARKER: &str = "ECHO_EXIT:";

fn echo_exit_code(message: &str) -> Option<i32> {
    let idx = message.find(ECHO_EXIT_MARKER)?;
    let rest = &message[idx + ECHO_EXIT_MARKER.len()..];
    let token: String = rest
        .chars()
        .enumerate()
        .take_while(|(i, c)| (*i == 0 && *c == '-') || c.is_ascii_digit())
        .map(|(_, c)| c)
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

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(execute, m)?)?;
    m.add_function(wrap_pyfunction!(execute_quiet, m)?)?;
    m.add_class::<NativeFunction>()?;
    m.add_class::<NativeInstance>()?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    m.add("CHUNK_VERSIONS", PyTuple::new(m.py(), SUPPORTED_VERSIONS)?)?;
    Ok(())
}
