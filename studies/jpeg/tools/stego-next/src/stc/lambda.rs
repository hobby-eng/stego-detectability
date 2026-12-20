//! The optimal change distribution: per-direction probabilities at a multiplier λ, their
//! entropy, and the searches for the λ whose distribution carries a payload.

use super::StcError;
use crate::model::Costs;

/// Stands for λ → ∞: [`solve_lambda`] returns it when zero-cost changes alone carry the payload
/// (nothing of positive cost changes); a λ solved from costs below 1e-299 can exceed it.
pub const FREE_MOVE_LAMBDA: f64 = 1e300;

/// Above this `ln λ` every change of positive cost has probability 0: the smallest positive
/// cost, 2^-1074, has `ln ρ > −745`, and `e^{−λρ}` is 0 in `f64` once `λρ` exceeds 746.
const LN_LAMBDA_SUPPRESSES_ALL: f64 = 760.0;

/// The multiplier the ternary coder computes with: λ itself, or `ln λ` when λ exceeds
/// `f64::MAX` ([`solve_lambda`] returns [`StcError::Range`]).
#[derive(Clone, Copy, Debug)]
pub(super) enum Multiplier {
    /// λ, as [`solve_lambda`] returns it.
    Value(f64),
    /// `ln λ` of a λ beyond `f64::MAX`.
    Log(f64),
}

impl Multiplier {
    /// The multiplier of `bits` bits: λ when it is representable, otherwise `ln λ`.
    pub(super) fn solve(costs: &Costs, bits: f64) -> Result<Self, StcError> {
        match solve_lambda(costs, bits) {
            Ok(lambda) => Ok(Self::Value(lambda)),
            Err(StcError::Range) => Ok(Self::Log(solve_ln_lambda(costs, bits))),
            Err(other) => Err(other),
        }
    }

    /// λ as reported: `f64::INFINITY` beyond `f64::MAX`.
    pub(super) fn reported(self) -> f64 {
        match self {
            Self::Value(lambda) => lambda,
            Self::Log(_) => f64::INFINITY,
        }
    }

    /// `λρ` of a finite non-negative cost, +∞ beyond `f64::MAX`.
    pub(super) fn times(self, rho: f64) -> f64 {
        match self {
            Self::Value(lambda) => lambda * rho,
            // A zero cost gives `e^{−∞}`, 0.
            Self::Log(ln_lambda) => (ln_lambda + rho.ln()).exp(),
        }
    }

    /// `x / λ`.
    pub(super) fn divide(self, x: f64) -> f64 {
        match self {
            Self::Value(lambda) => x / lambda,
            Self::Log(ln_lambda) => x * (-ln_lambda).exp(),
        }
    }

    /// [`change_probabilities`] at this multiplier, on checked costs.
    pub(super) fn probabilities(self, plus: f64, minus: f64) -> [f64; 2] {
        match self {
            Self::Value(lambda) => probabilities(lambda, plus, minus),
            Self::Log(_) => {
                let weight = |rho: f64| {
                    if rho.is_finite() {
                        (-self.times(rho)).exp()
                    } else {
                        0.0
                    }
                };
                let (up, down) = (weight(plus), weight(minus));
                let total = 1.0 + up + down;
                [up / total, down / total]
            }
        }
    }
}

/// `ln λ` for `bits` bits when λ exceeds `f64::MAX`, by bisection between `ln f64::MAX`, where
/// the payload still exceeds `bits`, and [`LN_LAMBDA_SUPPRESSES_ALL`], where only the zero-cost
/// changes remain and carry less than `bits` (otherwise λ would be the free-move value).
fn solve_ln_lambda(costs: &Costs, bits: f64) -> f64 {
    let payload = |ln_lambda: f64| -> f64 {
        costs
            .plus
            .iter()
            .zip(&costs.minus)
            .map(|(&p, &m)| entropy3(Multiplier::Log(ln_lambda).probabilities(p, m)))
            .sum()
    };
    let (mut low, mut high) = (f64::MAX.ln(), LN_LAMBDA_SUPPRESSES_ALL);
    loop {
        let mid = low + 0.5 * (high - low);
        if mid == low || mid == high {
            return high;
        }
        if payload(mid) > bits {
            low = mid;
        } else {
            high = mid;
        }
    }
}

