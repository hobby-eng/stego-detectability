//! Kani harnesses. Bounds are stated in each harness's documentation and in its unwind
//! attribute; "for all" ranges over every value Kani can choose within those bounds.

use crate::verbatim::{bit_end, eliminate, segment_spans};
use stego_next::model::{BLOCK, CostError, DctPlane, Permitted};
use stego_next::policy::{AC_LIMIT, ZeroRule, permitted};
use stego_next::stc::{Code, StcError, columns, lsb, second_bit};
use stego_next::wetpaper::{WetPaperError, magnitude_bit, pack, solve, syndrome};

/// `stc::binary_embed` with the code's height and segment as separate arguments, as these
/// harnesses were written: since AUD-021-API006's fix the crate takes one `Code`, whose
/// constructor refuses a height outside 1 to 16 or a zero segment with the same input error.
fn binary_embed(
    cover: &[u8],
    costs: &[f64],
    message: &[u8],
    generators: &[u32],
    height: usize,
    segment: usize,
) -> Result<Vec<u8>, StcError> {
    Code::new(height, segment)
        .and_then(|code| stego_next::stc::binary_embed(cover, costs, message, generators, code))
}

/// `stc::binary_extract` with the code's height and segment as separate arguments (see
/// [`binary_embed`]).
fn binary_extract(
    stego: &[u8],
    length: usize,
    generators: &[u32],
    height: usize,
    segment: usize,
) -> Result<Vec<u8>, StcError> {
    Code::new(height, segment)
        .and_then(|code| stego_next::stc::binary_extract(stego, length, generators, code))
}

/// The message bit owning column `j` of `n` when `m ≥ 1` bits share them, written from the
/// documented ranges `⌊kn/m⌋ … ⌊(k+1)n/m⌋ − 1` as the largest `k` with `k·n < (j+1)·m`.
fn owner(j: usize, n: usize, m: usize) -> usize {
    ((j + 1) * m).div_ceil(n) - 1
}

/// Row `r` of `H · y` for the documented parity-check matrix (see `matrix.rs` of the reference).
fn matrix_row(
    y: &[u8],
    m: usize,
    generators: &[u32],
    height: usize,
    segment: usize,
    r: usize,
) -> u8 {
    let n = y.len();
    let mut parity = 0;
    for j in 0..n {
        let k = owner(j, n, m);
        if y[j] == 1 && r >= k && r - k < height && r / segment == k / segment {
            parity ^= ((u64::from(generators[j]) >> (r - k)) & 1) as u8;
        }
    }
    parity
}

/// `stc::columns` gives `count` columns of `height` bits whose lowest and highest bits are set,
/// for every seed, every height from 1 to 16 and every count up to 3.
#[kani::proof]
#[kani::unwind(5)]
fn columns_set_the_documented_bits() {
    let count: usize = kani::any_where(|c| *c <= 3);
    let height: usize = kani::any_where(|h| (1..=16).contains(h));
    let seed: u64 = kani::any();
    let result = columns(count, height, seed);
    assert!(result.as_ref().is_ok_and(|v| v.len() == count));
    for column in result.unwrap_or_default() {
        assert_eq!(column & 1, 1);
        assert_eq!((column >> (height - 1)) & 1, 1);
        assert_eq!(column >> height, 0);
    }
}

/// `stc::columns` refuses with `Input`, before allocating, every height outside 1 to 16 and
/// every count no vector of `u32` can hold (any `usize`). The unwind bound only cuts the
/// generating loop, which these arguments never reach.
#[kani::proof]
#[kani::unwind(2)]
fn columns_refuse_invalid_arguments() {
    let count: usize = kani::any();
    let height: usize = kani::any();
    kani::assume(!(1..=16).contains(&height) || count > isize::MAX as usize / 4);
    assert_eq!(columns(count, height, kani::any()), Err(StcError::Input));
}

