//! Writes our UERD costs for every AC coefficient of a luminance plane, for the comparison with
//! conseal in tmp/real-stego/uerd-check (public photos only).
//!
//! uerd_check Y.bin ROWS COLS QT.bin OUT.bin
//! Y.bin: int16 LE (ROWS, COLS, 8, 8); QT.bin: 64 int16; OUT.bin: float64 LE costs, DC included.

use std::error::Error;
use std::fs;

use stego_next::model::{BLOCK, DctPlane};
use stego_next::uerd::distortions;

fn read_i16(path: &str) -> Result<Vec<i16>, Box<dyn Error>> {
    let bytes = fs::read(path)?;
    let (values, extra) = bytes.as_chunks::<2>();
    if !extra.is_empty() {
        return Err("input ends with an incomplete int16 value".into());
    }
    Ok(values
        .iter()
        .map(|pair| i16::from_le_bytes([pair[0], pair[1]]))
        .collect())
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [y, rows, cols, qt, out] = args.as_slice() else {
        return Err("usage: uerd_check Y.bin ROWS COLS QT.bin OUT.bin".into());
    };
    let coefficients = read_i16(y)?;
    let table = read_i16(qt)?;
    if table.len() != BLOCK {
        return Err("expected exactly 64 quantization values".into());
    }
    let mut quant = [0_u16; BLOCK];
    for (step, value) in quant.iter_mut().zip(table) {
        *step = u16::try_from(value)?;
    }
    let plane = DctPlane {
        blocks_wide: cols.parse()?,
        blocks_high: rows.parse()?,
        coefficients,
        quant,
    };
    plane.validate().map_err(|e| format!("{e:?}"))?;
    let all: Vec<usize> = (0..plane.coefficients.len()).collect();
    let costs = distortions(&plane, &all);
    fs::write(
        out,
        costs
            .iter()
            .flat_map(|c| c.to_le_bytes())
            .collect::<Vec<u8>>(),
    )?;
    Ok(())
}
