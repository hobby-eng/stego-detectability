//! Fuzz target for the examples' readers of untrusted input: NPY arrays, raw value files, window
//! corners, and the probes' raw DCT fixtures with their position arithmetic.
#![no_main]

use libfuzzer_sys::fuzz_target;

#[path = "../../examples/support/fixture.rs"]
mod fixture;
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
    if let Ok(plane) = fixture::read_fixture(&mut &bytes[..]) {
        assert_eq!(
            Some(plane.coefficients.len()),
            plane
                .blocks_wide
                .checked_mul(plane.blocks_high)
                .and_then(|n| n.checked_mul(64))
        );
        assert!(plane.quant.len() == 64);
    }
    if let Some((words, _)) = bytes.split_first_chunk::<24>() {
        let [i, len, count] = [0, 8, 16].map(|at| {
            let mut word = [0; 8];
            word.copy_from_slice(&words[at..at + 8]);
            usize::from_le_bytes(word)
        });
        if let Ok(position) = fixture::spread(i, len, count) {
            assert!(position < len.max(1));
        }
    }
});
