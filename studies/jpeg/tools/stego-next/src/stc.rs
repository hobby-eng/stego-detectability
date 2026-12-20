//! Syndrome-trellis codes (Filler, Judas and Fridrich, IEEE TIFS 2011).
//!
//! The binary coder hides message bits in the parities of cover elements at minimum total
//! cost. `m` message bits share `n` columns of the parity-check matrix as evenly as possible:
//! bit `k` owns columns `⌊kn/m⌋ … ⌊(k+1)n/m⌋ − 1`. Every column is a `height`-bit vector
//! whose lowest bit is the current message bit's row. The trellis restarts every `segment`
//! message bits; `usize::MAX` gives one trellis over the whole cover. A [`Code`] holds the
//! height and the segment, and every coder and reader takes it whole, so that a writer and its
//! reader cannot pass the two numbers in different orders.
//!
//! The ternary coder implements ±1 changes with Algorithm 1 of the paper (section VI): it
//! first embeds into the second bit `P2(x) = ⌊x/2⌋ mod 2`, then into the least significant bit
//! `P1(x) = x mod 2` conditioned on the first result. Within `{x − 1, x, x + 1}` the two bits
//! identify the value. The paper's example shows why the order matters: starting from the LSB
//! leaves the second layer at relative payload 1 on mostly wet elements, where the coder fails.
//! The ternary seed selects both layers' parity-check matrices through [`layer_seed`].

use crate::splitmix::{GOLDEN, mix};

mod lambda;
mod ternary;

pub use lambda::{FREE_MOVE_LAMBDA, change_probabilities, solve_lambda, solve_lambda_near};
pub use ternary::{Ternary, ternary_embed, ternary_embed_split, ternary_extract};

/// Constraint height of the trellis.
pub const HEIGHT: usize = 10;
/// Message bits per trellis segment in the current product format.
pub const SEGMENT_BITS: usize = 128;
/// Largest constraint height: a column is a `u32` and the trellis has `2^height` states.
const MAX_HEIGHT: usize = 16;

/// Why the coder could not embed.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StcError {
    /// More message bits than the cover can carry.
    Capacity,
    /// The coder found no assignment of the changeable elements that produces the message (too
    /// many wet elements). From the binary coder, and from the ternary coder on a cover of at
    /// most 16 elements, this is proved: no such assignment exists. On a larger ternary cover it
    /// means only that the coder's attempts failed ([`ternary_embed_split`]); another seed or
    /// split may succeed.
    Infeasible,
    /// Inputs have mismatched lengths, an invalid code or invalid costs.
    Input,
    /// The path table does not fit in the available address space or memory.
    Memory,
    /// The multiplier λ exceeds `f64::MAX`: changes that cost less than about 1e-307 carry part
    /// of the payload. The ternary coder still embeds; only [`solve_lambda`] reports it.
    Range,
}

impl std::fmt::Display for StcError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::Capacity => "message exceeds cover capacity",
            Self::Infeasible => "the coder found no assignment for the message",
            Self::Input => "invalid STC parameters or input",
            Self::Memory => "not enough memory for the STC path table",
            Self::Range => "the Lagrange multiplier exceeds the range of f64",
        })
    }
}

impl std::error::Error for StcError {}

/// The shape of a syndrome-trellis code: its constraint height and the message bits of each
/// trellis segment. A writer and its reader take the same value.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Code {
    height: usize,
    segment: usize,
}

impl Code {
    /// The product's code: height [`HEIGHT`], [`SEGMENT_BITS`] message bits per segment.
    pub const PRODUCT: Self = Self {
        height: HEIGHT,
        segment: SEGMENT_BITS,
    };

    /// A code of constraint height `height` (1 to 16) whose trellis restarts every `segment`
    /// message bits (at least 1; `usize::MAX` gives one trellis over the whole cover). Any other
    /// value is an input error.
    pub fn new(height: usize, segment: usize) -> Result<Self, StcError> {
        if !valid_height(height) || segment == 0 {
            return Err(StcError::Input);
        }
        Ok(Self { height, segment })
    }

    /// The constraint height.
    #[must_use]
    pub fn height(self) -> usize {
        self.height
    }

    /// The message bits of each trellis segment.
    #[must_use]
    pub fn segment(self) -> usize {
        self.segment
    }
}

fn valid_height(height: usize) -> bool {
    (1..=MAX_HEIGHT).contains(&height)
}

/// Deterministic matrix columns for research runs. The product derives them from the record key.
/// The height must be between 1 and 16 inclusive.
pub fn columns(count: usize, height: usize, seed: u64) -> Result<Vec<u32>, StcError> {
    if !valid_height(height) {
        return Err(StcError::Input);
    }
    // A count no vector can hold is an input error; one the allocator refuses is out of memory.
    if count > isize::MAX as usize / std::mem::size_of::<u32>() {
        return Err(StcError::Input);
    }
    let mut out = Vec::new();
    out.try_reserve_exact(count).map_err(|_| StcError::Memory)?;
    let mut state = seed ^ GOLDEN;
    let mask = (1_u32 << height) - 1;
    out.extend((0..count).map(|_| {
        state = state.wrapping_add(GOLDEN);
        ((mix(state) as u32) & mask) | 1 | (1 << (height - 1))
    }));
    Ok(out)
}

