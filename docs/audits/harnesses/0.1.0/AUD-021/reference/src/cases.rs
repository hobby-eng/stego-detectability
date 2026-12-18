//! Instance generators for the comparisons, driven by a stream of choices: a pseudo-random
//! generator for the bulk run, or the fuzzer's bytes for the differential target.

use crate::binary::BinaryCase;
use crate::ternary::TernaryCase;
use crate::wet::WetCase;
use stego_next::stc;

/// A stream of choices.
pub trait Source {
    /// The next 64 bits of choice.
    fn next(&mut self) -> u64;

    /// A choice in `0..bound` (0 when `bound` is 0).
    fn below(&mut self, bound: u64) -> u64 {
        if bound == 0 { 0 } else { self.next() % bound }
    }

    /// True with probability `numerator / denominator`.
    fn chance(&mut self, numerator: u64, denominator: u64) -> bool {
        self.below(denominator) < numerator
    }

    /// One bit, 0 or 1.
    fn bit(&mut self) -> u8 {
        (self.next() & 1) as u8
    }
}

/// xorshift64* pseudo-random choices.
#[derive(Clone, Debug)]
pub struct Random(pub u64);

impl Source for Random {
    fn next(&mut self) -> u64 {
        // A zero state would stay zero.
        if self.0 == 0 {
            self.0 = 0x2545_F491_4F6C_DD1D;
        }
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }
}

/// Choices read from a fuzzer's bytes; zeros once they run out.
#[derive(Clone, Debug)]
pub struct Bytes<'a> {
    data: &'a [u8],
    at: usize,
}

impl<'a> Bytes<'a> {
    /// Choices from `data`.
    #[must_use]
    pub fn new(data: &'a [u8]) -> Self {
        Self { data, at: 0 }
    }

    fn take(&mut self, count: usize) -> u64 {
        let mut value = 0_u64;
        for index in 0..count {
            let byte = self.data.get(self.at).copied().unwrap_or(0);
            self.at += 1;
            value |= u64::from(byte) << (8 * index);
        }
        value
    }
}

impl Source for Bytes<'_> {
    fn next(&mut self) -> u64 {
        self.take(8)
    }

    fn below(&mut self, bound: u64) -> u64 {
        let width = match bound {
            0 => return 0,
            1..=256 => 1,
            257..=65_536 => 2,
            _ => 8,
        };
        self.take(width) % bound
    }

    fn bit(&mut self) -> u8 {
        (self.take(1) & 1) as u8
    }
}

fn bits(source: &mut impl Source, count: usize) -> Vec<u8> {
    (0..count).map(|_| source.bit()).collect()
}

fn index(source: &mut impl Source, bound: usize) -> usize {
    source.below(bound as u64) as usize
}

/// A value from a list.
fn pick(source: &mut impl Source, values: &[f64]) -> f64 {
    values[index(source, values.len())]
}

/// Values at the edges of the double range.
const EXTREMES: [f64; 13] = [
    f64::MAX,
    0.75 * f64::MAX,
    0.5 * f64::MAX,
    1e308,
    1e300,
    2.0,
    1.0,
    f64::MIN_POSITIVE,
    1e-308,
    1e-320,
    1e-323,
    5e-324,
    0.0,
];

/// A uniform double in (0, 1).
fn unit(source: &mut impl Source) -> f64 {
    ((source.next() >> 11) as f64 + 0.5) / (1_u64 << 53) as f64
}

/// One binary cost in a regime.
fn binary_cost(source: &mut impl Source, regime: u64) -> f64 {
    let wet_share = if regime == 7 { 50 } else { 15 };
    if source.chance(wet_share, 100) {
        return f64::INFINITY;
    }
    match regime {
        0 | 7 => source.below(9) as f64,
        1 => source.below(17) as f64 - 8.0,
        2 => {
            let scale = 10_f64.powi(index(source, 7) as i32 - 3);
            let value = unit(source) * scale;
            if source.chance(1, 4) { -value } else { value }
        }
        3 => 1.0,
        4 => pick(source, &EXTREMES),
        5 => {
            let value = pick(source, &EXTREMES);
            if source.chance(1, 2) { -value } else { value }
        }
        8 => {
            let value = pick(source, &NEAR_MAX);
            if source.chance(1, 2) { -value } else { value }
        }
        _ => -pick(source, &EXTREMES),
    }
}