/// For every `1 ≤ m ≤ n` and `k < m` (any `usize`), `bit_end` (verbatim) neither truncates nor
/// overflows, gives every bit at least one column, increases strictly, and ends at `n`: the
/// bits partition the columns, so `embed_segments`' `bit_end(k) − start` cannot underflow and
/// `extract_bits` reads `start..end` inside the stego vector.
#[kani::proof]
#[kani::solver(kissat)]
fn bit_ownership_partitions_the_columns() {
    let n: usize = kani::any();
    let m: usize = kani::any_where(|m| *m >= 1 && *m <= n);
    let k: usize = kani::any_where(|k| *k < m);
    let wide = (k as u128 + 1) * n as u128 / m as u128;
    assert!(wide <= n as u128);
    let end = bit_end(k, n, m);
    assert_eq!(end as u128, wide);
    assert!(end > k);
    if k > 0 {
        assert!(bit_end(k - 1, n, m) < end);
    }
    assert_eq!(bit_end(m - 1, n, m), n);
}

/// For every cover length up to 4,096, every message of 1 to 4 bits and every segment length
/// from 1 to 4 or `usize::MAX`, the spans `embed_segments` computes (verbatim) start at 0, follow
/// each other, end at `n`, and their relative bit ends increase strictly from at least 1 to the
/// span's length. (A first run with `n ≤ 2^16`, `m ≤ 6` exceeded 6 GB while bit-blasting.)
#[kani::proof]
#[kani::unwind(6)]
#[kani::solver(kissat)]
fn segment_spans_tile_the_cover() {
    let n: usize = kani::any_where(|n| *n <= 1 << 12);
    let m: usize = kani::any_where(|m| *m >= 1 && *m <= 4 && *m <= n);
    let segment: usize = if kani::any() {
        usize::MAX
    } else {
        kani::any_where(|s| (1..=4).contains(s))
    };
    let message = vec![0_u8; m];
    let spans = segment_spans(n, &message, segment);
    let mut expected_start = 0;
    for (span, ends) in &spans {
        assert_eq!(span.start, expected_start);
        assert!(!ends.is_empty() && ends[0] >= 1);
        for pair in ends.windows(2) {
            assert!(pair[0] < pair[1]);
        }
        assert_eq!(ends.last().copied(), Some(span.end - span.start));
        expected_start = span.end;
    }
    assert_eq!(expected_start, n);
}

/// For every height from 1 to 16, every cover length whose path table size does not overflow,
/// every column `j < n`, state `t < 2^h` and generator word, the index expressions of `viterbi`
/// (`stc.rs:169-229`, verbatim) stay inside their tables: the column mask, `t ^ column`, the
/// shifted state `(t << 1) | parity` for `t < 2^(h−1)`, the decision words `path[j·w..][..w]`
/// and the decision bit `path[j·w + t/64] >> (t % 64)`.
#[kani::proof]
fn trellis_indices_stay_in_bounds() {
    let height: usize = kani::any_where(|h| (1..=16).contains(h));
    let n: usize = kani::any_where(|n| *n >= 1);
    let states = 1_usize << height;
    let words = states.div_ceil(64);
    let Some(entries) = n.checked_mul(words) else {
        return;
    };
    let j: usize = kani::any_where(|j| *j < n);
    let t: usize = kani::any_where(|t| *t < states);
    let word: u32 = kani::any();
    let column = word as usize & (states - 1);
    assert!(column < states);
    assert!(t ^ column < states);
    assert!(j * words + words <= entries);
    assert!(j * words + t / 64 < entries);
    assert!(t % 64 < 64);
    if t < states / 2 {
        let parity = usize::from(kani::any::<bool>());
        assert!(((t << 1) | parity) < states);
    }
    // The chunks of 64 states of `next` cover exactly the `words` decision words.
    let index: usize = kani::any_where(|i| *i < words);
    let offset: usize = kani::any_where(|o| *o < 64);
    if index * 64 + offset < states {
        assert!(index * 64 + offset < words * 64);
    }
}

