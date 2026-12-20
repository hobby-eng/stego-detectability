//! Embeds random messages into 512x512 luminance tiles for the first stage of the research
//! comparison of embedding methods by detectability.
//!
//! Reads `DATA/tiles/<tile>.npy` (int16, 64x64x8x8 quantized luminance coefficients, jpeglib's
//! layout) and `<tile>.qt.npy` (int16, 8x8). Writes `OUT/<method>-<payload>/<tile>.npy`: one int32
//! code per changed coefficient, `index << 1 | (delta == +1)`, index into the C-order tile.
//!
//! Methods:
//! - `lsbr`: the current module's principle: the least significant bit of |q| replaced on
//!   coefficients with |q| >= 2 (2<->3, 4<->5, ...), binary STC, J-UNIWARD cost of that move;
//! - `juniward-nz`, `jmipod-nz`: +-1 ternary STC on the same coefficients (no zero made or lost);
//! - `juniward`, `jmipod`: +-1 ternary STC on every AC coefficient, as in the papers;
//! - `jcrfw`: J-CRFW (Pan et al. 2024) costs, +-1 on every AC coefficient, its heavy zigzag modes
//!   chosen from the quantization table (`FrequencyProfile::Auto`: 3 at quality 95).
//!
//! The payload is in bits per nonzero AC coefficient of the tile. Messages are random bits seeded
//! by the tile, method and payload. Synthetic research data only; nothing here is a product.
//!
//! cargo run --release --example tile_embed -- DATA OUT METHODS PAYLOADS TILES-FILE
//! (METHODS and PAYLOADS comma-separated; TILES-FILE one tile name per line)

use std::error::Error;
use std::fs;
use std::io::Write;
use std::path::Path;
use std::process::ExitCode;

use stego_next::jcrfw::JCrfw;
use stego_next::jmipod::JMiPod;
use stego_next::juniward::JUniward;
use stego_next::model::{BLOCK, CostModel, DctPlane, Permitted};
use stego_next::policy::{ZeroRule, permitted};
use stego_next::stc::{Code, binary_embed, columns, ternary_embed};

const BLOCKS: usize = 64;
/// The longest NPY header read: NumPy pads headers to 64 bytes, far below this.
const NPY_HEADER: u64 = 65_536;
/// The longest list of tiles read.
const TILES_BYTES: u64 = 64 << 20;

mod support {
    pub mod args;
    pub mod input;
    pub mod npy;
}

use support::args::{arguments, exit, parse};
use support::input::{coefficient_count, read};

/// An error about `path`, given as `name`: every message names the file it is about.
fn at(name: &str, path: &Path, error: impl std::fmt::Display) -> Box<dyn Error> {
    format!("{name} {}: {error}", path.display()).into()
}

/// An int16 NPY file of `shape` (`count` values), refused before reading when its size cannot be
/// the values plus a header.
fn read_npy_i16(path: &Path, shape: &[usize], count: usize) -> Result<Vec<i16>, Box<dyn Error>> {
    let data = 2 * count as u64;
    let bytes = read("NPY tile", path, data + 10, data + 12 + NPY_HEADER)?;
    support::npy::npy_i16(&bytes, shape)
        .map_err(|error| format!("{}: {error}", path.display()).into())
}

fn write_npy_i32(path: &Path, values: &[i32]) -> Result<(), Box<dyn Error>> {
    let mut header = format!(
        "{{'descr': '<i4', 'fortran_order': False, 'shape': ({},), }}",
        values.len()
    );
    while (10 + header.len() + 1) % 64 != 0 {
        header.push(' ');
    }
    header.push('\n');
    let mut out = Vec::with_capacity(10 + header.len() + values.len() * 4);
    out.extend_from_slice(b"\x93NUMPY\x01\x00");
    out.extend_from_slice(&u16::try_from(header.len())?.to_le_bytes());
    out.extend_from_slice(header.as_bytes());
    for value in values {
        out.extend_from_slice(&value.to_le_bytes());
    }
    let temporary = path.with_extension(format!("{}.part", std::process::id()));
    let mut file = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&temporary)
        .map_err(|error| at("output", &temporary, error))?;
    let result = file.write_all(&out);
    drop(file);
    if let Err(error) = result.and_then(|()| fs::rename(&temporary, path)) {
        let _ = fs::remove_file(&temporary);
        return Err(at("output", path, error));
    }
    Ok(())
}

/// FNV-1a of `text`, a seed that does not depend on the process.
fn seed_of(text: &str) -> u64 {
    text.bytes().fold(0xcbf2_9ce4_8422_2325, |hash, byte| {
        (hash ^ u64::from(byte)).wrapping_mul(0x0100_0000_01b3)
    })
}

fn bits(count: usize, seed: u64) -> Vec<u8> {
    let mut state = seed | 1;
    (0..count)
        .map(|_| {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            (state & 1) as u8
        })
        .collect()
}