/// Large costs of both signs for tightly constrained problems, where a cheap path can overflow
/// on its way (AUD-020-API005's regime).
const NEAR_MAX: [f64; 6] = [
    f64::MAX,
    0.9 * f64::MAX,
    0.75 * f64::MAX,
    0.6 * f64::MAX,
    0.5 * f64::MAX,
    1.0,
];

/// Column generators: the crate's own, height-bit random ones, or arbitrary words.
fn generators(source: &mut impl Source, n: usize, height: usize) -> Vec<u32> {
    let kind = source.below(4);
    if kind == 0
        && let Ok(columns) = stc::columns(n, height, source.next())
    {
        return columns;
    }
    (0..n)
        .map(|_| {
            let word = source.next() as u32;
            match kind {
                1 => word & ((1 << height) - 1),
                2 => word,
                _ => (word & ((1 << height) - 1)) | 1,
            }
        })
        .collect()
}

/// A binary coding problem of at most `max_n` elements (at most 20).
pub fn binary(source: &mut impl Source, max_n: usize) -> BinaryCase {
    let regime = source.below(9);
    if regime == 8 {
        // Few solutions: 3 to 6 elements, 1 to n − 1 bits, height 1 to 3.
        let n = 3 + index(source, 4.min(max_n.saturating_sub(2)).max(1));
        let m = 1 + index(source, n - 1);
        let height = 1 + index(source, 3);
        let segment = if source.chance(1, 2) {
            usize::MAX
        } else {
            1 + index(source, 3)
        };
        let generators = generators(source, n, height);
        let cover = bits(source, n);
        let message = bits(source, m);
        let costs = (0..n).map(|_| binary_cost(source, regime)).collect();
        return BinaryCase {
            cover,
            costs,
            message,
            generators,
            height,
            segment,
        };
    }
    let n = 1 + index(source, max_n.min(20));
    let m = match source.below(10) {
        0 => 0,
        1 => n,
        _ => index(source, n + 1),
    };
    let height = match source.below(20) {
        0..=13 => 1 + index(source, 4),
        14..=18 => 5 + index(source, 6),
        _ => 11 + index(source, 6),
    };
    let segment = match source.below(4) {
        0 => usize::MAX,
        1 => 1,
        _ => 1 + index(source, m + 1),
    };
    let generators = generators(source, n, height);
    let cover = bits(source, n);
    let message = bits(source, m);
    let costs = (0..n).map(|_| binary_cost(source, regime)).collect();
    BinaryCase {
        cover,
        costs,
        message,
        generators,
        height,
        segment,
    }
}

/// One ternary cost in a regime.
fn ternary_cost(source: &mut impl Source, regime: u64) -> f64 {
    let wet_share = if regime == 4 { 40 } else { 15 };
    if source.chance(wet_share, 100) {
        return f64::INFINITY;
    }
    match regime {
        0 | 4 => 1.0 + source.below(8) as f64,
        1 => source.below(9) as f64,
        2 => 0.01 + 10.0 * unit(source),
        _ => {
            if source.chance(1, 8) {
                0.0
            } else {
                1e3 * 10_f64.powi(index(source, 8) as i32) * (0.5 + unit(source))
            }
        }
    }
}

