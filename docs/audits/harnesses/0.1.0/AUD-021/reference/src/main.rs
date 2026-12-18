//! Bulk comparison of `stego-next` with the independent references on random instances.
//!
//! `aud021-reference [seed] [binary] [ternary] [wet] [seconds per family] [medium ternary]`
//! runs the families on pseudo-random instances; `aud021-reference --corpus <folder>` replays
//! the differential fuzz target's corpus and tallies the outcomes it reaches.
//! prints what each family found and exits 1 when a difference no finding records shows up.

use aud021_reference::cases::{self, Random};
use aud021_reference::{Class, binary, ternary, wet};
use std::collections::BTreeMap;
use std::process::ExitCode;
use std::time::{Duration, Instant};

/// Counts per class with the smallest example of each difference.
#[derive(Default)]
struct Tally {
    cases: u64,
    classes: BTreeMap<String, u64>,
    examples: BTreeMap<String, (usize, String)>,
    notes: BTreeMap<&'static str, u64>,
}

impl Tally {
    fn record(&mut self, class: Class, size: usize, detail: &str) {
        self.cases += 1;
        let name = match class {
            Class::Agree => "agree".to_owned(),
            Class::Known(id) => format!("known {id}"),
            Class::Mismatch(kind) => format!("MISMATCH {kind}"),
        };
        *self.classes.entry(name.clone()).or_default() += 1;
        if class != Class::Agree {
            let entry = self
                .examples
                .entry(name)
                .or_insert_with(|| (usize::MAX, String::new()));
            if size < entry.0 {
                *entry = (size, detail.to_owned());
            }
        }
    }

    fn note(&mut self, name: &'static str) {
        *self.notes.entry(name).or_default() += 1;
    }

    fn mismatches(&self) -> u64 {
        self.classes
            .iter()
            .filter(|(name, _)| name.starts_with("MISMATCH"))
            .map(|(_, count)| count)
            .sum()
    }

    fn print(&self, family: &str, elapsed: Duration) {
        println!(
            "== {family}: {} cases in {:.1} s",
            self.cases,
            elapsed.as_secs_f64()
        );
        for (name, count) in &self.classes {
            println!("  {name}: {count}");
        }
        for (name, count) in &self.notes {
            println!("  note {name}: {count}");
        }
        for (name, (size, detail)) in &self.examples {
            println!("  smallest {name} (n = {size}): {detail}");
        }
    }
}

/// Parses the positional argument `at`, or the default.
fn argument(at: usize, default: u64) -> u64 {
    std::env::args()
        .nth(at)
        .and_then(|text| text.parse().ok())
        .unwrap_or(default)
}

fn run_binary(seed: u64, count: u64, budget: Duration) -> (Tally, f64, f64) {
    let mut source = Random(seed);
    let mut tally = Tally::default();
    let (mut worst_gap, mut worst_overflow_gap) = (0.0_f64, 0.0_f64);
    let start = Instant::now();
    while tally.cases < count && start.elapsed() < budget {
        let case = cases::binary(&mut source, 16);
        let outcome = binary::compare(&case);
        tally.note(if outcome.feasible {
            "feasible"
        } else {
            "infeasible"
        });
        tally.note(match outcome.domain {
            binary::Domain::None => "domain none",
            binary::Domain::Given => "domain given",
            binary::Domain::Rescaled => "domain rescaled",
            binary::Domain::RefusedByDesign => "domain refused by design",
        });
        if outcome.embedded {
            tally.note("embedded");
        }
        if outcome.overflow_regime {
            tally.note("overflow regime");
        }
        if case.message.is_empty() {
            tally.note("empty message");
        }
        if let Some(relative) = outcome.relative_gap.filter(|gap| *gap > 0.0) {
            if outcome.overflow_regime {
                tally.note("exact gap > 0 (overflow regime)");
                worst_overflow_gap = worst_overflow_gap.max(relative);
            } else {
                tally.note("exact gap > 0 (rounding)");
                worst_gap = worst_gap.max(relative);
            }
            if relative > 1e-12 {
                tally.note("exact gap above 1e-12 of Σ|cost|");
            }
        }
        tally.record(outcome.class, case.cover.len(), &outcome.detail);
    }
    (tally, worst_gap, worst_overflow_gap)
}

