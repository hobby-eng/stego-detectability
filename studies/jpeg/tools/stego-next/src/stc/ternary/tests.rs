use super::*;
use crate::stc::tests::{Rng, code, costs};
use crate::stc::{FREE_MOVE_LAMBDA, HEIGHT, SEGMENT_BITS, change_probabilities, solve_lambda_near};

/// Every element changes by at most one, only in a permitted direction, and the reported
/// changes and distortion are those of the stego values.
fn assert_permitted(cover: &[i32], costs: &Costs, result: &Ternary) {
    let (mut changes, mut distortion) = (0, 0.0);
    for (i, (s, c)) in result.stego.iter().zip(cover).enumerate() {
        match s - c {
            0 => continue,
            1 => distortion += costs.plus[i],
            -1 => distortion += costs.minus[i],
            _ => panic!("change larger than one at {i}"),
        }
        assert!(distortion.is_finite(), "forbidden direction at {i}");
        changes += 1;
    }
    assert_eq!((result.changes, result.distortion), (changes, distortion));
}

fn case(rng: &mut Rng, n: usize, wet: bool) -> (Vec<i32>, Costs) {
    let cover: Vec<i32> = (0..n).map(|_| (rng.next() % 41) as i32 - 20).collect();
    let mut plus = Vec::with_capacity(n);
    let mut minus = Vec::with_capacity(n);
    for _ in 0..n {
        let base = 0.1 + 10.0 * rng.unit().powi(3);
        let skew = 0.5 + rng.unit();
        let kind = if wet { rng.next() % 10 } else { 9 };
        plus.push(if kind == 0 || kind == 2 {
            f64::INFINITY
        } else {
            base
        });
        minus.push(if kind == 1 || kind == 2 {
            f64::INFINITY
        } else {
            base * skew
        });
    }
    (cover, Costs { plus, minus })
}

/// Expected distortion of the optimal change distribution carrying `bits` bits.
fn bound(costs: &Costs, bits: usize) -> f64 {
    let lambda = solve_lambda(costs, bits as f64).unwrap();
    costs
        .plus
        .iter()
        .zip(&costs.minus)
        .map(|(&p, &m)| {
            let [up, down] = change_probabilities(lambda, p, m).unwrap();
            (if up > 0.0 { up * p } else { 0.0 }) + if down > 0.0 { down * m } else { 0.0 }
        })
        .sum()
}

/// λ and the second bit's expected payload, which sets the first layer's share, against an
/// independent solution: Python bisection of the payload equation to full precision, then
/// `Σ H2(q)` with `q` the probability of each element's toward change.
#[test]
fn lambda_and_layer_share_match_an_independent_solution() {
    let cover = [0, 1, 2, 3, -2, 5];
    let costs = costs(
        &[1.3, 2.9, 0.7, 4.1, 1.9, 3.3],
        &[2.2, 0.9, 3.7, 1.1, 2.6, 0.5],
    );
    let lambda = solve_lambda(&costs, 4.0).unwrap();
    assert!(
        (lambda / 1.667_842_408_759_25 - 1.0).abs() < 1e-11,
        "{lambda}"
    );
    let model = Model::new(&cover, &costs, 4).unwrap();
    assert!(
        (model.expected - 0.362_776_127_948_340_13).abs() < 1e-10,
        "{}",
        model.expected
    );
    assert_eq!(model.lambda, lambda);
}

#[test]
fn value_bits_identify_the_change() {
    for x in -9..=9 {
        let bits = |y: i32| (lsb(y), second_bit(y));
        assert_ne!(bits(x - 1), bits(x));
        assert_ne!(bits(x + 1), bits(x));
        assert_ne!(bits(x - 1), bits(x + 1));
        let toward = toward(x);
        assert_ne!(second_bit(x + toward), second_bit(x));
        assert_eq!(second_bit(x - toward), second_bit(x));
    }
    assert_eq!([-3, -2, -1, 0, 1, 2, 3].map(lsb), [1, 0, 1, 0, 1, 0, 1]);
    assert_eq!(
        [-3, -2, -1, 0, 1, 2, 3].map(second_bit),
        [0, 1, 1, 0, 0, 1, 1]
    );
}

