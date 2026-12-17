//! Syndrome-trellis codes (Filler, Judas and Fridrich, IEEE TIFS 2011).
//!
//! The binary coder hides message bits in the parities of cover elements at minimum total
//! cost. `m` message bits share `n` columns of the parity-check matrix as evenly as possible:
//! bit `k` owns columns `⌊kn/m⌋ … ⌊(k+1)n/m⌋ − 1`. Every column is a `height`-bit vector
//! whose lowest bit is the current message bit's row. The trellis restarts every `segment`
//! message bits; `usize::MAX` gives one trellis over the whole cover.
//!
//! The ternary coder implements ±1 changes with Algorithm 1 of the paper (section VI): it
//! first embeds into the second bit `P2(x) = ⌊x/2⌋ mod 2`, then into the least significant bit
//! `P1(x) = x mod 2` conditioned on the first result. Within `{x − 1, x, x + 1}` the two bits
//! identify the value. The paper's example shows why the order matters: starting from the LSB
//! leaves the second layer at relative payload 1 on mostly wet elements, where the coder fails.

use crate::model::Costs;

/// Constraint height of the trellis.
pub const HEIGHT: usize = 10;
/// Message bits per trellis segment in the current product format.
pub const SEGMENT_BITS: usize = 128;
/// Relative sizes of the first layer tried in turn when a layer cannot be embedded.
const SPLITS: [f64; 7] = [1.0, 1.02, 0.98, 1.05, 0.95, 1.1, 0.9];

/// Why the coder could not embed.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StcError {
    /// More message bits than the cover can carry.
    Capacity,
    /// No assignment of the changeable elements produces the message (too many wet elements).
    Infeasible,
    /// Inputs have mismatched lengths, a zero segment, or invalid costs.
    Input,
    /// The path table does not fit in the available address space or memory.
    Memory,
}

impl std::fmt::Display for StcError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::Capacity => "message exceeds cover capacity",
            Self::Infeasible => "no feasible assignment for the message",
            Self::Input => "invalid STC parameters or input",
            Self::Memory => "not enough memory for the STC path table",
        })
    }
}

impl std::error::Error for StcError {}

/// Deterministic matrix columns for research runs. The product derives them from the record key.
/// The height must be between 1 and 16 inclusive.
pub fn columns(count: usize, height: usize, seed: u64) -> Result<Vec<u32>, StcError> {
    if !(1..=16).contains(&height) {
        return Err(StcError::Input);
    }
    // A count no vector can hold is an input error; one the allocator refuses is out of memory.
    if count > isize::MAX as usize / std::mem::size_of::<u32>() {
        return Err(StcError::Input);
    }
    let mut out = Vec::new();
    out.try_reserve_exact(count).map_err(|_| StcError::Memory)?;
    let mut state = seed ^ 0x9e37_79b9_7f4a_7c15;
    let mask = (1_u32 << height) - 1;
    out.extend((0..count).map(|_| {
        state = state.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = state;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^= z >> 31;
        ((z as u32) & mask) | 1 | (1 << (height - 1))
    }));
    Ok(out)
}

/// One past the last column of message bit `k` when `n` columns carry `m` bits.
fn bit_end(k: usize, n: usize, m: usize) -> usize {
    ((k as u128 + 1) * n as u128 / m as u128) as usize
}

