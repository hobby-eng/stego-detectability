//! Writes our UERD costs for every coefficient of a luminance plane, DC included, for the
//! comparison with conseal (`conseal.uerd.compute_cost_adjusted`) on public photos only.
//!
//! uerd_check Y.bin ROWS COLS QT.bin OUT.bin
//! Y.bin: int16 LE (ROWS, COLS, 8, 8); QT.bin: 64 int16; OUT.bin: float64 LE costs, DC included.

use std::error::Error;
use std::fs;
use std::path::Path;
use std::process::ExitCode;

use stego_next::uerd::distortions;

mod support {
    pub mod args;
    pub mod input;
    pub mod plane;
    pub mod raw;
}

use support::args::{arguments, exit, parse};
use support::plane::read_plane;

fn main() -> ExitCode {
    exit("uerd_check", run())
}

fn run() -> Result<(), Box<dyn Error>> {
    let args = arguments();
    let [y, rows, cols, qt, out] = args.as_slice() else {
        return Err("usage: uerd_check Y.bin ROWS COLS QT.bin OUT.bin".into());
    };
    let (rows, cols): (usize, usize) = (parse("ROWS", rows)?, parse("COLS", cols)?);
    let plane = read_plane("Y.bin", Path::new(y), rows, cols, Path::new(qt))?;
    let all: Vec<usize> = (0..plane.coefficients.len()).collect();
    let costs = distortions(&plane, &all)?;
    fs::write(
        out,
        costs
            .iter()
            .flat_map(|c| c.to_le_bytes())
            .collect::<Vec<u8>>(),
    )
    .map_err(|error| format!("OUT.bin {}: {error}", Path::new(out).display()))?;
    Ok(())
}
