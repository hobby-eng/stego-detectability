//! Reference for the ternary coder: Algorithm 1 of Filler, Judas and Fridrich (IEEE TIFS 6(3),
//! 2011, section VI), ±1 embedding as two binary layers.
//!
//! Definitions used, from the paper and the crate's documentation only:
//!
//! - `P1(y) = y mod 2` and `P2(y) = ⌊y/2⌋ mod 2`; within `{x − 1, x, x + 1}` the pair
//!   `(P1, P2)` identifies the value. Exactly one of the two changes flips `P2` ("toward"); the
//!   other ("away") keeps it.
//! - The optimal change distribution at multiplier `λ` is `π(x + d) ∝ exp(−λ ρ(x + d))` with
//!   `ρ(x) = 0`, and `λ` makes the ternary entropies sum to the message length.
//! - Layer one embeds the first bits into `P2` with binary costs `ln((1 − q)/q)`, `q` the
//!   probability of the toward change. Layer two embeds the rest into `P1`; an element whose
//!   `P2` flipped is fixed (wet), the others may take the away change. The paper's layer-two cost
//!   is `λ ρ_away`; the coder uses `ρ_away`, the same minimiser for `λ > 0`, and the check below
//!   uses the coder's.
//! - The layers' parity-check matrices are the binary coder's (see [`Matrix`]) with the columns
//!   `stc::columns(n, h, seed ^ 2)` for layer one and `seed ^ 1` for layer two
//!   (`stc.rs:492,512,574,581`, the only facts taken from the code). After the audit
//!   (AUD-021-API008) the crate documents `stc::columns(n, h, stc::layer_seed(seed, layer))`.
//! - After the audit (AUD-020-API006, AUD-021-API011, API012) the coder documents its layers as:
//!   layer one the cheapest solution after which layer two has one (exhaustively on covers of up
//!   to 16 elements), in costs divided by λ where some `λρ` overflows; with no layer-one bits,
//!   layer two at `min(ρ+, ρ−)` per element, each change in its cheaper direction; and the
//!   automatic split tries every split, nearest to the expected payload first, up to 64.
//!
//! The comparison checks the stego values (±1 changes in permitted directions only), both
//! syndromes, the reported fields, the payload equation for `λ`, the optimality of each layer by
//! exhaustive search in the coder's layer costs, and classifies refusals by an exhaustive
//! feasibility search (layer one enumerated, layer two decided over GF(2)). For eight elements
//! or fewer it also measures the gap to the joint minimum over all `3^n` stego vectors.

use crate::gf2::{self, Basis, Bits};
use crate::matrix::Matrix;
use crate::{Class, render_costs};
use stego_next::model::Costs;
use stego_next::stc::{self, StcError, Ternary};

/// The free-move value of `λ` the coder returns when zero-cost moves alone carry the payload.
pub const FREE_MOVE_LAMBDA: f64 = 1e300;
/// Layer-one shares the automatic split tries, in order (`stc.rs:22`).
pub const SPLITS: [f64; 7] = [1.0, 1.02, 0.98, 1.05, 0.95, 1.1, 0.9];

/// One ternary embedding problem.
#[derive(Clone, Debug)]
pub struct TernaryCase {
    /// Cover values.
    pub cover: Vec<i32>,
    /// Costs of `+1`; infinity forbids it.
    pub plus: Vec<f64>,
    /// Costs of `−1`; infinity forbids it.
    pub minus: Vec<f64>,
    /// Message bits.
    pub message: Vec<u8>,
    /// Column seed.
    pub seed: u64,
    /// Message bits per trellis segment.
    pub segment: usize,
    /// Constraint height.
    pub height: usize,
    /// Bits of layer one for `ternary_embed_split_with`; None for `ternary_embed_with`.
    pub first: Option<usize>,
}

impl TernaryCase {
    /// A Rust expression that reproduces the call.
    #[must_use]
    pub fn render(&self) -> String {
        let costs = format!(
            "&Costs {{ plus: {}.to_vec(), minus: {}.to_vec() }}",
            render_costs(&self.plus),
            render_costs(&self.minus)
        );
        let segment = if self.segment == usize::MAX {
            "usize::MAX".to_owned()
        } else {
            self.segment.to_string()
        };
        let code = format!("Code::new({}, {segment})?", self.height);
        match self.first {
            Some(first) => format!(
                "ternary_embed_split(&{:?}, {costs}, &{:?}, {}, {code}, {first})",
                self.cover, self.message, self.seed
            ),
            None => format!(
                "ternary_embed(&{:?}, {costs}, &{:?}, {}, {code})",
                self.cover, self.message, self.seed
            ),
        }
    }
}

