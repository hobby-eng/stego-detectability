//! The SplitMix64 output function (Steele, Lea and Flood, "Fast splittable pseudorandom number
//! generators", OOPSLA 2014), from which the coders derive their keyed matrix columns.

/// The SplitMix64 increment: 2^64 divided by the golden ratio, rounded to an odd number.
pub(crate) const GOLDEN: u64 = 0x9E37_79B9_7F4A_7C15;

/// The SplitMix64 output function: a bijection of `u64` in which every input bit reaches every
/// output bit.
pub(crate) fn mix(mut z: u64) -> u64 {
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Known answers of the reference SplitMix64 generator seeded with 0 and with 1234567: its
    /// outputs are `mix(seed + k · GOLDEN)` for k = 1, 2, 3. For seed 1234567 they are the
    /// published test vectors 6457827717110365317, 3203168211198807973 and 9817491932198370423;
    /// all six were recomputed with Python integers:
    /// `python3 -c "M=2**64-1
    /// def mix(z):
    ///   z=((z^(z>>30))*0xBF58476D1CE4E5B9)&M; z=((z^(z>>27))*0x94D049BB133111EB)&M; return z^(z>>31)
    /// print([hex(mix((s+k*0x9E3779B97F4A7C15)&M)) for s in (0,1234567) for k in (1,2,3)])"`.
    #[test]
    fn outputs_match_the_reference_generator() {
        let outputs: Vec<u64> = [0_u64, 1_234_567]
            .iter()
            .flat_map(|&seed| {
                (1..=3_u64).map(move |k| mix(seed.wrapping_add(k.wrapping_mul(GOLDEN))))
            })
            .collect();
        assert_eq!(
            outputs,
            [
                0xe220_a839_7b1d_cdaf,
                0x6e78_9e6a_a1b9_65f4,
                0x06c4_5d18_8009_454f,
                0x599e_d017_fb08_fc85,
                0x2c73_f084_5854_0fa5,
                0x883e_bce5_a3f2_7c77,
            ]
        );
    }
}
