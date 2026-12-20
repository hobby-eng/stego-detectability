//! The hidden record of the decoy mode: a wet-paper code on the second bit of |q|.
//!
//! The decoy's binary coder decides which coefficients change; a change at a coefficient with
//! |q| >= 2 may go either way, and the two results differ in the second bit of |q|. The hidden
//! record's bits are the keyed syndrome `H · b`, where `b` is the second bit of |q| at every site
//! and column `j` of `H` comes from the hidden key and the site's position alone. The sender knows
//! which sites are free (changed, two-way) and solves `H_free · x = m ⊕ H_rest · b_rest` over GF(2),
//! taking a uniformly random solution (free variables from a keyed stream), so that with a uniform
//! message the free bits are uniform, like the coin of a file without a hidden record. The reader
//! computes the syndrome over all sites with the hidden key. Fridrich, Goljan, Soukal, "Perturbed
//! quantization steganography with wet paper codes" (ACM MM&Sec 2004) is the wet-paper idea; the
//! layer on the decoy's directions is the double-layered ±1 scheme of Zhang, Zhang, Wang (IEEE SPL
//! 14(11), 2007) under a separate key.

use crate::splitmix::{GOLDEN, mix};

/// The longest hidden record in bits: the 4 KiB the reference writer accepts (protocol, section
/// 12, step 8).
pub const MAX_BITS: usize = 32_768;

/// The most free sites [`solve`] takes. The writer solves over the record's size plus 64 free
/// changes (protocol, section 4.2); twice the longest record bounds the system at
/// `MAX_BITS · MAX_FREE` bits (256 MiB) and its elimination work.
pub const MAX_FREE: usize = 2 * MAX_BITS;

/// Why the wet-paper code refused its input.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum WetPaperError {
    /// A bit above 1, a target whose length does not match the record or whose padding bits are
    /// set, or a free position given twice.
    Input,
    /// A record longer than [`MAX_BITS`] or more free sites than [`MAX_FREE`].
    Size,
    /// The system does not fit in the available memory.
    Memory,
}

impl std::fmt::Display for WetPaperError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::Input => "invalid wet-paper bits, target or free positions",
            Self::Size => "the hidden record or its free sites exceed the wet-paper limits",
            Self::Memory => "not enough memory for the wet-paper system",
        })
    }
}

impl std::error::Error for WetPaperError {}

/// The second bit of |q|: `⌊|q| / 2⌋ mod 2`. The two neighbours of any |q| >= 2 differ in it.
#[must_use]
pub fn magnitude_bit(q: i32) -> u8 {
    ((q.unsigned_abs() >> 1) & 1) as u8
}

/// Words of a k-bit vector.
fn words(bits: usize) -> usize {
    bits.div_ceil(64)
}

/// XORs the keyed column of `position` (k bits) into `acc`.
fn add_column(acc: &mut [u64], key: u64, position: u64, bits: usize) {
    let base = mix(key ^ mix(position.wrapping_add(GOLDEN)));
    let last = acc.len().saturating_sub(1);
    for (w, word) in acc.iter_mut().enumerate() {
        let mut value = mix(base.wrapping_add((w as u64).wrapping_mul(GOLDEN)));
        if w == last && !bits.is_multiple_of(64) {
            value &= (1u64 << (bits % 64)) - 1;
        }
        *word ^= value;
    }
}

/// Refuses a record longer than [`MAX_BITS`].
fn check_bits(bits: usize) -> Result<(), WetPaperError> {
    if bits > MAX_BITS {
        return Err(WetPaperError::Size);
    }
    Ok(())
}

/// The syndrome of k bits over sites `(position, bit)`: the XOR of the columns of the sites whose
/// bit is 1. A bit above 1 is an input error; more than [`MAX_BITS`] bits are refused before
/// anything is allocated.
pub fn syndrome(
    sites: impl Iterator<Item = (u64, u8)>,
    key: u64,
    bits: usize,
) -> Result<Vec<u64>, WetPaperError> {
    check_bits(bits)?;
    let mut acc = vec![0u64; words(bits)];
    for (position, bit) in sites {
        if bit > 1 {
            return Err(WetPaperError::Input);
        }
        if bit == 1 {
            add_column(&mut acc, key, position, bits);
        }
    }
    Ok(acc)
}

/// The k-bit vector of a message given as one bit per byte. A byte above 1 is an input error; a
/// message longer than [`MAX_BITS`] is refused.
pub fn pack(message: &[u8]) -> Result<Vec<u64>, WetPaperError> {
    check_bits(message.len())?;
    if message.iter().any(|&bit| bit > 1) {
        return Err(WetPaperError::Input);
    }
    let mut out = vec![0u64; words(message.len())];
    for (i, &bit) in message.iter().enumerate() {
        out[i / 64] |= u64::from(bit) << (i % 64);
    }
    Ok(out)
}

fn bit(row: &[u64], i: usize) -> bool {
    (row[i / 64] >> (i % 64)) & 1 == 1
}

