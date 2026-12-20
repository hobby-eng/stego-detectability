//! The ternary coder: ±1 changes as two binary layers (Algorithm 1 of Filler, Judas and
//! Fridrich, section VI), the layer split, and the searches that keep a split with an embedding
//! from being refused.

use super::lambda::{Multiplier, entropy2, solve_lambda};
use super::{
    Code, Layer, StcError, binary_embed, columns, extract_bits, layer_seed, lsb, second_bit,
};
use crate::model::Costs;

/// Relative sizes of the first layer tried in turn when a layer cannot be embedded.
const SPLITS: [f64; 7] = [1.0, 1.02, 0.98, 1.05, 0.95, 1.1, 0.9];
/// The most layer splits the automatic ternary coder tries, the shares of [`SPLITS`] included:
/// a message of up to 63 bits gets every split.
const MAX_SPLITS: usize = 64;
/// Covers of at most this many elements get an exhaustive search of the second-bit layer
/// (at most 2^16 sets of changes) when its cheapest choice leaves the LSB layer no solution.
const EXACT_ELEMENTS: usize = 16;
/// Retries of the second-bit layer on larger covers, each keeping more elements for the LSB
/// layer.
const RETRIES: usize = 4;
/// The exhaustive search sums at most [`EXACT_ELEMENTS`] costs of up to `f64::MAX` each; this
/// power of two keeps the sums finite and is exact while a cost stays normal.
const EXACT_SCALE: f64 = 1.0 / 32.0;

/// The direction (+1 or −1) that changes the second bit of `x`.
pub(super) fn toward(x: i32) -> i32 {
    if x.rem_euclid(2) == 0 { -1 } else { 1 }
}

/// Result of a ternary embedding.
#[derive(Clone, Debug)]
pub struct Ternary {
    /// Stego values, one per cover element.
    pub stego: Vec<i32>,
    /// Message bits in the second-bit layer and in the LSB layer. A reader needs both.
    pub layer_bits: [usize; 2],
    /// Number of changed elements.
    pub changes: usize,
    /// Sum of the costs of the actual changes.
    pub distortion: f64,
    /// Lagrange multiplier of the optimal change distribution that set the layer costs and the
    /// split: [`solve_lambda`] for the message's length, so for an empty message, which changes
    /// nothing, [`FREE_MOVE_LAMBDA`](super::FREE_MOVE_LAMBDA). `f64::INFINITY` where
    /// [`solve_lambda`] returns [`StcError::Range`]; the coder then works with `ln λ`.
    pub lambda: f64,
}

/// Embeds `message` (one bit per byte) with ±1 changes of `cover` values at minimum cost.
///
/// `costs.plus[i]` and `costs.minus[i]` are the costs of `cover[i] + 1` and `cover[i] − 1`,
/// non-negative or `f64::INFINITY`, which forbids a direction; a change that would leave the
/// range of `i32` must be forbidden. `seed` selects both layers' matrices ([`layer_seed`]).
/// The coder tries the layer splits the optimal change distribution suggests (0.9 to 1.1 times
/// the second bit's expected payload), then every other split by its distance from that
/// payload, at most 64 in all; `layer_bits` tells the reader which split it used. For each split
/// it behaves as [`ternary_embed_split`].
///
/// Errors: [`StcError::Input`] for mismatched lengths, a message byte above 1, a NaN or negative
/// cost or a permitted change that would leave `i32`; [`StcError::Capacity`] for more bits than
/// the permitted changes carry; [`StcError::Infeasible`] when no split it tried has an embedding
/// it finds; [`StcError::Memory`] when a path table does not fit. Where λ exceeds `f64::MAX`
/// the coder works with `ln λ`, so it never returns [`StcError::Range`]. A refusal has tried
/// every split it may, so it can cost up to 64 times the trellis passes of an embedding, and on
/// covers larger than 16 elements up to five times more again (the retries of
/// [`ternary_embed_split`]).
pub fn ternary_embed(
    cover: &[i32],
    costs: &Costs,
    message: &[u8],
    seed: u64,
    code: Code,
) -> Result<Ternary, StcError> {
    check_ternary(cover, costs, message)?;
    if message.is_empty() {
        return unchanged(cover, costs);
    }
    let model = Model::new(cover, costs, message.len())?;
    for first in splits(model.expected, message.len(), cover.len()) {
        match layered(cover, costs, &model, message, first, seed, code) {
            Err(StcError::Infeasible) => {}
            result => return result,
        }
    }
    Err(StcError::Infeasible)
}