/// For every stego vector of up to 5 elements, every length up to `n`, height from 1 to 16,
/// segment from 1 to 6 or `usize::MAX` and every generator word, `binary_extract` returns
/// `H · y` for the documented parity-check matrix, and it refuses with `Input` exactly the
/// out-of-range arguments listed in its documentation.
#[kani::proof]
#[kani::unwind(7)]
fn binary_extract_matches_the_parity_check_matrix() {
    const N: usize = 5;
    let n: usize = kani::any_where(|n| *n <= N);
    let length: usize = kani::any_where(|l| *l <= N + 1);
    let height: usize = kani::any_where(|h| *h <= 17);
    let segment: usize = if kani::any() {
        usize::MAX
    } else {
        kani::any_where(|s| *s <= 6)
    };
    let stego: [u8; N] = kani::any();
    let generators: [u32; N] = kani::any();
    let columns_given: usize = kani::any_where(|c| *c <= N);
    let invalid = length > n
        || columns_given < n
        || stego[..n].iter().any(|&b| b > 1)
        || !(1..=16).contains(&height)
        || segment == 0;
    let result = binary_extract(
        &stego[..n],
        length,
        &generators[..columns_given],
        height,
        segment,
    );
    if invalid {
        assert_eq!(result, Err(StcError::Input));
        return;
    }
    assert!(result.is_ok(), "valid arguments refused");
    let read = result.unwrap_or_default();
    assert_eq!(read.len(), length);
    for (r, &bit) in read.iter().enumerate() {
        assert_eq!(
            bit,
            matrix_row(&stego[..n], length, &generators, height, segment, r)
        );
    }
}

/// Cost of a choice: 0, 1, 2, 3 or −1 (`negative`), and infinity.
fn cost(choice: u8, negative: bool) -> f64 {
    integer_cost(choice, negative).map_or(f64::INFINITY, f64::from)
}

/// The same costs as integers; None for infinity.
fn integer_cost(choice: u8, negative: bool) -> Option<i32> {
    match choice % 5 {
        0 => Some(0),
        1 => Some(1),
        2 => Some(2),
        3 if negative => Some(-1),
        3 => Some(3),
        _ => None,
    }
}

/// Shared body of the `binary_embed` harnesses: for every cover, message (`min_bits` to
/// `max_bits` bits, at most `n`), generator words, height 1 to 3, segment 1, 2 or `usize::MAX`
/// and costs from [`cost`] on covers of 1 to `N` elements: a returned vector has the message's
/// syndrome, keeps the infinite-cost elements and costs no more than any other such vector;
/// `Infeasible` means no such vector exists; no other error occurs. The coder gets `f64` costs;
/// the property adds the same costs as integers, which is exact.
fn binary_embed_is_minimal<const N: usize>(negative: bool, min_bits: usize, max_bits: usize) {
    let n: usize = kani::any_where(|n| (1..=N).contains(n));
    // A literal zero lets symbolic execution fold the trellis away for the empty message.
    let m: usize = if max_bits == 0 {
        0
    } else {
        kani::any_where(|m| *m >= min_bits && *m <= max_bits && *m <= n)
    };
    let height: usize = kani::any_where(|h| (1..=3).contains(h));
    let segment = match kani::any::<u8>() % 3 {
        0 => 1,
        1 => 2,
        _ => usize::MAX,
    };
    let cover: [u8; N] = kani::any();
    let message: [u8; N] = kani::any();
    let other: [u8; N] = kani::any();
    kani::assume(cover.iter().chain(&message).chain(&other).all(|&b| b <= 1));
    let generators: [u32; N] = kani::any();
    let choices: [u8; N] = kani::any();
    let costs: Vec<f64> = choices[..n].iter().map(|&c| cost(c, negative)).collect();
    let (cover, message, generators) = (&cover[..n], &message[..m], &generators[..n]);
    // Another candidate: valid when it reads the message and keeps the wet elements.
    let other = &other[..n];
    let keeps_wet =
        |y: &[u8]| (0..n).all(|j| integer_cost(choices[j], negative).is_some() || y[j] == cover[j]);
    let reads =
        |y: &[u8]| binary_extract(y, m, generators, height, segment).ok() == Some(message.to_vec());
    let total = |y: &[u8]| -> i32 {
        (0..n)
            .filter(|&j| y[j] != cover[j])
            .map(|j| integer_cost(choices[j], negative).unwrap_or(0))
            .sum()
    };
    let other_valid = keeps_wet(other) && reads(other);
    match binary_embed(cover, &costs, message, generators, height, segment) {
        Ok(stego) => {
            assert_eq!(stego.len(), n);
            assert!(keeps_wet(&stego));
            assert!(reads(&stego));
            if other_valid {
                assert!(total(&stego) <= total(other));
            }
        }
        Err(error) => {
            assert_eq!(error, StcError::Infeasible);
            assert!(!other_valid);
        }
    }
}

