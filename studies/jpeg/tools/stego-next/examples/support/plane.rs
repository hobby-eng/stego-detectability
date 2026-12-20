//! The quantized luminance plane of the cost examples, from a `Y.bin` and a `QT.bin` file.

use std::error::Error;
use std::path::Path;

use stego_next::model::{BLOCK, DctPlane};

use super::input::{coefficient_count, read};
use super::raw::values;

type Res<T> = Result<T, Box<dyn Error>>;

/// Bytes of a quantization table: 64 int16 steps.
const QT_BYTES: u64 = 2 * BLOCK as u64;

/// The plane of the file `y`, given as argument `name`: int16 LE coefficients of `rows × cols`
/// blocks in jpeglib's (ROWS, COLS, 8, 8) order, and of `qt`, 64 int16 LE steps in natural
/// order. Both sizes are checked before the files are read; a step that is not positive is
/// refused.
pub fn read_plane(name: &str, y: &Path, rows: usize, cols: usize, qt: &Path) -> Res<DctPlane> {
    let count = coefficient_count(rows, cols).map_err(|error| format!("ROWS × COLS: {error}"))?;
    let bytes = 2 * count as u64;
    let coefficients = values(&read(name, y, bytes, bytes)?, i16::from_le_bytes)
        .map_err(|error| format!("{name} {}: {error}", y.display()))?;
    let steps = values(&read("QT.bin", qt, QT_BYTES, QT_BYTES)?, i16::from_le_bytes)?;
    let mut quant = [0_u16; BLOCK];
    for (i, (step, &value)) in quant.iter_mut().zip(&steps).enumerate() {
        *step = u16::try_from(value)
            .ok()
            .filter(|&step| step > 0)
            .ok_or_else(|| {
                format!(
                    "QT.bin {}: step {i} is {value}, not a positive quantization step",
                    qt.display()
                )
            })?;
    }
    let plane = DctPlane {
        blocks_wide: cols,
        blocks_high: rows,
        coefficients,
        quant,
    };
    plane
        .validate()
        .map_err(|error| format!("{name} and QT.bin: {error}"))?;
    Ok(plane)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The plane's files are checked against the declared blocks before they are read, and a
    /// step that is not positive is named.
    #[test]
    fn planes_refuse_wrong_sizes_and_steps() {
        let folder = std::env::temp_dir();
        let id = std::process::id();
        let (y, qt) = (
            folder.join(format!("stego-next-plane-y-{id}")),
            folder.join(format!("stego-next-plane-qt-{id}")),
        );
        std::fs::write(&y, vec![0_u8; 2 * 2 * 3 * 64]).unwrap();
        let mut steps: Vec<u8> = [3_i16; 64].iter().flat_map(|s| s.to_le_bytes()).collect();
        std::fs::write(&qt, &steps).unwrap();
        let plane = read_plane("Y.bin", &y, 2, 3, &qt).unwrap();
        assert_eq!(
            (plane.blocks_high, plane.blocks_wide, plane.quant[63]),
            (2, 3, 3)
        );
        assert_eq!(
            read_plane("Y.bin", &y, 3, 3, &qt).unwrap_err().to_string(),
            format!("Y.bin {}: 768 bytes, expected 1152 bytes", y.display())
        );
        steps[10..12].copy_from_slice(&(-4_i16).to_le_bytes());
        std::fs::write(&qt, &steps).unwrap();
        assert_eq!(
            read_plane("Y.bin", &y, 2, 3, &qt).unwrap_err().to_string(),
            format!(
                "QT.bin {}: step 5 is -4, not a positive quantization step",
                qt.display()
            )
        );
        std::fs::remove_file(&y).unwrap();
        std::fs::remove_file(&qt).unwrap();
    }
}