/// What the comparison of one case found.
#[derive(Clone, Debug)]
pub struct TernaryOutcome {
    /// Agreement, known difference or new mismatch.
    pub class: Class,
    /// Details of a difference.
    pub detail: String,
    /// The coder returned an embedding.
    pub embedded: bool,
    /// The coder refused with `Infeasible`.
    pub refused: bool,
    /// Distortion over the joint minimum, minus one (eight elements or fewer).
    pub joint_gap: Option<f64>,
    /// `|payload(λ) − m|` in bits, for a finite non-sentinel `λ`.
    pub lambda_error: Option<f64>,
}

/// `P1(y) = y mod 2`, from the two's-complement low bit.
#[must_use]
pub fn p1(y: i64) -> u8 {
    (y & 1) as u8
}

/// `P2(y) = ⌊y/2⌋ mod 2`, from an arithmetic shift (floor division).
#[must_use]
pub fn p2(y: i64) -> u8 {
    ((y >> 1) & 1) as u8
}

/// The change (+1 or −1) that flips `P2(x)`.
#[must_use]
pub fn toward(x: i64) -> i64 {
    if p2(x + 1) != p2(x) { 1 } else { -1 }
}

/// Log-weight `−λρ` of a change, `−∞` when forbidden.
fn log_weight(lambda: f64, rho: f64) -> f64 {
    if rho.is_finite() {
        -(lambda * rho)
    } else {
        f64::NEG_INFINITY
    }
}

/// `ln Σ e^v`, `−∞` for an empty or all-`−∞` list.
fn log_sum_exp(values: &[f64]) -> f64 {
    let top = values.iter().copied().fold(f64::NEG_INFINITY, f64::max);
    if top == f64::NEG_INFINITY {
        return top;
    }
    top + values.iter().map(|v| (v - top).exp()).sum::<f64>().ln()
}

/// `[P(+1), P(−1)]` of the optimal distribution at `λ`.
#[must_use]
pub fn probabilities(lambda: f64, plus: f64, minus: f64) -> [f64; 2] {
    let (up, down) = (log_weight(lambda, plus), log_weight(lambda, minus));
    let z = log_sum_exp(&[0.0, up, down]);
    [(up - z).exp(), (down - z).exp()]
}

/// Ternary entropy in bits of `[P(+1), P(−1)]`.
fn entropy(probabilities: [f64; 2]) -> f64 {
    let stay = 1.0 - probabilities[0] - probabilities[1];
    [probabilities[0], probabilities[1], stay]
        .iter()
        .filter(|p| **p > 0.0)
        .map(|p| -p * p.log2())
        .sum()
}

/// Bits the optimal distribution carries at `λ`.
#[must_use]
pub fn payload(plus: &[f64], minus: &[f64], lambda: f64) -> f64 {
    plus.iter()
        .zip(minus)
        .map(|(&p, &m)| entropy(probabilities(lambda, p, m)))
        .sum()
}

/// Per element: the toward direction, its cost and the away cost.
#[derive(Clone, Copy, Debug)]
struct Element {
    toward: i64,
    rho_toward: f64,
    rho_away: f64,
}

fn elements(case: &TernaryCase) -> Vec<Element> {
    (0..case.cover.len())
        .map(|i| {
            let t = toward(i64::from(case.cover[i]));
            let (rho_toward, rho_away) = if t == 1 {
                (case.plus[i], case.minus[i])
            } else {
                (case.minus[i], case.plus[i])
            };
            Element {
                toward: t,
                rho_toward,
                rho_away,
            }
        })
        .collect()
}

/// Layer-one cost `ln((1 − q)/q)`, `q` the probability of the toward change, in log form.
fn layer_one_cost(lambda: f64, element: &Element) -> f64 {
    let t = log_weight(lambda, element.rho_toward);
    if t == f64::NEG_INFINITY {
        return f64::INFINITY;
    }
    let a = log_weight(lambda, element.rho_away);
    let z = log_sum_exp(&[0.0, t, a]);
    let log_q = t - z;
    let log_rest = log_sum_exp(&[0.0, a]) - z;
    log_rest - log_q
}

/// Column bit masks (rows below 64) of a matrix.
fn masks(matrix: &Matrix) -> Vec<u64> {
    matrix
        .columns
        .iter()
        .map(|rows| rows.iter().fold(0_u64, |acc, &r| acc | (1 << r)))
        .collect()
}

/// The message bits `bits` as a mask.
fn mask_of(bits: &[u8]) -> u64 {
    bits.iter()
        .enumerate()
        .fold(0_u64, |acc, (r, &b)| acc | (u64::from(b & 1) << r))
}

