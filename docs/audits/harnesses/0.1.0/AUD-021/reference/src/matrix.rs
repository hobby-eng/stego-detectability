//! The parity-check matrix of the crate's syndrome-trellis code, built from its definition.
//!
//! Filler, Judas and Fridrich (IEEE TIFS 6(3), 2011, section IV) build `H` by placing a small
//! submatrix of height `h` along the diagonal, each copy one row below the previous one, and
//! truncating it at the bottom. The crate documents its variant (`stc.rs`, module comment): `m`
//! message bits share `n` columns as evenly as possible, bit `k` owns columns
//! `⌊kn/m⌋ … ⌊(k+1)n/m⌋ − 1`; every column is an `h`-bit vector whose lowest bit sits on the
//! row of the bit that owns it; the trellis restarts every `segment` message bits, so a column
//! reaches no row of a later segment; rows past `m` do not exist.
//!
//! Here `H` is an explicit list of the rows of each column, and the syndrome is the XOR of the
//! columns where the stego bit is one. The owner of a column is computed as
//! `⌈(j + 1) m / n⌉ − 1`, the largest `k` with `⌊kn/m⌋ ≤ j`, rather than by walking the bits.

/// The `m × n` parity-check matrix, column by column.
#[derive(Clone, Debug)]
pub struct Matrix {
    /// Number of rows (message bits).
    pub rows: usize,
    /// `columns[j]` lists the rows where column `j` has a one, in increasing order.
    pub columns: Vec<Vec<usize>>,
    /// `owner[j]` is the message bit that owns column `j` (zero when there are no rows).
    pub owner: Vec<usize>,
    /// Message bits per trellis segment.
    pub segment: usize,
}

/// The message bit that owns column `j` of `n` when `m ≥ 1` bits share them:
/// the largest `k` with `k·n < (j + 1)·m`.
#[must_use]
pub fn owner(j: usize, n: usize, m: usize) -> usize {
    let numerator = (j as u128 + 1) * m as u128;
    (numerator.div_ceil(n as u128) - 1) as usize
}

impl Matrix {
    /// The matrix of `n` columns (from the first `n` generators), `m` rows, constraint height
    /// `height` and `segment` message bits per trellis.
    ///
    /// Requires `1 ≤ height ≤ 16`, `segment ≥ 1`, `m ≤ n ≤ generators.len()`.
    #[must_use]
    pub fn new(n: usize, m: usize, generators: &[u32], height: usize, segment: usize) -> Self {
        let mask = (1_u64 << height) - 1;
        let mut columns = Vec::with_capacity(n);
        let mut owners = Vec::with_capacity(n);
        for (j, &generator) in generators.iter().enumerate().take(n) {
            if m == 0 {
                columns.push(Vec::new());
                owners.push(0);
                continue;
            }
            let k = owner(j, n, m);
            let bits = u64::from(generator) & mask;
            let rows: Vec<usize> = (0..height)
                .filter(|&i| (bits >> i) & 1 == 1)
                .map(|i| k + i)
                .filter(|&r| r < m && r / segment == k / segment)
                .collect();
            columns.push(rows);
            owners.push(k);
        }
        Self {
            rows: m,
            columns,
            owner: owners,
            segment,
        }
    }

    /// `H · y` over GF(2), one bit per byte; `y` holds 0 or 1 per column.
    #[must_use]
    pub fn syndrome(&self, y: &[u8]) -> Vec<u8> {
        let mut out = vec![0_u8; self.rows];
        for (column, &bit) in self.columns.iter().zip(y) {
            if bit & 1 == 1 {
                for &r in column {
                    out[r] ^= 1;
                }
            }
        }
        out
    }

    /// The groups of columns the code splits into: the columns whose owners share a segment,
    /// with that segment's rows. Groups do not share rows or columns, so the minimum-cost
    /// problem splits into one problem per group. With no rows, all columns form one group.
    #[must_use]
    pub fn groups(&self) -> Vec<Group> {
        let n = self.columns.len();
        if self.rows == 0 {
            return vec![Group {
                columns: 0..n,
                rows: 0..0,
            }];
        }
        let mut groups: Vec<Group> = Vec::new();
        for j in 0..n {
            let segment = self.owner[j] / self.segment;
            match groups.last_mut() {
                Some(group) if group.rows.start / self.segment == segment => {
                    group.columns.end = j + 1;
                }
                _ => {
                    let start = segment * self.segment;
                    let end = start.saturating_add(self.segment).min(self.rows);
                    groups.push(Group {
                        columns: j..j + 1,
                        rows: start..end,
                    });
                }
            }
        }
        groups
    }
}

/// Columns and rows of one independent part of the code.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Group {
    /// The group's columns, contiguous.
    pub columns: std::ops::Range<usize>,
    /// The group's rows, contiguous.
    pub rows: std::ops::Range<usize>,
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The owner formula gives every bit the documented column range `⌊kn/m⌋ … ⌊(k+1)n/m⌋ − 1`.
    #[test]
    fn owners_match_the_documented_ranges() {
        for n in 1..=40_usize {
            for m in 1..=n {
                for k in 0..m {
                    let (start, end) = (k * n / m, (k + 1) * n / m);
                    assert!(end > start, "bit {k} of {m} over {n} owns no column");
                    for j in start..end {
                        assert_eq!(owner(j, n, m), k, "n {n} m {m} j {j}");
                    }
                }
            }
        }
    }

    /// With one segment and a full-height generator of ones, row `r` sees the columns of bits
    /// `r − h + 1 … r`.
    #[test]
    fn diagonal_band() {
        let h = 3;
        let matrix = Matrix::new(6, 6, &[0b111; 6], h, usize::MAX);
        assert_eq!(matrix.columns[0], vec![0, 1, 2]);
        assert_eq!(matrix.columns[4], vec![4, 5]);
        assert_eq!(matrix.columns[5], vec![5]);
        let segmented = Matrix::new(6, 6, &[0b111; 6], h, 2);
        assert_eq!(segmented.columns[0], vec![0, 1]);
        assert_eq!(segmented.columns[1], vec![1]);
        assert_eq!(segmented.groups().len(), 3);
    }
}