/// Ternary embedding with a layer split the reader can compute without the sender: `first`
/// message bits go into the second-bit layer and the rest into the LSB layer. Unlike
/// [`ternary_embed`], it never tries another split.
///
/// The second-bit layer takes its cheapest solution. When that leaves the LSB layer without a
/// solution, a cover of at most 16 elements gets the cheapest second-bit solution that leaves
/// one, found by trying every set of changes, and [`StcError::Infeasible`] means that no
/// assignment of the permitted changes carries the message with this split. A larger cover
/// gets up to four more second-bit solutions, each with the elements the previous one took
/// from the LSB layer forbidden; a refusal there means only that these attempts failed, and a
/// caller can change the seed or the split. With `first = 0` the second bit is free, so the LSB
/// layer pays `min(ρ+, ρ−)` per element and takes the cheaper direction.
///
/// Errors as [`ternary_embed`]; `first` above the message's length is an input error, and a
/// layer longer than the cover exceeds the capacity.
pub fn ternary_embed_split(
    cover: &[i32],
    costs: &Costs,
    message: &[u8],
    seed: u64,
    code: Code,
    first: usize,
) -> Result<Ternary, StcError> {
    check_ternary(cover, costs, message)?;
    if first > message.len() {
        return Err(StcError::Input);
    }
    if message.is_empty() {
        return unchanged(cover, costs);
    }
    if first > cover.len() || message.len() - first > cover.len() {
        return Err(StcError::Capacity);
    }
    let model = Model::new(cover, costs, message.len())?;
    layered(cover, costs, &model, message, first, seed, code)
}

fn check_ternary(cover: &[i32], costs: &Costs, message: &[u8]) -> Result<(), StcError> {
    let n = cover.len();
    if costs.plus.len() != n
        || costs.minus.len() != n
        || message.iter().any(|&bit| bit > 1)
        || costs
            .plus
            .iter()
            .chain(&costs.minus)
            .any(|c| c.is_nan() || *c < 0.0)
    {
        return Err(StcError::Input);
    }
    // A permitted change must not leave i32, whether or not the coder would choose it.
    let leaves = |(&x, (plus, minus)): (&i32, (&f64, &f64))| {
        (x == i32::MAX && plus.is_finite()) || (x == i32::MIN && minus.is_finite())
    };
    if cover
        .iter()
        .zip(costs.plus.iter().zip(&costs.minus))
        .any(leaves)
    {
        return Err(StcError::Input);
    }
    Ok(())
}

/// The embedding of an empty message: no change, at the multiplier of a zero payload.
fn unchanged(cover: &[i32], costs: &Costs) -> Result<Ternary, StcError> {
    Ok(Ternary {
        stego: cover.to_vec(),
        layer_bits: [0, 0],
        changes: 0,
        distortion: 0.0,
        lambda: solve_lambda(costs, 0.0)?,
    })
}

/// The splits [`ternary_embed`] tries: the shares of [`SPLITS`] of the expected second-bit
/// payload, then every other split nearest to it first, each at most once and only those whose
/// layers fit the cover, at most [`MAX_SPLITS`].
fn splits(expected: f64, m: usize, n: usize) -> Vec<usize> {
    let (low, high) = (m.saturating_sub(n), m.min(n));
    let mut out: Vec<usize> = Vec::with_capacity(MAX_SPLITS);
    let add = |first: usize, out: &mut Vec<usize>| {
        if (low..=high).contains(&first) && !out.contains(&first) && out.len() < MAX_SPLITS {
            out.push(first);
        }
    };
    for share in SPLITS {
        add(((expected * share).round() as usize).min(m), &mut out);
    }
    let centre = (expected.round() as usize).min(high).max(low);
    // At each distance from the centre, the side nearer to the expected payload comes first.
    let above_first = expected >= centre as f64;
    for distance in 0..=high.saturating_sub(low) {
        if out.len() == MAX_SPLITS {
            break;
        }
        let (above, below) = (centre.checked_add(distance), centre.checked_sub(distance));
        let (near, far) = if above_first {
            (above, below)
        } else {
            (below, above)
        };
        for first in [near, far].into_iter().flatten() {
            add(first, &mut out);
        }
    }
    out
}