/// [`binary_embed_is_minimal`] on covers of 1 to 3 elements with costs 0, 1, 2, 3 and infinity,
/// messages of 0 to `n` bits.
#[kani::proof]
#[kani::unwind(9)]
#[kani::solver(kissat)]
fn binary_embed_is_minimal_with_nonnegative_costs() {
    binary_embed_is_minimal::<3>(false, 0, 3);
}

/// [`binary_embed_is_minimal`] on covers of 1 to 3 elements with costs −1, 0, 1, 2 and
/// infinity, messages of 1 to `n` bits.
#[kani::proof]
#[kani::unwind(9)]
#[kani::solver(kissat)]
fn binary_embed_is_minimal_with_negative_costs_and_a_message() {
    binary_embed_is_minimal::<3>(true, 1, 3);
}

/// [`binary_embed_is_minimal`] on covers of 1 to 4 elements with costs −1, 0, 1, 2 and infinity
/// and an empty message: the
/// documented contract with negative costs. Fails on the reviewed snapshot (candidate C1: an
/// empty message ignores negative costs).
#[kani::proof]
#[kani::unwind(9)]
fn binary_embed_is_minimal_with_negative_costs_and_no_message() {
    binary_embed_is_minimal::<4>(true, 0, 0);
}

/// Fixed-shape body: `N` elements, `M` message bits, the given height and segment (concrete, so
/// that symbolic execution does not unroll the coder over symbolic sizes); every cover, message,
/// generator word, candidate vector and cost from [`cost`]: a returned vector reads the message,
/// keeps the infinite-cost elements and costs no more than any valid candidate; `Infeasible`
/// means no valid candidate exists; no other error occurs.
fn minimal_for_shape<const N: usize, const M: usize>(height: usize, segment: usize) {
    let cover: [u8; N] = kani::any();
    let message: [u8; M] = kani::any();
    let other: [u8; N] = kani::any();
    kani::assume(cover.iter().chain(&message).chain(&other).all(|&b| b <= 1));
    let generators: [u32; N] = kani::any();
    let choices: [u8; N] = kani::any();
    let costs: Vec<f64> = choices.iter().map(|&c| cost(c, true)).collect();
    let keeps_wet =
        |y: &[u8]| (0..N).all(|j| integer_cost(choices[j], true).is_some() || y[j] == cover[j]);
    let reads = |y: &[u8]| {
        binary_extract(y, M, &generators, height, segment).ok() == Some(message.to_vec())
    };
    let total = |y: &[u8]| -> i32 {
        (0..N)
            .filter(|&j| y[j] != cover[j])
            .map(|j| integer_cost(choices[j], true).unwrap_or(0))
            .sum()
    };
    let other_valid = keeps_wet(&other) && reads(&other);
    match binary_embed(&cover, &costs, &message, &generators, height, segment) {
        Ok(stego) => {
            assert_eq!(stego.len(), N);
            assert!(keeps_wet(&stego));
            assert!(reads(&stego));
            if other_valid {
                assert!(total(&stego) <= total(&other));
            }
        }
        Err(error) => {
            assert_eq!(error, StcError::Infeasible);
            assert!(!other_valid);
        }
    }
}