#[test]
fn ternary_stc_can_use_free_moves() {
    let cover = [1, 2, 3, 4, 5, 6, 7, 8];
    let free = costs(&[0.0; 8], &[0.0; 8]);
    let result = ternary_embed(&cover, &free, &[1], 5, Code::PRODUCT).unwrap();
    assert_eq!(result.distortion, 0.0);
    assert_eq!(
        ternary_extract(&result.stego, result.layer_bits, 5, Code::PRODUCT).unwrap(),
        [1]
    );
    let exact = costs(&[0.0], &[f64::INFINITY]);
    let single = ternary_embed(&[0], &exact, &[1], 5, Code::PRODUCT).unwrap();
    assert_eq!(
        ternary_extract(&single.stego, single.layer_bits, 5, Code::PRODUCT).unwrap(),
        [1]
    );
    assert_eq!(single.lambda, FREE_MOVE_LAMBDA);
    assert_eq!(solve_lambda_near(&exact, 1.0, 1.0, 1e-9), Ok(single.lambda));
    let paid = costs(&[1.0], &[f64::INFINITY]);
    let one = ternary_embed(&[0], &paid, &[1], 5, Code::PRODUCT).unwrap();
    assert_eq!(
        ternary_extract(&one.stego, one.layer_bits, 5, Code::PRODUCT).unwrap(),
        [1]
    );
}

/// An empty message changes nothing, so both entry points report the multiplier of a zero
/// payload, `solve_lambda(costs, 0)`, not λ = 0, at which every element changes with
/// probability 2/3.
#[test]
fn an_empty_message_reports_the_multiplier_of_no_change() {
    let cover = vec![3_i32; 64];
    let costs = costs(&[1.0; 64], &[1.0; 64]);
    let zero = solve_lambda(&costs, 0.0).unwrap();
    assert_eq!(zero, FREE_MOVE_LAMBDA);
    for result in [
        ternary_embed(&cover, &costs, &[], 7, Code::PRODUCT).unwrap(),
        ternary_embed_split(&cover, &costs, &[], 7, Code::PRODUCT, 0).unwrap(),
    ] {
        assert_eq!(result.lambda, zero);
        assert_eq!(
            (result.stego, result.layer_bits, result.changes),
            (cover.clone(), [0, 0], 0)
        );
    }
}

/// Round trips with seeds whose bit 1 is set as well as clear: a reader that derived a layer's
/// matrix differently from the writer would fail here.
#[test]
fn ternary_round_trip_changes_only_by_one() {
    let mut rng = Rng(42);
    for (n, bits, wet, segment, seed) in [
        (20_000, 300, false, SEGMENT_BITS, 77),
        (20_000, 4_000, true, SEGMENT_BITS, 6),
        (5_000, 4_000, true, usize::MAX, 0xDEAD_BEEF),
        (3_000, 600, true, 64, 2),
    ] {
        let (cover, costs) = case(&mut rng, n, wet);
        let message = rng.bits(bits);
        let code = code(HEIGHT, segment);
        let result = ternary_embed(&cover, &costs, &message, seed, code).unwrap();
        assert_eq!(
            ternary_extract(&result.stego, result.layer_bits, seed, code).unwrap(),
            message
        );
        assert_ne!(
            ternary_extract(&result.stego, result.layer_bits, seed ^ 2, code).unwrap(),
            message
        );
        assert!(result.layer_bits.iter().all(|&b| b > 0));
        assert_permitted(&cover, &costs, &result);
    }
}