/// What both layers take from one element and the optimal change distribution.
struct Element {
    /// Direction (+1 or −1) that changes the second bit.
    toward: i32,
    /// Cost of the change toward (it flips the second bit) and away (it keeps it), in the
    /// distribution's units.
    rho_toward: f64,
    rho_away: f64,
    /// Flip probability of the second bit.
    second_probability: f64,
}

/// The optimal change distribution for a message, and what the layers take from it.
pub(super) struct Model {
    /// λ in the caller's units, as reported.
    pub(super) lambda: f64,
    elements: Vec<Element>,
    /// Second-bit layer cost of each element, `ln((1 − q)/q)` with `q` its flip probability, or
    /// that cost divided by λ where λρ overflows; finite wherever the toward change is.
    second_costs: Vec<f64>,
    /// Expected payload of the second-bit layer, `Σ H2(q)`.
    pub(super) expected: f64,
}

impl Model {
    pub(super) fn new(cover: &[i32], costs: &Costs, bits: usize) -> Result<Self, StcError> {
        let multiplier = Multiplier::solve(costs, bits as f64)?;
        let elements: Vec<Element> = cover
            .iter()
            .zip(costs.plus.iter().zip(&costs.minus))
            .map(|(&x, (&plus, &minus))| {
                let toward = toward(x);
                let [up, down] = multiplier.probabilities(plus, minus);
                let (rho_toward, rho_away, second_probability) = if toward == 1 {
                    (plus, minus, up)
                } else {
                    (minus, plus, down)
                };
                Element {
                    toward,
                    rho_toward,
                    rho_away,
                    second_probability,
                }
            })
            .collect();
        let expected = elements
            .iter()
            .map(|e| entropy2(e.second_probability))
            .sum();
        Ok(Self {
            lambda: multiplier.reported(),
            second_costs: second_costs(&elements, multiplier),
            elements,
            expected,
        })
    }
}

/// Second-bit layer costs `λρt + ln(1 + e^{−λρa})`, which equal `ln((1 − q)/q)` with
/// `q = e^{−λρt} / (1 + e^{−λρt} + e^{−λρa})`; where some `λρt` overflows they are all divided by
/// λ (then above 1), the same minimiser with every finite toward cost kept finite.
fn second_costs(elements: &[Element], lambda: Multiplier) -> Vec<f64> {
    let cost = |e: &Element, divided: bool| {
        if !e.rho_toward.is_finite() {
            return f64::INFINITY;
        }
        let away = if e.rho_away.is_finite() {
            (-lambda.times(e.rho_away)).exp()
        } else {
            0.0
        };
        if divided {
            e.rho_toward + lambda.divide(away.ln_1p())
        } else {
            lambda.times(e.rho_toward) + away.ln_1p()
        }
    };
    let costs: Vec<f64> = elements.iter().map(|e| cost(e, false)).collect();
    if costs
        .iter()
        .zip(elements)
        .any(|(c, e)| c.is_infinite() && e.rho_toward.is_finite())
    {
        return elements.iter().map(|e| cost(e, true)).collect();
    }
    costs
}

/// One split: `first` bits into the second-bit layer, the rest into the LSB layer.
fn layered(
    cover: &[i32],
    costs: &Costs,
    model: &Model,
    message: &[u8],
    first: usize,
    seed: u64,
    code: Code,
) -> Result<Ternary, StcError> {
    let n = cover.len();
    let split = Split {
        cover,
        model,
        code,
        upper: &message[..first],
        lower: &message[first..],
        second_columns: columns(n, code.height, layer_seed(seed, Layer::Second))?,
        lsb_columns: columns(n, code.height, layer_seed(seed, Layer::Lsb))?,
        seconds: cover.iter().map(|&x| second_bit(x)).collect(),
    };
    let chosen = split.second_layer(&model.second_costs)?;
    let (chosen, parities) = match split.lsb_layer(&chosen) {
        Ok(parities) => (chosen, parities),
        Err(StcError::Infeasible) if first > 0 => split.rescue(chosen)?,
        Err(other) => return Err(other),
    };
    split.assemble(costs, &chosen, &parities)
}

/// One layer split of a ternary embedding.
struct Split<'a> {
    cover: &'a [i32],
    model: &'a Model,
    code: Code,
    /// Message bits of the second-bit layer and of the LSB layer.
    upper: &'a [u8],
    lower: &'a [u8],
    second_columns: Vec<u32>,
    lsb_columns: Vec<u32>,
    /// Second bits of the cover.
    seconds: Vec<u8>,
}