/// [`minimal_for_shape`] for 3 elements, 2 message bits, height 2, one trellis; costs −1, 0, 1,
/// 2 and +∞ in every shape.
#[kani::proof]
#[kani::unwind(9)]
fn binary_embed_is_minimal_for_3_elements_2_bits() {
    minimal_for_shape::<3, 2>(2, usize::MAX);
}

/// [`minimal_for_shape`] for 4 elements, 2 message bits, height 3, a trellis per bit.
#[kani::proof]
#[kani::unwind(9)]
fn binary_embed_is_minimal_for_4_elements_2_bits_segmented() {
    minimal_for_shape::<4, 2>(3, 1);
}

/// [`minimal_for_shape`] for 4 elements, 4 message bits (no free column), height 2.
#[kani::proof]
#[kani::unwind(9)]
fn binary_embed_is_minimal_for_4_elements_4_bits() {
    minimal_for_shape::<4, 4>(2, usize::MAX);
}

/// With an empty message every vector is valid, so the documented minimum flips every element
/// of negative cost and no element of positive cost. For every cover of 4 elements, costs −1,
/// 0, 1, 2 or infinity, any generator words and heights 1 to 3. Fails on the reviewed snapshot
/// (candidate C1). A version over symbolic cover lengths 1 to 4 exceeded 6 GB in the solver.
#[kani::proof]
#[kani::unwind(6)]
fn binary_embed_with_an_empty_message_takes_negative_costs() {
    const N: usize = 4;
    let cover: [u8; N] = kani::any();
    kani::assume(cover.iter().all(|&b| b <= 1));
    let choices: [u8; N] = kani::any();
    let costs: Vec<f64> = choices.iter().map(|&c| cost(c, true)).collect();
    let generators: [u32; N] = kani::any();
    let height: usize = kani::any_where(|h| (1..=3).contains(h));
    let result = binary_embed(&cover, &costs, &[], &generators, height, usize::MAX);
    assert!(result.is_ok());
    let stego = result.unwrap_or_default();
    for j in 0..N {
        if costs[j] < 0.0 {
            assert_ne!(stego[j], cover[j]);
        }
        if costs[j] > 0.0 {
            assert_eq!(stego[j], cover[j]);
        }
    }
}

/// `binary_embed` refuses with `Input` exactly the invalid arguments its documentation lists
/// (mismatched lengths, short generators, height outside 1 to 16, zero segment, a NaN or −∞
/// cost, a bit above 1), checked before `Capacity` (more message bits than elements), for every
/// argument of up to 3 elements, any cost bits, heights 0, 1, 2 and 17 and segments 0 to 2.
/// (With every height to 17 the trellis these arguments never reach was still encoded and the
/// run exceeded 15 minutes.)
#[kani::proof]
#[kani::unwind(8)]
fn binary_embed_refuses_exactly_invalid_arguments() {
    const N: usize = 3;
    let n: usize = kani::any_where(|n| *n <= N);
    let costs_given: usize = kani::any_where(|c| *c <= N);
    let columns_given: usize = kani::any_where(|c| *c <= N);
    let m: usize = kani::any_where(|m| *m <= N);
    let height: usize = [0, 1, 2, 17][usize::from(kani::any::<u8>() % 4)];
    let segment: usize = kani::any_where(|s| *s <= 2);
    let cover: [u8; N] = kani::any();
    let message: [u8; N] = kani::any();
    let costs: [f64; N] = kani::any();
    let generators: [u32; N] = kani::any();
    let invalid = costs_given != n
        || columns_given < n
        || !(1..=16).contains(&height)
        || segment == 0
        || costs[..costs_given]
            .iter()
            .any(|c| c.is_nan() || *c == f64::NEG_INFINITY)
        || cover[..n].iter().chain(&message[..m]).any(|&b| b > 1);
    kani::assume(invalid || m > n);
    let result = binary_embed(
        &cover[..n],
        &costs[..costs_given],
        &message[..m],
        &generators[..columns_given],
        height,
        segment,
    );
    let expected = if invalid {
        StcError::Input
    } else {
        StcError::Capacity
    };
    assert_eq!(result, Err(expected));
}

