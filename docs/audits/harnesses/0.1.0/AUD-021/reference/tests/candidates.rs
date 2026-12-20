//! AUD-021 candidate findings: each test states the documented behavior and fails on the
//! reviewed snapshot with the minimal counterexample the references found.

use aud021_reference::Class;
use aud021_reference::binary::{self, BinaryCase};
use aud021_reference::ternary::{self, TernaryCase};
use stego_next::model::Costs;
use stego_next::stc::{Code, binary_embed, ternary_embed_split, ternary_extract};

/// `binary_embed` promises the minimum total cost and allows negative costs; with an empty
/// message every vector is valid, so the minimum flips each negative-cost element.
#[test]
fn empty_message_takes_negative_costs() {
    assert_eq!(
        Code::new(1, 1).and_then(|code| binary_embed(&[0], &[-1.0], &[], &[1], code)),
        Ok(vec![1])
    );
}

/// Flipping element 1 alone costs −MAX and gives the message; the coder returns the cover (cost
/// 0). The path flipping elements 0 and 1 reaches −∞, and the wet element's +∞ turns it into a
/// NaN that replaces the −MAX path in the same state, so no overflow reaches the result and the
/// retry never runs. The reference agrees on the minimum.
#[test]
fn negative_overflow_before_a_wet_element_keeps_the_cheapest_path() {
    let case = BinaryCase {
        cover: vec![0, 0, 1],
        costs: vec![-f64::MAX, -f64::MAX, f64::INFINITY],
        message: vec![1],
        generators: vec![3, 2, 3],
        height: 2,
        segment: usize::MAX,
    };
    assert_eq!(
        Code::new(2, usize::MAX).and_then(|code| binary_embed(
            &case.cover,
            &case.costs,
            &case.message,
            &case.generators,
            code
        )),
        Ok(vec![0, 1, 1])
    );
    let outcome = binary::compare(&case);
    assert_eq!(outcome.class, Class::Agree, "{}", outcome.detail);
}

/// Control for the test above: with the third element changeable (cost 5 instead of +∞) the
/// cheapest embedding flips all three (cost 5 − 2·MAX) and the coder finds it, as the
/// documented retry after an overflow promises.
#[test]
fn negative_overflow_without_a_wet_element_is_retried() {
    assert_eq!(
        Code::new(2, usize::MAX).and_then(|code| binary_embed(
            &[0, 0, 1],
            &[-f64::MAX, -f64::MAX, 5.0],
            &[1],
            &[3, 2, 3],
            code
        )),
        Ok(vec![1, 1, 0])
    );
}

/// Split 1 of `[1, 1]` has an embedding: `[1, 2]` (element 0 takes its away change +1, element 1
/// its toward change +1). The coder refuses because layer one takes the cheaper element 0, which
/// leaves layer two no changeable element.
#[test]
fn a_split_with_an_embedding_is_not_refused_after_layer_one() {
    let costs = Costs {
        plus: vec![4.0, 6.0],
        minus: vec![2.0, f64::INFINITY],
    };
    assert_eq!(
        ternary_extract(&[1, 2], [1, 1], 0, Code::PRODUCT),
        Ok(vec![1, 1])
    );
    let case = TernaryCase {
        cover: vec![0, 1],
        plus: costs.plus.clone(),
        minus: costs.minus.clone(),
        message: vec![1, 1],
        seed: 0,
        segment: 128,
        height: 10,
        first: Some(1),
    };
    assert!(ternary::split_feasible(&case, 1));
    let result = ternary_embed_split(&[0, 1], &costs, &[1, 1], 0, Code::PRODUCT, 1);
    assert!(result.is_ok(), "{result:?}");
}

/// With no layer-one bits the second bit is free, so `+1` from 1 to 2 carries the bit 0; the
/// coder only offers layer two the away change (−1, forbidden here) and refuses.
#[test]
fn an_empty_first_layer_does_not_forbid_the_toward_change() {
    let costs = Costs {
        plus: vec![1.0],
        minus: vec![f64::INFINITY],
    };
    assert_eq!(ternary_extract(&[2], [0, 1], 0, Code::PRODUCT), Ok(vec![0]));
    let result = ternary_embed_split(&[1], &costs, &[0], 0, Code::PRODUCT, 0);
    assert!(result.is_ok(), "{result:?}");
}

/// With no layer-one bits, an odd value's `+1` flips its least significant bit as well as `−1`
/// does; the coder pays the away change (100) where the toward change (1) carries the same
/// message: `[1, 3, 5, 8, …]` reads `[0, 0, 0, 1]` as well as the coder's `[1, 3, 5, 6, …]`.
/// (Before AUD-021-API008's fix changed the layers' matrices it read `[0, 1, 1, 0]`, the message
/// of the reviewed test; the cover reads `[0, 1, 1, 1]`.)
#[test]
fn an_empty_first_layer_takes_the_cheaper_change() {
    let costs = Costs {
        plus: vec![1.0; 8],
        minus: vec![100.0; 8],
    };
    let cover = [1, 3, 5, 7, 9, 11, 13, 15];
    let message = [0, 0, 0, 1];
    let cheaper = [1, 3, 5, 8, 9, 11, 13, 15];
    assert_eq!(
        ternary_extract(&cheaper, [0, 4], 3, Code::PRODUCT),
        Ok(message.to_vec())
    );
    assert_ne!(
        ternary_extract(&cover, [0, 4], 3, Code::PRODUCT),
        Ok(message.to_vec())
    );
    let result = ternary_embed_split(&cover, &costs, &message, 3, Code::PRODUCT, 0);
    assert!(
        result.as_ref().is_ok_and(|t| t.distortion <= 1.0),
        "{result:?}"
    );
}
