//! Reference for the binary coder: the minimum-cost stego vector by exhaustive search.
//!
//! The coder promises (`stc::binary_embed`) stego parities whose syndrome under the parity-check
//! matrix equals the message, that keep every element of infinite cost, at minimum total cost,
//! and a refusal (`Infeasible`) only when no such vector exists. The reference enumerates every
//! flip pattern of each independent group of columns (see [`Matrix::groups`]) and keeps:
//!
//! - whether any pattern is valid (feasibility);
//! - the minimum of the rounded left-to-right sums of the flipped costs, which is what the
//!   coder's dynamic program minimises (its cost domain), with the costs as given and with the
//!   costs multiplied by the power of two the coder documents for costs whose absolute values
//!   sum past `f64::MAX` (after the audit: up front, no longer as a retry after `Infeasible`);
//! - the minimum of the exact sums, to measure the gap between the coder's domain and the true
//!   optimum.

use crate::exact::Exact;
use crate::matrix::{Group, Matrix};
use crate::{Class, render_costs};
use stego_next::stc::{self, StcError};

/// One binary embedding problem, in the arguments of `stc::binary_embed`.
#[derive(Clone, Debug)]
pub struct BinaryCase {
    /// Cover parities, 0 or 1.
    pub cover: Vec<u8>,
    /// Cost of changing each element; `f64::INFINITY` keeps it.
    pub costs: Vec<f64>,
    /// Message bits, 0 or 1.
    pub message: Vec<u8>,
    /// Column generators, at least one per element.
    pub generators: Vec<u32>,
    /// Constraint height, 1 to 16.
    pub height: usize,
    /// Message bits per trellis segment, at least 1.
    pub segment: usize,
}

impl BinaryCase {
    /// A Rust expression that reproduces the call.
    #[must_use]
    pub fn render(&self) -> String {
        format!(
            "binary_embed(&{:?}, &{}, &{:?}, &{:?}, Code::new({}, {})?)",
            self.cover,
            render_costs(&self.costs),
            self.message,
            self.generators,
            self.height,
            if self.segment == usize::MAX {
                "usize::MAX".to_owned()
            } else {
                self.segment.to_string()
            }
        )
    }
}

/// Which cost domain the coder is expected to have minimised in.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Domain {
    /// No trellis runs (empty message) or no valid vector exists.
    None,
    /// The costs as given.
    Given,
    /// The costs multiplied by the documented power of two after an overflow.
    Rescaled,
    /// The coder's documented rule refuses although a vector exists.
    RefusedByDesign,
}

/// The reference's account of one group of columns.
#[derive(Clone, Debug)]
struct GroupMinimum {
    /// Some flip pattern satisfies the group's rows without changing a wet element.
    feasible: bool,
    /// Minimum rounded left-to-right sum, costs as given (`+inf` when none is finite).
    rounded: f64,
    /// Minimum rounded left-to-right sum, rescaled costs.
    rescaled: f64,
    /// Minimum exact sum.
    exact: Option<Exact>,
    /// Rounded sum (costs as given) of the first pattern reaching the exact minimum.
    rounded_of_exact: f64,
}

/// What the comparison of one case found.
#[derive(Clone, Debug)]
pub struct BinaryOutcome {
    /// Agreement, known difference or new mismatch.
    pub class: Class,
    /// Human-readable details of a difference.
    pub detail: String,
    /// The reference found a valid vector.
    pub feasible: bool,
    /// The coder returned a vector.
    pub embedded: bool,
    /// The domain the coder is expected to have used.
    pub domain: Domain,
    /// Exact cost of the coder's vector minus the exact minimum, when it embedded.
    pub gap: Option<f64>,
    /// The same gap over the exact sum of the absolute finite costs.
    pub relative_gap: Option<f64>,
    /// The finite costs sum past `f64::MAX` in magnitude.
    pub overflow_regime: bool,
}

/// The rounded left-to-right sum of the flipped costs of one group, as a dynamic program over
/// the columns in order accumulates it.
fn rounded_sum(costs: &[f64], columns: &std::ops::Range<usize>, pattern: u32, scale: f64) -> f64 {
    let mut sum = 0.0_f64;
    for (bit, j) in columns.clone().enumerate() {
        if (pattern >> bit) & 1 == 1 {
            sum += costs[j] * scale;
        }
    }
    sum
}

