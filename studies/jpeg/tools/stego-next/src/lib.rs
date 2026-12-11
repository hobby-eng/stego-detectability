//! Research crate for MnemoCode's next JPEG steganography profile.
//!
//! Cost models produce separate `+1` and `-1` costs per quantized luminance DCT coefficient;
//! the ternary syndrome-trellis coder turns them into actual changes. Nothing here reads or
//! writes JPEG files: callers pass quantized coefficients and the quantization table.

pub mod jcrfw;
pub mod jmipod;
pub mod juniward;
pub mod model;
pub mod policy;
pub mod stc;
pub mod uerd;
pub mod wetpaper;
