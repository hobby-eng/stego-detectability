use super::*;
use crate::model::Costs;

/// The code of `height` and `segment`, known valid.
pub(super) fn code(height: usize, segment: usize) -> Code {
    Code::new(height, segment).unwrap()
}

/// A small linear congruential generator for test inputs.
pub(super) struct Rng(pub(super) u64);
impl Rng {
    pub(super) fn next(&mut self) -> u64 {
        self.0 = self
            .0
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        self.0 >> 11
    }
    pub(super) fn unit(&mut self) -> f64 {
        (self.next() as f64) / ((1_u64 << 53) as f64)
    }
    pub(super) fn bits(&mut self, count: usize) -> Vec<u8> {
        (0..count).map(|_| (self.next() & 1) as u8).collect()
    }
}

pub(super) fn costs(plus: &[f64], minus: &[f64]) -> Costs {
    Costs {
        plus: plus.to_vec(),
        minus: minus.to_vec(),
    }
}

// Codes and the refusals of each coder.

#[test]
fn codes_refuse_invalid_heights_and_segments() {
    for (height, segment) in [(0, 1), (17, 1), (1, 0), (16, 0), (usize::MAX, 128)] {
        assert_eq!(Code::new(height, segment), Err(StcError::Input));
    }
    let product = Code::new(HEIGHT, SEGMENT_BITS).unwrap();
    assert_eq!(product, Code::PRODUCT);
    assert_eq!((product.height(), product.segment()), (10, 128));
    assert_eq!(code(1, 1).height(), 1);
    assert_eq!(code(16, usize::MAX).segment(), usize::MAX);
    assert_eq!(columns(1, 0, 77), Err(StcError::Input));
    assert_eq!(columns(1, 17, 77), Err(StcError::Input));
    assert_eq!(columns(usize::MAX, 1, 0), Err(StcError::Input));
    assert_eq!(
        columns(isize::MAX as usize / 4 + 1, 1, 0),
        Err(StcError::Input)
    );
    assert_eq!(columns(0, 16, 0), Ok(vec![]));
}

/// The two numbers of a code travel as one value: a writer and a reader with the same `Code`
/// agree, and the same numbers in the other order are another code, which reads another
/// message. (Binary and ternary coders once took them in opposite orders.)
#[test]
fn a_writer_and_its_reader_take_one_code_value() {
    let mut rng = Rng(3);
    let (n, m) = (2_048, 300);
    let message = rng.bits(m);
    let cover: Vec<i32> = (0..n).map(|_| (rng.next() % 41) as i32 - 20).collect();
    let costs = costs(&vec![1.0; n], &vec![1.5; n]);
    let (code, swapped) = (code(10, 6), code(6, 10));
    assert_ne!(code, swapped);
    let result = ternary_embed(&cover, &costs, &message, 6, code).unwrap();
    assert_eq!(
        ternary_extract(&result.stego, result.layer_bits, 6, code).unwrap(),
        message
    );
    assert_ne!(
        ternary_extract(&result.stego, result.layer_bits, 6, swapped).unwrap(),
        message
    );
    let parities: Vec<u8> = (0..n).map(|_| (rng.next() & 1) as u8).collect();
    let generators = columns(n, 10, 9).unwrap();
    let stego = binary_embed(&parities, &vec![1.0; n], &message, &generators, code).unwrap();
    assert_eq!(
        binary_extract(&stego, m, &generators, code).unwrap(),
        message
    );
}

/// Each refusal of `binary_embed` and `binary_extract` holds on its own: every other argument
/// is valid.
#[test]
fn each_binary_refusal_is_its_own_condition() {
    let one = code(1, 1);
    let valid = |cover: &[u8], costs: &[f64], message: &[u8], columns: &[u32]| {
        binary_embed(cover, costs, message, columns, one)
    };
    // The cover's parity is already 1; a message bit 0 needs the cheaper of the two flips.
    assert_eq!(valid(&[0, 1], &[1.0, 1.0], &[1], &[1, 1]), Ok(vec![0, 1]));
    assert_eq!(valid(&[0, 1], &[2.0, 1.0], &[0], &[1, 1]), Ok(vec![0, 0]));
    assert_eq!(valid(&[0, 1], &[1.0], &[1], &[1, 1]), Err(StcError::Input));
    assert_eq!(
        valid(&[0, 1], &[1.0, 1.0], &[1], &[1]),
        Err(StcError::Input)
    );
    for cost in [f64::NAN, f64::NEG_INFINITY] {
        assert_eq!(
            valid(&[0, 1], &[1.0, cost], &[1], &[1, 1]),
            Err(StcError::Input)
        );
    }
    assert_eq!(
        valid(&[0, 2], &[1.0, 1.0], &[1], &[1, 1]),
        Err(StcError::Input)
    );
    assert_eq!(
        valid(&[0, 1], &[1.0, 1.0], &[2], &[1, 1]),
        Err(StcError::Input)
    );
    assert_eq!(
        valid(&[0, 1], &[1.0, 1.0], &[1, 0, 1], &[1, 1]),
        Err(StcError::Capacity)
    );
    assert_eq!(
        valid(&[0], &[f64::INFINITY], &[1], &[1]),
        Err(StcError::Infeasible)
    );
    for weight in 2..=u8::MAX {
        assert_eq!(valid(&[weight], &[1.0], &[0], &[1]), Err(StcError::Input));
        assert_eq!(valid(&[0], &[1.0], &[weight], &[1]), Err(StcError::Input));
        assert_eq!(
            binary_extract(&[weight], 1, &[1], one),
            Err(StcError::Input)
        );
    }
    assert_eq!(binary_extract(&[1], 2, &[1], one), Err(StcError::Input));
    assert_eq!(binary_extract(&[1, 0], 1, &[1], one), Err(StcError::Input));
    assert_eq!(
        binary_extract(&[1], 1, &[1, 1], code(HEIGHT, 1)),
        Ok(vec![1])
    );
}