/// `H · v` as a mask, `v` one bit per element.
fn syndrome_mask(columns: &[u64], v: &[u8]) -> u64 {
    columns
        .iter()
        .zip(v)
        .filter(|(_, b)| **b & 1 == 1)
        .fold(0, |acc, (c, _)| acc ^ c)
}

/// Minimum of `Σ cost` over flip patterns `d` (allowed where `allowed` is set) with
/// `H · d = target`, by Gray-code enumeration; None when no pattern is valid.
fn minimum(columns: &[u64], costs: &[f64], allowed: u32, target: u64) -> Option<f64> {
    minimum_where(columns, costs, allowed, target, |_| true)
}

/// [`minimum`] over the valid patterns that `accept` also takes.
fn minimum_where(
    columns: &[u64],
    costs: &[f64],
    allowed: u32,
    target: u64,
    accept: impl Fn(u32) -> bool,
) -> Option<f64> {
    let n = columns.len();
    let (mut pattern, mut syndrome, mut best) = (0_u32, 0_u64, None::<f64>);
    for step in 0..(1_u64 << n) {
        if step > 0 {
            let bit = step.trailing_zeros() as usize;
            pattern ^= 1 << bit;
            syndrome ^= columns[bit];
        }
        if syndrome == target && pattern & !allowed == 0 && accept(pattern) {
            let cost: f64 = (0..n)
                .filter(|&i| (pattern >> i) & 1 == 1)
                .map(|i| costs[i])
                .sum();
            best = Some(best.map_or(cost, |b| b.min(cost)));
        }
    }
    best
}

/// The two layer matrices for a split, or None when a layer exceeds the cover (a capacity
/// refusal).
fn layers(case: &TernaryCase, first: usize) -> Option<(Matrix, Matrix)> {
    let (n, m) = (case.cover.len(), case.message.len());
    if first > m || first > n || m - first > n {
        return None;
    }
    let second = stc::columns(
        n,
        case.height,
        stc::layer_seed(case.seed, stc::Layer::Second),
    )
    .ok()?;
    let lsb = stc::columns(n, case.height, stc::layer_seed(case.seed, stc::Layer::Lsb)).ok()?;
    Some((
        Matrix::new(n, first, &second, case.height, case.segment),
        Matrix::new(n, m - first, &lsb, case.height, case.segment),
    ))
}

/// Whether some stego vector carries the split `first`: layer one enumerated, layer two decided
/// over GF(2). A change is possible where its cost is finite.
#[must_use]
pub fn split_feasible(case: &TernaryCase, first: usize) -> bool {
    let Some((h2, h1)) = layers(case, first) else {
        return false;
    };
    let n = case.cover.len();
    let items = elements(case);
    let x: Vec<i64> = case.cover.iter().map(|&v| i64::from(v)).collect();
    let c2 = masks(&h2);
    let x2: Vec<u8> = x.iter().map(|&v| p2(v)).collect();
    let target2 = mask_of(&case.message[..first]) ^ syndrome_mask(&c2, &x2);
    let toward_ok = (0..n)
        .filter(|&i| items[i].rho_toward.is_finite())
        .fold(0_u32, |acc, i| acc | (1 << i));
    let columns1 = bit_columns(&h1);
    let (mut pattern, mut syndrome) = (0_u32, 0_u64);
    for step in 0..(1_u64 << n) {
        if step > 0 {
            let bit = step.trailing_zeros() as usize;
            pattern ^= 1 << bit;
            syndrome ^= c2[bit];
        }
        if syndrome != target2 || pattern & !toward_ok != 0 {
            continue;
        }
        if lsb_feasible(case, &items, &x, &columns1, h1.rows, first, pattern) {
            return true;
        }
    }
    false
}

/// The columns of a matrix as GF(2) vectors of its rows.
fn bit_columns(matrix: &Matrix) -> Vec<Bits> {
    matrix
        .columns
        .iter()
        .map(|rows| {
            let mut v = gf2::zeros(matrix.rows);
            for &r in rows {
                gf2::set(&mut v, r);
            }
            v
        })
        .collect()
}