/// Solves `H_free · x = target` for the free sites' bits `x` (one per position of `free`, in that
/// order) with k = `bits` equations, choosing the variables outside the pivots from `coins`, so
/// that the solution is uniform among all solutions. Returns `None` when the system has no
/// solution (rank below k and the target outside the span), which with at least 64 more free
/// sites than bits happens with probability below 2^-64.
///
/// Errors: [`WetPaperError::Input`] for a target of other than `⌈k/64⌉` words or with a bit set
/// past bit k, and for a free position given twice; [`WetPaperError::Size`] for more than
/// [`MAX_BITS`] bits or [`MAX_FREE`] free sites, refused before anything is allocated;
/// [`WetPaperError::Memory`] when the system does not fit in memory.
pub fn solve(
    free: &[u64],
    key: u64,
    bits: usize,
    target: &[u64],
    coins: &mut impl FnMut() -> u64,
) -> Result<Option<Vec<u8>>, WetPaperError> {
    check_bits(bits)?;
    if free.len() > MAX_FREE {
        return Err(WetPaperError::Size);
    }
    let remainder = bits % 64;
    if target.len() != words(bits)
        || (remainder != 0 && target.last().is_some_and(|word| word >> remainder != 0))
    {
        return Err(WetPaperError::Input);
    }
    let mut sorted = free.to_vec();
    sorted.sort_unstable();
    if sorted.windows(2).any(|pair| pair[0] == pair[1]) {
        return Err(WetPaperError::Input);
    }
    let f = free.len();
    let row_words = words(f);
    // Row r of the system holds bit r of every free column.
    let mut rows: Vec<Vec<u64>> = Vec::new();
    rows.try_reserve_exact(bits)
        .map_err(|_| WetPaperError::Memory)?;
    for _ in 0..bits {
        let mut row = Vec::new();
        row.try_reserve_exact(row_words)
            .map_err(|_| WetPaperError::Memory)?;
        row.resize(row_words, 0u64);
        rows.push(row);
    }
    let mut column = vec![0u64; words(bits)];
    for (c, &position) in free.iter().enumerate() {
        column.iter_mut().for_each(|w| *w = 0);
        add_column(&mut column, key, position, bits);
        for (r, row) in rows.iter_mut().enumerate() {
            if bit(&column, r) {
                row[c / 64] |= 1u64 << (c % 64);
            }
        }
    }
    Ok(eliminate(rows, bits, f, target, coins))
}