#[test]
fn ternary_stays_close_to_the_bound() {
    let mut rng = Rng(5);
    let (cover, costs) = case(&mut rng, 30_000, false);
    for rate in [0.05, 0.2, 0.5] {
        let bits = (rate * cover.len() as f64) as usize;
        let message = rng.bits(bits);
        let code = code(HEIGHT, usize::MAX);
        let result = ternary_embed(&cover, &costs, &message, 3, code).unwrap();
        let loss = result.distortion / bound(&costs, bits);
        // h = 10 loses about 8-15 % on the binary constant profile (TIFS 2011, Fig. 8-9).
        assert!((1.0..1.25).contains(&loss), "rate {rate}: {loss}");
    }
}

#[test]
fn capacity_and_input_errors() {
    let costs = costs(&[1.0; 10], &[1.0; 10]);
    assert_eq!(
        ternary_embed(&[0; 10], &costs, &[1; 20], 1, Code::PRODUCT).unwrap_err(),
        StcError::Capacity
    );
    let bad = Costs {
        plus: vec![f64::NAN; 10],
        minus: vec![1.0; 10],
    };
    assert_eq!(
        ternary_embed(&[0; 10], &bad, &[1; 2], 1, Code::PRODUCT).unwrap_err(),
        StcError::Input
    );
}

/// A permitted change past the range of `i32` is an input error before any embedding, whether or
/// not the coder would take it, for every message and split; the changes into the range embed
/// and never wrap.
#[test]
fn extreme_coefficients_never_wrap() {
    let cover = [i32::MIN, 0, i32::MAX];
    let inward = costs(&[1.0, 1.0, f64::INFINITY], &[f64::INFINITY, 1.0, 1.0]);
    for leaving in [0, 2] {
        let mut outward = inward.clone();
        if leaving == 0 {
            outward.minus[0] = 2.0;
        } else {
            outward.plus[2] = 2.0;
        }
        for message in [&[][..], &[1][..], &[1, 0, 1][..]] {
            let whole = ternary_embed(&cover, &outward, message, 0, Code::PRODUCT);
            assert_eq!(whole.map(|t| t.stego), Err(StcError::Input), "{leaving}");
            for first in 0..=message.len() {
                let split = ternary_embed_split(&cover, &outward, message, 0, Code::PRODUCT, first);
                assert_eq!(
                    split.map(|t| t.stego),
                    Err(StcError::Input),
                    "{leaving}, {first}"
                );
            }
        }
    }
    let mut embedded = 0;
    for seed in 0..16 {
        for message in [[0, 1], [1, 1], [1, 0]] {
            if let Ok(result) = ternary_embed(&cover, &inward, &message, seed, Code::PRODUCT) {
                embedded += 1;
                let read = ternary_extract(&result.stego, result.layer_bits, seed, Code::PRODUCT);
                assert_eq!(read.unwrap(), message);
                assert!([i32::MIN, i32::MIN + 1].contains(&result.stego[0]));
                assert!([i32::MAX - 1, i32::MAX].contains(&result.stego[2]));
            }
        }
    }
    assert!(embedded > 0);
}

/// Known answers for every split of one cover, from a Python brute force written from the
/// documentation: λ from the payload equation, the cheapest second-bit
/// changes in `ln((1 − q)/q)`, then the cheapest LSB changes given them (`min(ρ+, ρ−)` and the
/// cheaper direction when the first layer is empty). Each optimum is unique by at least 0.1.
/// The automatic coder takes split 0, the rounding of the expected 0.36 second-bit bits.
#[test]
fn split_embeddings_match_independent_known_answers() {
    let cover = [0, 1, 2, 3, -2, 5];
    let costs = costs(
        &[1.3, 2.9, 0.7, 4.1, 1.9, 3.3],
        &[2.2, 0.9, 3.7, 1.1, 2.6, 0.5],
    );
    let message = [1, 0, 1, 1];
    for (first, stego, distortion) in [
        (0, [1, 1, 2, 2, -2, 5], 2.4),
        (1, [1, 1, 2, 3, -2, 5], 1.3),
        (2, [0, 1, 2, 3, -2, 5], 0.0),
        (3, [-1, 1, 2, 3, -2, 4], 2.7),
        (4, [-1, 2, 2, 4, -2, 5], 9.2),
    ] {
        let result =
            ternary_embed_split(&cover, &costs, &message, 6, Code::PRODUCT, first).unwrap();
        assert_eq!(result.stego, stego, "split {first}");
        assert!(
            (result.distortion - distortion).abs() < 1e-12,
            "split {first}"
        );
        assert_eq!(result.layer_bits, [first, 4 - first]);
        assert_eq!(
            ternary_extract(&stego, [first, 4 - first], 6, Code::PRODUCT).unwrap(),
            message
        );
        assert_permitted(&cover, &costs, &result);
    }
    let automatic = ternary_embed(&cover, &costs, &message, 6, Code::PRODUCT).unwrap();
    assert_eq!(
        (automatic.stego, automatic.layer_bits),
        (vec![1, 1, 2, 2, -2, 5], [0, 4])
    );
}

