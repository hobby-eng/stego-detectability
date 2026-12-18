//! Verbatim copies of private `stego-next` code (snapshot of commit 4c1d0aa), each with the
//! lines it reproduces. Only the signatures differ where the original takes its inputs from
//! the surrounding function.

use std::ops::Range;

/// `stc.rs:76-78`: one past the last column of message bit `k` when `n` columns carry `m` bits.
#[must_use]
pub fn bit_end(k: usize, n: usize, m: usize) -> usize {
    ((k as u128 + 1) * n as u128 / m as u128) as usize
}

/// `stc.rs:133-157` without the trellis: the column span of each segment and the relative ends
/// of its bits, as `embed_segments` computes them before calling `viterbi`.
#[must_use]
pub fn segment_spans(n: usize, message: &[u8], segment: usize) -> Vec<(Range<usize>, Vec<usize>)> {
    let m = message.len();
    let mut out = Vec::new();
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
        out.push((span, ends));
        first += bits.len();
    }
    out
}

/// `stc.rs:115-116`: the power of two of the overflow retry for `count` finite costs.
#[must_use]
pub fn retry_scale(count: usize) -> f64 {
    let count = count as f64;
    2_f64.powi(-(count.log2().ceil() as i32 + 1))
}

/// `wetpaper.rs:76-78`.
fn bit(row: &[u64], i: usize) -> bool {
    (row[i / 64] >> (i % 64)) & 1 == 1
}

/// `wetpaper.rs:27-30`.
fn words(bits: usize) -> usize {
    bits.div_ceil(64)
}

/// `wetpaper.rs:113-163`: the elimination and back-substitution of `solve`, given the rows of
/// the system (`rows[r]` holds bit `r` of every free column, `words(f)` words each) instead of
/// building them from the keyed columns (`wetpaper.rs:99-112`).
pub fn eliminate(
    mut rows: Vec<Vec<u64>>,
    bits: usize,
    f: usize,
    target: &[u64],
    coins: &mut impl FnMut() -> u64,
) -> Option<Vec<u8>> {
    let row_words = words(f);
    let mut rhs: Vec<bool> = (0..bits).map(|r| bit(target, r)).collect();
    // Reduced row echelon form; `pivots[r]` is the column of row r's leading one.
    let mut pivots = Vec::with_capacity(bits);
    let mut next = 0;
    for c in 0..f {
        if next == bits {
            break;
        }
        let Some(found) = (next..bits).find(|&r| bit(&rows[r], c)) else {
            continue;
        };
        rows.swap(next, found);
        rhs.swap(next, found);
        let (pivot_row, pivot_rhs) = (rows[next].clone(), rhs[next]);
        for r in 0..bits {
            if r != next && bit(&rows[r], c) {
                for (a, b) in rows[r].iter_mut().zip(&pivot_row) {
                    *a ^= b;
                }
                rhs[r] ^= pivot_rhs;
            }
        }
        pivots.push(c);
        next += 1;
    }
    // Rows without a pivot are zero: their target bit must be zero too.
    if rhs[next..].iter().any(|&b| b) {
        return None;
    }
    // Variables outside the pivots from the coins, then each pivot from its row.
    let mut x = vec![0u64; row_words];
    let mut is_pivot = vec![false; f];
    for &c in &pivots {
        is_pivot[c] = true;
    }
    for c in (0..f).filter(|&c| !is_pivot[c]) {
        if coins() & 1 == 1 {
            x[c / 64] |= 1u64 << (c % 64);
        }
    }
    for (r, &c) in pivots.iter().enumerate() {
        let others = rows[r]
            .iter()
            .zip(&x)
            .fold(0u32, |acc, (a, b)| acc ^ (a & b).count_ones())
            & 1;
        if u32::from(rhs[r]) ^ others == 1 {
            x[c / 64] |= 1u64 << (c % 64);
        }
    }
    Some((0..f).map(|c| u8::from(bit(&x, c))).collect())
}