/// For every `i32`: `lsb` and `second_bit` are the bits of floor division (`v & 1` and
/// `(v >> 1) & 1`); for every `x` with both neighbours in range, the two bits identify `x − 1`,
/// `x` and `x + 1`, and the direction `element` calls toward (`stc.rs:321`, verbatim) is the one
/// that flips the second bit while the other keeps it.
#[kani::proof]
fn ternary_bits_identify_the_change() {
    let v: i32 = kani::any();
    assert_eq!(lsb(v), (v & 1) as u8);
    assert_eq!(second_bit(v), ((v >> 1) & 1) as u8);
    let x: i32 = kani::any_where(|x| *x > i32::MIN && *x < i32::MAX);
    let bits = |y: i32| (lsb(y), second_bit(y));
    assert_ne!(bits(x - 1), bits(x));
    assert_ne!(bits(x + 1), bits(x));
    assert_ne!(bits(x - 1), bits(x + 1));
    let toward = if x.rem_euclid(2) == 0 { -1 } else { 1 };
    assert_ne!(second_bit(x + toward), second_bit(x));
    assert_eq!(second_bit(x - toward), second_bit(x));
}

/// For every `q` with `|q| ≥ 2` and both neighbours in range, `magnitude_bit` differs between
/// `q − 1` and `q + 1`, and for every `i32` it is `⌊|q|/2⌋ mod 2`.
#[kani::proof]
fn magnitude_bit_separates_the_neighbours() {
    let v: i32 = kani::any();
    assert_eq!(i64::from(magnitude_bit(v)), (i64::from(v).abs() / 2) % 2);
    let q: i32 = kani::any_where(|q: &i32| q.unsigned_abs() >= 2 && *q > i32::MIN && *q < i32::MAX);
    assert_ne!(magnitude_bit(q + 1), magnitude_bit(q - 1));
}

/// For every message of 65 bytes (one word and one bit), `pack` refuses exactly a byte above 1
/// and otherwise returns 2 words with bit `i` equal to byte `i` and zero padding. (Harnesses
/// with a symbolic length up to 70 or 65 exceeded 6 GB.)
#[kani::proof]
#[kani::unwind(67)]
fn pack_places_every_bit() {
    const L: usize = 65;
    let message: [u8; L] = kani::any();
    let result = pack(&message);
    if message.iter().any(|&b| b > 1) {
        assert_eq!(result, Err(WetPaperError::Input));
        return;
    }
    assert!(result.is_ok(), "valid message refused");
    let words = result.unwrap_or_default();
    assert_eq!(words.len(), 2);
    for (i, &byte) in message.iter().enumerate() {
        assert_eq!(((words[i / 64] >> (i % 64)) & 1) as u8, byte);
    }
    assert_eq!(words[1] >> 1, 0);
}

/// Parity of `row & x` for one-word rows.
fn product(row: u64, x: &[u8]) -> u8 {
    x.iter()
        .enumerate()
        .fold(0, |acc, (c, &b)| acc ^ (((row >> c) & 1) as u8 & b))
}

