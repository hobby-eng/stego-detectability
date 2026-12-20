//! Measures the ternary coder against the rate-distortion bound and times J-UNIWARD and the
//! coder on a synthetic 12-megapixel plane. Run with `cargo run --release --example
//! juniward_stc_measure`. Synthetic data only: the numbers show coding loss and speed, not
//! security.

use std::error::Error;
use std::time::Instant;

use stego_next::juniward::JUniward;
use stego_next::model::{BLOCK, CostModel, Costs, DctPlane, Permitted};
use stego_next::policy::{ZeroRule, permitted};
use stego_next::stc::{
    Code, HEIGHT, SEGMENT_BITS, change_probabilities, solve_lambda, ternary_embed, ternary_extract,
};

/// Libjpeg's luminance table at quality 90, natural order.
const QUANT_90: [u16; BLOCK] = [
    3, 2, 2, 3, 5, 8, 10, 12, 2, 2, 3, 4, 5, 12, 12, 11, 3, 3, 3, 5, 8, 11, 14, 11, 3, 3, 4, 6, 10,
    17, 16, 12, 4, 4, 7, 11, 14, 22, 21, 15, 5, 7, 11, 13, 16, 21, 23, 18, 10, 13, 16, 17, 21, 24,
    24, 20, 14, 18, 19, 20, 22, 20, 21, 20,
];

struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self
            .0
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        self.0 >> 11
    }

    fn unit(&mut self) -> f64 {
        (self.next() as f64 + 0.5) / ((1_u64 << 53) as f64)
    }

    /// Laplacian sample with the given scale, rounded.
    fn laplace(&mut self, scale: f64) -> i16 {
        let u = self.unit() - 0.5;
        let magnitude = -scale * (1.0 - 2.0 * u.abs()).ln();
        (magnitude.copysign(u).round() as i16).clamp(-1023, 1023)
    }
}

fn bound(costs: &Costs, bits: f64) -> Result<(f64, f64), Box<dyn Error>> {
    let lambda = solve_lambda(costs, bits).map_err(|e| format!("{e:?}"))?;
    let (mut distortion, mut changes) = (0.0, 0.0);
    for (&p, &m) in costs.plus.iter().zip(&costs.minus) {
        let [up, down] = change_probabilities(lambda, p, m).map_err(|e| format!("{e:?}"))?;
        if up > 0.0 {
            distortion += up * p;
        }
        if down > 0.0 {
            distortion += down * m;
        }
        changes += up + down;
    }
    Ok((distortion, changes))
}

fn coding_loss(rng: &mut Rng) -> Result<(), Box<dyn Error>> {
    let n = 200_000;
    let cover: Vec<i32> = (0..n).map(|_| i32::from(rng.laplace(4.0))).collect();
    let plus: Vec<f64> = (0..n)
        .map(|_| (2.0 * (rng.unit() - 0.5) * 3.0).exp())
        .collect();
    let minus: Vec<f64> = plus.iter().map(|p| p * (0.7 + 0.6 * rng.unit())).collect();
    let costs = Costs { plus, minus };
    println!("coding loss, {n} elements, log-uniform asymmetric costs");
    println!("segment  bits/element  distortion/bound  changes/bound  layers");
    for segment in [SEGMENT_BITS, usize::MAX] {
        let code = Code::new(HEIGHT, segment).map_err(|e| format!("{e:?}"))?;
        for rate in [0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8] {
            let bits = (rate * n as f64) as usize;
            let message: Vec<u8> = (0..bits).map(|_| (rng.next() & 1) as u8).collect();
            let label = if segment == usize::MAX {
                "whole".to_owned()
            } else {
                segment.to_string()
            };
            let Ok(result) = ternary_embed(&cover, &costs, &message, 11, code) else {
                println!("{label:>7}  {rate:>12}  could not embed");
                continue;
            };
            if ternary_extract(&result.stego, result.layer_bits, 11, code)? != message {
                return Err("round trip failed".into());
            }
            let (distortion, changes) = bound(&costs, bits as f64)?;
            println!(
                "{label:>7}  {rate:>12}  {:>16.3}  {:>13.3}  {:?}",
                result.distortion / distortion,
                result.changes as f64 / changes,
                result.layer_bits
            );
        }
    }
    Ok(())
}

fn speed(rng: &mut Rng) -> Result<(), Box<dyn Error>> {
    let (blocks_wide, blocks_high) = (500, 375);
    let mut coefficients = Vec::with_capacity(blocks_wide * blocks_high * BLOCK);
    for _ in 0..blocks_wide * blocks_high {
        for mode in 0..BLOCK {
            let frequency = (mode / 8 + mode % 8) as f64;
            let scale = if mode == 0 {
                30.0
            } else {
                6.0 / (1.0 + frequency)
            };
            coefficients.push(rng.laplace(scale));
        }
    }
    let plane = DctPlane {
        blocks_wide,
        blocks_high,
        coefficients,
        quant: QUANT_90,
    };
    let positions: Vec<usize> = (0..plane.coefficients.len())
        .filter(|i| i % BLOCK != 0)
        .collect();
    let start = Instant::now();
    let rules = permitted(&plane, &positions, ZeroRule::NoZeros)?;
    let costs = JUniward.costs(&plane, &positions, &rules, 0.0)?;
    println!(
        "\nJ-UNIWARD, 4000x3000 luma, {} AC positions: {:.2} s",
        positions.len(),
        start.elapsed().as_secs_f64()
    );
    let usable: Vec<usize> = (0..positions.len())
        .filter(|&i| rules[i] == Permitted::Both)
        .collect();
    let cover: Vec<i32> = usable
        .iter()
        .map(|&i| i32::from(plane.coefficients[positions[i]]))
        .collect();
    let sub = Costs {
        plus: usable.iter().map(|&i| costs.plus[i]).collect(),
        minus: usable.iter().map(|&i| costs.minus[i]).collect(),
    };
    let bits = (0.05 * (usable.len() as f64)) as usize;
    let message: Vec<u8> = (0..bits).map(|_| (rng.next() & 1) as u8).collect();
    let start = Instant::now();
    let result =
        ternary_embed(&cover, &sub, &message, 3, Code::PRODUCT).map_err(|e| format!("{e:?}"))?;
    println!(
        "ternary STC, {} usable coefficients (|q|>=2), {bits} bits: {:.2} s, {} changes, layers {:?}",
        usable.len(),
        start.elapsed().as_secs_f64(),
        result.changes,
        result.layer_bits
    );
    Ok(())
}

fn main() -> Result<(), Box<dyn Error>> {
    let mut rng = Rng(2026);
    coding_loss(&mut rng)?;
    speed(&mut rng)
}
