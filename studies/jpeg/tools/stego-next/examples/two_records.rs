//! Demonstration (2026-11-11): two records in one photo by the proposed decoy layout.
//! The real record is written first, ternary STC in a password-keyed region sized in proportion to
//! its payload; the decoy is written last, ternary STC over every editable site with that region
//! wet. Both are then read back. Public photos and synthetic messages only.
//!
//! two_records Y.bin ROWS COLS COSTS.bin DECOY_BYTES REAL_BYTES OUT_Y.bin OUT_MAP.bin
//! Y.bin: int16 LE luminance (ROWS, COLS, 8, 8); COSTS.bin: float32 from photo_costs (+inf where
//! not editable). OUT_MAP: one byte per coefficient, 0 unchanged, 1 decoy change, 2 real change.

use std::error::Error;
use std::fs;
use std::path::Path;
use std::process::ExitCode;

use stego_next::model::Costs;
use stego_next::stc::{Code, ternary_embed, ternary_extract};

mod support {
    pub mod args;
    pub mod input;
    pub mod raw;
}

use support::args::{arguments, exit, parse};
use support::input::{coefficient_count, read};
use support::raw::values;

const AC_LIMIT: i32 = 1023;
const OVERHEAD: usize = 61; // 56 framing bytes + 5 body header bytes, as in MnemoCode
/// Seeds of the two records' layer matrices: unrelated values, as two independent record keys
/// would give (the seed selects both matrices of a ternary code).
const REAL_SEED: u64 = 0x7a1c_e5d2_93b0_4f68;
const DECOY_SEED: u64 = 0xc4f8_1d36_0b9e_a527;

/// SplitMix64, enough for a keyed shuffle in a demonstration.
struct Mix(u64);
impl Mix {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    fn shuffle(&mut self, items: &mut [usize]) {
        for i in (1..items.len()).rev() {
            let j = (self.next() % (i as u64 + 1)) as usize;
            items.swap(i, j);
        }
    }
    fn bits(&mut self, count: usize) -> Vec<u8> {
        (0..count).map(|_| (self.next() & 1) as u8).collect()
    }
}

/// Costs for ±1 at `sites`, keeping |q| >= 2 (the editable set does not change) and |q| <= 1023.
fn costs_of(y: &[i16], cost: &[f32], sites: &[usize], wet: &dyn Fn(usize) -> bool) -> Costs {
    let mut plus = Vec::with_capacity(sites.len());
    let mut minus = Vec::with_capacity(sites.len());
    for &s in sites {
        let q = i32::from(y[s]);
        let c = f64::from(cost[s]);
        let ok = |v: i32| v.abs() >= 2 && v.abs() <= AC_LIMIT && !wet(s);
        plus.push(if ok(q + 1) { c } else { f64::INFINITY });
        minus.push(if ok(q - 1) { c } else { f64::INFINITY });
    }
    Costs { plus, minus }
}

fn main() -> ExitCode {
    exit("two_records", run())
}