/// AUD-021-API011: split 1 of `[1, 1]` has exactly one embedding, `[1, 2]` (element 0's away
/// change +1, element 1's toward change +1, cost 10), whatever the matrices, since each layer
/// has one row over both elements. The cheapest second-bit choice, element 0, leaves the LSB
/// layer nothing to change, and the coder once refused. A cover padded with 18 wet elements
/// takes the retry of larger covers instead of the exhaustive search.
#[test]
fn a_split_with_an_embedding_is_not_refused_after_layer_one() {
    let costs = costs(&[4.0, 6.0], &[2.0, f64::INFINITY]);
    let result = ternary_embed_split(&[0, 1], &costs, &[1, 1], 0, Code::PRODUCT, 1).unwrap();
    assert_eq!(
        (result.stego.as_slice(), result.distortion, result.changes),
        ([1, 2].as_slice(), 10.0, 2)
    );
    let mut padded = costs.clone();
    padded.plus.extend([f64::INFINITY; 18]);
    padded.minus.extend([f64::INFINITY; 18]);
    let mut cover = vec![0; 20];
    cover[1] = 1;
    for seed in [0, 3, 6] {
        let result = ternary_embed_split(&cover, &padded, &[1, 1], seed, Code::PRODUCT, 1).unwrap();
        assert_eq!(&result.stego[..2], [1, 2]);
        assert_eq!(result.distortion, 10.0);
    }
}

/// AUD-021-API012: with no second-bit layer either change flips the LSB, so the cheaper one is
/// taken. `[1]` with only +1 permitted becomes `[2]` (it was refused); and among eight odd
/// values, +1 costing 1 and −1 costing 100, the one change that carries `[0, 0, 0, 1]` with seed
/// 3 is element 3's +1 (Python brute force: the next cheapest costs 2).
#[test]
fn an_empty_first_layer_takes_the_cheaper_change() {
    let one_way = costs(&[1.0], &[f64::INFINITY]);
    let result = ternary_embed_split(&[1], &one_way, &[0], 0, Code::PRODUCT, 0).unwrap();
    assert_eq!((result.stego, result.distortion), (vec![2], 1.0));
    let cover = [1, 3, 5, 7, 9, 11, 13, 15];
    let skewed = costs(&[1.0; 8], &[100.0; 8]);
    let result = ternary_embed_split(&cover, &skewed, &[0, 0, 0, 1], 3, Code::PRODUCT, 0).unwrap();
    assert_eq!(result.stego, [1, 3, 5, 8, 9, 11, 13, 15]);
    assert_eq!((result.distortion, result.changes), (1.0, 1));
}

