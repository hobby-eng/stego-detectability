//! AUD-021 bounded proofs for `stego-next` (CHECK-BLD-009 of the major-release audit).
//!
//! The harnesses in `proofs.rs` are compiled only under Kani (`#[cfg(kani)]`) and run one at a
//! time with `cargo kani --harness <name>`. Each states its bounds and what it proves. They call
//! the crate's public API where the logic is reachable through it; private code is proved on a
//! verbatim copy in [`verbatim`], each copy citing the lines it reproduces.
//!
//! The power-of-two rescaling of `binary_embed` uses `f64::log2` and `f64::powi`, which Kani
//! does not model exactly (a harness over counts 1 to 1,024 fails spuriously), so it is checked
//! by the exhaustive test `rescaling_never_overflows` below instead.

pub mod verbatim;

#[cfg(kani)]
mod proofs;

#[cfg(test)]
mod tests {
    use crate::verbatim::retry_scale;

    /// The retry scale `2^-(⌈log2 count⌉ + 1)` keeps `count` costs of at most `f64::MAX` below
    /// `f64::MAX` in sum (`count · scale < 1`), and loses at most two bits (`count · scale >
    /// 1/4`), for every count to 2^20 and every count within 64 of a power of two to 2^62.
    /// `log2` rounds `2^k + 1` down to `k` from `k = 49`, so the product exceeds 1/2 there by
    /// 2^-(k+1): the documented margin is "below `f64::MAX`", not "at most half".
    #[test]
    fn rescaling_never_overflows() {
        let mut counts: Vec<u64> = (1..=1 << 20).collect();
        for k in 20..=62 {
            let power = 1_u64 << k;
            counts.extend((power - 64)..=(power + 64));
        }
        let mut above_half = 0;
        for count in counts {
            let scale = retry_scale(count as usize);
            let product = count as f64 * scale;
            assert!(product < 1.0, "count {count}: {product}");
            assert!(product > 0.25, "count {count}: {product}");
            assert!(f64::MAX * scale * count as f64 <= f64::MAX, "count {count}");
            if product > 0.5 {
                assert!(product < 0.5 + 1e-12, "count {count}: {product}");
                above_half += 1;
            }
        }
        // Counts 2^k + 1 to 2^k + 64 for k = 49 to 62 round their logarithm down.
        assert!(above_half > 0 && above_half <= 14 * 64, "{above_half}");
    }
}