/// Exhaustive search over the flip patterns of one group (Gray-code order).
fn search(case: &BinaryCase, matrix: &Matrix, group: &Group, scale: f64) -> GroupMinimum {
    let width = group.columns.len();
    let masks: Vec<u64> = group
        .columns
        .clone()
        .map(|j| {
            matrix.columns[j]
                .iter()
                .fold(0_u64, |acc, &r| acc | (1 << (r - group.rows.start)))
        })
        .collect();
    let wet = group
        .columns
        .clone()
        .enumerate()
        .filter(|&(_, j)| case.costs[j] == f64::INFINITY)
        .fold(0_u32, |acc, (bit, _)| acc | (1 << bit));
    let cover_syndrome = matrix.syndrome(&case.cover);
    let target = group.rows.clone().fold(0_u64, |acc, r| {
        acc | (u64::from((case.message[r] ^ cover_syndrome[r]) & 1) << (r - group.rows.start))
    });
    let mut best = GroupMinimum {
        feasible: false,
        rounded: f64::INFINITY,
        rescaled: f64::INFINITY,
        exact: None,
        rounded_of_exact: f64::INFINITY,
    };
    let mut pattern = 0_u32;
    let mut syndrome = 0_u64;
    for step in 0..(1_u64 << width) {
        if step > 0 {
            let bit = step.trailing_zeros() as usize;
            pattern ^= 1 << bit;
            syndrome ^= masks[bit];
        }
        if syndrome != target || pattern & wet != 0 {
            continue;
        }
        best.feasible = true;
        let rounded = rounded_sum(&case.costs, &group.columns, pattern, 1.0);
        best.rounded = best.rounded.min(rounded);
        best.rescaled = best
            .rescaled
            .min(rounded_sum(&case.costs, &group.columns, pattern, scale));
        let exact = Exact::sum(
            group
                .columns
                .clone()
                .enumerate()
                .filter(|&(bit, _)| (pattern >> bit) & 1 == 1)
                .map(|(_, j)| case.costs[j]),
        );
        if let Some(exact) = exact
            && best.exact.is_none_or(|current| exact < current)
        {
            best.exact = Some(exact);
            best.rounded_of_exact = rounded;
        }
    }
    best
}

/// The power of two the coder documents for its retry: `2^-(⌈log2 count⌉ + 1)` for `count`
/// finite costs, computed here with integers.
#[must_use]
pub fn retry_scale(count: usize) -> f64 {
    let mut exponent = 0_u32;
    while (1_u128 << exponent) < count as u128 {
        exponent += 1;
    }
    let mut scale = 1.0_f64;
    for _ in 0..=exponent {
        scale *= 0.5;
    }
    scale
}

/// The exact cost of the coder's flips (finite costs only).
fn exact_cost(case: &BinaryCase, stego: &[u8]) -> Option<Exact> {
    Exact::sum(
        (0..case.cover.len())
            .filter(|&j| stego[j] != case.cover[j])
            .map(|j| case.costs[j]),
    )
}

