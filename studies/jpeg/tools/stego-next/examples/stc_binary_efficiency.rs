//! Binary STC embedding efficiency on the constant profile against the bound α / h⁻¹(α).

use stego_next::stc::{HEIGHT, SEGMENT_BITS, binary_embed, columns};

fn entropy(p: f64) -> f64 {
    -p * p.log2() - (1.0 - p) * (1.0 - p).log2()
}

fn inverse_entropy(alpha: f64) -> f64 {
    let (mut low, mut high) = (0.0, 0.5);
    for _ in 0..100 {
        let mid = 0.5 * (low + high);
        if entropy(mid) < alpha {
            low = mid
        } else {
            high = mid
        }
    }
    low
}

fn main() -> Result<(), stego_next::stc::StcError> {
    let mut state = 7_u64;
    let mut bit = move || {
        state = state
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        ((state >> 33) & 1) as u8
    };
    let n = 100_000;
    println!("segment  alpha  efficiency  bound  loss");
    for segment in [SEGMENT_BITS, usize::MAX] {
        for alpha in [0.5, 0.25, 0.1, 0.05] {
            let m = (alpha * n as f64) as usize;
            let cover: Vec<u8> = (0..n).map(|_| bit()).collect();
            let message: Vec<u8> = (0..m).map(|_| bit()).collect();
            let costs = vec![1.0; n];
            let Ok(stego) = binary_embed(
                &cover,
                &costs,
                &message,
                &columns(n, HEIGHT, 1)?,
                HEIGHT,
                segment,
            ) else {
                println!("failed");
                continue;
            };
            let changes = stego.iter().zip(&cover).filter(|(a, b)| a != b).count();
            let e = m as f64 / changes as f64;
            let bound = alpha / inverse_entropy(alpha);
            let label = if segment == usize::MAX {
                "whole".to_owned()
            } else {
                segment.to_string()
            };
            println!(
                "{label:>7}  {alpha:>5}  {e:>10.3}  {bound:>5.3}  {:>4.1}%",
                100.0 * (1.0 - e / bound)
            );
        }
    }
    Ok(())
}
