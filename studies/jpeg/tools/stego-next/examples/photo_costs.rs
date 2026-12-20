//! J-UNIWARD costs of a whole photo's editable luminance sites, for the analyst's estimate of where
//! MnemoCode's JPEG module puts its changes (the "estimated" windows of the study's window
//! selection, `studies/jpeg/server/windows.py`). The module edits the least significant bit of
//! |q| >= 2 on AC coefficients with J-UNIWARD-derived costs; every other site gets +inf here.
//!
//! photo_costs Y.bin ROWS COLS QT.bin OUT.bin [all]
//! With `all`, every AC site is priced, zeros and ones included (the cost check against conseal).
//! Y.bin: int16 LE quantized luminance, (ROWS, COLS, 8, 8) C order (jpeglib's layout); QT.bin: 64
//! int16; OUT.bin: float32 LE costs in the same layout. Public photos only. A refused input ends
//! with exit status 1 and a message that names the argument.

use std::error::Error;
use std::ffi::OsStr;
use std::fs;
use std::io::{BufWriter, Write};
use std::path::Path;
use std::process::ExitCode;

use stego_next::juniward::distortions;
use stego_next::model::BLOCK;

mod support {
    pub mod args;
    pub mod input;
    pub mod plane;
    pub mod raw;
}

use support::args::{arguments, exit, parse};
use support::plane::read_plane;

const USAGE: &str = "usage: photo_costs Y.bin ROWS COLS QT.bin OUT.bin [all]";

fn main() -> ExitCode {
    exit("photo_costs", run())
}

fn run() -> Result<(), Box<dyn Error>> {
    let args = arguments();
    let (y, rows, cols, qt, out, every_ac) = match args.as_slice() {
        [y, rows, cols, qt, out] => (y, rows, cols, qt, out, false),
        [y, rows, cols, qt, out, all] if all == "all" => (y, rows, cols, qt, out, true),
        _ => return Err(USAGE.into()),
    };
    let (rows, cols): (usize, usize) = (parse("ROWS", rows)?, parse("COLS", cols)?);
    let plane = read_plane("Y.bin", Path::new(y), rows, cols, Path::new(qt))?;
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
    write_map(out, &all)
        .map_err(|error| format!("OUT.bin {}: {error}", Path::new(out).display()).into())
}

/// Writes the costs as float32 LE to `OUT.part`, then renames it to `out`.
fn write_map(out: &OsStr, values: &[f32]) -> std::io::Result<()> {
    let mut temporary = out.to_os_string();
    temporary.push(".part");
    let mut writer = BufWriter::new(fs::File::create(&temporary)?);
    for value in values {
        writer.write_all(&value.to_le_bytes())?;
    }
    writer.into_inner().map_err(|error| error.into_error())?;
    fs::rename(temporary, out)
}