/// Compares `stc::binary_embed` on one case with the reference.
#[must_use]
pub fn compare(case: &BinaryCase) -> BinaryOutcome {
    let (n, m) = (case.cover.len(), case.message.len());
    let matrix = Matrix::new(n, m, &case.generators, case.height, case.segment);
    let groups = matrix.groups();
    let finite: Vec<f64> = case
        .costs
        .iter()
        .copied()
        .filter(|c| c.is_finite())
        .collect();
    let scale = retry_scale(finite.len());
    let minima: Vec<GroupMinimum> = groups
        .iter()
        .map(|group| search(case, &matrix, group, scale))
        .collect();
    let feasible = minima.iter().all(|g| g.feasible);
    let abs_rounded: f64 = finite.iter().map(|c| c.abs()).fold(0.0, |a, c| a + c);
    let overflow_regime = Exact::sum(finite.iter().map(|c| c.abs()))
        .is_some_and(|total| total > Exact::sum([f64::MAX]).unwrap_or_default());
    // The coder divides every cost by the power of two whenever the finite costs' absolute
    // values sum past f64::MAX (AUD-020-API005's fix), and works on the costs as given otherwise.
    let domain = if !feasible || m == 0 {
        Domain::None
    } else if abs_rounded.is_finite() {
        if minima.iter().all(|g| g.rounded.is_finite()) {
            Domain::Given
        } else {
            Domain::RefusedByDesign
        }
    } else if minima.iter().all(|g| g.rescaled.is_finite()) {
        Domain::Rescaled
    } else {
        Domain::RefusedByDesign
    };
    let mut outcome = BinaryOutcome {
        class: Class::Agree,
        detail: String::new(),
        feasible,
        embedded: false,
        domain,
        gap: None,
        relative_gap: None,
        overflow_regime,
    };
    let result = stc::Code::new(case.height, case.segment).and_then(|code| {
        stc::binary_embed(
            &case.cover,
            &case.costs,
            &case.message,
            &case.generators,
            code,
        )
    });
    match result {
        Ok(stego) => judge_vector(case, &matrix, &groups, &minima, &stego, &mut outcome),
        Err(StcError::Infeasible) if !feasible => {}
        Err(StcError::Infeasible) => {
            outcome.class = Class::Mismatch(if domain == Domain::RefusedByDesign {
                "binary-refuses-feasible-after-overflow"
            } else {
                "binary-refuses-feasible"
            });
            outcome.detail = format!("{} returned Infeasible", case.render());
        }
        Err(other) => {
            outcome.class = Class::Mismatch("binary-unexpected-error");
            outcome.detail = format!("{} returned {other:?}", case.render());
        }
    }
    outcome
}