fn plane_of(data: &Path, tile: &str) -> Result<DctPlane, Box<dyn Error>> {
    let raw_file = data.join(format!("{tile}.npy"));
    let raw_file = raw_file
        .canonicalize()
        .map_err(|error| at("NPY tile", &raw_file, error))?;
    let table_file = data.join(format!("{tile}.qt.npy"));
    let table_file = table_file
        .canonicalize()
        .map_err(|error| at("NPY table", &table_file, error))?;
    if raw_file.parent() != Some(data) || table_file.parent() != Some(data) {
        return Err("tile input escapes the tile directory".into());
    }
    let raw = read_npy_i16(
        &raw_file,
        &[BLOCKS, BLOCKS, 8, 8],
        coefficient_count(BLOCKS, BLOCKS)?,
    )?;
    let qt = read_npy_i16(&table_file, &[8, 8], BLOCK)?;
    let mut quant = [0_u16; BLOCK];
    for (step, value) in quant.iter_mut().zip(&qt) {
        *step = u16::try_from(*value)?;
    }
    // jpeglib's (row, col, u, v) C order is the plane's block-major natural order already.
    let plane = DctPlane {
        blocks_wide: BLOCKS,
        blocks_high: BLOCKS,
        coefficients: raw,
        quant,
    };
    plane.validate().map_err(|e| format!("{tile}: {e:?}"))?;
    Ok(plane)
}

/// The changes of one method at one payload: (index, delta) pairs.
fn embed(
    plane: &DctPlane,
    method: &str,
    payload_bits: usize,
    seed: u64,
) -> Result<Vec<(usize, i32)>, Box<dyn Error>> {
    let all: Vec<usize> = (0..plane.coefficients.len())
        .filter(|i| i % BLOCK != 0)
        .collect();
    let jcrfw = JCrfw::default();
    let (model, rule): (&dyn CostModel, ZeroRule) = match method {
        "lsbr" | "juniward-nz" => (&JUniward, ZeroRule::NoZeros),
        "juniward" => (&JUniward, ZeroRule::Unrestricted),
        "jmipod-nz" => (&JMiPod, ZeroRule::NoZeros),
        "jmipod" => (&JMiPod, ZeroRule::Unrestricted),
        "jcrfw" => (&jcrfw, ZeroRule::Unrestricted),
        other => return Err(format!("unknown method {other}").into()),
    };
    let rules = permitted(plane, &all, rule).map_err(|e| format!("{e:?}"))?;
    let usable: Vec<usize> = (0..all.len())
        .filter(|&i| rules[i] == Permitted::Both)
        .collect();
    let positions: Vec<usize> = usable.iter().map(|&i| all[i]).collect();
    let capacity = if method == "lsbr" {
        positions.len() as f64
    } else {
        positions.len() as f64 * 3.0_f64.log2()
    };
    if payload_bits as f64 > capacity {
        return Err(stego_next::stc::StcError::Capacity.into());
    }
    let both = vec![Permitted::Both; positions.len()];
    let costs = model
        .costs(plane, &positions, &both, payload_bits as f64)
        .map_err(|e| format!("{e:?}"))?;
    let message = bits(payload_bits, seed);
    let values: Vec<i32> = positions
        .iter()
        .map(|&p| i32::from(plane.coefficients[p]))
        .collect();
    if method == "lsbr" {
        // Toggling the LSB of |q| moves away from zero for an even |q|, toward it for an odd one.
        let moves: Vec<i32> = values
            .iter()
            .map(|&q| {
                let away = q.signum();
                if q.abs() % 2 == 0 { away } else { -away }
            })
            .collect();
        let flip_costs: Vec<f64> = moves
            .iter()
            .zip(costs.plus.iter().zip(&costs.minus))
            .map(|(&step, (&plus, &minus))| if step > 0 { plus } else { minus })
            .collect();
        let cover: Vec<u8> = values.iter().map(|q| (q.abs() % 2) as u8).collect();
        let code = Code::PRODUCT;
        let matrix = columns(cover.len(), code.height(), seed)?;
        let stego = binary_embed(&cover, &flip_costs, &message, &matrix, code)
            .map_err(|e| format!("{e:?}"))?;
        return Ok(cover
            .iter()
            .zip(&stego)
            .enumerate()
            .filter(|(_, (a, b))| a != b)
            .map(|(i, _)| (positions[i], moves[i]))
            .collect());
    }
    let result = ternary_embed(&values, &costs, &message, seed, Code::PRODUCT)
        .map_err(|e| format!("{e:?}"))?;
    Ok(values
        .iter()
        .zip(&result.stego)
        .enumerate()
        .filter(|(_, (a, b))| a != b)
        .map(|(i, (a, b))| (positions[i], b - a))
        .collect())
}