/// Each refusal of the ternary coders holds on its own.
#[test]
fn each_ternary_refusal_is_its_own_condition() {
    let cover = [3, 4];
    let good = costs(&[1.0, 2.0], &[1.5, 0.5]);
    let embed =
        |costs: &Costs, message: &[u8]| ternary_embed(&cover, costs, message, 6, Code::PRODUCT);
    assert!(embed(&good, &[1, 0]).is_ok());
    assert_eq!(
        embed(&costs(&[1.0], &[1.5, 0.5]), &[1]).unwrap_err(),
        StcError::Input
    );
    assert_eq!(
        embed(&costs(&[1.0, 2.0], &[1.5]), &[1]).unwrap_err(),
        StcError::Input
    );
    assert_eq!(embed(&good, &[1, 2]).unwrap_err(), StcError::Input);
    for bad in [f64::NAN, -1.0, f64::NEG_INFINITY] {
        assert_eq!(
            embed(&costs(&[1.0, bad], &[1.5, 0.5]), &[1]).unwrap_err(),
            StcError::Input
        );
        assert_eq!(
            embed(&costs(&[1.0, 2.0], &[bad, 0.5]), &[1]).unwrap_err(),
            StcError::Input
        );
    }
    assert_eq!(embed(&good, &[1, 0, 1, 1]).unwrap_err(), StcError::Capacity);
    let split = |message: &[u8], first| {
        ternary_embed_split(&cover, &good, message, 6, Code::PRODUCT, first)
    };
    assert!(split(&[1, 0], 2).is_ok());
    assert_eq!(split(&[1, 0], 3).unwrap_err(), StcError::Input);
    assert_eq!(split(&[1, 2], 1).unwrap_err(), StcError::Input);
    assert_eq!(split(&[1, 0, 1], 3).unwrap_err(), StcError::Capacity);
    assert_eq!(split(&[1, 0, 1], 0).unwrap_err(), StcError::Capacity);
    assert_eq!(
        ternary_extract(&[0], [2, 0], 77, Code::PRODUCT),
        Err(StcError::Input)
    );
    assert_eq!(
        ternary_extract(&[0], [0, 2], 77, Code::PRODUCT),
        Err(StcError::Input)
    );
    assert_eq!(
        ternary_extract(&[0], [0, 0], 77, Code::PRODUCT),
        Ok(Vec::new())
    );
}

/// The largest count a vector of `u32` can hold reaches the allocator, which refuses it: out of
/// memory, not an input error. Miri stops at an allocation this large instead of failing it.
#[test]
#[cfg_attr(miri, ignore = "Miri does not fail an allocation of 2^63 bytes")]
fn the_largest_column_count_is_out_of_memory() {
    assert_eq!(
        columns(isize::MAX as usize / 4, 1, 0),
        Err(StcError::Memory)
    );
}

/// Each error states its own condition.
#[test]
fn errors_state_their_condition() {
    for (error, text) in [
        (StcError::Capacity, "message exceeds cover capacity"),
        (
            StcError::Infeasible,
            "the coder found no assignment for the message",
        ),
        (StcError::Input, "invalid STC parameters or input"),
        (StcError::Memory, "not enough memory for the STC path table"),
        (
            StcError::Range,
            "the Lagrange multiplier exceeds the range of f64",
        ),
    ] {
        assert_eq!(error.to_string(), text);
    }
}

// Matrix columns and layer seeds.

