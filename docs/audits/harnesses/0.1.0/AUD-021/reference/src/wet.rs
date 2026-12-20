//! Reference for the wet-paper solver (Fridrich, Goljan, Soukal, ACM MM&Sec 2004).
//!
//! The hidden record is the syndrome `H · b` over GF(2) of the bits `b` of every site; column
//! `j` of `H` depends on the key and the site's position (`wetpaper.rs`, module comment). The
//! sender may set only the free (dry) sites and solves `H_free · x = m ⊕ H_rest · b_rest`.
//!
//! The reference takes each column from the public `syndrome` of a single site with bit 1 (the
//! keyed column is the crate's format, not an algorithm of the solver), and decides feasibility
//! and rank with the XOR basis of [`crate::gf2`]. It checks that `solve` answers exactly when
//! the system is solvable, that the answer satisfies it and leaves every wet site alone, that it
//! draws one coin per variable outside the pivots (`f − rank`), and, on small systems, that the
//! map from coins to solutions is a bijection onto all `2^(f − rank)` solutions, which makes the
//! solution uniform when the coins are. After the audit (AUD-020-API009) `solve` returns a
//! `Result`, and a free position given twice is an input error, which the reference expects.

use crate::Class;
use crate::gf2::{self, Bits};
use stego_next::wetpaper;

/// One hidden-record problem.
#[derive(Clone, Debug)]
pub struct WetCase {
    /// Position of every site.
    pub positions: Vec<u64>,
    /// Bit of every site before embedding.
    pub bits: Vec<u8>,
    /// Indexes of the free sites, distinct.
    pub free: Vec<usize>,
    /// Hidden key.
    pub key: u64,
    /// Message bits (k = its length).
    pub message: Vec<u8>,
    /// Seed of the coin stream.
    pub coins: u64,
}

/// What the comparison of one case found.
#[derive(Clone, Debug)]
pub struct WetOutcome {
    /// Agreement or mismatch.
    pub class: Class,
    /// Details.
    pub detail: String,
    /// The system was solvable.
    pub feasible: bool,
    /// The bijection check ran.
    pub bijection_checked: bool,
}

/// A coin stream (splitmix64) that counts its draws.
struct Coins {
    state: u64,
    drawn: usize,
}

