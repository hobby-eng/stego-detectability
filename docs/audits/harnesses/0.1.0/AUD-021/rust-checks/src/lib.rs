//! AUD-021 checks against the public research-crate API at the reviewed snapshot.

#[cfg(test)]
mod tests {
    use stego_next::model::Costs;
    use stego_next::stc::{
        HEIGHT, SEGMENT_BITS, columns, solve_lambda, ternary_embed, ternary_embed_split,
    };

    /// An empty message changes nothing, so the λ it reports is that of a zero payload, as
    /// `ternary_embed_split` and `solve_lambda(costs, 0.0)` report it, not λ = 0 (maximal change).
    #[test]
    fn an_empty_message_reports_the_lambda_of_no_change() {
        let cover = vec![3_i32; 64];
        let costs = Costs {
            plus: vec![1.0; 64],
            minus: vec![1.0; 64],
        };
        let zero_payload = solve_lambda(&costs, 0.0).expect("zero payload has a λ");
        let split = ternary_embed_split(&cover, &costs, &[], 7, SEGMENT_BITS, 0)
            .expect("empty message embeds");
        let whole =
            ternary_embed(&cover, &costs, &[], 7, SEGMENT_BITS).expect("empty message embeds");
        assert_eq!(split.lambda, zero_payload);
        assert_eq!(
            whole.lambda, zero_payload,
            "ternary_embed reports λ = {} for an empty message",
            whole.lambda
        );
    }

    /// Two ternary seeds give two pairs of layer matrices with nothing in common: seeds s and
    /// s ^ 3 must not swap the same two matrices between the layers (two_records.rs uses 2 and 1).
    #[test]
    fn distinct_ternary_seeds_share_no_layer_matrix() {
        let n = 4096;
        for (a, b) in [(2_u64, 1_u64), (0x10, 0x13), (7, 4)] {
            let first = (columns(n, HEIGHT, a ^ 2), columns(n, HEIGHT, a ^ 1));
            let second = (columns(n, HEIGHT, b ^ 2), columns(n, HEIGHT, b ^ 1));
            assert_ne!(
                first.0, second.1,
                "seed {a} second-bit layer is seed {b} LSB layer"
            );
            assert_ne!(
                first.1, second.0,
                "seed {a} LSB layer is seed {b} second-bit layer"
            );
        }
    }
}