fn run() -> Result<(), Box<dyn Error>> {
    let args = arguments();
    let [y_path, rows, cols, cost_path, decoy, real, out_y, out_map] = args.as_slice() else {
        return Err("usage: two_records Y.bin ROWS COLS COSTS.bin DECOY_BYTES REAL_BYTES OUT_Y.bin OUT_MAP.bin".into());
    };
    let (rows, cols): (usize, usize) = (parse("ROWS", rows)?, parse("COLS", cols)?);
    let count =
        coefficient_count(rows, cols).map_err(|error| format!("ROWS × COLS: {error}"))? as u64;
    let mut y: Vec<i16> = values(
        &read("Y.bin", Path::new(y_path), 2 * count, 2 * count)?,
        i16::from_le_bytes,
    )
    .map_err(|error| format!("Y.bin: {error}"))?;
    let cost: Vec<f32> = values(
        &read("COSTS.bin", Path::new(cost_path), 4 * count, 4 * count)?,
        f32::from_le_bytes,
    )
    .map_err(|error| format!("COSTS.bin: {error}"))?;
    let cover = y.clone();
    let sites: Vec<usize> = (0..y.len()).filter(|&i| cost[i].is_finite()).collect();
    let capacity = sites
        .len()
        .checked_mul(2)
        .ok_or("too many editable coefficients")?;
    let bits = |name: &str, argument| -> Result<usize, Box<dyn Error>> {
        parse::<usize>(name, argument)?
            .checked_add(OVERHEAD)
            .and_then(|bytes| bytes.checked_mul(8))
            .ok_or_else(|| format!("{name}: payload size overflow").into())
    };
    let decoy_bits = bits("DECOY_BYTES", decoy)?;
    let real_bits = bits("REAL_BYTES", real)?;
    let total = decoy_bits
        .checked_add(real_bits)
        .filter(|&bits| bits <= capacity)
        .ok_or("payload exceeds the editable coefficients' capacity")?;
    let region_size = sites
        .len()
        .checked_mul(real_bits)
        .ok_or("region size overflow")?
        / total;
    let mut messages = Mix(0x5EED_0001);
    let decoy_message = messages.bits(decoy_bits);
    let real_message = messages.bits(real_bits);

    // The real record: a keyed region in proportion to its payload, written first.
    let mut region = sites.clone();
    Mix(0xBEEF_0002).shuffle(&mut region);
    region.truncate(region_size);
    let mut in_region = vec![false; y.len()];
    for &s in &region {
        in_region[s] = true;
    }
    let real_costs = costs_of(&y, &cost, &region, &|_| false);
    let real_cover: Vec<i32> = region.iter().map(|&s| i32::from(y[s])).collect();
    let r = ternary_embed(
        &real_cover,
        &real_costs,
        &real_message,
        REAL_SEED,
        Code::PRODUCT,
    )
    .map_err(|e| format!("the real record: {e}"))?;
    for (&s, &v) in region.iter().zip(&r.stego) {
        y[s] = i16::try_from(v)?;
    }

    // The decoy: every editable site in its own keyed order, the real record's region wet.
    let mut order = sites.clone();
    Mix(0xD3C0_0001).shuffle(&mut order);
    let decoy_costs = costs_of(&y, &cost, &order, &|s| in_region[s]);
    let decoy_cover: Vec<i32> = order.iter().map(|&s| i32::from(y[s])).collect();
    let d = ternary_embed(
        &decoy_cover,
        &decoy_costs,
        &decoy_message,
        DECOY_SEED,
        Code::PRODUCT,
    )
    .map_err(|e| format!("the decoy: {e}"))?;
    for (&s, &v) in order.iter().zip(&d.stego) {
        y[s] = i16::try_from(v)?;
    }

    // Read both back from the final values.
    let final_region: Vec<i32> = region.iter().map(|&s| i32::from(y[s])).collect();
    let final_order: Vec<i32> = order.iter().map(|&s| i32::from(y[s])).collect();
    let real_ok =
        ternary_extract(&final_region, r.layer_bits, REAL_SEED, Code::PRODUCT)? == real_message;
    let decoy_ok =
        ternary_extract(&final_order, d.layer_bits, DECOY_SEED, Code::PRODUCT)? == decoy_message;
    let editable_kept = sites.iter().all(|&s| y[s].unsigned_abs() >= 2);

    let mut map = vec![0u8; y.len()];
    for i in 0..y.len() {
        if y[i] != cover[i] {
            map[i] = if in_region[i] { 2 } else { 1 };
        }
    }
    let decoy_changes = map.iter().filter(|&&m| m == 1).count();
    let real_changes = map.iter().filter(|&&m| m == 2).count();
    println!(
        "sites {} region {} | real {} bits: {} changes, read back {} | decoy {} bits: {} changes, read back {} | editable set kept {}",
        sites.len(),
        region.len(),
        real_bits,
        real_changes,
        real_ok,
        decoy_bits,
        decoy_changes,
        decoy_ok,
        editable_kept
    );
    let written = |name: &str, path: &Path, bytes: &[u8]| -> Result<(), Box<dyn Error>> {
        fs::write(path, bytes).map_err(|error| format!("{name} {}: {error}", path.display()).into())
    };
    written(
        "OUT_Y.bin",
        Path::new(out_y),
        &y.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<u8>>(),
    )?;
    written("OUT_MAP.bin", Path::new(out_map), &map)?;
    if !(real_ok && decoy_ok && editable_kept) {
        return Err("readback failed".into());
    }
    Ok(())
}