/// The automatic coder falls back to other splits. Here the share of the expected 1.71
/// second-bit bits gives split 2, which has no embedding; split 1, the nearest with one, is
/// taken. Found by a Python search over small covers, where every split
/// was decided by enumerating the permitted stego vectors.
#[test]
fn the_automatic_split_falls_back_to_the_nearest_split_with_an_embedding() {
    let cover = [-2, -5, 2, -3, -2];
    let inf = f64::INFINITY;
    let costs = costs(&[3.0, inf, 2.0, 2.0, 3.0], &[inf, inf, 2.0, 2.0, 1.0]);
    let code = code(3, 128);
    let model = Model::new(&cover, &costs, 3).unwrap();
    assert!((model.expected - 1.711_849_286_191_636_1).abs() < 1e-9);
    assert_eq!(
        ternary_embed_split(&cover, &costs, &[1, 0, 0], 2, code, 2).unwrap_err(),
        StcError::Infeasible
    );
    let result = ternary_embed(&cover, &costs, &[1, 0, 0], 2, code).unwrap();
    assert_eq!(result.layer_bits, [1, 2]);
    assert_eq!(
        ternary_extract(&result.stego, [1, 2], 2, code).unwrap(),
        [1, 0, 0]
    );
    assert_permitted(&cover, &costs, &result);
}

/// On covers of up to 16 elements a split is refused exactly when no permitted stego vector
/// carries it: every vector is enumerated and read with `ternary_extract`.
#[test]
fn small_covers_refuse_a_split_only_without_an_embedding() {
    let mut rng = Rng(23);
    let inf = f64::INFINITY;
    let mut refusals = 0;
    for round in 0..300 {
        let n = 2 + round % 5;
        let m = 1 + (rng.next() as usize) % n;
        let cover: Vec<i32> = (0..n).map(|_| (rng.next() % 13) as i32 - 6).collect();
        let pick = |rng: &mut Rng| [1.0, 2.0, 3.0, inf, inf][(rng.next() % 5) as usize];
        let plus: Vec<f64> = (0..n).map(|_| pick(&mut rng)).collect();
        let minus: Vec<f64> = (0..n).map(|_| pick(&mut rng)).collect();
        let costs = Costs { plus, minus };
        let message = rng.bits(m);
        let first = (rng.next() as usize) % (m + 1);
        let code = code(1 + round % 3, if round % 2 == 0 { 128 } else { 1 });
        let seed = rng.next();
        let carried = |stego: &[i32]| {
            ternary_extract(stego, [first, m - first], seed, code).unwrap() == message
        };
        let mut options = vec![vec![0]; n];
        for (i, list) in options.iter_mut().enumerate() {
            if costs.plus[i].is_finite() {
                list.push(1);
            }
            if costs.minus[i].is_finite() {
                list.push(-1);
            }
        }
        let mut index = vec![0_usize; n];
        let feasible = loop {
            let stego: Vec<i32> = (0..n).map(|i| cover[i] + options[i][index[i]]).collect();
            if carried(&stego) {
                break true;
            }
            let Some(i) = (0..n).find(|&i| index[i] + 1 < options[i].len()) else {
                break false;
            };
            index[i] += 1;
            index[..i].fill(0);
        };
        match ternary_embed_split(&cover, &costs, &message, seed, code, first) {
            Ok(result) => {
                assert!(carried(&result.stego), "round {round}");
                assert_permitted(&cover, &costs, &result);
            }
            Err(StcError::Infeasible) => {
                assert!(!feasible, "round {round} refused a split with an embedding");
                refusals += 1;
            }
            Err(StcError::Capacity) => {
                assert!(first > n || m - first > n || solve_lambda(&costs, m as f64).is_err())
            }
            Err(other) => panic!("round {round}: {other:?}"),
        }
    }
    assert!(refusals > 0);
}

/// AUD-020-API006: two zero-cost sites among costs of 1e10 carry three bits. The free-move
/// multiplier 1e300 made λρ overflow and every other site wet, and 20 of these 64 seeds were
/// refused; the second-bit costs now stay finite.
#[test]
fn free_moves_among_large_costs_embed_for_every_seed() {
    let n = 102;
    let (mut plus, mut minus) = (vec![1e10; n], vec![1e10; n]);
    for i in [84, 59] {
        plus[i] = 0.0;
        minus[i] = 0.0;
    }
    let costs = Costs { plus, minus };
    let message = [1, 0, 1];
    for seed in 0..64 {
        let result = ternary_embed(&vec![0; n], &costs, &message, seed, Code::PRODUCT).unwrap();
        assert_eq!(result.lambda, FREE_MOVE_LAMBDA);
        assert_eq!(
            ternary_extract(&result.stego, result.layer_bits, seed, Code::PRODUCT).unwrap(),
            message,
            "seed {seed}"
        );
        assert_permitted(&vec![0; n], &costs, &result);
    }
}