fn run_ternary(seed: u64, count: u64, budget: Duration) -> (Tally, Vec<f64>, f64) {
    let mut source = Random(seed);
    let mut tally = Tally::default();
    let mut gaps = Vec::new();
    let mut worst_lambda = 0.0_f64;
    let start = Instant::now();
    while tally.cases < count && start.elapsed() < budget {
        let case = cases::ternary(&mut source, 12);
        let outcome = ternary::compare(&case);
        tally.note(if case.first.is_some() {
            "split API"
        } else {
            "automatic split"
        });
        if outcome.embedded {
            tally.note("embedded");
        }
        if outcome.refused {
            tally.note("refused Infeasible");
        }
        if let Some(gap) = outcome.joint_gap {
            gaps.push(gap);
        }
        if let Some(error) = outcome.lambda_error {
            worst_lambda = worst_lambda.max(error);
        }
        tally.record(outcome.class, case.cover.len(), &outcome.detail);
    }
    (tally, gaps, worst_lambda)
}

/// Refusals of the split API at medium sizes, with the split the automatic coder tries first:
/// counts only (no exhaustive reference at these sizes).
fn run_ternary_medium(seed: u64, count: u64, budget: Duration) -> Tally {
    let mut source = Random(seed);
    let mut tally = Tally::default();
    let start = Instant::now();
    while tally.cases < count && start.elapsed() < budget {
        let mut case = cases::ternary_medium(&mut source);
        let costs = stego_next::model::Costs {
            plus: case.plus.clone(),
            minus: case.minus.clone(),
        };
        let Ok(lambda) = stego_next::stc::solve_lambda(&costs, case.message.len() as f64) else {
            tally.note("payload above capacity");
            continue;
        };
        case.first = Some(ternary::tried_splits(&case, lambda)[0]);
        let outcome = ternary::compare(&case);
        if outcome.embedded {
            tally.note("embedded");
        }
        if outcome.refused {
            tally.note("refused Infeasible");
            println!("  medium refusal: {}", outcome.detail);
        }
        // Refusals cannot be checked exhaustively here; only wrong embeddings are differences.
        let class = match outcome.class {
            Class::Mismatch(kind) if !kind.contains("refus") => outcome.class,
            _ => Class::Agree,
        };
        tally.record(class, case.cover.len(), &outcome.detail);
    }
    tally
}

fn run_wet(seed: u64, count: u64, budget: Duration) -> Tally {
    let mut source = Random(seed);
    let mut tally = Tally::default();
    let start = Instant::now();
    while tally.cases < count && start.elapsed() < budget {
        let case = cases::wet(&mut source);
        let outcome = wet::compare(&case);
        tally.note(if outcome.feasible {
            "solvable"
        } else {
            "unsolvable"
        });
        if outcome.bijection_checked {
            tally.note("bijection checked");
        }
        tally.record(outcome.class, case.free.len(), &outcome.detail);
    }
    tally
}

