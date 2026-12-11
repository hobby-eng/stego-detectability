//! J-UNIWARD costs of a whole photo's editable luminance sites, for the analyst's estimate of where
//! MnemoCode's JPEG module puts its changes (tmp/real-stego/server/DESIGN.md, "estimated" windows).
//! The module edits the least significant bit of |q| >= 2 on AC coefficients with J-UNIWARD-derived
//! costs; every other site gets +inf here.
//!
//! photo_costs Y.bin ROWS COLS QT.bin OUT.bin [all]
//! With `all`, every AC site is priced, zeros and ones included (the cost check against conseal).
//! Y.bin: int16 LE quantized luminance, (ROWS, COLS, 8, 8) C order (jpeglib's layout); QT.bin: 64
//! int16; OUT.bin: float32 LE costs in the same layout. Public photos only.

use std::error::Error;
use std::fs;
use std::io::Write;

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
        .map(|&pair| i16::from_le_bytes(pair))
        .collect())
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (y, rows, cols, qt, out, every_ac) = match args.as_slice() {
        [y, rows, cols, qt, out] => (y, rows, cols, qt, out, false),
        [y, rows, cols, qt, out, all] if all == "all" => (y, rows, cols, qt, out, true),
        _ => return Err("usage: photo_costs Y.bin ROWS COLS QT.bin OUT.bin [all]".into()),
    };
    let (rows, cols): (usize, usize) = (rows.parse()?, cols.parse()?);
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
        blocks_wide: cols,
        blocks_high: rows,
        coefficients,
        quant,
    };
    plane.validate().map_err(|e| format!("{e:?}"))?;
    let sites: Vec<usize> = (0..plane.coefficients.len())
        .filter(|&i| i % BLOCK != 0 && (every_ac || plane.coefficients[i].unsigned_abs() >= 2))
        .collect();
    let costs = distortions(&plane, &sites);
    let mut all = vec![f32::INFINITY; plane.coefficients.len()];
    for (&site, &cost) in sites.iter().zip(&costs) {
        #[expect(
            clippy::cast_possible_truncation,
            reason = "a float32 map is enough to rank windows"
        )]
        let value = cost as f32;
        all[site] = value;
    }
    let mut bytes = Vec::with_capacity(all.len() * 4);
    for value in all {
        bytes.extend_from_slice(&value.to_le_bytes());
    }
    let temporary = format!("{out}.part");
    fs::File::create(&temporary)?.write_all(&bytes)?;
    fs::rename(temporary, out)?;
    Ok(())
}