fn completed_output(path: &Path) -> Result<bool, Box<dyn Error>> {
    match path.symlink_metadata() {
        Ok(meta) if meta.is_file() => Ok(true),
        Ok(_) => Err(format!("{}: expected a regular output file", path.display()).into()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(false),
        Err(error) => Err(at("output", path, error)),
    }
}

fn valid_tile(tile: &str) -> bool {
    !tile.is_empty()
        && !matches!(tile, "." | "..")
        && tile
            .bytes()
            .all(|ch| ch.is_ascii_alphanumeric() || matches!(ch, b'_' | b'-' | b'.'))
}

fn main() -> ExitCode {
    exit("tile_embed", run())
}

fn run() -> Result<(), Box<dyn Error>> {
    let args = arguments();
    let [data, out, methods, payloads, tiles_file] = args.as_slice() else {
        return Err("usage: tile_embed DATA OUT METHODS PAYLOADS TILES-FILE".into());
    };
    let (data, out) = (Path::new(data), Path::new(out));
    let methods: String = parse("METHODS", methods)?;
    let payloads: String = parse("PAYLOADS", payloads)?;
    let payloads: Vec<f64> = payloads
        .split(',')
        .map(|rate| {
            rate.parse()
                .map_err(|error| format!("PAYLOADS {rate:?}: {error}"))
        })
        .collect::<Result<_, _>>()?;
    if payloads
        .iter()
        .any(|rate| !rate.is_finite() || *rate <= 0.0)
    {
        return Err("payloads must be finite and positive".into());
    }
    let methods: Vec<&str> = methods.split(',').collect();
    if methods.iter().any(|m| {
        !matches!(
            *m,
            "lsbr" | "juniward" | "juniward-nz" | "jmipod" | "jmipod-nz" | "jcrfw"
        )
    }) {
        return Err("unknown tile embedding method".into());
    }
    let tiles_path = Path::new(tiles_file);
    let tiles = String::from_utf8(read("TILES-FILE", tiles_path, 0, TILES_BYTES)?)
        .map_err(|_| format!("TILES-FILE {}: not UTF-8 text", tiles_path.display()))?;
    let tiles = tiles.lines().map(str::trim).filter(|t| !t.is_empty());
    if !tiles.clone().all(valid_tile) {
        return Err("invalid tile name".into());
    }
    let data = data
        .canonicalize()
        .map_err(|error| at("DATA", data, error))?;
    let tile_root = data.join("tiles");
    let tile_root = tile_root
        .canonicalize()
        .map_err(|error| at("DATA tiles folder", &tile_root, error))?;
    if tile_root.parent() != Some(data.as_path()) {
        return Err("tile directory escapes the data directory".into());
    }
    fs::create_dir_all(out).map_err(|error| at("OUT", out, error))?;
    let out = out.canonicalize().map_err(|error| at("OUT", out, error))?;
    let mut done = 0_usize;
    for tile in tiles {
        let plane = plane_of(&tile_root, tile)?;
        let nonzero_ac = plane
            .coefficients
            .iter()
            .enumerate()
            .filter(|(i, v)| i % BLOCK != 0 && **v != 0)
            .count();
        for method in &methods {
            for &payload in &payloads {
                let folder = out.join(format!("{method}-{payload}"));
                fs::create_dir_all(&folder).map_err(|error| at("OUT folder", &folder, error))?;
                let resolved = folder
                    .canonicalize()
                    .map_err(|error| at("OUT folder", &folder, error))?;
                if resolved != folder {
                    return Err("result directory is a symbolic link".into());
                }
                let target = folder.join(format!("{tile}.npy"));
                let refused = folder.join(format!("{tile}.refused"));
                if completed_output(&target)? || completed_output(&refused)? {
                    continue;
                }
                let payload_bits = (payload * nonzero_ac as f64).round() as usize;
                let seed = seed_of(&format!("{tile}/{method}/{payload}"));
                match embed(&plane, method, payload_bits, seed) {
                    Ok(changes) => {
                        let codes: Vec<i32> = changes
                            .iter()
                            .map(|&(index, delta)| {
                                let index = i32::try_from(index).unwrap_or(i32::MAX);
                                (index << 1) | i32::from(delta > 0)
                            })
                            .collect();
                        write_npy_i32(&target, &codes)?;
                    }
                    Err(error) => {
                        // A payload this method cannot carry is a result, not a stop.
                        let mut file = fs::OpenOptions::new()
                            .write(true)
                            .create_new(true)
                            .open(&refused)
                            .map_err(|error| at("refusal", &refused, error))?;
                        writeln!(file, "{error}")
                            .map_err(|error| at("refusal", &refused, error))?;
                    }
                }
            }
        }
        done += 1;
        if done.is_multiple_of(50) {
            println!("{done} tiles");
        }
    }
    println!("{done} tiles done");
    Ok(())
}
