//! Research crate for MnemoCode's next JPEG steganography profile.
//!
//! Cost models ([`juniward`], [`jmipod`], [`jcrfw`], [`uerd`]) produce separate `+1` and `-1`
//! costs per quantized luminance DCT coefficient, within the changes [`policy`] permits; the
//! binary and ternary syndrome-trellis coders of [`stc`] turn them into actual changes, and
//! [`wetpaper`] solves the hidden record of the decoy mode. Nothing here reads or writes JPEG
//! files: callers pass quantized coefficients and the quantization table. The examples are the
//! study's helper programs (`photo_costs`, `sca_dctr`) and research drivers.

pub mod jcrfw;
pub mod jmipod;
pub mod juniward;
pub mod model;
pub mod policy;
mod splitmix;
pub mod stc;
pub mod uerd;
pub mod wetpaper;
