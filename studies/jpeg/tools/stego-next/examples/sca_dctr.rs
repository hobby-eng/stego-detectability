//! DCTR and SCA-DCTR features of many 512 x 512 windows of one photo (judges D and E of protocol 3.4,
//! tmp/real-stego): the Rust form of `tmp/real-stego/server/dctr_fast.py`, which matches sealwatch's
//! DCTR and a transcription of DDE Lab's SCA_DCTR.m (Denemark, Boroumand, Fridrich, IEEE TIFS 11(8),
//! 2016). Public photos only.
//!
//! sca_dctr PIXELS.bin HEIGHT WIDTH STEP CORNERS.txt OUT.bin [BETA.bin QT.bin]
//! - PIXELS.bin: float64 LE luminance decompressed without rounding or clipping, minus 128 (the input
//!   of DDE Lab's DCTR.m and SCA_DCTR.m and of sealwatch's extract_from_file), HEIGHT x WIDTH, row-major.
//! - STEP: DCTR's quantization step of the photo's quality.
//! - CORNERS.txt: one window per line, "ROW COL" in blocks (top-left), whole windows inside the photo.
//! - BETA.bin and QT.bin: SCA-DCTR. Float32 LE change probabilities (HEIGHT/8, WIDTH/8, 8, 8), as
//!   `stego-lab selection` writes them, and the 64 int16 LE luminance quantization steps. Without them: DCTR.
//! - OUT.bin: float32 LE, one row of 64 x 25 x 5 = 8,000 features per window, in sealwatch's order.
//!
//! Residuals: the pixels convolved ("valid") with each 8 x 8 DCT basis pattern (separable), divided by
//! STEP, rounded half away from zero with sealwatch's tolerance (a value within 5.00001e-6 of a half
//! counts as a half), magnitudes truncated at 4. SCA weight of a residual: the square root of the map
//! "sum over DCT modes of beta * Q * |basis|", laid out block by block, convolved with the absolute
//! pattern. Each of the 25 merged phase groups of a mode is a histogram normalised by its total
//! (count, or weight).
use std::error::Error;
use std::fs;

type Res<T> = Result<T, Box<dyn Error>>;

const T: usize = 4;
mod support {
    pub mod raw;
}

use support::raw::{WINDOW, values, window_corners};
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

/// Vertical "valid" convolution of a (h, w) plane with an 8-tap kernel: (h - 7, w).
fn conv_rows(x: &[f64], h: usize, w: usize, k: &[f64; 8]) -> Vec<f64> {
    let mut out = vec![0.0; (h - 7) * w];
    for i in 0..h - 7 {
        let row = &mut out[i * w..(i + 1) * w];
        for (t, &kt) in k.iter().rev().enumerate() {
            let src = &x[(i + t) * w..(i + t + 1) * w];
            for (o, &s) in row.iter_mut().zip(src) {
                *o += s * kt;
            }
        }
    }
    out
}

/// Horizontal "valid" convolution of a (h, w) plane with an 8-tap kernel: (h, w - 7).
fn conv_cols(x: &[f64], h: usize, w: usize, k: &[f64; 8]) -> Vec<f64> {
    let wo = w - 7;
    let mut out = vec![0.0; h * wo];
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
    out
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
fn spatial(beta: &[f32], qt: &[i16], h: usize, w: usize, a: &[[f64; 8]; 8]) -> Vec<f64> {
    let (rows, cols) = (h / 8, w / 8);
    let mut out = vec![0.0; h * w];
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
    out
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
        .ok_or("too many feature windows")?;
    let mut feats = Vec::new();
    feats.try_reserve_exact(count)?;
    feats.resize(count, 0.0_f32);
    for mr in 0..8 {
        let xv = conv_rows(x, h, w, &a[mr]);
        let sv = weights_map.map(|s| conv_rows(s, h, w, &abs_a[mr]));
        for mc in 0..8 {
            let r: Vec<u8> = conv_cols(&xv, hv, w, &a[mc])
                .into_iter()
                .map(|v| quantized(v, step))
                .collect();
            let q: Option<Vec<f64>> = sv.as_ref().map(|s| {
                conv_cols(s, hv, w, &abs_a[mc])
                    .into_iter()
                    .map(|v| v.max(0.0).sqrt())
                    .collect()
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

fn main() -> Res<()> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let (pix, h, w, step, corners, out, sca) = match args.as_slice() {
        [p, h, w, s, c, o] => (p, h, w, s, c, o, None),
        [p, h, w, s, c, o, b, q] => (p, h, w, s, c, o, Some((b, q))),
        _ => return Err(
            "usage: sca_dctr PIXELS.bin HEIGHT WIDTH STEP CORNERS.txt OUT.bin [BETA.bin QT.bin]"
                .into(),
        ),
    };
    let (h, w): (usize, usize) = (h.parse()?, w.parse()?);
    let step: f64 = step.parse()?;
    if !step.is_finite() || step <= 0.0 {
        return Err("STEP must be finite and positive".into());
    }
    let x = values(&fs::read(pix)?, f64::from_le_bytes)?;
    if Some(x.len()) != h.checked_mul(w)
        || h < WINDOW
        || w < WINDOW
        || h % 8 != 0
        || w % 8 != 0
        // An 8x8 IDCT over signed 16-bit coefficients and positive 16-bit quantizers
        // is bounded by 8 * 32768^2, including the level shift within this rounded limit.
        || x.iter().any(|value| !(-1.0e10..=1.0e10).contains(value))
    {
        return Err(
            "invalid JPEG pixel values or dimensions (whole blocks of at least one window required)"
                .into(),
        );
    }
    let places = window_corners(&fs::read_to_string(corners)?, h, w)?;
    let weights_map = match sca {
        Some((b, q)) => {
            let beta = values(&fs::read(b)?, f32::from_le_bytes)?;
            let qt = values(&fs::read(q)?, i16::from_le_bytes)?;
            if beta.len() != x.len()
                || qt.len() != 64
                || beta.iter().any(|value| !(0.0..=1.0).contains(value))
                || qt.iter().any(|value| *value <= 0)
            {
                return Err("invalid selection probabilities or quantization table".into());
            }
            Some(spatial(&beta, &qt, h, w, &dct_matrix()))
        }
        None => None,
    };
    let feats = features(&x, h, w, step, &places, weights_map.as_deref())?;
    let bytes: Vec<u8> = feats.iter().flat_map(|v| v.to_le_bytes()).collect();
    let temporary = format!("{out}.part");
    fs::write(&temporary, bytes)?;
    fs::rename(temporary, out)?;
    Ok(())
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
        let map = spatial(&beta, &qt, WINDOW, WINDOW, &dct_matrix());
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