/// AUD-020-API007: uniform costs of any scale embed the same changes. λ for costs of 1e-308 and
/// below exceeds f64::MAX (reported as +∞); the coder works with `ln λ`.
#[test]
fn tiny_normal_and_huge_uniform_costs_embed_alike() {
    let mut rng = Rng(8);
    let cover: Vec<i32> = (0..64).map(|_| (rng.next() % 9) as i32 - 4).collect();
    let message = rng.bits(8);
    let embed = |cost: f64| {
        let costs = costs(&[cost; 64], &[cost; 64]);
        ternary_embed(&cover, &costs, &message, 3, Code::PRODUCT).unwrap()
    };
    let reference = embed(1.0);
    for cost in [1e300, 1e10, 1e-300, 1e-308, 1e-310, 5e-324] {
        let result = embed(cost);
        assert_eq!(result.stego, reference.stego, "{cost:e}");
        assert_eq!(result.layer_bits, reference.layer_bits, "{cost:e}");
        assert_eq!(
            ternary_extract(&result.stego, result.layer_bits, 3, Code::PRODUCT).unwrap(),
            message
        );
        if cost < 1e-307 {
            assert_eq!(result.lambda, f64::INFINITY, "{cost:e}");
        } else {
            assert!(
                (result.lambda * cost / reference.lambda - 1.0).abs() < 1e-9,
                "{cost:e}"
            );
        }
    }
}

/// Changes of subnormal cost beside ordinary ones carry the payload: λ exceeds f64::MAX although
/// the largest cost is 1, so scaling the costs by their largest would not help, and the coder
/// works with `ln λ` instead of refusing.
#[test]
fn subnormal_costs_beside_ordinary_ones_embed() {
    let mut rng = Rng(12);
    let cover: Vec<i32> = (0..64).map(|_| (rng.next() % 9) as i32 - 4).collect();
    let message = [1, 0, 1, 1, 0, 0, 1, 0];
    for (large, tiny) in [(1.0, 1e-320), (1e-15, 5e-324)] {
        let mut uneven = costs(&[tiny; 64], &[tiny; 64]);
        uneven.plus[0] = large;
        uneven.minus[0] = large;
        assert_eq!(solve_lambda(&uneven, 8.0), Err(StcError::Range));
        let result = ternary_embed(&cover, &uneven, &message, 3, Code::PRODUCT).unwrap();
        assert_eq!(result.lambda, f64::INFINITY);
        assert_eq!(
            ternary_extract(&result.stego, result.layer_bits, 3, Code::PRODUCT).unwrap(),
            message
        );
        assert_eq!(result.stego[0], cover[0], "the dear element stays");
        assert_permitted(&cover, &uneven, &result);
        for first in 0..=8 {
            let split = ternary_embed_split(&cover, &uneven, &message, 3, Code::PRODUCT, first);
            let read =
                split.and_then(|t| ternary_extract(&t.stego, t.layer_bits, 3, Code::PRODUCT));
            assert_eq!(read, Ok(message.to_vec()), "split {first}");
        }
    }
}