/// Optimal per-direction change probabilities `[P(+1), P(−1)]` at multiplier `lambda`.
///
/// The domain is a finite non-negative `lambda` (as [`solve_lambda`] returns it) and costs
/// that are non-negative or `f64::INFINITY`, a forbidden direction of probability 0. Anything
/// else, NaN included, is an input error.
pub fn change_probabilities(lambda: f64, plus: f64, minus: f64) -> Result<[f64; 2], StcError> {
    if !lambda.is_finite() || lambda < 0.0 || [plus, minus].iter().any(|c| c.is_nan() || *c < 0.0) {
        return Err(StcError::Input);
    }
    Ok(probabilities(lambda, plus, minus))
}

/// [`change_probabilities`] on checked inputs.
pub(super) fn probabilities(lambda: f64, plus: f64, minus: f64) -> [f64; 2] {
    let up = if plus.is_finite() {
        (-lambda * plus).exp()
    } else {
        0.0
    };
    let down = if minus.is_finite() {
        (-lambda * minus).exp()
    } else {
        0.0
    };
    let total = 1.0 + up + down;
    [up / total, down / total]
}

/// Ternary entropy in bits of an element with the given direction probabilities.
pub(super) fn entropy3([up, down]: [f64; 2]) -> f64 {
    let stay = 1.0 - up - down;
    [up, down, stay]
        .iter()
        .filter(|p| **p > 0.0)
        .map(|p| -p * p.log2())
        .sum()
}

/// Binary entropy in bits.
pub(super) fn entropy2(p: f64) -> f64 {
    if p <= 0.0 || p >= 1.0 {
        0.0
    } else {
        -p * p.log2() - (1.0 - p) * (1.0 - p).log2()
    }
}

/// Finds λ near `guess` to relative precision `tolerance` (a cheaper search for repeated solves
/// over slowly changing costs); falls back to [`solve_lambda`] when `guess` is not usable.
/// Errors as [`solve_lambda`], and an input error for a tolerance that is not finite and positive.
pub fn solve_lambda_near(
    costs: &Costs,
    bits: f64,
    guess: f64,
    tolerance: f64,
) -> Result<f64, StcError> {
    if !tolerance.is_finite() || tolerance <= 0.0 || !valid_payload(costs, bits) {
        return Err(StcError::Input);
    }
    if !(guess.is_finite() && guess > 0.0) {
        return solve_lambda(costs, bits);
    }
    let payload = |lambda| payload_at(costs, lambda);
    if free_payload(costs) >= bits || payload(0.0) <= bits {
        return solve_lambda(costs, bits);
    }
    let (mut low, mut high) = (guess, guess);
    while payload(low) <= bits {
        low *= 0.5;
    }
    while payload(high) > bits {
        low = high;
        if high == f64::MAX {
            return Err(StcError::Range);
        }
        high = (high * 2.0).min(f64::MAX);
    }
    Ok(bisect_payload(low, high, bits, tolerance, payload))
}

fn bisect_payload(
    mut low: f64,
    mut high: f64,
    bits: f64,
    tolerance: f64,
    payload: impl Fn(f64) -> f64,
) -> f64 {
    loop {
        let mid = low + 0.5 * (high - low);
        if mid == low || mid == high || high - low <= high * tolerance {
            return high;
        }
        if payload(mid) > bits {
            low = mid;
        } else {
            high = mid;
        }
    }
}

pub(super) fn payload_at(costs: &Costs, lambda: f64) -> f64 {
    costs
        .plus
        .iter()
        .zip(&costs.minus)
        .map(|(&p, &m)| entropy3(probabilities(lambda, p, m)))
        .sum()
}

fn valid_payload(costs: &Costs, bits: f64) -> bool {
    bits.is_finite()
        && bits >= 0.0
        && costs.plus.len() == costs.minus.len()
        && costs
            .plus
            .iter()
            .chain(&costs.minus)
            .all(|cost| *cost >= 0.0)
}

