//! Differential fuzz target for CHECK-FUN-008: `stc::binary_embed`, `stc::ternary_embed_with`,
//! `stc::ternary_embed_split_with` and `wetpaper::solve` against the AUD-021 independent
//! references (`../reference`). The input bytes choose the instance. A difference that no
//! finding records stops the run; the differences of AUD-020-API005 to API007 and of the AUD-021
//! candidates are tolerated, so that one known difference does not end the search.
#![no_main]

use aud021_reference::cases::{self, Bytes, Source};
use aud021_reference::{Class, binary, ternary, wet};
use libfuzzer_sys::fuzz_target;

/// Differences reported by AUD-021 (candidates), tolerated like the AUD-020 findings.
const REPORTED: [&str; 5] = [
    "binary-empty-message-ignores-negative-costs",
    "binary-negative-overflow-meets-wet-element",
    "ternary-refuses-with-empty-first-layer",
    "ternary-split-refuses-after-layer-one",
    "ternary-auto-refuses-after-layer-one",
];

/// Stops the run on a difference no finding records.
fn judge(class: Class, detail: &str) {
    if let Class::Mismatch(kind) = class {
        assert!(REPORTED.contains(&kind), "{kind}: {detail}");
    }
}

fuzz_target!(|data: &[u8]| {
    let mut source = Bytes::new(data);
    match source.below(4) {
        0 | 1 => {
            let case = cases::binary(&mut source, 14);
            let outcome = binary::compare(&case);
            judge(outcome.class, &outcome.detail);
        }
        2 => {
            let case = cases::ternary(&mut source, 10);
            let outcome = ternary::compare(&case);
            judge(outcome.class, &outcome.detail);
        }
        _ => {
            let case = cases::wet(&mut source);
            let outcome = wet::compare(&case);
            judge(outcome.class, &outcome.detail);
        }
    }
});