/// `columns` against an independent generator: SplitMix64 from `seed ^ GOLDEN`, each output
/// cut to `height` bits with the lowest and highest set. Values from Python integers
/// (`columns(count, height, seed)` written from the module documentation).
#[test]
fn columns_match_an_independent_generator() {
    assert_eq!(
        columns(6, 10, 77).unwrap(),
        [0x311, 0x39f, 0x2c5, 0x2a5, 0x23b, 0x207]
    );
    assert_eq!(columns(4, 3, 0).unwrap(), [5, 7, 5, 7]);
    assert_eq!(columns(3, 16, u64::MAX).unwrap(), [0xbd7b, 0xac21, 0x82c9]);
    // Height 1 leaves only the bit that is always set.
    assert_eq!(columns(64, 1, 0).unwrap(), [1; 64]);
}

/// Layer seeds against the same Python generator: `mix(mix(seed) + k · GOLDEN)`, k = 1 for
/// the second-bit layer and 2 for the LSB layer.
#[test]
fn layer_seeds_match_an_independent_generator() {
    let seeds = [0, 1, 2, 3, 0xDEAD_BEEF]
        .map(|s| [layer_seed(s, Layer::Second), layer_seed(s, Layer::Lsb)]);
    assert_eq!(
        seeds,
        [
            [0xe220_a839_7b1d_cdaf, 0x6e78_9e6a_a1b9_65f4],
            [0xbfef_8030_ddc2_d772, 0x5f55_2ce4_82f2_aa47],
            [0x4114_2829_ae9e_115e, 0xe50c_946b_3256_58b5],
            [0xd0bb_866a_ae32_8182, 0x6f62_0338_7a58_2791],
            [0x279a_0eb2_9629_b2f9, 0xef1b_a5ff_cee6_8f7c],
        ]
    );
}

/// Distinct seeds select distinct matrices for both layers: seeds 0 to 1,023 give 2,048
/// distinct pairs of 64 columns, so no seed shares a layer's matrix with another, swapped or
/// not (the layers once used `seed ^ 2` and `seed ^ 1`, so seeds `s` and `s ^ 3` swapped them).
#[test]
fn distinct_ternary_seeds_select_distinct_layer_matrices() {
    let mut seen = std::collections::HashSet::new();
    for seed in 0..1_024_u64 {
        for layer in [Layer::Second, Layer::Lsb] {
            assert!(seen.insert(columns(64, HEIGHT, layer_seed(seed, layer)).unwrap()));
        }
    }
    assert_eq!(seen.len(), 2_048);
}

// The binary coder.

#[test]
fn binary_round_trip_with_uneven_widths_and_segments() {
    let mut rng = Rng(1);
    for (n, m, segment) in [
        (1_000, 300, 128),
        (2_345, 300, 128),
        (777, 700, 128),
        (5_000, 300, usize::MAX),
        (300, 300, 7),
    ] {
        let message = rng.bits(m);
        let cover = rng.bits(n);
        let costs: Vec<f64> = (0..n).map(|_| rng.unit() + 0.01).collect();
        let cols = columns(n, HEIGHT, 5).unwrap();
        let code = code(HEIGHT, segment);
        let stego = binary_embed(&cover, &costs, &message, &cols, code).unwrap();
        assert_eq!(
            binary_extract(&stego, m, &cols, code).unwrap(),
            message,
            "{n} {m}"
        );
    }
}

/// The minimum over every stego vector of up to 12 elements, with wet and negative costs.
#[test]
fn binary_matches_exhaustive_minimum() {
    let mut rng = Rng(9);
    for round in 0..60 {
        let (n, bits) = (10 + round % 3, 3);
        let message = rng.bits(bits);
        let cover = rng.bits(n);
        let costs: Vec<f64> = (0..n)
            .map(|_| {
                if rng.next().is_multiple_of(5) {
                    f64::INFINITY
                } else {
                    rng.unit() - 0.2
                }
            })
            .collect();
        let cols = columns(n, 3, rng.next()).unwrap();
        let code = code(3, if round % 2 == 0 { usize::MAX } else { 2 });
        let best = exhaustive(&cover, &costs, &message, &cols, code, 1.0);
        match binary_embed(&cover, &costs, &message, &cols, code) {
            Ok(stego) => {
                assert_eq!(binary_extract(&stego, bits, &cols, code).unwrap(), message);
                let cost = flipped_cost(&cover, &stego, &costs, 1.0);
                assert!((cost - best).abs() < 1e-9, "{cost} vs {best}");
            }
            Err(StcError::Infeasible) => assert!(best.is_infinite()),
            Err(other) => panic!("{other:?}"),
        }
    }
}

/// The least sum of `scale · cost` over the flip patterns that read the message and keep the
/// wet elements, by enumeration; +∞ when none does.
fn exhaustive(
    cover: &[u8],
    costs: &[f64],
    message: &[u8],
    cols: &[u32],
    code: Code,
    scale: f64,
) -> f64 {
    let n = cover.len();
    let mut best = f64::INFINITY;
    for pattern in 0_u32..(1 << n) {
        let stego: Vec<u8> = (0..n)
            .map(|j| cover[j] ^ ((pattern >> j) & 1) as u8)
            .collect();
        if binary_extract(&stego, message.len(), cols, code).unwrap() == message {
            best = best.min(flipped_cost(cover, &stego, costs, scale));
        }
    }
    best
}