fn free_payload(costs: &Costs) -> f64 {
    costs
        .plus
        .iter()
        .zip(&costs.minus)
        .map(|(&plus, &minus)| {
            let free = f64::from(u8::from(plus == 0.0) + u8::from(minus == 0.0));
            (1.0 + free).log2()
        })
        .sum()
}

/// Finds λ so that the optimal change distribution carries `bits` bits.
///
/// Returns [`FREE_MOVE_LAMBDA`] when zero-cost changes alone carry the bits (a zero payload
/// included) and 0 when the bits equal the capacity. Errors: [`StcError::Input`] for
/// mismatched lengths, a NaN or negative cost or a payload that is not finite and
/// non-negative; [`StcError::Capacity`] for more bits than the permitted changes carry;
/// [`StcError::Range`] when λ exceeds `f64::MAX`, which happens only when changes that cost less
/// than about 1e-307 carry part of the bits ([`ternary_embed`](super::ternary_embed) then works
/// with `ln λ`).
pub fn solve_lambda(costs: &Costs, bits: f64) -> Result<f64, StcError> {
    if !valid_payload(costs, bits) {
        return Err(StcError::Input);
    }
    let payload = |lambda| payload_at(costs, lambda);
    let capacity = payload(0.0);
    if capacity < bits {
        return Err(StcError::Capacity);
    }
    if free_payload(costs) >= bits {
        // Free moves may carry extra entropy even at the limiting multiplier.
        return Ok(FREE_MOVE_LAMBDA);
    }
    if capacity == bits {
        return Ok(0.0);
    }
    let (mut low, mut high) = (0.0_f64, 1.0_f64);
    while payload(high) > bits {
        low = high;
        if high == f64::MAX {
            return Err(StcError::Range);
        }
        high = (high * 2.0).min(f64::MAX);
    }
    Ok(bisect_payload(low, high, bits, 1e-12, payload))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn costs_of(plus: &[f64], minus: &[f64]) -> Costs {
        Costs {
            plus: plus.to_vec(),
            minus: minus.to_vec(),
        }
    }

    #[test]
    fn multiplier_brackets_extreme_but_representable_roots() {
        for (cost, guess) in [(1.0, 1e100), (1e308, 1.0), (1e-305, 1.0)] {
            let costs = costs_of(&[cost], &[cost]);
            let exact = solve_lambda(&costs, 1.0).unwrap();
            let near = solve_lambda_near(&costs, 1.0, guess, 1e-9).unwrap();
            assert!((payload_at(&costs, exact) - 1.0).abs() < 1e-8);
            assert!((payload_at(&costs, near) - 1.0).abs() < 1e-8);
        }
    }

    #[test]
    fn lambda_matches_entropy_at_large_cost_scale() {
        let costs = costs_of(&[1e100], &[1e100]);
        let lambda = solve_lambda(&costs, 0.5).unwrap();
        let entropy =
            entropy3(change_probabilities(lambda, costs.plus[0], costs.minus[0]).unwrap());
        assert!((entropy - 0.5).abs() < 1e-10, "{entropy}");
    }

    #[test]
    fn lambda_rejects_invalid_tolerance_and_misaligned_costs() {
        let mut costs = costs_of(&[1.0; 8], &[1.0; 8]);
        for tolerance in [0.0, -1.0, f64::NAN] {
            assert_eq!(
                solve_lambda_near(&costs, 1.0, 1.0, tolerance),
                Err(StcError::Input)
            );
        }
        costs.minus.pop();
        assert_eq!(
            solve_lambda_near(&costs, 1.0, 1.0, 1e-9),
            Err(StcError::Input)
        );
        assert_eq!(solve_lambda(&costs, 1.0), Err(StcError::Input));
    }

    /// The probabilities' domain is λ finite and non-negative and costs non-negative or +∞; NaN and
    /// everything else outside it is an input error (λ = +∞ or −1000 and a NaN cost once gave NaN
    /// probabilities or a silently forbidden direction).
    #[test]
    fn change_probabilities_refuse_inputs_outside_their_domain() {
        // e^-1 / (1 + e^-1 + e^-2) and e^-2 / (1 + e^-1 + e^-2), from Python.
        let [up, down] = change_probabilities(1.0, 1.0, 2.0).unwrap();
        assert!((up - 0.244_728_471_054_797_64).abs() < 1e-15);
        assert!((down - 0.090_030_573_170_380_46).abs() < 1e-15);
        assert_eq!(
            change_probabilities(0.0, 3.0, 0.5),
            Ok([1.0 / 3.0, 1.0 / 3.0])
        );
        assert_eq!(
            change_probabilities(FREE_MOVE_LAMBDA, 0.0, 1e10),
            Ok([0.5, 0.0])
        );
        assert_eq!(
            change_probabilities(2.0, f64::INFINITY, f64::INFINITY),
            Ok([0.0, 0.0])
        );
        for lambda in [f64::NAN, f64::INFINITY, -1000.0, -f64::MIN_POSITIVE] {
            assert_eq!(
                change_probabilities(lambda, 1.0, 1.0),
                Err(StcError::Input),
                "{lambda}"
            );
        }
        for cost in [f64::NAN, -1.0, f64::NEG_INFINITY] {
            assert_eq!(change_probabilities(1.0, cost, 1.0), Err(StcError::Input));
            assert_eq!(change_probabilities(1.0, 1.0, cost), Err(StcError::Input));
        }
    }

    /// Entropies against their definition, in Python: `−p log2 p − (1 − p) log2 (1 − p)`.
    #[test]
    fn entropies_match_their_definitions() {
        assert!((entropy2(0.25) - 0.811_278_124_459_132_8).abs() < 1e-15);
        assert!((entropy2(0.1) - 0.468_995_593_589_281_2).abs() < 1e-15);
        assert_eq!(entropy2(0.5), 1.0);
        assert_eq!([entropy2(0.0), entropy2(1.0)], [0.0, 0.0]);
        assert!((entropy3([0.25, 0.25]) - 1.5).abs() < 1e-15);
        assert_eq!(entropy3([0.0, 0.0]), 0.0);
    }

    /// λ beyond f64::MAX is a range error, not a capacity one: 64 elements of cost 1e-308 carry 8
    /// bits as easily as elements of cost 1.
    #[test]
    fn a_multiplier_beyond_the_double_range_is_a_range_error() {
        for cost in [1e-308, 1e-310, 5e-324] {
            let tiny = costs_of(&[cost; 64], &[cost; 64]);
            assert_eq!(solve_lambda(&tiny, 8.0), Err(StcError::Range), "{cost:e}");
            assert_eq!(
                solve_lambda_near(&tiny, 8.0, 1.0, 1e-9),
                Err(StcError::Range)
            );
            assert_eq!(solve_lambda(&tiny, 200.0), Err(StcError::Capacity));
        }
        assert!(solve_lambda(&costs_of(&[1e-300; 64], &[1e-300; 64]), 8.0).is_ok());
    }

    /// Where λ itself is representable, its logarithm gives the same products, quotients and
    /// probabilities as λ, to rounding; the coder uses the logarithm only beyond `f64::MAX`.
    #[test]
    fn the_logarithm_of_lambda_gives_what_lambda_gives() {
        let close = |a: f64, b: f64| (a - b).abs() <= 1e-12 * a.abs().max(b.abs());
        for lambda in [0.5, 3.0, 1e10, 1e300] {
            let (value, log) = (Multiplier::Value(lambda), Multiplier::Log(lambda.ln()));
            for rho in [0.0, 1e-310, 0.25, 2.0, 1e-300] {
                assert!(close(value.times(rho), log.times(rho)), "{lambda} {rho}");
            }
            assert!(close(value.divide(0.75), log.divide(0.75)), "{lambda}");
            for (plus, minus) in [
                (0.0, 0.0),
                (0.1, f64::INFINITY),
                (1.0 / lambda, 3.0 / lambda),
                (f64::INFINITY, 2.0 / lambda),
            ] {
                let [a, b] = value.probabilities(plus, minus);
                let [c, d] = log.probabilities(plus, minus);
                assert!(close(a, c) && close(b, d), "{lambda} {plus} {minus}");
            }
        }
        assert_eq!(Multiplier::Value(2.5).reported(), 2.5);
        assert_eq!(Multiplier::Log(710.0).reported(), f64::INFINITY);
    }

    /// `ln λ` beyond `f64::MAX` against an independent solution: with uniform costs ρ the
    /// payload equation reads `n · H3(y) = m` for `y = λρ`, which a 60-digit bisection (mpmath)
    /// solves; then `ln λ = ln y − ln ρ`. The smallest subnormal cost is included.
    #[test]
    fn ln_lambda_matches_an_independent_solution() {
        for (rho, n, bits, expected) in [
            (1e-310, 4, 1.0, 715.195_122_510_580_5),
            (5e-324, 8, 3.0, 745.689_881_315_416_7),
        ] {
            let uniform = costs_of(&vec![rho; n], &vec![rho; n]);
            assert_eq!(solve_lambda(&uniform, bits), Err(StcError::Range));
            let Ok(Multiplier::Log(ln_lambda)) = Multiplier::solve(&uniform, bits) else {
                panic!("λ for {rho:e} is not beyond f64::MAX");
            };
            assert!((ln_lambda - expected).abs() < 1e-9, "{ln_lambda}");
        }
        let representable = costs_of(&[1e-300; 2], &[1e-300; 2]);
        let Ok(Multiplier::Value(lambda)) = Multiplier::solve(&representable, 1.0) else {
            panic!("λ for 1e-300 exceeds f64::MAX");
        };
        // y = 3.082694423859820 from the same bisection.
        assert!(
            (lambda * 1e-300 / 3.082_694_423_859_82 - 1.0).abs() < 1e-9,
            "{lambda}"
        );
    }

    /// An unusable guess (not finite and positive), zero-cost changes that carry the payload, and
    /// a payload at or past the capacity all take `solve_lambda`'s answer, exactly.
    #[test]
    fn near_falls_back_to_the_full_search() {
        let costs = costs_of(&[1.0, 2.0, 0.5], &[1.5, 0.7, 3.0]);
        let exact = solve_lambda(&costs, 2.0).unwrap();
        for guess in [f64::NAN, f64::INFINITY, -1.0, 0.0, -0.0] {
            assert_eq!(
                solve_lambda_near(&costs, 2.0, guess, 1e-6),
                Ok(exact),
                "{guess}"
            );
        }
        // One element changes freely both ways: log2 3 bits without cost.
        let free = costs_of(&[0.0, 2.0, 0.5], &[0.0, 0.7, 3.0]);
        assert_eq!(
            solve_lambda_near(&free, 1.5, 1.0, 1e-6),
            Ok(FREE_MOVE_LAMBDA)
        );
        let capacity = payload_at(&costs, 0.0);
        assert!((capacity - 3.0 * 3_f64.log2()).abs() < 1e-12);
        assert_eq!(solve_lambda_near(&costs, capacity, 1.0, 1e-6), Ok(0.0));
        assert_eq!(
            solve_lambda_near(&costs, capacity + 1.0, 1.0, 1e-6),
            Err(StcError::Capacity)
        );
    }

    /// A tolerance below double precision searches to the last bit: the result carries at most
    /// the payload, and the next smaller double carries more.
    #[test]
    fn a_tolerance_below_double_precision_finds_the_last_bit() {
        let costs = costs_of(&[1.0, 2.0, 0.5, 4.0], &[1.5, 0.7, 3.0, 0.25]);
        for (bits, guess) in [(2.0, 0.3), (1.0, 7.0), (3.5, 1e-3)] {
            let lambda = solve_lambda_near(&costs, bits, guess, 1e-300).unwrap();
            let below = f64::from_bits(lambda.to_bits() - 1);
            assert!(payload_at(&costs, lambda) <= bits, "{bits}");
            assert!(payload_at(&costs, below) > bits, "{bits}");
        }
    }
}
