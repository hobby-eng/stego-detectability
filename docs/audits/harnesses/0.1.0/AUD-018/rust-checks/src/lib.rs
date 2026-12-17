//! AUD-018 boundary checks against the public research-crate API.

#[cfg(test)]
mod tests {
    use stego_next::stc::{binary_embed, StcError};

    #[test]
    fn negative_infinite_cost_is_an_input_error() {
        assert_eq!(
            binary_embed(&[0], &[f64::NEG_INFINITY], &[1], &[1], 1, 1),
            Err(StcError::Input),
        );
    }

    #[test]
    fn a_feasible_finite_case_is_a_positive_control() {
        assert_eq!(binary_embed(&[0], &[0.0], &[1], &[1], 1, 1), Ok(vec![1]));
    }
}