/// The two binary layers of the ternary coder, in the order they are embedded.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Layer {
    /// The second bit `⌊x/2⌋ mod 2`, embedded first.
    Second,
    /// The least significant bit `x mod 2`, embedded second.
    Lsb,
}

/// The column seed of `layer` in the ternary code with seed `seed`: that layer's parity-check
/// matrix is `columns(n, height, layer_seed(seed, layer))`. The ternary seed selects both
/// matrices. Each layer seed is an output of a SplitMix64 generator started from the mixed
/// ternary seed, so no simple relation between two seeds makes them share a matrix (a test finds
/// 2,048 distinct matrices of 64 columns of height 10 for seeds 0 to 1,023).
#[must_use]
pub fn layer_seed(seed: u64, layer: Layer) -> u64 {
    let step: u64 = match layer {
        Layer::Second => 1,
        Layer::Lsb => 2,
    };
    mix(mix(seed).wrapping_add(step.wrapping_mul(GOLDEN)))
}

/// One past the last column of message bit `k` when `n` columns carry `m` bits.
fn bit_end(k: usize, n: usize, m: usize) -> usize {
    ((k as u128 + 1) * n as u128 / m as u128) as usize
}

/// Embeds `message` into the parities `cover` (0 or 1 each) at minimum total `costs`.
///
/// `f64::INFINITY` marks an element that must keep its parity; every other cost is finite, and
/// negative costs are allowed: the result minimises the total, so an element of negative cost
/// changes wherever the message permits, and with an empty message every such element
/// changes. A NaN or `f64::NEG_INFINITY` cost is an input error. When the finite costs sum past
/// `f64::MAX` in magnitude, the coder works on the costs divided by a power of two, which keeps
/// every path sum finite and is exact for every cost that stays normal (2^-1022 or more) after
/// the division. Returns the stego parities.
pub fn binary_embed(
    cover: &[u8],
    costs: &[f64],
    message: &[u8],
    columns: &[u32],
    code: Code,
) -> Result<Vec<u8>, StcError> {
    let (n, m) = (cover.len(), message.len());
    if cover.len() != costs.len()
        || columns.len() < n
        || costs.iter().any(|c| c.is_nan() || *c == f64::NEG_INFINITY)
        || cover.iter().chain(message).any(|&bit| bit > 1)
    {
        return Err(StcError::Input);
    }
    if m > n {
        return Err(StcError::Capacity);
    }
    if m == 0 {
        // No row constrains the parities: the minimum takes every negative cost.
        return Ok(cover
            .iter()
            .zip(costs)
            .map(|(&bit, &cost)| bit ^ u8::from(cost < 0.0))
            .collect());
    }
    let finite = || costs.iter().filter(|c| c.is_finite()).map(|c| c.abs());
    // Left to right, in the trellis's order: every path's partial sums are at most this sum in
    // magnitude, since rounding is monotone.
    if finite().fold(0.0, |sum, c| sum + c).is_finite() {
        return embed_segments(cover, costs, message, columns, code.height, code.segment);
    }
    // Some path could sum past f64::MAX, and its infinity would hide a cheaper path: the same
    // embedding with every cost divided by a power of two, which is exact while a cost stays
    // normal and brings the sum of all finite costs, so every path sum, below f64::MAX.
    let count = finite().count() as f64;
    let scale = 2_f64.powi(-(count.log2().ceil() as i32 + 1));
    let scaled: Vec<f64> = costs.iter().map(|c| c * scale).collect();
    embed_segments(cover, &scaled, message, columns, code.height, code.segment)
}

/// The segments of [`binary_embed`], on checked inputs.
fn embed_segments(
    cover: &[u8],
    costs: &[f64],
    message: &[u8],
    columns: &[u32],
    height: usize,
    segment: usize,
) -> Result<Vec<u8>, StcError> {
    let (n, m) = (cover.len(), message.len());
    let mut stego = cover.to_vec();
    let mut first = 0;
    for bits in message.chunks(segment) {
        let start = if first == 0 {
            0
        } else {
            bit_end(first - 1, n, m)
        };
        let ends: Vec<usize> = (first..first + bits.len())
            .map(|k| bit_end(k, n, m) - start)
            .collect();
        let span = start..start + ends.last().copied().unwrap_or(0);
        let chosen = viterbi(
            &cover[span.clone()],
            &costs[span.clone()],
            bits,
            &ends,
            &columns[span.clone()],
            height,
        )?;
        stego[span].copy_from_slice(&chosen);
        first += bits.len();
    }
    Ok(stego)
}

