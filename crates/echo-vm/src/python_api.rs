use crate::vm::Vm;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

#[pyfunction]
#[pyo3(signature = (chunk, *, quiet=false))]
fn execute(chunk: &Bound<'_, PyBytes>, quiet: bool) -> PyResult<(i32, String)> {
    let mut vm = Vm::new();
    vm.quiet = quiet;
    match vm.execute_bytes(chunk.as_bytes()) {
        Ok(code) => Ok((code, vm.output)),
        Err(e) => Err(PyRuntimeError::new_err(e.to_string())),
    }
}

#[pyfunction]
fn execute_quiet(chunk: &Bound<'_, PyBytes>) -> PyResult<(i32, String)> {
    execute(chunk, true)
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(execute, m)?)?;
    m.add_function(wrap_pyfunction!(execute_quiet, m)?)?;
    m.add("__version__", "0.1.0")?;
    Ok(())
}
