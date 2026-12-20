//! AUD-018 boundary checks against the public research-crate API.

#[cfg(test)]
mod tests {
    use stego_next::stc::{binary_embed, Code, StcError};

    /// Height 1 and one-element segments, the two numbers of the calls as audited (the crate takes
    /// them as one `Code` since AUD-021-API006).
    fn code() -> Code {
        Code::new(1, 1).expect("a valid code")
    }

    #[test]
    fn negative_infinite_cost_is_an_input_error() {
        assert_eq!(
            binary_embed(&[0], &[f64::NEG_INFINITY], &[1], &[1], code()),
            Err(StcError::Input),
        );
    }

    #[test]
    fn a_feasible_finite_case_is_a_positive_control() {
        assert_eq!(binary_embed(&[0], &[0.0], &[1], &[1], code()), Ok(vec![1]));
    }
}