/// Replays a fuzz corpus as the fuzz target decodes it (`differential.rs`: selector 0 or 1
/// binary of up to 14 elements, 2 ternary of up to 10, 3 wet paper) and tallies the outcomes it
/// reaches.
fn replay(folder: &str) -> ExitCode {
    let Ok(entries) = std::fs::read_dir(folder) else {
        eprintln!("cannot read {folder}");
        return ExitCode::FAILURE;
    };
    let (mut binary, mut ternary, mut wet) = (Tally::default(), Tally::default(), Tally::default());
    for entry in entries.flatten() {
        let Ok(data) = std::fs::read(entry.path()) else {
            continue;
        };
        let mut source = cases::Bytes::new(&data);
        match cases::Source::below(&mut source, 4) {
            0 | 1 => {
                let case = cases::binary(&mut source, 14);
                let outcome = binary::compare(&case);
                binary.note(if outcome.feasible {
                    "feasible"
                } else {
                    "infeasible"
                });
                binary.note(match outcome.domain {
                    binary::Domain::None => "domain none",
                    binary::Domain::Given => "domain given",
                    binary::Domain::Rescaled => "domain rescaled",
                    binary::Domain::RefusedByDesign => "domain refused by design",
                });
                if outcome.overflow_regime {
                    binary.note("overflow regime");
                }
                binary.record(outcome.class, case.cover.len(), &outcome.detail);
            }
            2 => {
                let case = cases::ternary(&mut source, 10);
                let outcome = ternary::compare(&case);
                ternary.note(if case.first.is_some() {
                    "split API"
                } else {
                    "automatic split"
                });
                if outcome.embedded {
                    ternary.note("embedded");
                }
                if outcome.refused {
                    ternary.note("refused Infeasible");
                }
                ternary.record(outcome.class, case.cover.len(), &outcome.detail);
            }
            _ => {
                let case = cases::wet(&mut source);
                let outcome = wet::compare(&case);
                wet.note(if outcome.feasible {
                    "solvable"
                } else {
                    "unsolvable"
                });
                if outcome.bijection_checked {
                    wet.note("bijection checked");
                }
                wet.record(outcome.class, case.free.len(), &outcome.detail);
            }
        }
    }
    let elapsed = Duration::ZERO;
    binary.print("corpus binary", elapsed);
    ternary.print("corpus ternary", elapsed);
    wet.print("corpus wet paper", elapsed);
    ExitCode::SUCCESS
}

fn main() -> ExitCode {
    if let Some(folder) = std::env::args()
        .nth(1)
        .filter(|a| a == "--corpus")
        .and_then(|_| std::env::args().nth(2))
    {
        return replay(&folder);
    }
    let seed = argument(1, 0xA0D_0021);
    let budget = Duration::from_secs(argument(5, 180));
    let start = Instant::now();
    let (binary, worst_gap, worst_overflow_gap) = run_binary(seed, argument(2, 100_000), budget);
    binary.print("binary_embed", start.elapsed());
    println!("  largest gap / Σ|cost| outside the overflow regime: {worst_gap:e}");
    println!("  largest gap / Σ|cost| in the overflow regime: {worst_overflow_gap:e}");
    let start = Instant::now();
    let (ternary, mut gaps, worst_lambda) = run_ternary(seed ^ 1, argument(3, 30_000), budget);
    ternary.print("ternary_embed[_split]_with", start.elapsed());
    gaps.sort_by(f64::total_cmp);
    let finite: Vec<f64> = gaps.iter().copied().filter(|g| g.is_finite()).collect();
    if !finite.is_empty() {
        let at = |q: f64| finite[((finite.len() - 1) as f64 * q) as usize];
        println!(
            "  joint-minimum gap (distortion / joint minimum − 1) over {} embeddings with n ≤ 8: \
             above 1e-12 in {}, median {:.4}, 90th {:.4}, 99th {:.4}, max {:.4}; joint minimum 0 \
             but distortion > 0 in {}",
            gaps.len(),
            finite.iter().filter(|g| **g > 1e-12).count(),
            at(0.5),
            at(0.9),
            at(0.99),
            at(1.0),
            gaps.len() - finite.len()
        );
    }
    println!("  largest |payload(λ) − m|: {worst_lambda:e} bits");
    let start = Instant::now();
    let medium = run_ternary_medium(seed ^ 3, argument(6, 2_000), budget);
    medium.print("ternary_embed_split_with, n = 64 to 1,024", start.elapsed());
    let start = Instant::now();
    let wet = run_wet(seed ^ 2, argument(4, 30_000), budget);
    wet.print("wetpaper::solve", start.elapsed());
    if binary.mismatches() + ternary.mismatches() + medium.mismatches() + wet.mismatches() > 0 {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}
