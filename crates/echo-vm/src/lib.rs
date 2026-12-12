//! Echo bytecode VM (chunk format v1). See docs/project/bytecode-vm.md.

mod chunk;
mod value;
mod vm;

pub use chunk::{Chunk, DecodeError};
pub use value::Value;
pub use vm::{Vm, VmError, VmResult, HOST_LINE};

#[cfg(feature = "python")]
mod python_api;

#[cfg(feature = "python")]
use pyo3::prelude::*;

#[cfg(feature = "python")]
#[pymodule]
fn echo_vm(m: &Bound<'_, PyModule>) -> PyResult<()> {
    python_api::register(m)
}