/// Whether layer two has a solution after the layer-one flips `pattern`: base parities after
/// layer one, free where unflipped and the away change is finite, decided over GF(2).
fn lsb_feasible(
    case: &TernaryCase,
    items: &[Element],
    x: &[i64],
    columns1: &[Bits],
    rows1: usize,
    first: usize,
    pattern: u32,
) -> bool {
    let mut target1 = gf2::zeros(rows1);
    for (r, &bit) in case.message[first..].iter().enumerate() {
        if bit == 1 {
            gf2::set(&mut target1, r);
        }
    }
    let mut basis = Basis::new(rows1);
    for i in 0..case.cover.len() {
        let flipped = (pattern >> i) & 1 == 1;
        if p1(x[i]) ^ u8::from(flipped) == 1 {
            gf2::xor_into(&mut target1, &columns1[i]);
        }
        if !flipped && items[i].rho_away.is_finite() {
            basis.insert(&columns1[i]);
        }
    }
    basis.contains(&target1)
}

/// The layer-one sizes the automatic split tries at `λ` (`stc.rs:400-406`; after the audit the
/// crate documents the shares first, then every other split whose layers fit the cover by its
/// distance from the expected payload, each once, at most 64).
#[must_use]
pub fn tried_splits(case: &TernaryCase, lambda: f64) -> Vec<usize> {
    let expected: f64 = elements(case)
        .iter()
        .map(|e| {
            let q = if e.toward == 1 {
                probabilities(lambda, e.rho_toward, e.rho_away)[0]
            } else {
                probabilities(lambda, e.rho_away, e.rho_toward)[1]
            };
            if q <= 0.0 || q >= 1.0 {
                0.0
            } else {
                -q * q.log2() - (1.0 - q) * (1.0 - q).log2()
            }
        })
        .sum();
    let (m, n) = (case.message.len(), case.cover.len());
    let fits = |s: usize| s <= n && m - s <= n;
    let mut tried: Vec<usize> = Vec::new();
    for share in SPLITS {
        let s = ((expected * share).round() as usize).min(m);
        if fits(s) && !tried.contains(&s) {
            tried.push(s);
        }
    }
    let mut rest: Vec<usize> = (0..=m)
        .filter(|&s| fits(s) && !tried.contains(&s))
        .collect();
    rest.sort_by(|a, b| {
        (*a as f64 - expected)
            .abs()
            .total_cmp(&(*b as f64 - expected).abs())
    });
    tried.extend(rest);
    tried.truncate(64);
    tried
}

/// Compares the coder on one case with the reference.
#[must_use]
pub fn compare(case: &TernaryCase) -> TernaryOutcome {
    let costs = Costs {
        plus: case.plus.clone(),
        minus: case.minus.clone(),
    };
    let result = stc::Code::new(case.height, case.segment).and_then(|code| match case.first {
        Some(first) => {
            stc::ternary_embed_split(&case.cover, &costs, &case.message, case.seed, code, first)
        }
        None => stc::ternary_embed(&case.cover, &costs, &case.message, case.seed, code),
    });
    let mut outcome = TernaryOutcome {
        class: Class::Agree,
        detail: String::new(),
        embedded: false,
        refused: false,
        joint_gap: None,
        lambda_error: None,
    };
    match result {
        Ok(ternary) => {
            outcome.embedded = true;
            if let Err((class, detail)) = judge(case, &ternary, &mut outcome) {
                outcome.class = class;
                outcome.detail = detail;
            }
        }
        Err(StcError::Infeasible) => {
            outcome.refused = true;
            (outcome.class, outcome.detail) = classify_refusal(case, &costs);
        }
        Err(StcError::Capacity) => {
            (outcome.class, outcome.detail) = classify_capacity(case, &costs);
        }
        Err(other) => {
            outcome.class = Class::Mismatch("ternary-unexpected-error");
            outcome.detail = format!("{} returned {other:?}", case.render());
        }
    }
    outcome
}

/// A failed check: its class and details.
type Failure = (Class, String);

