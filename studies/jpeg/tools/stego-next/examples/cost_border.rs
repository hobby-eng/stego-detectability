//! How much a 512x512 tile's J-UNIWARD costs differ from the same coefficients' costs in the whole
//! photo (the tile has mirrored borders, the photo has real neighbours). Research check for
//! tmp/stego-gpu; public photos only.
//!
//! cost_border FULL.bin ROWS COLS QT.bin ROW COL
//! FULL.bin: int16 LE quantized Y coefficients, (ROWS, COLS, 8, 8) C order; QT.bin: 64 int16.
//! Prints, per ring of blocks from the tile's edge, the median relative difference and the share
//! of coefficients whose cost differs by more than 5%.

use std::error::Error;
use std::fs;

use stego_next::juniward::distortions;
use stego_next::model::{BLOCK, DctPlane};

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
    let [full, rows, cols, qt, row, col] = args.as_slice() else {
        return Err("usage: cost_border FULL.bin ROWS COLS QT.bin ROW COL".into());
    };
    let (rows, cols, row, col): (usize, usize, usize, usize) =
        (rows.parse()?, cols.parse()?, row.parse()?, col.parse()?);
    let coefficients = read_i16(full)?;
    let table = read_i16(qt)?;
    if table.len() != BLOCK {
        return Err("expected exactly 64 quantization values".into());
    }
    let mut quant = [0_u16; BLOCK];
    for (step, value) in quant.iter_mut().zip(table) {
        *step = u16::try_from(value)?;
    }
    let photo = DctPlane {
        blocks_wide: cols,
        blocks_high: rows,
        coefficients,
        quant,
    };
    photo.validate().map_err(|e| format!("{e:?}"))?;
    let side = 64;
    // The crop must lie inside the photo row by row; a linear index alone would wrap a too-wide crop
    // into the next block row.
    if row.checked_add(side).is_none_or(|end| end > rows)
        || col.checked_add(side).is_none_or(|end| end > cols)
    {
        return Err(format!(
            "a {side}-block crop at ({row}, {col}) does not fit {rows} x {cols} blocks"
        )
        .into());
    }
    let mut tile_coefficients = Vec::with_capacity(side * side * BLOCK);
    let mut photo_positions = Vec::with_capacity(side * side * (BLOCK - 1));
    let mut tile_positions = Vec::with_capacity(side * side * (BLOCK - 1));
    let mut ring = Vec::with_capacity(side * side * (BLOCK - 1));
    for r in 0..side {
        for c in 0..side {
            let block = (row + r) * cols + col + c;
            tile_coefficients
                .extend_from_slice(&photo.coefficients[block * BLOCK..(block + 1) * BLOCK]);
            for mode in 1..BLOCK {
                photo_positions.push(block * BLOCK + mode);
                tile_positions.push((r * side + c) * BLOCK + mode);
                ring.push(r.min(c).min(side - 1 - r).min(side - 1 - c));
            }
        }
    }
    let tile = DctPlane {
        blocks_wide: side,
        blocks_high: side,
        coefficients: tile_coefficients,
        quant,
    };
    let in_photo = distortions(&photo, &photo_positions);
    let in_tile = distortions(&tile, &tile_positions);
    let mut by_ring: Vec<Vec<f64>> = vec![Vec::new(); 6];
    for ((&a, &b), &depth) in in_photo.iter().zip(&in_tile).zip(&ring) {
        by_ring[depth.min(5)].push((b - a).abs() / a);
    }
    let all: usize = by_ring.iter().map(Vec::len).sum();
    for (depth, values) in by_ring.iter_mut().enumerate() {
        values.sort_by(f64::total_cmp);
        let over = values.iter().filter(|&&v| v > 0.05).count();
        println!(
            "ring {}{}: {:5.1}% of coefficients, median difference {:.4}%, over 5%: {:.2}% of the ring",
            depth,
            if depth == 5 { "+" } else { "" },
            100.0 * values.len() as f64 / all as f64,
            100.0 * values[values.len() / 2],
            100.0 * over as f64 / values.len() as f64
        );
    }
    let over_all: usize = by_ring
        .iter()
        .map(|v| v.iter().filter(|&&x| x > 0.05).count())
        .sum();
    println!(
        "whole tile: over 5% for {:.2}% of coefficients",
        100.0 * over_all as f64 / all as f64
    );
    Ok(())
}
