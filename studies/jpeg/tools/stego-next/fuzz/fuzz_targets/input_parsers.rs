//! Fuzz target for the examples' readers of untrusted input: NPY arrays, raw value files, window
//! corners with their count and size bounds, and the probes' raw DCT fixtures with their position
//! arithmetic.
#![no_main]

use libfuzzer_sys::fuzz_target;

#[path = "../../examples/support/fixture.rs"]
mod fixture;
#[path = "../../examples/support/npy.rs"]
mod npy;
#[path = "../../examples/support/raw.rs"]
mod raw;
#[path = "../../examples/support/windows.rs"]
mod windows;

fuzz_target!(|bytes: &[u8]| {
    for shape in [&[8, 8][..], &[64, 64, 8, 8][..]] {
        if let Ok(values) = npy::npy_i16(bytes, shape) {
            assert_eq!(values.len(), shape.iter().product::<usize>());
        }
    }
    if let Ok(values) = raw::values(bytes, i16::from_le_bytes) {
        assert_eq!(values.len() * 2, bytes.len());
    }
    let _ = raw::values(bytes, f32::from_le_bytes);
    let _ = raw::values(bytes, f64::from_le_bytes);
    if let Ok(text) = std::str::from_utf8(bytes) {
        // A photo of one to sixteen window corners on each side, from the first two bytes.
        let side = |at: usize| usize::from(bytes.get(at).copied().unwrap_or(0) % 16);
        let (h, w) = (windows::WINDOW + 8 * side(0), windows::WINDOW + 8 * side(1));
        let distinct = (side(0) + 1) * (side(1) + 1);
        assert_eq!(windows::corners_size(h, w), (distinct as u64 + 1) * 64);
        if let Ok(places) = windows::window_corners(text, h, w) {
            assert!(places.len() <= distinct);
            assert!(
                places
                    .iter()
                    .all(|&(r, c)| r + windows::WINDOW <= h && c + windows::WINDOW <= w)
            );
        }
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