/// Checks a returned embedding.
fn judge(case: &TernaryCase, t: &Ternary, outcome: &mut TernaryOutcome) -> Result<(), Failure> {
    let (n, m) = (case.cover.len(), case.message.len());
    let fail = |name: &'static str, what: String| {
        Err((
            Class::Mismatch(name),
            format!("{} → {t:?}: {what}", case.render()),
        ))
    };
    let first = t.layer_bits[0];
    if t.stego.len() != n
        || first.checked_add(t.layer_bits[1]) != Some(m)
        || case.first.is_some_and(|f| f != first)
    {
        return fail(
            "ternary-malformed-output",
            "shape or layer sizes".to_owned(),
        );
    }
    let mut changes = 0;
    let mut distortion = 0.0_f64;
    for i in 0..n {
        let delta = i64::from(t.stego[i]) - i64::from(case.cover[i]);
        let cost = match delta {
            0 => continue,
            1 => case.plus[i],
            -1 => case.minus[i],
            _ => return fail("ternary-change-larger-than-one", format!("element {i}")),
        };
        if !cost.is_finite() {
            return fail("ternary-forbidden-direction", format!("element {i}"));
        }
        changes += 1;
        distortion += cost;
    }
    if changes != t.changes || distortion != t.distortion {
        return fail(
            "ternary-reported-fields",
            format!("changes {changes}, distortion {distortion:e}"),
        );
    }
    let Some((h2, h1)) = layers(case, first) else {
        return fail(
            "ternary-malformed-output",
            "layer larger than cover".to_owned(),
        );
    };
    let y: Vec<i64> = t.stego.iter().map(|&v| i64::from(v)).collect();
    let second: Vec<u8> = y.iter().map(|&v| p2(v)).collect();
    let low: Vec<u8> = y.iter().map(|&v| p1(v)).collect();
    if h2.syndrome(&second) != case.message[..first] || h1.syndrome(&low) != case.message[first..] {
        return fail("ternary-wrong-syndrome", String::new());
    }
    match stc::Code::new(case.height, case.segment)
        .and_then(|code| stc::ternary_extract(&t.stego, t.layer_bits, case.seed, code))
    {
        Ok(read) if read == case.message => {}
        other => return fail("ternary-extract-disagrees", format!("{other:?}")),
    }
    if m == 0 {
        return Ok(());
    }
    check_lambda(case, t, outcome).or_else(|what| fail("ternary-lambda", what))?;
    check_layers(case, t, &h2, &h1).or_else(|what| fail("ternary-layer-not-minimal", what))?;
    if n <= 8 {
        outcome.joint_gap = joint_gap(case, t, &h2, &h1);
    }
    Ok(())
}

/// The payload equation and the probabilities at the coder's `λ`.
fn check_lambda(
    case: &TernaryCase,
    t: &Ternary,
    outcome: &mut TernaryOutcome,
) -> Result<(), String> {
    let m = case.message.len() as f64;
    let lambda = t.lambda;
    if lambda == f64::INFINITY {
        // After AUD-020-API007's fix the coder reports λ = +∞ exactly where λ exceeds f64::MAX.
        let costs = Costs {
            plus: case.plus.clone(),
            minus: case.minus.clone(),
        };
        return match stc::solve_lambda(&costs, m) {
            Err(StcError::Range) => Ok(()),
            other => Err(format!("λ = +∞ where solve_lambda gives {other:?}")),
        };
    }
    for i in 0..case.cover.len() {
        let ours = probabilities(lambda, case.plus[i], case.minus[i]);
        let Ok(theirs) = stc::change_probabilities(lambda, case.plus[i], case.minus[i]) else {
            return Err(format!(
                "change_probabilities refuses λ = {lambda:e} at element {i}"
            ));
        };
        if (ours[0] - theirs[0]).abs() > 1e-12 || (ours[1] - theirs[1]).abs() > 1e-12 {
            return Err(format!(
                "change_probabilities at element {i}: {theirs:?} vs {ours:?}"
            ));
        }
    }
    if lambda >= FREE_MOVE_LAMBDA {
        let free: f64 = case
            .plus
            .iter()
            .zip(&case.minus)
            .map(|(&p, &q)| (1.0 + f64::from(u8::from(p == 0.0) + u8::from(q == 0.0))).log2())
            .sum();
        if free + 1e-9 < m {
            return Err(format!("free-move λ but zero-cost moves carry only {free}"));
        }
        return Ok(());
    }
    let error = (payload(&case.plus, &case.minus, lambda) - m).abs();
    outcome.lambda_error = Some(error);
    if error > 1e-6 * m.max(1.0) {
        return Err(format!(
            "payload at λ = {lambda:e} differs from {m} by {error:e}"
        ));
    }
    // The cheaper search from a guess must solve the same equation.
    if lambda > 0.0 {
        let costs = Costs {
            plus: case.plus.clone(),
            minus: case.minus.clone(),
        };
        for guess in [lambda * 4.0, lambda / 4.0] {
            let near = stc::solve_lambda_near(&costs, m, guess, 1e-9);
            let near_error = near.map(|l| (payload(&case.plus, &case.minus, l) - m).abs());
            if !near_error.is_ok_and(|e| e <= 1e-5 * m.max(1.0)) {
                return Err(format!(
                    "solve_lambda_near from {guess:e}: {near:?}, payload error {near_error:?}"
                ));
            }
        }
    }
    Ok(())
}