/// The elimination and back-substitution of [`solve`] on its rows (`rows[r]` holds bit `r` of
/// every free column, `words(f)` words each): the solution, or None when the system has none.
fn eliminate(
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

#[cfg(test)]
mod tests {
    use super::*;

    fn stream(seed: u64) -> impl FnMut() -> u64 {
        let mut s = seed;
        move || {
            s = s.wrapping_add(GOLDEN);
            mix(s)
        }
    }

    /// Malformed input is an input error, not an unsolvable system: a padding bit set, a target
    /// of the wrong length and a free position given twice.
    #[test]
    fn malformed_systems_are_input_errors() {
        assert_eq!(solve(&[], 0, 1, &[2], &mut || 0), Err(WetPaperError::Input));
        assert_eq!(solve(&[], 0, 1, &[0], &mut || 0), Ok(Some(vec![])));
        assert_eq!(
            solve(&[], 0, 65, &[0], &mut || 0),
            Err(WetPaperError::Input)
        );
        assert_eq!(
            solve(&[], 0, 64, &[0, 0], &mut || 0),
            Err(WetPaperError::Input)
        );
        assert_eq!(
            solve(&[3, 7, 3], 5, 2, &[0], &mut || 0),
            Err(WetPaperError::Input)
        );
        assert_eq!(
            solve(&[3, 7], 5, 2, &[0], &mut || 0).map(|x| x.is_some()),
            Ok(true)
        );
        for weight in 2..=u8::MAX {
            assert_eq!(pack(&[weight]), Err(WetPaperError::Input));
            assert_eq!(
                syndrome([(0, weight)].into_iter(), 1, 1),
                Err(WetPaperError::Input)
            );
        }
    }

    /// Sizes past the protocol's limits are refused before anything is allocated: a `bits` of
    /// `usize::MAX` once asked for 2^61 bytes.
    #[test]
    fn oversized_records_and_free_sets_are_refused_before_allocating() {
        assert_eq!(
            syndrome(std::iter::empty(), 0, usize::MAX),
            Err(WetPaperError::Size)
        );
        assert_eq!(
            syndrome(std::iter::empty(), 0, MAX_BITS + 1),
            Err(WetPaperError::Size)
        );
        assert_eq!(
            syndrome(std::iter::empty(), 0, MAX_BITS).map(|words| words.len()),
            Ok(MAX_BITS / 64)
        );
        assert_eq!(
            solve(&[], 0, usize::MAX, &[], &mut || 0),
            Err(WetPaperError::Size)
        );
        let target = vec![0; MAX_BITS / 64 + 1];
        assert_eq!(
            solve(&[], 0, MAX_BITS + 1, &target, &mut || 0),
            Err(WetPaperError::Size)
        );
        let crowd: Vec<u64> = (0..=MAX_FREE as u64).collect();
        assert_eq!(
            solve(&crowd, 0, 1, &[0], &mut || 0),
            Err(WetPaperError::Size)
        );
        assert_eq!(pack(&vec![0; MAX_BITS + 1]), Err(WetPaperError::Size));
        assert_eq!(
            pack(&vec![1; MAX_BITS]).map(|words| words.len()),
            Ok(MAX_BITS / 64)
        );
    }

    /// The keyed columns are pinned to an independent computation, so that a change to their
    /// mixing, which writer and reader share, cannot pass unseen. Values from Python integers:
    /// `base = mix(key ^ mix(position + GOLDEN))`, word `w` = `mix(base + w · GOLDEN)`, the last
    /// word cut to `bits % 64` bits, with `mix` as in `splitmix.rs`.
    #[test]
    fn keyed_columns_match_an_independent_computation() {
        assert_eq!(
            syndrome([(5, 1)].into_iter(), 0x1234, 70),
            Ok(vec![0x49c6_5d88_08c5_7ef3, 0x2e])
        );
        assert_eq!(
            syndrome([(5, 1), (9, 0), (12, 1)].into_iter(), 0x1234, 70),
            Ok(vec![0x6b41_8bc0_bcd6_3772, 0x2d])
        );
        assert_eq!(pack(&[1, 0, 1, 1]), Ok(vec![0b1101]));
    }

    #[test]
    fn neighbours_of_two_and_up_differ_in_the_magnitude_bit() {
        for q in [-9, -4, -3, -2, 2, 3, 4, 5, 8, 9] {
            assert_ne!(magnitude_bit(q + 1), magnitude_bit(q - 1), "q = {q}");
        }
        assert_eq!(
            [-5, -4, -3, -2, 2, 3, 4, 5, 6].map(magnitude_bit),
            [0, 0, 1, 1, 1, 1, 0, 0, 1]
        );
    }

    #[test]
    fn a_solved_record_reads_back_over_all_sites() {
        let key = 0x1234;
        let mut next = stream(7);
        // 3,000 sites, of which 400 free; 300 hidden bits.
        let mut sites: Vec<(u64, u8)> = (0..3000u64)
            .map(|p| (p * 7 + 3, (next() & 1) as u8))
            .collect();
        let free: Vec<usize> = (0..3000).filter(|i| i % 7 == 0).take(400).collect();
        let bits = 300;
        let message: Vec<u8> = (0..bits).map(|_| (next() & 1) as u8).collect();
        let rest = syndrome(
            sites
                .iter()
                .enumerate()
                .filter(|(i, _)| !free.contains(i))
                .map(|(_, &s)| s),
            key,
            bits,
        )
        .unwrap_or_default();
        let target: Vec<u64> = pack(&message)
            .unwrap_or_default()
            .iter()
            .zip(&rest)
            .map(|(a, b)| a ^ b)
            .collect();
        let positions: Vec<u64> = free.iter().map(|&i| sites[i].0).collect();
        let x = solve(&positions, key, bits, &target, &mut stream(9))
            .ok()
            .flatten()
            .unwrap_or_default();
        assert_eq!(x.len(), free.len());
        for (&i, &b) in free.iter().zip(&x) {
            sites[i].1 = b;
        }
        assert_eq!(syndrome(sites.iter().copied(), key, bits), pack(&message));
    }

    #[test]
    fn different_coins_give_different_solutions_of_one_system() {
        let positions: Vec<u64> = (0..200).collect();
        let target = pack(&[1u8; 100]).unwrap_or_default();
        let solution = |seed| {
            solve(&positions, 5, 100, &target, &mut stream(seed))
                .ok()
                .flatten()
                .unwrap_or_default()
        };
        let (a, b) = (solution(1), solution(2));
        assert_ne!(a, b);
        assert_eq!(
            syndrome(positions.iter().copied().zip(a), 5, 100),
            Ok(target.clone())
        );
        assert_eq!(
            syndrome(positions.iter().copied().zip(b), 5, 100),
            Ok(target)
        );
    }

    /// A rank-deficient system with a target outside its span is a result, not an error: one
    /// free site cannot give two independent bits. Its 2-bit column under key 3 is `0b01`
    /// (Python, as in the test above).
    #[test]
    fn an_unsolvable_system_is_no_solution() {
        assert_eq!(syndrome([(11, 1)].into_iter(), 3, 2), Ok(vec![0b01]));
        assert_eq!(solve(&[11], 3, 2, &[0b10], &mut || 0), Ok(None));
        assert_eq!(solve(&[11], 3, 2, &[0b11], &mut || 0), Ok(None));
        assert_eq!(solve(&[11], 3, 2, &[0b01], &mut || 0), Ok(Some(vec![1])));
        assert_eq!(solve(&[11], 3, 2, &[0b00], &mut || 0), Ok(Some(vec![0])));
    }
}