fn flipped_cost(cover: &[u8], stego: &[u8], costs: &[f64], scale: f64) -> f64 {
    (0..cover.len())
        .filter(|&j| stego[j] != cover[j])
        .map(|j| costs[j] * scale)
        .sum()
}

/// With an empty message no row constrains the parities, so the documented minimum flips every
/// element of negative cost and keeps every other one (it once returned the cover).
#[test]
fn an_empty_message_takes_every_negative_cost() {
    assert_eq!(
        binary_embed(&[0], &[-1.0], &[], &[1], code(1, 1)),
        Ok(vec![1])
    );
    assert_eq!(
        binary_embed(
            &[0, 0, 1, 0, 1],
            &[-1.0, f64::INFINITY, 0.0, -1.0, 2.0],
            &[],
            &[1; 5],
            code(3, usize::MAX)
        ),
        Ok(vec![1, 0, 1, 1, 1])
    );
    assert_eq!(binary_embed(&[], &[], &[], &[], code(1, 1)), Ok(vec![]));
}

/// AUD-020-API005: flipping elements 2, 3 and 4 costs 0.6 M, flipping 2 alone M, but the
/// cheaper path's partial sum M + 0.5 M overflowed. Every path is now summed on costs divided by
/// a power of two whenever the finite costs sum past f64::MAX. Random cases near ±f64::MAX are
/// compared with the enumerated minimum, summed exactly on costs divided by 2^10.
#[test]
fn mixed_sign_costs_past_the_double_range_keep_the_cheapest_path() {
    let m = f64::MAX;
    let costs = [-0.9 * m, -m, m, 0.5 * m, -0.9 * m];
    assert_eq!(
        binary_embed(&[1; 5], &costs, &[1, 1, 0, 0], &[1; 5], code(1, usize::MAX)),
        Ok(vec![1, 1, 0, 0, 0])
    );
    let mut rng = Rng(17);
    let near = [1.0, 0.9, 0.75, 0.6, 0.5];
    let scale = 2_f64.powi(-10);
    for round in 0..400 {
        let n = 3 + round % 8;
        let bits = 1 + (rng.next() as usize) % (n - 1);
        let cover = rng.bits(n);
        let message = rng.bits(bits);
        let costs: Vec<f64> = (0..n)
            .map(|_| match rng.next() % 7 {
                0 => f64::INFINITY,
                1 => 1.0,
                pick => {
                    let value = near[(pick as usize) % near.len()] * m;
                    if rng.next() & 1 == 1 { -value } else { value }
                }
            })
            .collect();
        let cols = columns(n, 2, rng.next()).unwrap();
        let code = code(2, if round % 3 == 0 { 1 } else { usize::MAX });
        let best = exhaustive(&cover, &costs, &message, &cols, code, scale);
        match binary_embed(&cover, &costs, &message, &cols, code) {
            Ok(stego) => {
                assert_eq!(binary_extract(&stego, bits, &cols, code).unwrap(), message);
                let cost = flipped_cost(&cover, &stego, &costs, scale);
                assert!(
                    (cost - best).abs() <= 1e-12 * m * scale,
                    "round {round}: {cost:e} vs {best:e}"
                );
            }
            Err(StcError::Infeasible) => assert!(best.is_infinite(), "round {round}"),
            Err(other) => panic!("{other:?}"),
        }
    }
}

/// AUD-021-API010: flipping element 1 alone costs −f64::MAX; the path through elements 0 and 1
/// reached −∞, and the wet element's +∞ turned it into a NaN that replaced the cheaper path.
/// The control, with the third element changeable, takes all three (cost 5 − 2 f64::MAX).
#[test]
fn a_path_past_minus_infinity_does_not_hide_the_cheapest_embedding() {
    let m = f64::MAX;
    let code = code(2, usize::MAX);
    assert_eq!(
        binary_embed(&[0, 0, 1], &[-m, -m, f64::INFINITY], &[1], &[3, 2, 3], code),
        Ok(vec![0, 1, 1])
    );
    assert_eq!(
        binary_embed(&[0, 0, 1], &[-m, -m, 5.0], &[1], &[3, 2, 3], code),
        Ok(vec![1, 1, 0])
    );
    // Wet elements of either parity keep it, on every path.
    assert_eq!(
        binary_embed(
            &[1, 0, 1, 0],
            &[f64::INFINITY, 1.0, f64::INFINITY, 2.0],
            &[0, 1],
            &[1; 4],
            code
        ),
        Ok(vec![1, 1, 1, 0])
    );
}
