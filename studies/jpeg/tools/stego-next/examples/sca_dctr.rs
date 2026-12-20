//! DCTR and SCA-DCTR features of many 512 x 512 windows of one photo (judges D and E of the
//! protocol, section 3.4): the Rust form of `studies/jpeg/server/dctr_fast.py`, which matches
//! sealwatch's DCTR and a transcription of DDE Lab's SCA_DCTR.m (Denemark, Boroumand, Fridrich,
//! IEEE TIFS 11(8), 2016). Public photos only.
//!
//! sca_dctr PIXELS.bin HEIGHT WIDTH STEP CORNERS.txt OUT.bin [BETA.bin QT.bin]
//! - PIXELS.bin: float64 LE luminance decompressed without rounding or clipping, minus 128 (the input
//!   of DDE Lab's DCTR.m and SCA_DCTR.m and of sealwatch's extract_from_file), HEIGHT x WIDTH, row-major.
//! - STEP: DCTR's quantization step of the photo's quality.
//! - CORNERS.txt: one window per line, "ROW COL" in blocks (top-left), whole windows inside the photo,
//!   no more than the photo's distinct windows.
//! - BETA.bin and QT.bin: SCA-DCTR. Float32 LE change probabilities (HEIGHT/8, WIDTH/8, 8, 8), as
//!   `stego-lab selection` writes them, and the 64 int16 LE luminance quantization steps. Without them: DCTR.
//! - OUT.bin: float32 LE, one row of 64 x 25 x 5 = 8,000 features per window, in sealwatch's order.
//!
//! A refused input ends with exit status 1 and a message that names the argument or file, the line
//! of a corner, and the expected and actual sizes; nothing is written then. Memory for the photo,
//! its working planes and the features is reserved fallibly, so a photo or window list too large
//! for the machine ends the same way.
//!
//! Residuals: the pixels convolved ("valid") with each 8 x 8 DCT basis pattern (separable), divided by
//! STEP, rounded half away from zero with sealwatch's tolerance (a value within 5.00001e-6 of a half
//! counts as a half), magnitudes truncated at 4. SCA weight of a residual: the square root of the map
//! "sum over DCT modes of beta * Q * |basis|", laid out block by block, convolved with the absolute
//! pattern. Each of the 25 merged phase groups of a mode is a histogram normalised by its total
//! (count, or weight).
use std::error::Error;
use std::ffi::OsStr;
use std::fs;
use std::io::{BufWriter, Write};
use std::path::Path;
use std::process::ExitCode;

type Res<T> = Result<T, Box<dyn Error>>;

const T: usize = 4;
mod support {
    pub mod args;
    pub mod input;
    pub mod raw;
    pub mod windows;
}

use support::args::{arguments, exit, parse};
use support::input::{coefficient_count, read};
use support::raw::values;
use support::windows::{WINDOW, corners_size, window_corners};

const USAGE: &str =
    "usage: sca_dctr PIXELS.bin HEIGHT WIDTH STEP CORNERS.txt OUT.bin [BETA.bin QT.bin]";
/// An 8x8 IDCT over signed 16-bit coefficients and positive 16-bit quantizers is bounded by
/// 8 * 32768^2, including the level shift, within this rounded limit.
const PIXEL_LIMIT: f64 = 1.0e10;
const VALID: usize = WINDOW - 7;
/// np.isclose(frac, 0.5) with numpy's default tolerances, as sealwatch rounds.
const HALF: f64 = 0.5 - (1e-8 + 1e-5 * 0.5);

fn dct_matrix() -> [[f64; 8]; 8] {
    let mut m = [[0.0; 8]; 8];
    for (row, line) in m.iter_mut().enumerate() {
        for (col, value) in line.iter_mut().enumerate() {
            *value =
                0.5 * (std::f64::consts::PI * (2.0 * col as f64 + 1.0) * row as f64 / 16.0).cos();
            if row == 0 {
                *value /= 2f64.sqrt();
            }
        }
    }
    m
}

/// The 25 groups of residual phases merged by symmetry (sealwatch's order).
fn groups() -> Vec<Vec<(usize, usize)>> {
    let mut out = Vec::new();
    for i in 0..5usize {
        for j in 0..5usize {
            let mut g: Vec<(usize, usize)> = Vec::new();
            for c in [(i, j), (i, 8 - j), (8 - i, j), (8 - i, 8 - j)] {
                if c.0 < 8 && c.1 < 8 && !g.contains(&c) {
                    g.push(c);
                }
            }
            out.push(g);
        }
    }
    out
}

