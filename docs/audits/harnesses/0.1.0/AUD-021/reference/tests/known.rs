//! The references classified the reproductions of the AUD-020 findings in their area as known,
//! so that a known difference was neither missed nor reported again. After the fixes of
//! AUD-020-API005 and API006 the same reproductions agree with the references.

use stego_next::stc::Code;

use aud021_reference::Class;
use aud021_reference::binary::{self, BinaryCase};
use aud021_reference::ternary::{self, TernaryCase};

/// AUD-020-API005: mixed-sign costs near `f64::MAX`, now embedded at the minimum.
#[test]
fn api005_reproduction_now_agrees() {
    let m = f64::MAX;
    let case = BinaryCase {
        cover: vec![1; 5],
        costs: vec![-0.9 * m, -m, m, 0.5 * m, -0.9 * m],
        message: vec![1, 1, 0, 0],
        generators: vec![1; 5],
        height: 1,
        segment: usize::MAX,
    };
    let outcome = binary::compare(&case);
    assert_eq!(outcome.class, Class::Agree, "{}", outcome.detail);
}

/// AUD-020-API006: two free sites among costs of 1e10, seed 12, now embedded and read back.
#[test]
fn api006_reproduction_now_embeds() {
    let n = 102;
    let (mut plus, mut minus) = (vec![1e10; n], vec![1e10; n]);
    for i in [84, 59] {
        plus[i] = 0.0;
        minus[i] = 0.0;
    }
    let case = TernaryCase {
        cover: vec![0; n],
        plus,
        minus,
        message: vec![1, 0, 1],
        seed: 12,
        segment: 128,
        height: 10,
        first: None,
    };
    // 102 elements are beyond the exhaustive search; the refusal was the known symptom.
    let code = Code::new(case.height, case.segment);
    let result = code.and_then(|code| {
        stego_next::stc::ternary_embed(
            &case.cover,
            &stego_next::model::Costs {
                plus: case.plus.clone(),
                minus: case.minus.clone(),
            },
            &case.message,
            case.seed,
            code,
        )
    });
    let read = code.and_then(|code| {
        result
            .and_then(|t| stego_next::stc::ternary_extract(&t.stego, t.layer_bits, case.seed, code))
    });
    assert_eq!(read, Ok(case.message.clone()));
    // The same mechanism on a cover the reference can search: one free site, the rest 1e10.
    let small = TernaryCase {
        cover: vec![0; 6],
        plus: vec![0.0, 1e10, 1e10, 1e10, 1e10, 1e10],
        minus: vec![0.0, 1e10, 1e10, 1e10, 1e10, 1e10],
        message: vec![1],
        seed: 12,
        segment: 128,
        height: 10,
        first: Some(1),
    };
    let outcome = ternary::compare(&small);
    assert_eq!(outcome.class, Class::Agree, "{}", outcome.detail);
}