impl Split<'_> {
    /// The second bits after the second-bit layer at `costs`.
    fn second_layer(&self, costs: &[f64]) -> Result<Vec<u8>, StcError> {
        binary_embed(
            &self.seconds,
            costs,
            self.upper,
            &self.second_columns,
            self.code,
        )
    }

    /// The parities before and after the LSB layer, given the second bits `chosen`. Where the
    /// second bit flipped, the value is `x + toward` and its LSB is fixed. Elsewhere the LSB
    /// flips by the change away; with no second-bit layer, by the cheaper change.
    fn lsb_layer(&self, chosen: &[u8]) -> Result<[Vec<u8>; 2], StcError> {
        let free = self.upper.is_empty();
        let (parities, lsb_costs): (Vec<u8>, Vec<f64>) = self
            .cover
            .iter()
            .zip(chosen.iter().zip(&self.seconds))
            .zip(&self.model.elements)
            .map(|((&x, (&y, &s)), e)| {
                let flipped = y != s;
                let cost = if flipped {
                    f64::INFINITY
                } else if free {
                    e.rho_toward.min(e.rho_away)
                } else {
                    e.rho_away
                };
                (lsb(x) ^ u8::from(flipped), cost)
            })
            .unzip();
        let out = binary_embed(
            &parities,
            &lsb_costs,
            self.lower,
            &self.lsb_columns,
            self.code,
        )?;
        Ok([parities, out])
    }

    /// Another second-bit solution after which the LSB layer has one, with that solution.
    fn rescue(&self, chosen: Vec<u8>) -> Result<(Vec<u8>, [Vec<u8>; 2]), StcError> {
        if self.cover.len() <= EXACT_ELEMENTS {
            let chosen = self.exact().ok_or(StcError::Infeasible)?;
            let parities = self.lsb_layer(&chosen)?;
            return Ok((chosen, parities));
        }
        let mut costs = self.model.second_costs.clone();
        let mut chosen = chosen;
        for _ in 0..RETRIES {
            // The elements the second-bit layer changed whose away change the LSB layer could
            // have used are forbidden to the next second-bit solution.
            let mut kept = false;
            for (i, e) in self.model.elements.iter().enumerate() {
                if chosen[i] != self.seconds[i] && e.rho_away.is_finite() {
                    costs[i] = f64::INFINITY;
                    kept = true;
                }
            }
            if !kept {
                break;
            }
            chosen = self.second_layer(&costs)?;
            match self.lsb_layer(&chosen) {
                Ok(parities) => return Ok((chosen, parities)),
                Err(StcError::Infeasible) => {}
                Err(other) => return Err(other),
            }
        }
        Err(StcError::Infeasible)
    }

    /// The cheapest second bits, in second-bit layer costs, after which the LSB layer has a
    /// solution: every set of toward changes that carries the second-bit layer's message is
    /// tried, and the LSB layer is decided over GF(2). None when no set leaves a solution.
    fn exact(&self) -> Option<Vec<u8>> {
        let n = self.cover.len();
        let second_rows = self.rows(&self.second_columns, self.upper.len());
        let lsb_rows = self.rows(&self.lsb_columns, self.lower.len());
        let parities: Vec<u8> = self.cover.iter().map(|&x| lsb(x)).collect();
        let target = mask(self.upper) ^ combination(&second_rows, &self.seconds);
        let lsb_target = mask(self.lower) ^ combination(&lsb_rows, &parities);
        let toward: Vec<usize> = (0..n)
            .filter(|&i| self.model.second_costs[i].is_finite())
            .collect();
        let mut best: Option<(f64, usize)> = None;
        for pattern in 0..1_usize << toward.len() {
            let (mut syndrome, mut rest, mut cost, mut flips) = (0, lsb_target, 0.0, 0_usize);
            for (bit, &i) in toward.iter().enumerate() {
                if (pattern >> bit) & 1 == 1 {
                    syndrome ^= second_rows[i];
                    rest ^= lsb_rows[i];
                    cost += self.model.second_costs[i] * EXACT_SCALE;
                    flips |= 1 << i;
                }
            }
            if syndrome != target || best.is_some_and(|(least, _)| least <= cost) {
                continue;
            }
            let free = (0..n)
                .filter(|&i| (flips >> i) & 1 == 0 && self.model.elements[i].rho_away.is_finite())
                .map(|i| lsb_rows[i]);
            if spans(free, rest) {
                best = Some((cost, flips));
            }
        }
        best.map(|(_, flips)| {
            (0..n)
                .map(|i| self.seconds[i] ^ u8::from((flips >> i) & 1 == 1))
                .collect()
        })
    }

    /// Column `j` of a layer's parity-check matrix of `length` rows, as a mask of its rows: the
    /// message the reader takes from a vector with only element `j` set.
    fn rows(&self, columns: &[u32], length: usize) -> Vec<u64> {
        let n = self.cover.len();
        (0..n)
            .map(|j| {
                let mut unit = vec![0_u8; n];
                unit[j] = 1;
                mask(&extract_bits(
                    &unit,
                    length,
                    columns,
                    self.code.height,
                    self.code.segment,
                ))
            })
            .collect()
    }

    /// The stego values of the chosen second bits and parities, and their changes and cost.
    fn assemble(
        &self,
        costs: &Costs,
        chosen: &[u8],
        [parities, out]: &[Vec<u8>; 2],
    ) -> Result<Ternary, StcError> {
        let free = self.upper.is_empty();
        let mut stego = Vec::with_capacity(self.cover.len());
        let (mut changes, mut distortion) = (0, 0.0);
        for (i, e) in self.model.elements.iter().enumerate() {
            let change = if chosen[i] != self.seconds[i] {
                e.toward
            } else if out[i] != parities[i] {
                if free && e.rho_toward < e.rho_away {
                    e.toward
                } else {
                    -e.toward
                }
            } else {
                0
            };
            stego.push(self.cover[i].checked_add(change).ok_or(StcError::Input)?);
            match change {
                1 => distortion += costs.plus[i],
                -1 => distortion += costs.minus[i],
                _ => continue,
            }
            changes += 1;
        }
        Ok(Ternary {
            stego,
            layer_bits: [self.upper.len(), self.lower.len()],
            changes,
            distortion,
            lambda: self.model.lambda,
        })
    }
}

