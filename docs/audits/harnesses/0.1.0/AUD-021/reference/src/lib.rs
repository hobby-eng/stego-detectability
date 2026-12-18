//! AUD-021 independent references for `stego-next` (CHECK-FUN-008 of the major-release audit).
//!
//! Each reference is written from the definitions (Filler, Judas and Fridrich, "Minimizing
//! additive distortion in steganography using syndrome-trellis codes", IEEE TIFS 6(3), 2011;
//! Fridrich, Goljan and Soukal, "Perturbed quantization steganography with wet paper codes",
//! ACM MM&Sec 2004) and the crate's documented formats. They share no code with `stc.rs` or
//! `wetpaper.rs`: they call the crate's public API and nothing else, and they solve by brute
//! force or by an XOR basis where the crate uses a Viterbi trellis and row elimination.
//!
//! - [`binary`]: every stego vector of up to 16 elements, the coder's rounded cost domain, its
//!   power-of-two retry, and exact sums.
//! - [`ternary`]: the two binary layers of Algorithm 1, each against its exhaustive minimum, the
//!   payload equation of `λ`, the joint minimum, and the feasibility of refused splits.
//! - [`wet`]: feasibility, rank and solution of the wet-paper system, coin use and uniformity.
//! - [`cases`]: instance generators driven by a random or a fuzzer's byte stream.

pub mod binary;
pub mod cases;
pub mod exact;
pub mod gf2;
pub mod matrix;
pub mod ternary;
pub mod wet;

/// How a case compares.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Class {
    /// The crate agrees with the reference.
    Agree,
    /// A difference an earlier audit already records, by finding identifier.
    Known(&'static str),
    /// A difference no finding records yet, by kind.
    Mismatch(&'static str),
}

/// Costs as a Rust array expression (infinities spelled out).
#[must_use]
pub fn render_costs(costs: &[f64]) -> String {
    let items: Vec<String> = costs
        .iter()
        .map(|&c| {
            if c == f64::INFINITY {
                "f64::INFINITY".to_owned()
            } else if c == f64::MAX {
                "f64::MAX".to_owned()
            } else if c == -f64::MAX {
                "-f64::MAX".to_owned()
            } else {
                format!("{c:?}")
            }
        })
        .collect();
    format!("[{}]", items.join(", "))
}