/// `len` zeros, reserved fallibly: a photo too large for the memory ends in an error, not an
/// abort.
fn zeros(len: usize) -> Res<Vec<f64>> {
    let mut out = Vec::new();
    out.try_reserve_exact(len)?;
    out.resize(len, 0.0);
    Ok(out)
}

/// Vertical "valid" convolution of a (h, w) plane with an 8-tap kernel: (h - 7, w).
fn conv_rows(x: &[f64], h: usize, w: usize, k: &[f64; 8]) -> Res<Vec<f64>> {
    let mut out = zeros((h - 7) * w)?;
    for i in 0..h - 7 {
        let row = &mut out[i * w..(i + 1) * w];
        for (t, &kt) in k.iter().rev().enumerate() {
            let src = &x[(i + t) * w..(i + t + 1) * w];
            for (o, &s) in row.iter_mut().zip(src) {
                *o += s * kt;
            }
        }
    }
    Ok(out)
}

/// Horizontal "valid" convolution of a (h, w) plane with an 8-tap kernel: (h, w - 7).
fn conv_cols(x: &[f64], h: usize, w: usize, k: &[f64; 8]) -> Res<Vec<f64>> {
    let wo = w - 7;
    let mut out = zeros(h * wo)?;
    for i in 0..h {
        let src = &x[i * w..(i + 1) * w];
        let row = &mut out[i * wo..(i + 1) * wo];
        for (j, o) in row.iter_mut().enumerate() {
            let mut sum = 0.0;
            for (t, &kt) in k.iter().rev().enumerate() {
                sum += src[j + t] * kt;
            }
            *o = sum;
        }
    }
    Ok(out)
}

fn quantized(r: f64, step: f64) -> u8 {
    let a = (r / step).abs();
    let lo = a.floor();
    let v = lo + if a - lo >= HALF { 1.0 } else { 0.0 };
    #[expect(
        clippy::cast_possible_truncation,
        clippy::cast_sign_loss,
        reason = "clamped to 0..=4 first"
    )]
    let q = v.min(T as f64) as u8;
    q
}

/// The SCA map of the whole photo: per pixel, sum over DCT modes of beta * Q * |basis|.
fn spatial(beta: &[f32], qt: &[i16], h: usize, w: usize, a: &[[f64; 8]; 8]) -> Res<Vec<f64>> {
    let (rows, cols) = (h / 8, w / 8);
    let mut out = zeros(h * w)?;
    for br in 0..rows {
        for bc in 0..cols {
            let block = &beta[(br * cols + bc) * 64..(br * cols + bc + 1) * 64];
            for y in 0..8 {
                for x in 0..8 {
                    let mut s = 0.0;
                    for k in 0..8 {
                        for l in 0..8 {
                            s += f64::from(block[k * 8 + l])
                                * f64::from(qt[k * 8 + l])
                                * (a[k][y] * a[l][x]).abs();
                        }
                    }
                    out[(br * 8 + y) * w + bc * 8 + x] = s;
                }
            }
        }
    }
    Ok(out)
}

/// One mode's histograms of every window: residual codes `r` and weights `q` over a (h - 7, w - 7) plane.
fn histograms(
    r: &[u8],
    q: Option<&[f64]>,
    wv: usize,
    places: &[(usize, usize)],
    mode: usize,
    groups: &[Vec<(usize, usize)>],
    feats: &mut [f32],
) {
    for (k, &(y0, x0)) in places.iter().enumerate() {
        let mut counts = [[[0.0f64; T + 1]; 8]; 8];
        for (rs, by_row) in counts.iter_mut().enumerate() {
            for (cs, bins) in by_row.iter_mut().enumerate() {
                for i in (rs..VALID).step_by(8) {
                    let base = (y0 + i) * wv + x0;
                    for j in (cs..VALID).step_by(8) {
                        bins[usize::from(r[base + j])] += q.map_or(1.0, |q| q[base + j]);
                    }
                }
            }
        }
        for (g, phases) in groups.iter().enumerate() {
            let mut acc = [0.0f64; T + 1];
            for &(rs, cs) in phases {
                for (s, c) in acc.iter_mut().zip(counts[rs][cs]) {
                    *s += c;
                }
            }
            let total: f64 = acc.iter().sum();
            let at = ((k * 64 + mode) * 25 + g) * (T + 1);
            for (slot, &s) in feats[at..at + T + 1].iter_mut().zip(&acc) {
                #[expect(
                    clippy::cast_possible_truncation,
                    reason = "features are stored as float32"
                )]
                let value = if total > 0.0 { (s / total) as f32 } else { 0.0 };
                *slot = value;
            }
        }
    }
}