/// Bits (at most 64) as a mask, bit `r` at position `r`.
fn mask(bits: &[u8]) -> u64 {
    bits.iter()
        .enumerate()
        .fold(0, |acc, (r, &bit)| acc | (u64::from(bit & 1) << r))
}

/// The XOR of the masks whose bit is set.
fn combination(masks: &[u64], bits: &[u8]) -> u64 {
    masks
        .iter()
        .zip(bits)
        .filter(|&(_, &bit)| bit & 1 == 1)
        .fold(0, |acc, (m, _)| acc ^ m)
}

/// Whether `target` is the XOR of some of `vectors` (Gaussian elimination over GF(2)).
fn spans(vectors: impl Iterator<Item = u64>, mut target: u64) -> bool {
    let mut basis = [0_u64; 64];
    for mut vector in vectors {
        while vector != 0 {
            let top = 63 - vector.leading_zeros() as usize;
            if basis[top] == 0 {
                basis[top] = vector;
                break;
            }
            vector ^= basis[top];
        }
    }
    while target != 0 {
        let top = 63 - target.leading_zeros() as usize;
        if basis[top] == 0 {
            return false;
        }
        target ^= basis[top];
    }
    true
}

/// Reads a ternary message given the layer split. A layer longer than the stego vector is an
/// input error.
pub fn ternary_extract(
    stego: &[i32],
    layer_bits: [usize; 2],
    seed: u64,
    code: Code,
) -> Result<Vec<u8>, StcError> {
    let n = stego.len();
    if layer_bits.iter().any(|&len| len > n) {
        return Err(StcError::Input);
    }
    let seconds: Vec<u8> = stego.iter().map(|&y| second_bit(y)).collect();
    let parities: Vec<u8> = stego.iter().map(|&y| lsb(y)).collect();
    let mut message = extract_bits(
        &seconds,
        layer_bits[0],
        &columns(n, code.height, layer_seed(seed, Layer::Second))?,
        code.height,
        code.segment,
    );
    message.extend(extract_bits(
        &parities,
        layer_bits[1],
        &columns(n, code.height, layer_seed(seed, Layer::Lsb))?,
        code.height,
        code.segment,
    ));
    Ok(message)
}

#[cfg(test)]
mod tests;