/// Where some finite toward cost overflows `λρ`, the second-bit costs are divided by λ,
/// `ρt + ln(1 + e^{−λρa})/λ`, which orders the elements as `λρt + ln(1 + e^{−λρa})` does. One
/// second-bit bit over three elements of the product code (every column has its lowest bit set)
/// takes the cheapest single change: element 1, whose toward cost is 1 unit against element 0's
/// 1.9 although its away change is nearly free (its logarithmic term, at most ln 2/λ with λ
/// about 1e11 per unit, stays far below 0.9 units). Element 2's toward cost of 1e300 overflows
/// `λρ`. With units of 1e-320, λ exceeds `f64::MAX` and the coder works with `ln λ`.
#[test]
fn divided_layer_costs_keep_the_logarithmic_term() {
    let cover = [0, 2, 4];
    for unit in [1e-10, 1e-320] {
        let costs = costs(
            &[100.0 * unit, 0.01 * unit, f64::INFINITY],
            &[1.9 * unit, unit, 1e300],
        );
        let result = ternary_embed_split(&cover, &costs, &[0], 0, Code::PRODUCT, 1).unwrap();
        assert_eq!(result.stego, [0, 1, 4], "unit {unit:e}");
        assert_eq!(result.distortion, unit);
        assert_eq!(result.lambda.is_finite(), unit > 1e-300);
    }
}

/// The splits the automatic coder tries, against lists computed from the documented rule alone
/// (Python): the shares of the expected second-bit payload, rounded and at most the message's
/// length, then every other split by its distance from the expected payload, each once, only
/// splits whose layers fit the cover, at most 64. With 11 bits over 10 elements share 1.1 gives
/// 11, a layer longer than the cover, which is left out; share 0.95 gives 9.
#[test]
fn splits_follow_the_documented_order() {
    assert_eq!(splits(9.996, 11, 10), [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]);
    assert_eq!(splits(0.362_776_127_948_340_13, 4, 6), [0, 1, 2, 3, 4]);
    assert_eq!(splits(5.6, 8, 12), [6, 5, 7, 4, 8, 3, 2, 1, 0]);
    let many = splits(40.3, 100, 200);
    assert_eq!(many[..9], [40, 41, 39, 42, 38, 44, 36, 43, 37]);
    let rest: Vec<usize> = (0..27).flat_map(|k| [45 + k, 35 - k]).collect();
    assert_eq!(many[9..63], rest);
    assert_eq!(many[63..], [72]);
}

/// The second-bit costs against their definition evaluated in 50-digit arithmetic (mpmath):
/// `λρt + ln(1 + e^{−λρa})`, all divided by λ where some `λρt` overflows, at λ = 1e10 and at
/// λ = e^720, beyond `f64::MAX`. The subnormal values hold about 36 bits.
#[test]
fn second_costs_match_their_definition() {
    let element = |rho_toward, rho_away| Element {
        toward: 1,
        rho_toward,
        rho_away,
        second_probability: 0.0,
    };
    let check = |elements: &[Element], lambda, expected: &[f64], tolerance: f64| {
        let costs = second_costs(elements, lambda);
        for (i, (&cost, &value)) in costs.iter().zip(expected).enumerate() {
            let close = cost == value || (cost - value).abs() <= tolerance * value.abs();
            assert!(close, "{lambda:?} element {i}: {cost:e} against {value:e}");
        }
    };
    let (value, log) = (Multiplier::Value(1e10), Multiplier::Log(720.0));
    let plain = [
        element(2e-10, 1e-10),
        element(0.0, 3e-11),
        element(f64::INFINITY, 1.0),
        element(1.0, f64::INFINITY),
    ];
    let expected = [
        2.313_261_687_518_223,
        0.554_355_244_468_527_1,
        f64::INFINITY,
        1e10,
    ];
    check(&plain, value, &expected, 1e-15);
    let divided = [
        element(2e-10, 1e-10),
        element(0.0, 3e-11),
        element(1e300, f64::INFINITY),
    ];
    let expected = [2.313_261_687_518_223e-10, 5.543_552_444_685_271e-11, 1e300];
    check(&divided, value, &expected, 1e-15);
    let tiny = [element(1e-312, 2e-313), element(3e-313, 1e-312)];
    check(
        &tiny,
        log,
        &[5.238_252_766_261_844, 1.483_477_822_844_368],
        1e-12,
    );
    let divided = [
        element(1e-312, 2e-313),
        element(3e-313, 1e-312),
        element(1.0, f64::INFINITY),
    ];
    check(
        &divided,
        log,
        &[1.064_533_862_25e-312, 3.014_769_326_3e-313, 1.0],
        1e-9,
    );
}