/// DCTR (no `weights_map`) or SCA-DCTR features of the windows at `places` (pixel offsets).
fn features(
    x: &[f64],
    h: usize,
    w: usize,
    step: f64,
    places: &[(usize, usize)],
    weights_map: Option<&[f64]>,
) -> Res<Vec<f32>> {
    let a = dct_matrix();
    let abs_a: Vec<[f64; 8]> = a.iter().map(|row| row.map(f64::abs)).collect();
    let groups = groups();
    let (hv, wv) = (h - 7, w - 7);
    let count = places
        .len()
        .checked_mul(64 * 25 * (T + 1))
        .ok_or("the windows' features exceed the address space")?;
    let mut feats = Vec::new();
    feats.try_reserve_exact(count)?;
    feats.resize(count, 0.0_f32);
    for mr in 0..8 {
        let xv = conv_rows(x, h, w, &a[mr])?;
        let sv = weights_map
            .map(|s| conv_rows(s, h, w, &abs_a[mr]))
            .transpose()?;
        for mc in 0..8 {
            let residuals = conv_cols(&xv, hv, w, &a[mc])?;
            let mut r: Vec<u8> = Vec::new();
            r.try_reserve_exact(residuals.len())?;
            r.extend(residuals.into_iter().map(|v| quantized(v, step)));
            let q: Option<Vec<f64>> = sv
                .as_ref()
                .map(|s| conv_cols(s, hv, w, &abs_a[mc]))
                .transpose()?
                .map(|mut weights| {
                    weights.iter_mut().for_each(|v| *v = v.max(0.0).sqrt());
                    weights
                });
            histograms(
                &r,
                q.as_deref(),
                wv,
                places,
                mr * 8 + mc,
                &groups,
                &mut feats,
            );
        }
    }
    Ok(feats)
}

fn main() -> ExitCode {
    exit("sca_dctr", run())
}

fn run() -> Res<()> {
    let args = arguments();
    let (pix, h, w, step, corners, out, sca) = match args.as_slice() {
        [p, h, w, s, c, o] => (p, h, w, s, c, o, None),
        [p, h, w, s, c, o, b, q] => (p, h, w, s, c, o, Some((b, q))),
        _ => return Err(USAGE.into()),
    };
    let (h, w): (usize, usize) = (parse("HEIGHT", h)?, parse("WIDTH", w)?);
    let step: f64 = parse("STEP", step)?;
    if !step.is_finite() || step <= 0.0 {
        return Err(format!("STEP {step} is not finite and positive").into());
    }
    let pixels = dimensions(h, w)?;
    // The corners first: a list longer than the photo's windows is refused before the plane, and
    // before any memory in proportion to it, is taken.
    let path = Path::new(corners);
    let text = String::from_utf8(read("CORNERS.txt", path, 0, corners_size(h, w))?)
        .map_err(|_| format!("CORNERS.txt {}: not UTF-8 text", path.display()))?;
    let places = window_corners(&text, h, w)
        .map_err(|error| format!("CORNERS.txt {}: {error}", path.display()))?;
    let x = plane_values("PIXELS.bin", pix, pixels, f64::from_le_bytes)?;
    if let Some((i, value)) = x.iter().enumerate().find(|(_, value)| !value.is_finite()) {
        return Err(format!("PIXELS.bin: pixel {i} is {value}, not finite").into());
    }
    if let Some((i, value)) = x
        .iter()
        .enumerate()
        .find(|(_, value)| !(-PIXEL_LIMIT..=PIXEL_LIMIT).contains(*value))
    {
        return Err(format!(
            "PIXELS.bin: pixel {i} is {value}, beyond any JPEG's ±{PIXEL_LIMIT:e}"
        )
        .into());
    }
    let weights_map = match sca {
        Some((b, q)) => {
            let beta = plane_values("BETA.bin", b, pixels, f32::from_le_bytes)?;
            if let Some((i, value)) = beta
                .iter()
                .enumerate()
                .find(|(_, value)| !(0.0..=1.0).contains(*value))
            {
                return Err(format!("BETA.bin: value {i} is {value}, not a probability").into());
            }
            let qt = plane_values("QT.bin", q, 64, i16::from_le_bytes)?;
            if let Some((i, value)) = qt.iter().enumerate().find(|(_, value)| **value <= 0) {
                return Err(format!("QT.bin: step {i} is {value}, not positive").into());
            }
            let map = spatial(&beta, &qt, h, w, &dct_matrix())
                .map_err(|error| format!("BETA.bin: the selection map: {error}"))?;
            Some(map)
        }
        None => None,
    };
    let feats = features(&x, h, w, step, &places, weights_map.as_deref()).map_err(|error| {
        let windows = if places.len() == 1 {
            "window"
        } else {
            "windows"
        };
        format!(
            "the features of {} {windows} of a {h} × {w} photo: {error}",
            places.len()
        )
    })?;
    write_features(out, &feats)
        .map_err(|error| format!("OUT.bin {}: {error}", Path::new(out).display()).into())
}