/// A ternary coding problem of at most `max_n` elements (at most 16).
pub fn ternary(source: &mut impl Source, max_n: usize) -> TernaryCase {
    let n = 1 + index(source, max_n.min(16));
    let m = match source.below(10) {
        0 => 0,
        1..=7 => index(source, n + 1),
        _ => index(source, n + n / 2 + 1),
    };
    let height = match source.below(10) {
        0..=6 => 1 + index(source, 4),
        7 | 8 => 5 + index(source, 6),
        _ => stc::HEIGHT,
    };
    let segment = match source.below(4) {
        0 => usize::MAX,
        1 => 1,
        _ => 1 + index(source, m + 1),
    };
    let regime = source.below(5);
    let mut cover = Vec::with_capacity(n);
    let mut plus = Vec::with_capacity(n);
    let mut minus = Vec::with_capacity(n);
    for _ in 0..n {
        let mut up = ternary_cost(source, regime);
        let mut down = ternary_cost(source, regime);
        let value = if source.chance(1, 40) {
            // Extremes of i32, with the direction that would leave the type forbidden.
            let value = [i32::MAX, i32::MAX - 1, i32::MIN, i32::MIN + 1][index(source, 4)];
            if value == i32::MAX {
                up = f64::INFINITY;
            }
            if value == i32::MIN {
                down = f64::INFINITY;
            }
            value
        } else {
            index(source, 81) as i32 - 40
        };
        cover.push(value);
        plus.push(up);
        minus.push(down);
    }
    let first = if source.chance(1, 2) {
        let low = m.saturating_sub(n);
        let high = m.min(n);
        Some(low + index(source, high - low + 1))
    } else {
        None
    };
    TernaryCase {
        cover,
        plus,
        minus,
        message: bits(source, m),
        seed: source.next(),
        segment,
        height,
        first,
    }
}

/// A hidden-record problem.
pub fn wet(source: &mut impl Source) -> WetCase {
    let small = source.chance(1, 2);
    let k = if small {
        index(source, 9)
    } else {
        match source.below(4) {
            0 => 0,
            1 => 1 + index(source, 64),
            _ => 1 + index(source, 200),
        }
    };
    let free_count = if small {
        index(source, 13)
    } else {
        match source.below(5) {
            0 => index(source, k + 1),
            1 => k + index(source, 3),
            2 => k + 64 + index(source, 10),
            _ => k + index(source, 20),
        }
    };
    let total = free_count + index(source, 40);
    let mut positions = Vec::with_capacity(total);
    for i in 0..total {
        let position = match source.below(20) {
            0 if i > 0 => positions[index(source, i)],
            1..=9 => i as u64 * 7 + 3,
            _ => source.next(),
        };
        positions.push(position);
    }
    let mut order: Vec<usize> = (0..total).collect();
    for i in (1..total).rev() {
        order.swap(i, index(source, i + 1));
    }
    let mut free: Vec<usize> = order[..free_count].to_vec();
    free.sort_unstable();
    WetCase {
        bits: bits(source, total),
        positions,
        free,
        key: source.next(),
        message: bits(source, k),
        coins: source.next(),
    }
}

/// A ternary problem of 64 to 1,024 elements with realistic costs: both directions finite for
/// most elements, a share of one-sided ones, payload 5 % to 50 % of the elements.
pub fn ternary_medium(source: &mut impl Source) -> TernaryCase {
    let n = 64 + index(source, 961);
    let one_sided = index(source, 31);
    let m = n * (5 + index(source, 46)) / 100;
    let mut cover = Vec::with_capacity(n);
    let mut plus = Vec::with_capacity(n);
    let mut minus = Vec::with_capacity(n);
    for _ in 0..n {
        let base = 0.1 + 10.0 * unit(source).powi(3);
        let (mut up, mut down) = (base, base * (0.5 + unit(source)));
        if index(source, 100) < one_sided {
            if source.chance(1, 2) {
                up = f64::INFINITY;
            } else {
                down = f64::INFINITY;
            }
        }
        cover.push(index(source, 81) as i32 - 40);
        plus.push(up);
        minus.push(down);
    }
    TernaryCase {
        cover,
        plus,
        minus,
        message: bits(source, m),
        seed: source.next(),
        segment: stc::SEGMENT_BITS,
        height: stc::HEIGHT,
        first: None,
    }
}