/// Shared body of the elimination harnesses: for every system of `BITS` equations in `F`
/// unknowns over GF(2), every right-hand side and every coin stream, the elimination of
/// `wetpaper::solve` (verbatim) answers exactly the solvable systems: an answer satisfies every
/// equation, and when it answers nothing no assignment of the unknowns satisfies them all. It
/// draws at most one coin per unknown.
fn elimination_is_exact<const BITS: usize, const F: usize>() {
    let mask = (1_u64 << F) - 1;
    let matrix: [u64; BITS] = kani::any();
    let rows: Vec<Vec<u64>> = (0..BITS).map(|r| vec![matrix[r] & mask]).collect();
    let target_word: u64 = kani::any::<u64>() & ((1 << BITS) - 1);
    let coin_bits: u8 = kani::any();
    let mut drawn = 0_u32;
    let mut coins = || {
        let bit = u64::from((coin_bits >> drawn) & 1);
        drawn += 1;
        bit
    };
    let answer = eliminate(rows, BITS, F, &[target_word], &mut coins);
    assert!(drawn as usize <= F);
    let equations_hold = |x: &[u8]| {
        (0..BITS).all(|r| product(matrix[r] & mask, x) == ((target_word >> r) & 1) as u8)
    };
    match answer {
        Some(x) => {
            assert_eq!(x.len(), F);
            assert!(x.iter().all(|&b| b <= 1));
            assert!(equations_hold(&x));
        }
        None => {
            let z: [u8; F] = kani::any();
            kani::assume(z.iter().all(|&b| b <= 1));
            assert!(!equations_hold(&z));
        }
    }
}

/// [`elimination_is_exact`] for 4 equations in 5 unknowns (more unknowns than equations: free
/// variables from the coins, refusal only when the rank falls short and the target is outside).
/// A first harness with symbolic sizes up to 4 × 5 was still in symbolic execution after 8.5
/// minutes (nested vectors of symbolic size) and was stopped.
#[kani::proof]
#[kani::unwind(7)]
fn wet_paper_elimination_is_exact_for_4_by_5() {
    elimination_is_exact::<4, 5>();
}

/// [`elimination_is_exact`] for 5 equations in 3 unknowns (always rank-deficient: refusal for
/// every target outside the span).
#[kani::proof]
#[kani::unwind(7)]
fn wet_paper_elimination_is_exact_for_5_by_3() {
    elimination_is_exact::<5, 3>();
}

/// Through the public API with the keyed columns: for every key, every 3 positions (free sites)
/// and every right-hand side of up to 3 bits, `wetpaper::solve` answers exactly when some
/// assignment of the free bits gives the target syndrome, and its answer does. Since
/// AUD-020-API009's fix a position given twice is an input error instead.
#[kani::proof]
#[kani::unwind(5)]
#[kani::solver(kissat)]
fn wet_paper_solve_answers_exactly_the_solvable_systems() {
    const F: usize = 3;
    let bits: usize = kani::any_where(|b| (1..=3).contains(b));
    let key: u64 = kani::any();
    let positions: [u64; F] = kani::any();
    let target = vec![kani::any::<u64>() & ((1 << bits) - 1)];
    let answer = solve(&positions, key, bits, &target, &mut || 0);
    let reads = |x: &[u8]| syndrome(positions.iter().copied().zip(x.iter().copied()), key, bits);
    let repeated = positions[0] == positions[1]
        || positions[0] == positions[2]
        || positions[1] == positions[2];
    assert_eq!(
        answer.is_err(),
        repeated,
        "repeated positions are refused, others are not"
    );
    match answer {
        Err(error) => assert_eq!(error, WetPaperError::Input),
        Ok(Some(x)) => assert_eq!(reads(&x), Ok(target)),
        Ok(None) => {
            let z: [u8; F] = kani::any();
            kani::assume(z.iter().all(|&b| b <= 1));
            assert_ne!(reads(&z), Ok(target));
        }
    }
}

