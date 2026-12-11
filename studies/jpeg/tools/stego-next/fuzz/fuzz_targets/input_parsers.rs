#![no_main]

use libfuzzer_sys::fuzz_target;

#[path = "../../examples/support/npy.rs"]
mod npy;
#[path = "../../examples/support/raw.rs"]
mod raw;

fuzz_target!(|bytes: &[u8]| {
    let _ = npy::npy_i16(bytes, &[8, 8]);
    let _ = npy::npy_i16(bytes, &[64, 64, 8, 8]);
    let _ = raw::values(bytes, i16::from_le_bytes);
    let _ = raw::values(bytes, f32::from_le_bytes);
    let _ = raw::values(bytes, f64::from_le_bytes);
    if let Ok(text) = std::str::from_utf8(bytes) {
        let _ = raw::window_corners(text, raw::WINDOW + 16, raw::WINDOW + 16);
    }
});