/// Each layer minimal by exhaustive search in the coder's layer costs.
fn check_layers(case: &TernaryCase, t: &Ternary, h2: &Matrix, h1: &Matrix) -> Result<(), String> {
    let n = case.cover.len();
    if n > 16 {
        return Ok(());
    }
    let first = t.layer_bits[0];
    let items = elements(case);
    let x: Vec<i64> = case.cover.iter().map(|&v| i64::from(v)).collect();
    let y: Vec<i64> = t.stego.iter().map(|&v| i64::from(v)).collect();
    if first == 0 {
        return check_free_lsb_layer(case, &items, &x, &y, &masks(h1));
    }
    // Layer one: minimal among the solutions after which layer two has one.
    let c2 = layer_one_costs(t.lambda, &items);
    let cols2 = masks(h2);
    let x2: Vec<u8> = x.iter().map(|&v| p2(v)).collect();
    let target2 = mask_of(&case.message[..first]) ^ syndrome_mask(&cols2, &x2);
    let finite2 = (0..n)
        .filter(|&i| c2[i].is_finite())
        .fold(0_u32, |acc, i| acc | (1 << i));
    let chosen2: Vec<usize> = (0..n).filter(|&i| p2(y[i]) != x2[i]).collect();
    let cost2: f64 = chosen2.iter().map(|&i| c2[i]).sum();
    let columns1 = bit_columns(h1);
    let best2 = minimum_where(&cols2, &c2, finite2, target2, |pattern| {
        lsb_feasible(case, &items, &x, &columns1, h1.rows, first, pattern)
    });
    let scale2: f64 = c2.iter().filter(|c| c.is_finite()).map(|c| c.abs()).sum();
    match best2 {
        Some(best) if cost2 <= best + 1e-9 * scale2.max(1e-300) => {}
        other => {
            return Err(format!(
                "layer one costs {cost2:e} at λ = {:e}, minimum {other:?}",
                t.lambda
            ));
        }
    }
    // Layer two, given the coder's layer one.
    let cols1 = masks(h1);
    let flipped = chosen2.iter().fold(0_u32, |acc, &i| acc | (1 << i));
    let base: Vec<u8> = (0..n)
        .map(|i| p1(x[i]) ^ u8::from((flipped >> i) & 1 == 1))
        .collect();
    let target1 = mask_of(&case.message[first..]) ^ syndrome_mask(&cols1, &base);
    let c1: Vec<f64> = items.iter().map(|e| e.rho_away).collect();
    let free1 = (0..n)
        .filter(|&i| (flipped >> i) & 1 == 0 && c1[i].is_finite())
        .fold(0_u32, |acc, i| acc | (1 << i));
    let cost1: f64 = (0..n).filter(|&i| p1(y[i]) != base[i]).map(|i| c1[i]).sum();
    let scale1: f64 = c1.iter().filter(|c| c.is_finite()).sum();
    match minimum(&cols1, &c1, free1, target1) {
        Some(best) if cost1 <= best + 1e-9 * scale1.max(1e-300) => Ok(()),
        other => Err(format!("layer two costs {cost1:e}, minimum {other:?}")),
    }
}

/// Layer-one costs at `λ` as the coder documents them: `ln((1 − q)/q)`, all divided by `λ` (then
/// above 1) when some finite toward cost overflows `λρ`, which keeps every finite cost finite and
/// the minimiser unchanged (AUD-020-API006's fix).
fn layer_one_costs(lambda: f64, items: &[Element]) -> Vec<f64> {
    let overflow = items
        .iter()
        .any(|e| e.rho_toward.is_finite() && (lambda * e.rho_toward).is_infinite());
    items
        .iter()
        .map(|e| {
            if !overflow {
                layer_one_cost(lambda, e)
            } else if e.rho_toward.is_finite() {
                // ln((1 − q)/q) = λρt + ln(1 + e^{−λρa}), divided by λ.
                e.rho_toward + log_sum_exp(&[0.0, log_weight(lambda, e.rho_away)]) / lambda
            } else {
                f64::INFINITY
            }
        })
        .collect()
}

/// With no layer-one bits nothing constrains the second bit: layer two is one binary layer over
/// every element with a permitted change, at `min(ρ+, ρ−)`, each change in its cheaper
/// direction (AUD-021-API012's fix).
fn check_free_lsb_layer(
    case: &TernaryCase,
    items: &[Element],
    x: &[i64],
    y: &[i64],
    cols1: &[u64],
) -> Result<(), String> {
    let n = case.cover.len();
    let c1: Vec<f64> = items.iter().map(|e| e.rho_toward.min(e.rho_away)).collect();
    let free1 = (0..n)
        .filter(|&i| c1[i].is_finite())
        .fold(0_u32, |acc, i| acc | (1 << i));
    let base: Vec<u8> = x.iter().map(|&v| p1(v)).collect();
    let target1 = mask_of(&case.message) ^ syndrome_mask(cols1, &base);
    let mut cost1 = 0.0;
    for i in (0..n).filter(|&i| y[i] != x[i]) {
        let paid = if y[i] > x[i] {
            case.plus[i]
        } else {
            case.minus[i]
        };
        if paid != c1[i] {
            return Err(format!(
                "element {i} takes the dearer change: {paid:e} where {:e} is permitted",
                c1[i]
            ));
        }
        cost1 += paid;
    }
    let scale1: f64 = c1.iter().filter(|c| c.is_finite()).sum();
    match minimum(cols1, &c1, free1, target1) {
        Some(best) if cost1 <= best + 1e-9 * scale1.max(1e-300) => Ok(()),
        other => Err(format!("layer two costs {cost1:e}, minimum {other:?}")),
    }
}

