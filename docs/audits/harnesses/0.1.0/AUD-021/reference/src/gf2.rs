//! Linear algebra over GF(2) for the references: the span of a set of column vectors.
//!
//! A system `H x = t` has a solution exactly when `t` lies in the span of the columns of `H`,
//! and then it has `2^(f − rank)` solutions for `f` columns. The span is kept as an XOR basis
//! indexed by each vector's highest set bit (insertion reduces a new vector by the basis from
//! the top bit down). This is not the row-echelon elimination of `wetpaper::solve`.

/// A bit vector of `len` bits stored in 64-bit words, bit `i` in word `i / 64`.
pub type Bits = Vec<u64>;

/// A zero vector able to hold `len` bits.
#[must_use]
pub fn zeros(len: usize) -> Bits {
    vec![0; len.div_ceil(64)]
}

/// Bit `i` of a vector.
#[must_use]
pub fn get(vector: &[u64], i: usize) -> bool {
    (vector[i / 64] >> (i % 64)) & 1 == 1
}

/// Sets bit `i` of a vector to one.
pub fn set(vector: &mut [u64], i: usize) {
    vector[i / 64] |= 1 << (i % 64);
}

/// `a ^= b`, word by word.
pub fn xor_into(a: &mut [u64], b: &[u64]) {
    for (x, y) in a.iter_mut().zip(b) {
        *x ^= y;
    }
}

/// The highest set bit of a vector, if any.
fn top(vector: &[u64]) -> Option<usize> {
    vector
        .iter()
        .enumerate()
        .rev()
        .find(|(_, word)| **word != 0)
        .map(|(index, word)| index * 64 + 63 - word.leading_zeros() as usize)
}

/// An XOR basis of the span of the vectors inserted so far.
#[derive(Clone, Debug)]
pub struct Basis {
    /// `by_top[b]` is the basis vector whose highest set bit is `b`.
    by_top: Vec<Option<Bits>>,
    /// Number of basis vectors (the rank of the inserted set).
    rank: usize,
}

impl Basis {
    /// An empty basis for vectors of `len` bits.
    #[must_use]
    pub fn new(len: usize) -> Self {
        Self {
            by_top: vec![None; len],
            rank: 0,
        }
    }

    /// Reduces `vector` by the basis; the result is zero exactly when it lies in the span.
    #[must_use]
    pub fn reduce(&self, vector: &[u64]) -> Bits {
        let mut rest = vector.to_vec();
        while let Some(bit) = top(&rest) {
            match &self.by_top[bit] {
                Some(basis) => xor_into(&mut rest, basis),
                None => break,
            }
        }
        rest
    }

    /// Adds a vector; returns true when it was independent of the earlier ones.
    pub fn insert(&mut self, vector: &[u64]) -> bool {
        let rest = self.reduce(vector);
        match top(&rest) {
            Some(bit) => {
                self.by_top[bit] = Some(rest);
                self.rank += 1;
                true
            }
            None => false,
        }
    }

    /// True when `vector` is a sum of inserted vectors (the zero vector always is).
    #[must_use]
    pub fn contains(&self, vector: &[u64]) -> bool {
        top(&self.reduce(vector)).is_none()
    }

    /// The rank of the inserted vectors.
    #[must_use]
    pub fn rank(&self) -> usize {
        self.rank
    }
}

/// Whether `columns · x = target` has a solution, and the rank of the columns.
#[must_use]
pub fn solvable(columns: &[Bits], target: &[u64], len: usize) -> (bool, usize) {
    let mut basis = Basis::new(len);
    for column in columns {
        basis.insert(column);
    }
    (basis.contains(target), basis.rank())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The basis agrees with enumeration of every combination on small random systems.
    #[test]
    fn span_matches_enumeration() {
        let mut state = 7_u64;
        let mut next = || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            state
        };
        for _ in 0..2_000 {
            let len = (next() % 9) as usize + 1;
            let count = (next() % 8) as usize;
            let mask = (1_u64 << len) - 1;
            let columns: Vec<Bits> = (0..count).map(|_| vec![next() & mask]).collect();
            let target = vec![next() & mask];
            let mut reachable = vec![false; 1 << len];
            let mut solutions = 0;
            for x in 0..(1_u32 << count) {
                let mut sum = 0;
                for (c, column) in columns.iter().enumerate() {
                    if (x >> c) & 1 == 1 {
                        sum ^= column[0];
                    }
                }
                reachable[sum as usize] = true;
                if sum == target[0] {
                    solutions += 1;
                }
            }
            let (ok, rank) = solvable(&columns, &target, len);
            assert_eq!(ok, reachable[target[0] as usize]);
            assert_eq!(reachable.iter().filter(|&&r| r).count(), 1 << rank);
            if ok {
                assert_eq!(solutions, 1 << (count - rank));
            }
        }
    }
}