/// For every grid size (any `usize` each way), every coefficient count up to 192 and every
/// quantization table, `DctPlane::validate` accepts exactly a non-empty grid whose block and
/// coefficient counts do not overflow and match, with no zero step; shape errors come first.
#[kani::proof]
#[kani::unwind(66)]
fn plane_validation_accepts_exactly_consistent_shapes() {
    let blocks_wide: usize = kani::any();
    let blocks_high: usize = kani::any();
    let len: usize = kani::any_where(|l| *l <= 3 * BLOCK);
    let quant: [u16; BLOCK] = kani::any();
    let plane = DctPlane {
        blocks_wide,
        blocks_high,
        coefficients: vec![0; len],
        quant,
    };
    let shape_ok = blocks_wide
        .checked_mul(blocks_high)
        .and_then(|b| b.checked_mul(BLOCK).map(|c| (b, c)))
        .is_some_and(|(b, c)| b != 0 && c == len);
    let expected = if !shape_ok {
        Err(CostError::Shape)
    } else if quant.contains(&0) {
        Err(CostError::Quantization)
    } else {
        Ok(())
    };
    assert_eq!(plane.validate(), expected);
}

/// The documented rule, written from `policy.rs`'s documentation: AC only, values within
/// ±`AC_LIMIT` only, zeros (and unit magnitudes for `NoZeros`) kept by the rule, and at a limit
/// only the inward direction.
fn documented(mode: usize, value: i16, rule: ZeroRule) -> Permitted {
    let limit = i32::from(AC_LIMIT);
    let v = i32::from(value);
    if mode == 0 || v.abs() > limit {
        return Permitted::None;
    }
    let kept = match rule {
        ZeroRule::Unrestricted => false,
        ZeroRule::NoZeros => v.abs() <= 1,
        ZeroRule::HighFrequencyZeros { from } => v == 0 && mode / 8 + mode % 8 >= usize::from(from),
    };
    if kept {
        return Permitted::None;
    }
    match (v + 1 <= limit, v - 1 >= -limit) {
        (true, true) => Permitted::Both,
        (true, false) => Permitted::Plus,
        (false, true) => Permitted::Minus,
        (false, false) => Permitted::None,
    }
}

/// For every coefficient value of a one-block plane, every position (any `usize`) and every
/// rule (any `from`), `policy::permitted` refuses a position outside the plane with
/// `Permission` and otherwise permits exactly the documented directions, so no permitted change
/// leaves ±`AC_LIMIT`, touches the DC, or (under `NoZeros`) creates or changes a zero or unit.
#[kani::proof]
#[kani::unwind(66)]
fn policy_permits_exactly_the_documented_changes() {
    let values: [i16; BLOCK] = kani::any();
    let plane = DctPlane {
        blocks_wide: 1,
        blocks_high: 1,
        coefficients: values.to_vec(),
        quant: [1; BLOCK],
    };
    let position: usize = kani::any();
    let rule = match kani::any::<u8>() % 3 {
        0 => ZeroRule::Unrestricted,
        1 => ZeroRule::NoZeros,
        _ => ZeroRule::HighFrequencyZeros { from: kani::any() },
    };
    let result = permitted(&plane, &[position], rule);
    if position >= BLOCK {
        assert_eq!(result, Err(CostError::Permission));
        return;
    }
    let expected = documented(position, values[position], rule);
    assert_eq!(result, Ok(vec![expected]));
    let v = i32::from(values[position]);
    let limit = i32::from(AC_LIMIT);
    if matches!(expected, Permitted::Plus | Permitted::Both) {
        assert!(v + 1 <= limit && v + 1 >= -limit);
    }
    if matches!(expected, Permitted::Minus | Permitted::Both) {
        assert!(v - 1 >= -limit && v - 1 <= limit);
    }
    if rule == ZeroRule::NoZeros && expected != Permitted::None {
        assert!(v.abs() >= 2);
    }
}