/// Minimum-cost parities for one segment; `ends[k]` is one past the last column of bit `k`.
fn viterbi(
    cover: &[u8],
    costs: &[f64],
    bits: &[u8],
    ends: &[usize],
    columns: &[u32],
    height: usize,
) -> Result<Vec<u8>, StcError> {
    let states = 1_usize << height;
    let words = states.div_ceil(64);
    let entries = cover.len().checked_mul(words).ok_or(StcError::Memory)?;
    let mut path = Vec::new();
    path.try_reserve_exact(entries)
        .map_err(|_| StcError::Memory)?;
    path.resize(entries, 0_u64);
    let mut cost = vec![f64::INFINITY; states];
    cost[0] = 0.0;
    let mut next = vec![f64::INFINITY; states];
    let mut bit = 0;
    for (j, ((&x, &rho), &column)) in cover.iter().zip(costs).zip(columns).enumerate() {
        let column = column as usize & (states - 1);
        let decisions = &mut path[j * words..][..words];
        if rho == f64::INFINITY {
            // A wet element keeps its parity. Its forbidden transition is skipped, not priced at
            // +∞: a path summed to −∞ plus +∞ would be NaN, which no comparison removes.
            wet_step(&cost, &mut next, decisions, column, x & 1 == 1);
        } else {
            // y = 0 keeps the state, y = 1 adds the column; either pays rho when it differs from x.
            let (pay_zero, pay_one) = if x & 1 == 1 { (rho, 0.0) } else { (0.0, rho) };
            for (index, (word, chunk)) in decisions.iter_mut().zip(next.chunks_mut(64)).enumerate()
            {
                let mut packed = 0_u64;
                for (offset, slot) in chunk.iter_mut().enumerate() {
                    let t = index * 64 + offset;
                    let zero = cost[t] + pay_zero;
                    let one = cost[t ^ column] + pay_one;
                    let take = one < zero;
                    *slot = if take { one } else { zero };
                    packed |= u64::from(take) << offset;
                }
                *word = packed;
            }
        }
        std::mem::swap(&mut cost, &mut next);
        if j + 1 == ends[bit] {
            let parity = usize::from(bits[bit] & 1);
            for t in 0..states / 2 {
                next[t] = cost[(t << 1) | parity];
            }
            next[states / 2..].fill(f64::INFINITY);
            std::mem::swap(&mut cost, &mut next);
            bit += 1;
        }
    }
    let (mut state, best) =
        cost.iter().enumerate().fold(
            (0, f64::INFINITY),
            |acc, (t, &c)| if c < acc.1 { (t, c) } else { acc },
        );
    if !best.is_finite() {
        return Err(StcError::Infeasible);
    }
    // `path` stores whether y = 1 was chosen on the best way into each state.
    let mut out = vec![0_u8; cover.len()];
    let mut bit = bits.len();
    for j in (0..cover.len()).rev() {
        if bit > 0 && j + 1 == ends[bit - 1] {
            bit -= 1;
            state = (state << 1) | usize::from(bits[bit] & 1);
        }
        let took = (path[j * words + state / 64] >> (state % 64)) & 1 == 1;
        out[j] = u8::from(took);
        if took {
            state ^= columns[j] as usize & (states - 1);
        }
    }
    Ok(out)
}

/// One trellis step of a wet element: `y = x`, so a parity of one adds the column.
fn wet_step(cost: &[f64], next: &mut [f64], decisions: &mut [u64], column: usize, one: bool) {
    for (index, (word, chunk)) in decisions.iter_mut().zip(next.chunks_mut(64)).enumerate() {
        for (offset, slot) in chunk.iter_mut().enumerate() {
            let t = index * 64 + offset;
            *slot = if one { cost[t ^ column] } else { cost[t] };
        }
        *word = if one { u64::MAX } else { 0 };
    }
}

/// Reads `length` message bits from stego parities. The reader must use the same `length`,
/// code and number of elements as the writer.
///
/// Returns an input error for mismatched lengths or a parity above 1.
pub fn binary_extract(
    stego: &[u8],
    length: usize,
    columns: &[u32],
    code: Code,
) -> Result<Vec<u8>, StcError> {
    if length > stego.len() || columns.len() < stego.len() || stego.iter().any(|&bit| bit > 1) {
        return Err(StcError::Input);
    }
    Ok(extract_bits(
        stego,
        length,
        columns,
        code.height,
        code.segment,
    ))
}

fn extract_bits(
    stego: &[u8],
    length: usize,
    columns: &[u32],
    height: usize,
    segment: usize,
) -> Vec<u8> {
    let (n, mask) = (stego.len(), (1_usize << height) - 1);
    let mut message = Vec::with_capacity(length);
    let mut state = 0_usize;
    let mut start = 0;
    for k in 0..length.min(n) {
        if k % segment == 0 {
            state = 0;
        }
        let end = bit_end(k, n, length);
        for j in start..end {
            if stego[j] & 1 == 1 {
                state ^= columns[j] as usize & mask;
            }
        }
        message.push((state & 1) as u8);
        state >>= 1;
        start = end;
    }
    message
}

/// Least significant bit of a coefficient value, for negative values too.
pub fn lsb(value: i32) -> u8 {
    value.rem_euclid(2) as u8
}

/// Second bit of a coefficient value: `⌊value / 2⌋ mod 2`.
pub fn second_bit(value: i32) -> u8 {
    value.div_euclid(2).rem_euclid(2) as u8
}

#[cfg(test)]
mod tests;