/// The coder's distortion over the minimum over all stego vectors with both syndromes.
fn joint_gap(case: &TernaryCase, t: &Ternary, h2: &Matrix, h1: &Matrix) -> Option<f64> {
    let n = case.cover.len();
    let first = t.layer_bits[0];
    let (cols2, cols1) = (masks(h2), masks(h1));
    let target2 = mask_of(&case.message[..first]);
    let target1 = mask_of(&case.message[first..]);
    let options: Vec<Vec<(i64, f64)>> = (0..n)
        .map(|i| {
            let mut list = vec![(0_i64, 0.0_f64)];
            if case.plus[i].is_finite() {
                list.push((1, case.plus[i]));
            }
            if case.minus[i].is_finite() {
                list.push((-1, case.minus[i]));
            }
            list
        })
        .collect();
    let mut index = vec![0_usize; n];
    let mut best = f64::INFINITY;
    loop {
        let (mut s2, mut s1, mut cost) = (0_u64, 0_u64, 0.0_f64);
        for i in 0..n {
            let (delta, rho) = options[i][index[i]];
            let value = i64::from(case.cover[i]) + delta;
            if p2(value) == 1 {
                s2 ^= cols2[i];
            }
            if p1(value) == 1 {
                s1 ^= cols1[i];
            }
            cost += rho;
        }
        if s2 == target2 && s1 == target1 {
            best = best.min(cost);
        }
        // Next combination (mixed radix).
        let mut i = 0;
        while i < n {
            index[i] += 1;
            if index[i] < options[i].len() {
                break;
            }
            index[i] = 0;
            i += 1;
        }
        if i == n {
            break;
        }
    }
    if best.is_finite() && best > 0.0 {
        Some(t.distortion / best - 1.0)
    } else if best == 0.0 {
        Some(if t.distortion == 0.0 {
            0.0
        } else {
            f64::INFINITY
        })
    } else {
        None
    }
}

/// Whether layer one alone has a solution for split `first` in the coder's layer-one costs at
/// `λ`, where an overflow of `λ ρ` makes a finite toward cost infinite.
fn layer_one_feasible(case: &TernaryCase, first: usize, lambda: f64) -> bool {
    let Some((h2, _)) = layers(case, first) else {
        return false;
    };
    let n = case.cover.len();
    let c2 = layer_one_costs(lambda, &elements(case));
    let cols2 = masks(&h2);
    let x2: Vec<u8> = case.cover.iter().map(|&v| p2(i64::from(v))).collect();
    let target2 = mask_of(&case.message[..first]) ^ syndrome_mask(&cols2, &x2);
    let finite2 = (0..n)
        .filter(|&i| c2[i].is_finite())
        .fold(0_u32, |acc, i| acc | (1 << i));
    minimum(&cols2, &c2, finite2, target2).is_some()
}