/// Embeds `message` into the parities `cover` (0 or 1 each) at minimum total `costs`.
///
/// `f64::INFINITY` marks an element that must keep its parity; every other cost is finite, and
/// negative costs are allowed. A NaN or `f64::NEG_INFINITY` cost is an input error.
/// Returns the stego parities.
pub fn binary_embed(
    cover: &[u8],
    costs: &[f64],
    message: &[u8],
    columns: &[u32],
    height: usize,
    segment: usize,
) -> Result<Vec<u8>, StcError> {
    let (n, m) = (cover.len(), message.len());
    if cover.len() != costs.len()
        || columns.len() < n
        || !(1..=16).contains(&height)
        || segment == 0
        || costs.iter().any(|c| c.is_nan() || *c == f64::NEG_INFINITY)
        || cover.iter().chain(message).any(|&bit| bit > 1)
    {
        return Err(StcError::Input);
    }
    if m > n {
        return Err(StcError::Capacity);
    }
    match embed_segments(cover, costs, message, columns, height, segment) {
        // The cheapest path itself summed past f64::MAX: the same embedding with every cost divided
        // by a power of two, which is exact for normal costs and brings the sum of all finite costs
        // below f64::MAX, so a feasible embedding is not reported infeasible.
        Err(StcError::Infeasible) => {
            let finite = || costs.iter().filter(|c| c.is_finite()).map(|c| c.abs());
            if finite().sum::<f64>().is_finite() {
                return Err(StcError::Infeasible);
            }
            let count = finite().count() as f64;
            let scale = 2_f64.powi(-(count.log2().ceil() as i32 + 1));
            let scaled: Vec<f64> = costs.iter().map(|c| c * scale).collect();
            embed_segments(cover, &scaled, message, columns, height, segment)
        }
        result => result,
    }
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
        // y = 0 keeps the state, y = 1 adds the column; either pays rho when it differs from x.
        let (pay_zero, pay_one) = if x & 1 == 1 { (rho, 0.0) } else { (0.0, rho) };
        let decisions = &mut path[j * words..][..words];
        for (index, (word, chunk)) in decisions.iter_mut().zip(next.chunks_mut(64)).enumerate() {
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

/// Reads `length` message bits from stego parities. The reader must use the same `length`,
/// `segment` and number of elements as the writer.
///
/// Returns an input error for mismatched lengths, an unsupported height or a zero segment.
pub fn binary_extract(
    stego: &[u8],
    length: usize,
    columns: &[u32],
    height: usize,
    segment: usize,
) -> Result<Vec<u8>, StcError> {
    if length > stego.len()
        || columns.len() < stego.len()
        || stego.iter().any(|&bit| bit > 1)
        || !(1..=16).contains(&height)
        || segment == 0
    {
        return Err(StcError::Input);
    }
    Ok(extract_bits(stego, length, columns, height, segment))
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
    /// Lagrange multiplier of the optimal change distribution that set the layer split.
    pub lambda: f64,
}

/// Per-element quantities of the optimal distribution that both layers use.
struct Element {
    /// Direction (+1 or −1) that changes the second bit.
    toward: i32,
    /// Cost of flipping the second bit: `ln((1 − q)/q)`, `q` its flip probability.
    second_cost: f64,
    /// Flip probability of the second bit.
    second_probability: f64,
    /// Cost of the change that keeps the second bit and flips the LSB.
    lsb_cost: f64,
}

fn element(x: i32, plus: f64, minus: f64, lambda: f64) -> Element {
    let toward = if x.rem_euclid(2) == 0 { -1 } else { 1 };
    let (rho_toward, rho_away) = if toward == 1 {
        (plus, minus)
    } else {
        (minus, plus)
    };
    let [up, down] = change_probabilities(lambda, plus, minus);
    let second_probability = if toward == 1 { up } else { down };
    // ln((1 − q)/q) with q = e^{−λρt} / (1 + e^{−λρt} + e^{−λρa}) equals λρt + ln(1 + e^{−λρa}).
    let away = if rho_away.is_finite() {
        (-lambda * rho_away).exp()
    } else {
        0.0
    };
    let second_cost = if rho_toward.is_finite() {
        lambda * rho_toward + away.ln_1p()
    } else {
        f64::INFINITY
    };
    Element {
        toward,
        second_cost,
        second_probability,
        lsb_cost: rho_away,
    }
}

/// Embeds `message` (one bit per byte) with ±1 changes of `cover` values at minimum cost.
///
/// `costs.plus[i]` and `costs.minus[i]` are the costs of `cover[i] + 1` and `cover[i] − 1`;
/// `f64::INFINITY` forbids a direction. Columns are generated from `seed`.
pub fn ternary_embed(
    cover: &[i32],
    costs: &Costs,
    message: &[u8],
    seed: u64,
    segment: usize,
) -> Result<Ternary, StcError> {
    ternary_embed_with(cover, costs, message, seed, segment, HEIGHT)
}

/// [`ternary_embed`] with another constraint height (the STC parameter sweep).
pub fn ternary_embed_with(
    cover: &[i32],
    costs: &Costs,
    message: &[u8],
    seed: u64,
    segment: usize,
    height: usize,
) -> Result<Ternary, StcError> {
    let n = cover.len();
    if costs.plus.len() != n
        || costs.minus.len() != n
        || message.iter().any(|&bit| bit > 1)
        || !(1..=16).contains(&height)
        || segment == 0
        || costs
            .plus
            .iter()
            .chain(&costs.minus)
            .any(|c| c.is_nan() || *c < 0.0)
    {
        return Err(StcError::Input);
    }
    if message.is_empty() {
        return Ok(Ternary {
            stego: cover.to_vec(),
            layer_bits: [0, 0],
            changes: 0,
            distortion: 0.0,
            lambda: 0.0,
        });
    }
    let lambda = solve_lambda(costs, message.len() as f64)?;
    let elements: Vec<Element> = cover
        .iter()
        .zip(costs.plus.iter().zip(&costs.minus))
        .map(|(&x, (&p, &m))| element(x, p, m, lambda))
        .collect();
    let expected: f64 = elements
        .iter()
        .map(|e| entropy2(e.second_probability))
        .sum();
    let mut last = StcError::Infeasible;
    for share in SPLITS {
        let first = ((expected * share).round() as usize).min(message.len());
        match layered(
            cover, costs, &elements, message, first, seed, segment, height,
        ) {
            Ok(mut result) => {
                result.lambda = lambda;
                return Ok(result);
            }
            Err(StcError::Infeasible) => last = StcError::Infeasible,
            Err(other) => last = other,
        }
    }
    Err(last)
}

/// Ternary embedding with a layer split the reader can compute without the sender: `first`
/// message bits go into the second-bit layer and the rest into the LSB layer. Unlike
/// [`ternary_embed`], it never tries another split, so a split that does not fit is refused.
pub fn ternary_embed_split(
    cover: &[i32],
    costs: &Costs,
    message: &[u8],
    seed: u64,
    segment: usize,
    first: usize,
) -> Result<Ternary, StcError> {
    ternary_embed_split_with(cover, costs, message, seed, segment, first, HEIGHT)
}

/// [`ternary_embed_split`] with another constraint height (the STC parameter sweep).
pub fn ternary_embed_split_with(
    cover: &[i32],
    costs: &Costs,
    message: &[u8],
    seed: u64,
    segment: usize,
    first: usize,
    height: usize,
) -> Result<Ternary, StcError> {
    let n = cover.len();
    if costs.plus.len() != n
        || costs.minus.len() != n
        || message.iter().any(|&bit| bit > 1)
        || !(1..=16).contains(&height)
        || segment == 0
        || first > message.len()
        || costs
            .plus
            .iter()
            .chain(&costs.minus)
            .any(|c| c.is_nan() || *c < 0.0)
    {
        return Err(StcError::Input);
    }
    let lambda = solve_lambda(costs, message.len() as f64)?;
    let elements: Vec<Element> = cover
        .iter()
        .zip(costs.plus.iter().zip(&costs.minus))
        .map(|(&x, (&p, &m))| element(x, p, m, lambda))
        .collect();
    let mut result = layered(
        cover, costs, &elements, message, first, seed, segment, height,
    )?;
    result.lambda = lambda;
    Ok(result)
}

/// One attempt: `first` bits into the second-bit layer, the rest into the LSB layer.
#[allow(clippy::too_many_arguments)]
fn layered(
    cover: &[i32],
    costs: &Costs,
    elements: &[Element],
    message: &[u8],
    first: usize,
    seed: u64,
    segment: usize,
    height: usize,
) -> Result<Ternary, StcError> {
    let n = cover.len();
    let seconds: Vec<u8> = cover.iter().map(|&x| second_bit(x)).collect();
    let second_costs: Vec<f64> = elements.iter().map(|e| e.second_cost).collect();
    let chosen = binary_embed(
        &seconds,
        &second_costs,
        &message[..first],
        &columns(n, height, seed ^ 2)?,
        height,
        segment,
    )?;
    // Where the second bit flipped, the value is x + toward and its LSB is fixed.
    let mut parities = Vec::with_capacity(n);
    let mut lsb_costs = Vec::with_capacity(n);
    for i in 0..n {
        let flipped = chosen[i] != seconds[i];
        parities.push(lsb(cover[i]) ^ u8::from(flipped));
        lsb_costs.push(if flipped {
            f64::INFINITY
        } else {
            elements[i].lsb_cost
        });
    }
    let parities_out = binary_embed(
        &parities,
        &lsb_costs,
        &message[first..],
        &columns(n, height, seed ^ 1)?,
        height,
        segment,
    )?;
    let stego: Vec<i32> = (0..n)
        .map(|i| {
            let change = if chosen[i] != seconds[i] {
                elements[i].toward
            } else if parities_out[i] != parities[i] {
                -elements[i].toward
            } else {
                0
            };
            cover[i].checked_add(change).ok_or(StcError::Input)
        })
        .collect::<Result<_, _>>()?;
    let mut changes = 0;
    let mut distortion = 0.0;
    for (i, (s, c)) in stego.iter().zip(cover).enumerate() {
        match s - c {
            1 => distortion += costs.plus[i],
            -1 => distortion += costs.minus[i],
            _ => continue,
        }
        changes += 1;
    }
    Ok(Ternary {
        stego,
        layer_bits: [first, message.len() - first],
        changes,
        distortion,
        lambda: 0.0,
    })
}

/// Reads a ternary message given the layer split. Invalid parameters return an input error.
pub fn ternary_extract(
    stego: &[i32],
    layer_bits: [usize; 2],
    seed: u64,
    segment: usize,
) -> Result<Vec<u8>, StcError> {
    ternary_extract_with(stego, layer_bits, seed, segment, HEIGHT)
}

/// [`ternary_extract`] with another constraint height (the STC parameter sweep).
pub fn ternary_extract_with(
    stego: &[i32],
    layer_bits: [usize; 2],
    seed: u64,
    segment: usize,
    height: usize,
) -> Result<Vec<u8>, StcError> {
    let n = stego.len();
    if !(1..=16).contains(&height) || segment == 0 || layer_bits.iter().any(|&len| len > n) {
        return Err(StcError::Input);
    }
    let seconds: Vec<u8> = stego.iter().map(|&y| second_bit(y)).collect();
    let parities: Vec<u8> = stego.iter().map(|&y| lsb(y)).collect();
    let mut message = extract_bits(
        &seconds,
        layer_bits[0],
        &columns(n, height, seed ^ 2)?,
        height,
        segment,
    );
    message.extend(extract_bits(
        &parities,
        layer_bits[1],
        &columns(n, height, seed ^ 1)?,
        height,
        segment,
    ));
    Ok(message)
}

/// Optimal per-direction change probabilities `[P(+1), P(−1)]` at multiplier `lambda`.
pub fn change_probabilities(lambda: f64, plus: f64, minus: f64) -> [f64; 2] {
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
fn entropy3([up, down]: [f64; 2]) -> f64 {
    let stay = 1.0 - up - down;
    [up, down, stay]
        .iter()
        .filter(|p| **p > 0.0)
        .map(|p| -p * p.log2())
        .sum()
}

/// Binary entropy in bits.
fn entropy2(p: f64) -> f64 {
    if p <= 0.0 || p >= 1.0 {
        0.0
    } else {
        -p * p.log2() - (1.0 - p) * (1.0 - p).log2()
    }
}

/// Finds λ near `guess` to relative precision `tolerance` (a cheaper search for repeated solves
/// over slowly changing costs); falls back to [`solve_lambda`] when `guess` is not usable.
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
            return Err(StcError::Capacity);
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

fn payload_at(costs: &Costs, lambda: f64) -> f64 {
    costs
        .plus
        .iter()
        .zip(&costs.minus)
        .map(|(&p, &m)| entropy3(change_probabilities(lambda, p, m)))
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
        return Ok(1e300);
    }
    if capacity == bits {
        return Ok(0.0);
    }
    let (mut low, mut high) = (0.0_f64, 1.0_f64);
    while payload(high) > bits {
        low = high;
        if high == f64::MAX {
            return Err(StcError::Capacity);
        }
        high = (high * 2.0).min(f64::MAX);
    }
    Ok(bisect_payload(low, high, bits, 1e-12, payload))
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::panic)]
mod tests {
    use super::*;

    #[test]
    fn multiplier_brackets_extreme_but_representable_roots() {
        for (cost, guess) in [(1.0, 1e100), (1e308, 1.0), (1e-305, 1.0)] {
            let costs = Costs {
                plus: vec![cost],
                minus: vec![cost],
            };
            let exact = solve_lambda(&costs, 1.0).unwrap();
            let near = solve_lambda_near(&costs, 1.0, guess, 1e-9).unwrap();
            assert!((payload_at(&costs, exact) - 1.0).abs() < 1e-8);
            assert!((payload_at(&costs, near) - 1.0).abs() < 1e-8);
        }
    }

    #[test]
    fn malformed_coding_inputs_are_rejected() {
        let generator = columns(1, HEIGHT, 77).unwrap();
        for weight in 2..=u8::MAX {
            assert_eq!(
                binary_embed(&[weight], &[1.0], &[0], &generator, HEIGHT, 1),
                Err(StcError::Input)
            );
            assert_eq!(
                binary_embed(&[0], &[1.0], &[weight], &generator, HEIGHT, 1),
                Err(StcError::Input)
            );
            assert_eq!(
                binary_extract(&[weight], 1, &generator, HEIGHT, 1),
                Err(StcError::Input)
            );
            assert_eq!(crate::wetpaper::pack(&[weight]), Err(StcError::Input));
            assert_eq!(
                crate::wetpaper::syndrome([(0, weight)].into_iter(), 1, 1),
                Err(StcError::Input)
            );
        }
        for cost in [f64::NEG_INFINITY, f64::NAN] {
            assert_eq!(
                binary_embed(&[0], &[cost], &[1], &[1], 1, 1),
                Err(StcError::Input)
            );
        }
        assert_eq!(binary_embed(&[0], &[-2.0], &[1], &[1], 1, 1), Ok(vec![1]));
        // Finite costs whose sum overflows still embed; a column count no vector holds is refused.
        assert_eq!(
            binary_embed(&[0, 0], &[f64::MAX, f64::MAX], &[1, 1], &[1, 1], 1, 2),
            Ok(vec![1, 1])
        );
        assert_eq!(
            binary_embed(
                &[0, 0, 0],
                &[f64::MAX, 1.0, f64::MAX],
                &[1],
                &[1, 1, 1],
                1,
                1
            ),
            Ok(vec![0, 1, 0])
        );
        // Tiny costs beside huge ones keep their order: the cheapest of them is chosen.
        assert_eq!(
            binary_embed(
                &[0; 4],
                &[f64::MAX, f64::MAX, 3e-300, 1e-300],
                &[1],
                &[1; 4],
                1,
                1
            ),
            Ok(vec![0, 0, 0, 1])
        );
        assert_eq!(columns(usize::MAX, 1, 0), Err(StcError::Input));
        assert_eq!(
            binary_embed(&[0], &[f64::INFINITY], &[1], &[1], 1, 1),
            Err(StcError::Infeasible)
        );
        assert_eq!(columns(0, 0, 77), Err(StcError::Input));
        assert_eq!(ternary_extract(&[0], [0, 0], 77, 0), Err(StcError::Input));
        assert_eq!(
            ternary_extract_with(&[0], [0, 0], 77, 1, 17),
            Err(StcError::Input)
        );
        assert_eq!(ternary_extract(&[0], [2, 0], 77, 1), Err(StcError::Input));
        assert_eq!(ternary_extract(&[0], [0, 0], 77, 1), Ok(Vec::new()));
    }

    #[test]
    fn lambda_matches_entropy_at_large_cost_scale() {
        let costs = Costs {
            plus: vec![1e100],
            minus: vec![1e100],
        };
        let lambda = solve_lambda(&costs, 0.5).unwrap();
        let entropy = entropy3(change_probabilities(lambda, costs.plus[0], costs.minus[0]));
        assert!((entropy - 0.5).abs() < 1e-10, "{entropy}");
    }

    #[test]
    fn extreme_coefficients_never_wrap() {
        for (value, plus, minus) in [
            (i32::MIN, f64::INFINITY, 1.0),
            (i32::MAX, 1.0, f64::INFINITY),
        ] {
            let costs = Costs {
                plus: vec![plus],
                minus: vec![minus],
            };
            for seed in 0..8 {
                if let Ok(result) = ternary_embed(&[value], &costs, &[1], seed, 128) {
                    assert!((i64::from(result.stego[0]) - i64::from(value)).abs() <= 1);
                }
            }
        }
    }

    #[test]
    fn lambda_rejects_invalid_tolerance_and_misaligned_costs() {
        let mut costs = Costs {
            plus: vec![1.0; 8],
            minus: vec![1.0; 8],
        };
        for tolerance in [0.0, -1.0, f64::NAN] {
            assert!(matches!(
                solve_lambda_near(&costs, 1.0, 1.0, tolerance),
                Err(StcError::Input)
            ));
        }
        costs.minus.pop();
        assert!(matches!(
            solve_lambda_near(&costs, 1.0, 1.0, 1e-9),
            Err(StcError::Input)
        ));
    }

    struct Rng(u64);
    impl Rng {
        fn next(&mut self) -> u64 {
            self.0 = self
                .0
                .wrapping_mul(6_364_136_223_846_793_005)
                .wrapping_add(1_442_695_040_888_963_407);
            self.0 >> 11
        }
        fn unit(&mut self) -> f64 {
            (self.next() as f64) / ((1_u64 << 53) as f64)
        }
        fn bits(&mut self, count: usize) -> Vec<u8> {
            (0..count).map(|_| (self.next() & 1) as u8).collect()
        }
    }

    #[test]
    fn binary_extraction_refuses_invalid_dimensions() {
        for (columns, height, segment) in [(0, HEIGHT, 1), (1, 0, 1), (1, HEIGHT, 0)] {
            assert!(matches!(
                binary_extract(&[1], 1, &vec![1; columns], height, segment),
                Err(StcError::Input)
            ));
        }
        assert_eq!(binary_extract(&[1], 1, &[1, 1], HEIGHT, 1).unwrap(), [1]);
    }

    #[test]
    fn ternary_stc_can_use_free_moves() {
        let cover = [1, 2, 3, 4, 5, 6, 7, 8];
        let costs = Costs {
            plus: vec![0.0; cover.len()],
            minus: vec![0.0; cover.len()],
        };
        let result = ternary_embed(&cover, &costs, &[1], 5, 128).unwrap();
        assert_eq!(result.distortion, 0.0);
        let exact = Costs {
            plus: vec![0.0],
            minus: vec![f64::INFINITY],
        };
        let single = ternary_embed(&[0], &exact, &[1], 5, 128).unwrap();
        assert_eq!(
            ternary_extract(&single.stego, single.layer_bits, 5, 128).unwrap(),
            [1]
        );
        assert_eq!(
            solve_lambda_near(&exact, 1.0, 1.0, 1e-9).unwrap(),
            single.lambda
        );
        let paid = Costs {
            plus: vec![1.0],
            minus: vec![f64::INFINITY],
        };
        let one = ternary_embed(&[0], &paid, &[1], 5, 128).unwrap();
        assert_eq!(
            ternary_extract(&one.stego, one.layer_bits, 5, 128).unwrap(),
            [1]
        );
        assert_eq!(
            ternary_extract(&result.stego, result.layer_bits, 5, 128).unwrap(),
            [1]
        );
    }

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
            let stego = binary_embed(&cover, &costs, &message, &cols, HEIGHT, segment).unwrap();
            assert_eq!(
                binary_extract(&stego, m, &cols, HEIGHT, segment).unwrap(),
                message,
                "{n} {m}"
            );
        }
    }

    #[test]
    fn binary_matches_exhaustive_minimum() {
        let mut rng = Rng(9);
        let height = 3;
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
            let cols = columns(n, height, rng.next()).unwrap();
            let segment = if round % 2 == 0 { usize::MAX } else { 2 };
            let mut best = f64::INFINITY;
            for pattern in 0_u32..(1 << n) {
                let stego: Vec<u8> = (0..n)
                    .map(|j| cover[j] ^ ((pattern >> j) & 1) as u8)
                    .collect();
                if binary_extract(&stego, bits, &cols, height, segment).unwrap() == message {
                    let cost: f64 = (0..n)
                        .filter(|j| (pattern >> j) & 1 == 1)
                        .map(|j| costs[j])
                        .sum();
                    best = best.min(cost);
                }
            }
            match binary_embed(&cover, &costs, &message, &cols, height, segment) {
                Ok(stego) => {
                    assert_eq!(
                        binary_extract(&stego, bits, &cols, height, segment).unwrap(),
                        message
                    );
                    let cost: f64 = (0..n)
                        .filter(|&j| stego[j] != cover[j])
                        .map(|j| costs[j])
                        .sum();
                    assert!((cost - best).abs() < 1e-9, "{cost} vs {best}");
                }
                Err(StcError::Infeasible) => assert!(best.is_infinite()),
                Err(other) => panic!("{other:?}"),
            }
        }
    }

    #[test]
    fn value_bits_identify_the_change() {
        for x in -9..=9 {
            let bits = |y: i32| (lsb(y), second_bit(y));
            assert_ne!(bits(x - 1), bits(x));
            assert_ne!(bits(x + 1), bits(x));
            assert_ne!(bits(x - 1), bits(x + 1));
            let toward = element(x, 1.0, 1.0, 1.0).toward;
            assert_ne!(second_bit(x + toward), second_bit(x));
            assert_eq!(second_bit(x - toward), second_bit(x));
        }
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
                let [up, down] = change_probabilities(lambda, p, m);
                (if up > 0.0 { up * p } else { 0.0 }) + if down > 0.0 { down * m } else { 0.0 }
            })
            .sum()
    }

    #[test]
    fn ternary_round_trip_changes_only_by_one() {
        let mut rng = Rng(42);
        for (n, bits, wet, segment) in [
            (20_000, 300, false, SEGMENT_BITS),
            (20_000, 4_000, true, SEGMENT_BITS),
            (5_000, 4_000, true, usize::MAX),
        ] {
            let (cover, costs) = case(&mut rng, n, wet);
            let message = rng.bits(bits);
            let result = ternary_embed(&cover, &costs, &message, 77, segment).unwrap();
            assert_eq!(
                ternary_extract(&result.stego, result.layer_bits, 77, segment).unwrap(),
                message
            );
            assert!(result.layer_bits.iter().all(|&b| b > 0));
            for (i, (s, c)) in result.stego.iter().zip(&cover).enumerate() {
                match s - c {
                    0 => {}
                    1 => assert!(costs.plus[i].is_finite()),
                    -1 => assert!(costs.minus[i].is_finite()),
                    _ => panic!("change larger than one"),
                }
            }
        }
    }

    #[test]
    fn ternary_stays_close_to_the_bound() {
        let mut rng = Rng(5);
        let (cover, costs) = case(&mut rng, 30_000, false);
        for rate in [0.05, 0.2, 0.5] {
            let bits = (rate * cover.len() as f64) as usize;
            let message = rng.bits(bits);
            let result = ternary_embed(&cover, &costs, &message, 3, usize::MAX).unwrap();
            let loss = result.distortion / bound(&costs, bits);
            // h = 10 loses about 8-15 % on the binary constant profile (TIFS 2011, Fig. 8-9).
            assert!((1.0..1.25).contains(&loss), "rate {rate}: {loss}");
        }
    }

    #[test]
    fn capacity_and_input_errors() {
        let costs = Costs {
            plus: vec![1.0; 10],
            minus: vec![1.0; 10],
        };
        assert_eq!(
            ternary_embed(&[0; 10], &costs, &[1; 20], 1, 128).unwrap_err(),
            StcError::Capacity
        );
        let bad = Costs {
            plus: vec![f64::NAN; 10],
            minus: vec![1.0; 10],
        };
        assert_eq!(
            ternary_embed(&[0; 10], &bad, &[1; 2], 1, 128).unwrap_err(),
            StcError::Input
        );
        assert_eq!(
            ternary_embed(&[0; 10], &costs, &[1; 2], 1, 0).unwrap_err(),
            StcError::Input
        );
    }
}