/// The pixels of an `h × w` photo: whole blocks, at least one window on each side, and no more
/// than a JPEG file can describe.
fn dimensions(h: usize, w: usize) -> Res<usize> {
    for (name, value) in [("HEIGHT", h), ("WIDTH", w)] {
        if value < WINDOW {
            return Err(format!("{name} {value} is below the {WINDOW}-pixel window").into());
        }
        if value % 8 != 0 {
            return Err(format!("{name} {value} is not a multiple of 8 (whole blocks)").into());
        }
    }
    coefficient_count(h / 8, w / 8).map_err(|error| format!("HEIGHT × WIDTH: {error}").into())
}

/// `count` values of `WIDTH` bytes from the file `path`, given as argument `name`, whose size is
/// checked before it is read.
fn plane_values<const WIDTH: usize, V>(
    name: &str,
    path: &OsStr,
    count: usize,
    decode: impl Fn([u8; WIDTH]) -> V,
) -> Res<Vec<V>> {
    let bytes = (count as u64).saturating_mul(WIDTH as u64);
    values(&read(name, Path::new(path), bytes, bytes)?, decode)
        .map_err(|error| format!("{name}: {error}").into())
}

/// Writes the features as float32 LE to `OUT.part`, then renames it to `out`.
fn write_features(out: &OsStr, feats: &[f32]) -> std::io::Result<()> {
    let mut temporary = out.to_os_string();
    temporary.push(".part");
    let mut writer = BufWriter::new(fs::File::create(&temporary)?);
    for value in feats {
        writer.write_all(&value.to_le_bytes())?;
    }
    writer.into_inner().map_err(|error| error.into_error())?;
    fs::rename(temporary, out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rounded_bins_and_weighted_reference_features() -> Res<()> {
        assert_eq!(quantized(0.499_999, 1.0), 1);
        assert_eq!(quantized(-0.499, 1.0), 0);
        assert_eq!(quantized(-2.5, 1.0), 3);
        assert_eq!(quantized(9.0, 1.0), 4);
        let x: Vec<_> = (0..WINDOW * WINDOW)
            .map(|i| (((3 * (i / WINDOW) + 5 * (i % WINDOW)) % 17) as f64 - 8.0) / 4.0)
            .collect();
        let mut beta = vec![0.0; x.len()];
        for (i, block) in beta.chunks_exact_mut(64).enumerate() {
            block[10] = (1 + (3 * (i / 64) + i % 64) % 11) as f32 / 16.0;
        }
        let qt: Vec<i16> = (0..64).map(|i| 1 + i % 7).collect();
        let map = spatial(&beta, &qt, WINDOW, WINDOW, &dct_matrix())?;
        let dctr = features(&x, WINDOW, WINDOW, 1.0, &[(0, 0)], None)?;
        let sca = features(&x, WINDOW, WINDOW, 1.0, &[(0, 0)], Some(&map))?;
        // DCTR from sealwatch. Weighted rows from the project's independent NumPy port
        // of the DDE Lab reference, with the same synthetic input.
        for (i, d, s) in [
            (0, 0.882_568_36, 0.882_407_8),
            (31, 0.117_598_89, 0.117_638),
            (155, 0.823_570_2, 0.823_622_8),
            (496, 0.293_776_78, 0.293_646_72),
            (527, 0.117_683_53, 0.117_619_44),
            (1085, 0.823_444_2, 0.823_411_17),
        ] {
            assert!((dctr[i] - d).abs() < 2.0e-7, "DCTR feature {i}");
            assert!((sca[i] - s).abs() < 2.0e-7, "SCA-DCTR feature {i}");
        }
        Ok(())
    }
}
