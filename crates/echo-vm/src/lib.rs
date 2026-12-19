//! Echo bytecode VM (chunk format v1/v2). See docs/project/bytecode-vm.md.

mod chunk;
mod value;
mod vm;

pub use chunk::{Chunk, DecodeError, SUPPORTED_VERSIONS};
pub use value::Value;
pub use vm::{Exit, Vm, VmError, VmResult};

#[cfg(feature = "python")]
mod python_api;

#[cfg(feature = "python")]
use pyo3::prelude::*;

#[cfg(feature = "python")]
#[pymodule(gil_used = true)]
fn echo_vm(m: &Bound<'_, PyModule>) -> PyResult<()> {
    python_api::register(m)
}