impl Coins {
    fn draw(&mut self) -> u64 {
        self.drawn += 1;
        self.state = self.state.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
}

/// The keyed column of a position, from the public syndrome of one site.
fn column(position: u64, key: u64, k: usize) -> Option<Bits> {
    wetpaper::syndrome(std::iter::once((position, 1)), key, k).ok()
}

/// The XOR of the columns of the sites whose bit is one.
fn combine(columns: &[Bits], bits: impl Iterator<Item = (usize, u8)>, k: usize) -> Bits {
    let mut out = gf2::zeros(k);
    for (index, bit) in bits {
        if bit == 1 {
            gf2::xor_into(&mut out, &columns[index]);
        }
    }
    out
}

/// Compares `wetpaper::solve` on one case with the reference.
#[must_use]
pub fn compare(case: &WetCase) -> WetOutcome {
    let k = case.message.len();
    let mut outcome = WetOutcome {
        class: Class::Agree,
        detail: String::new(),
        feasible: false,
        bijection_checked: false,
    };
    let fail = |outcome: &mut WetOutcome, name: &'static str, what: String| {
        outcome.class = Class::Mismatch(name);
        outcome.detail = format!(
            "key {:#x}, k {k}, {} sites, free {:?}: {what}",
            case.key,
            case.positions.len(),
            case.free
        );
    };
    let Some(columns) = case
        .positions
        .iter()
        .map(|&p| column(p, case.key, k))
        .collect::<Option<Vec<Bits>>>()
    else {
        fail(&mut outcome, "wet-column-refused", String::new());
        return outcome;
    };
    let is_free: Vec<bool> = (0..case.positions.len())
        .map(|i| case.free.contains(&i))
        .collect();
    // Syndrome of the wet sites: the crate's and the XOR of single columns must agree.
    let wet_sites = (0..case.positions.len()).filter(|&i| !is_free[i]);
    let rest_api = wetpaper::syndrome(
        wet_sites.clone().map(|i| (case.positions[i], case.bits[i])),
        case.key,
        k,
    );
    let rest = combine(&columns, wet_sites.map(|i| (i, case.bits[i])), k);
    if rest_api.as_ref() != Ok(&rest) {
        fail(
            &mut outcome,
            "wet-syndrome-not-linear",
            format!("{rest_api:?}"),
        );
        return outcome;
    }
    let mut message = gf2::zeros(k);
    for (r, &bit) in case.message.iter().enumerate() {
        if bit == 1 {
            gf2::set(&mut message, r);
        }
    }
    if wetpaper::pack(&case.message).as_ref() != Ok(&message) {
        fail(&mut outcome, "wet-pack", String::new());
        return outcome;
    }
    let mut target = message.clone();
    gf2::xor_into(&mut target, &rest);
    let free_columns: Vec<Bits> = case.free.iter().map(|&i| columns[i].clone()).collect();
    let (feasible, rank) = gf2::solvable(&free_columns, &target, k);
    outcome.feasible = feasible;
    let positions: Vec<u64> = case.free.iter().map(|&i| case.positions[i]).collect();
    let mut coins = Coins {
        state: case.coins,
        drawn: 0,
    };
    let repeated = positions
        .iter()
        .enumerate()
        .any(|(i, p)| positions[..i].contains(p));
    let answer = match wetpaper::solve(&positions, case.key, k, &target, &mut || coins.draw()) {
        Err(wetpaper::WetPaperError::Input) if repeated => return outcome,
        Err(error) => {
            fail(&mut outcome, "wet-unexpected-error", format!("{error:?}"));
            return outcome;
        }
        Ok(_) if repeated => {
            fail(&mut outcome, "wet-accepts-repeated-position", String::new());
            return outcome;
        }
        Ok(answer) => answer,
    };
    let Some(x) = answer else {
        if feasible {
            fail(
                &mut outcome,
                "wet-refuses-solvable-system",
                format!("rank {rank}"),
            );
        }
        return outcome;
    };
    if !feasible {
        fail(&mut outcome, "wet-answers-unsolvable-system", String::new());
        return outcome;
    }
    if x.len() != case.free.len() || x.iter().any(|&b| b > 1) {
        fail(&mut outcome, "wet-malformed-solution", format!("{x:?}"));
        return outcome;
    }
    // The whole record with the free sites set must read back as the message.
    let mut bits = case.bits.clone();
    for (&i, &b) in case.free.iter().zip(&x) {
        bits[i] = b;
    }
    let changed_wet = (0..bits.len()).any(|i| !is_free[i] && bits[i] != case.bits[i]);
    let read = combine(&columns, bits.iter().copied().enumerate(), k);
    if read != message || changed_wet {
        fail(&mut outcome, "wet-solution-wrong", format!("{x:?}"));
        return outcome;
    }
    if coins.drawn != case.free.len() - rank {
        fail(
            &mut outcome,
            "wet-coin-count",
            format!(
                "drew {} coins for {} free variables",
                coins.drawn,
                case.free.len() - rank
            ),
        );
        return outcome;
    }
    if case.free.len() <= 12 && case.free.len() - rank <= 8 {
        outcome.bijection_checked = true;
        if let Err(what) = bijection(&positions, &free_columns, case.key, k, &target, rank) {
            fail(&mut outcome, "wet-not-uniform", what);
        }
    }
    outcome
}

/// Every coin assignment gives a different valid solution, so all `2^(f − rank)` solutions are
/// reached once each.
fn bijection(
    positions: &[u64],
    columns: &[Bits],
    key: u64,
    k: usize,
    target: &[u64],
    rank: usize,
) -> Result<(), String> {
    let free = positions.len() - rank;
    let mut seen = std::collections::BTreeSet::new();
    for assignment in 0_u32..(1 << free) {
        let mut next = 0;
        let mut coins = || {
            let bit = u64::from((assignment >> next) & 1);
            next += 1;
            bit
        };
        let Ok(Some(x)) = wetpaper::solve(positions, key, k, target, &mut coins) else {
            return Err(format!("assignment {assignment} refused"));
        };
        let sum = combine(columns, x.iter().copied().enumerate(), k);
        if sum != target {
            return Err(format!("assignment {assignment} gives a non-solution"));
        }
        seen.insert(x);
    }
    if seen.len() == 1 << free {
        Ok(())
    } else {
        Err(format!(
            "{} distinct solutions of {}",
            seen.len(),
            1 << free
        ))
    }
}