/// Classifies an `Infeasible` refusal by its mechanism:
///
/// - no split the coder tried has an embedding: AUD-020-API006 (narrow split range);
/// - the only tried splits with an embedding have an empty layer one: layer two offers only the
///   away change although nothing constrains the second bit (new);
/// - a tried split with an embedding has a solvable layer one in the coder's costs: layer one's
///   minimum-cost choice left layer two without a solution (new);
/// - otherwise `λ ρ` overflowed and made layer one unsolvable: AUD-020-API006.
fn classify_refusal(case: &TernaryCase, costs: &Costs) -> Failure {
    let m = case.message.len();
    // The classification enumerates every flip pattern of the cover and keeps a layer's rows in
    // one u64, so a refusal past 16 elements or 64 message bits is reported, not classified.
    if case.cover.len() > 16 || m > 64 {
        let lambda = stc::solve_lambda(costs, m as f64).unwrap_or(f64::NAN);
        let detail = format!(
            "Infeasible with n = {}, m = {m}, first = {:?}, segment = {}, height = {}, seed = {}, λ = {lambda:e}",
            case.cover.len(),
            case.first,
            case.segment,
            case.height,
            case.seed
        );
        return (Class::Mismatch("ternary-refusal-not-classified"), detail);
    }
    let candidates: Vec<usize> = match case.first {
        Some(first) => vec![first],
        None => (0..=m).collect(),
    };
    let feasible: Vec<usize> = candidates
        .into_iter()
        .filter(|&s| split_feasible(case, s))
        .collect();
    if feasible.is_empty() {
        return (Class::Agree, String::new());
    }
    let lambda = stc::solve_lambda(costs, m as f64).unwrap_or(f64::NAN);
    let tried = match case.first {
        Some(first) => vec![first],
        None => tried_splits(case, lambda),
    };
    let detail = format!(
        "{} returned Infeasible; splits with an embedding {feasible:?}, tried {tried:?}, λ = {lambda:e}",
        case.render()
    );
    let missed: Vec<usize> = tried
        .iter()
        .copied()
        .filter(|s| feasible.contains(s))
        .collect();
    if missed.is_empty() {
        return (Class::Known("AUD-020-API006"), detail);
    }
    if missed.iter().all(|&s| s == 0) {
        return (
            Class::Mismatch("ternary-refuses-with-empty-first-layer"),
            detail,
        );
    }
    if missed
        .iter()
        .any(|&s| s > 0 && layer_one_feasible(case, s, lambda))
    {
        let kind = if case.first.is_some() {
            "ternary-split-refuses-after-layer-one"
        } else {
            "ternary-auto-refuses-after-layer-one"
        };
        return (Class::Mismatch(kind), detail);
    }
    (Class::Known("AUD-020-API006"), detail)
}

/// Classifies a `Capacity` refusal: expected when the cover's capacity at λ = 0 is below the
/// message, or when a layer of the split the coder used last would exceed the cover.
fn classify_capacity(case: &TernaryCase, costs: &Costs) -> Failure {
    let (n, m) = (case.cover.len(), case.message.len());
    let capacity = payload(&case.plus, &case.minus, 0.0);
    if capacity < m as f64 {
        return (Class::Agree, String::new());
    }
    let detail = format!(
        "{} returned Capacity; capacity {capacity} bits",
        case.render()
    );
    match stc::solve_lambda(costs, m as f64) {
        Ok(_) => {}
        Err(_) => {
            let tiny = costs
                .plus
                .iter()
                .chain(&costs.minus)
                .filter(|c| c.is_finite() && **c > 0.0)
                .all(|c| *c < 1e-290);
            let class = if tiny {
                Class::Known("AUD-020-API007")
            } else {
                Class::Mismatch("ternary-solver-capacity")
            };
            return (class, detail);
        }
    }
    // After the audit the automatic split tries only splits whose layers fit the cover, so it
    // reports Capacity only for a payload beyond the capacity.
    let Some(last) = case.first else {
        return (Class::Mismatch("ternary-unexpected-capacity"), detail);
    };
    if last > n || m.saturating_sub(last) > n {
        return (Class::Agree, String::new());
    }
    (Class::Mismatch("ternary-unexpected-capacity"), detail)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Exactly one of the two changes flips the second bit, and the pair of bits identifies the
    /// value among its neighbours.
    #[test]
    fn bit_definitions() {
        for x in -1000_i64..=1000 {
            let t = toward(x);
            assert_ne!(p2(x + t), p2(x));
            assert_eq!(p2(x - t), p2(x));
            let pairs = [x - 1, x, x + 1].map(|v| (p1(v), p2(v)));
            assert_ne!(pairs[0], pairs[1]);
            assert_ne!(pairs[1], pairs[2]);
            assert_ne!(pairs[0], pairs[2]);
            assert_eq!(i64::from(p1(x)), x.rem_euclid(2));
            assert_eq!(i64::from(p2(x)), x.div_euclid(2).rem_euclid(2));
        }
    }

    /// The layer-one cost equals `ln((1 − q)/q)` computed directly where that is accurate.
    #[test]
    fn layer_one_cost_definition() {
        for (lambda, t, a) in [(1.0, 1.0, 2.0), (0.5, 3.0, f64::INFINITY), (2.0, 0.0, 0.0)] {
            let e = Element {
                toward: 1,
                rho_toward: t,
                rho_away: a,
            };
            let q = probabilities(lambda, t, a)[0];
            let direct = ((1.0 - q) / q).ln();
            assert!((layer_one_cost(lambda, &e) - direct).abs() < 1e-12);
        }
    }
}