/// Judges a returned vector: shape, syndrome, wet elements, optimality in the coder's domain,
/// and the exact gap.
fn judge_vector(
    case: &BinaryCase,
    matrix: &Matrix,
    groups: &[Group],
    minima: &[GroupMinimum],
    stego: &[u8],
    outcome: &mut BinaryOutcome,
) {
    outcome.embedded = true;
    let n = case.cover.len();
    if stego.len() != n || stego.iter().any(|&b| b > 1) {
        outcome.class = Class::Mismatch("binary-malformed-output");
        outcome.detail = format!("{} returned {stego:?}", case.render());
        return;
    }
    if matrix.syndrome(stego) != case.message {
        outcome.class = Class::Mismatch("binary-wrong-syndrome");
        outcome.detail = format!("{} returned {stego:?}", case.render());
        return;
    }
    if (0..n).any(|j| stego[j] != case.cover[j] && case.costs[j] == f64::INFINITY) {
        outcome.class = Class::Mismatch("binary-changes-wet-element");
        outcome.detail = format!("{} returned {stego:?}", case.render());
        return;
    }
    // The coder's own reader must agree with the matrix.
    match stc::Code::new(case.height, case.segment)
        .and_then(|code| stc::binary_extract(stego, case.message.len(), &case.generators, code))
    {
        Ok(read) if read == case.message => {}
        other => {
            outcome.class = Class::Mismatch("binary-extract-disagrees");
            outcome.detail = format!("{} → {stego:?}, binary_extract {other:?}", case.render());
            return;
        }
    }
    let exact_min = minima
        .iter()
        .try_fold(Exact::ZERO, |acc, g| g.exact.map(|e| sum_exact(&acc, &e)));
    let got = exact_cost(case, stego);
    if let (Some(got), Some(best)) = (got, exact_min) {
        outcome.gap = Some(got.minus(&best).approximate());
    }
    if case.message.is_empty() {
        if outcome.gap.is_some_and(|gap| gap > 0.0) {
            outcome.class = Class::Mismatch("binary-empty-message-ignores-negative-costs");
            outcome.detail = format!(
                "{} returned {stego:?}; the minimum flips every negative cost (gap {:e})",
                case.render(),
                outcome.gap.unwrap_or_default()
            );
        }
        return;
    }
    let scale = retry_scale(case.costs.iter().filter(|c| c.is_finite()).count());
    for (group, minimum) in groups.iter().zip(minima) {
        let pattern = group
            .columns
            .clone()
            .enumerate()
            .filter(|&(_, j)| stego[j] != case.cover[j])
            .fold(0_u32, |acc, (bit, _)| acc | (1 << bit));
        let given = rounded_sum(&case.costs, &group.columns, pattern, 1.0);
        let rescaled = rounded_sum(&case.costs, &group.columns, pattern, scale);
        let optimal = match outcome.domain {
            Domain::Given => given == minimum.rounded,
            Domain::Rescaled => rescaled == minimum.rescaled,
            Domain::None | Domain::RefusedByDesign => {
                given == minimum.rounded || rescaled == minimum.rescaled
            }
        };
        if !optimal {
            // A path summed to −∞, then a wet element added +∞: NaN, which no comparison
            // prefers, can replace the cheaper paths of a state.
            let negative_overflow = Exact::sum(
                group
                    .columns
                    .clone()
                    .map(|j| case.costs[j])
                    .filter(|c| c.is_finite() && *c < 0.0),
            )
            .is_some_and(|total| total < Exact::sum([-f64::MAX]).unwrap_or_default());
            let wet = group
                .columns
                .clone()
                .any(|j| case.costs[j] == f64::INFINITY);
            outcome.class = Class::Mismatch(if negative_overflow && wet {
                "binary-negative-overflow-meets-wet-element"
            } else if outcome.overflow_regime {
                "binary-suboptimal-in-own-domain-overflow"
            } else {
                "binary-suboptimal-in-own-domain"
            });
            outcome.detail = format!(
                "{} returned {stego:?}; group {:?}: rounded cost {given:e} (rescaled {rescaled:e}) \
                 vs minimum {:e} (rescaled {:e}), domain {:?}, exact gap {:e}",
                case.render(),
                group.columns,
                minimum.rounded,
                minimum.rescaled,
                outcome.domain,
                outcome.gap.unwrap_or(f64::NAN)
            );
            return;
        }
    }
    let Some(gap) = outcome.gap.filter(|gap| *gap > 0.0) else {
        return;
    };
    // A gap far below the rounding unit of the costs' magnitude is absorption by rounding. Both
    // may exceed the double range, so the ratio is taken between the exact sums.
    let (Some(got), Some(best), Some(magnitude)) = (
        exact_cost(case, stego),
        exact_min,
        Exact::sum(case.costs.iter().filter(|c| c.is_finite()).map(|c| c.abs())),
    ) else {
        return;
    };
    let relative = got.minus(&best).ratio(&magnitude);
    outcome.relative_gap = Some(relative);
    if relative <= 1e-12 {
        return;
    }
    let mixed =
        case.costs.iter().any(|&c| c < 0.0) && case.costs.iter().any(|&c| c > 0.0 && c.is_finite());
    let unreachable = minima.iter().any(|g| !g.rounded_of_exact.is_finite());
    outcome.class = if outcome.overflow_regime && mixed && unreachable {
        Class::Known("AUD-020-API005")
    } else {
        Class::Mismatch("binary-substantive-gap")
    };
    outcome.detail = format!(
        "{} returned {stego:?}; exact gap {gap:e}, {relative:e} of Σ|cost|",
        case.render()
    );
}

/// Exact `a + b`.
fn sum_exact(a: &Exact, b: &Exact) -> Exact {
    a.minus(&Exact::ZERO.minus(b))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn retry_scale_is_the_documented_power() {
        assert_eq!(retry_scale(1), 0.5);
        assert_eq!(retry_scale(2), 0.25);
        assert_eq!(retry_scale(3), 0.125);
        assert_eq!(retry_scale(4), 0.125);
        assert_eq!(retry_scale(5), 0.0625);
    }

    #[test]
    fn crate_examples_agree() {
        let case = BinaryCase {
            cover: vec![0, 0, 0],
            costs: vec![f64::MAX, 1.0, f64::MAX],
            message: vec![1],
            generators: vec![1, 1, 1],
            height: 1,
            segment: 1,
        };
        let outcome = compare(&case);
        assert_eq!(outcome.class, Class::Agree, "{}", outcome.detail);
    }
}
