//! AUD-021 checks against the public research-crate API at the reviewed snapshot.

#[cfg(test)]
mod tests {
    use stego_next::model::Costs;
    use stego_next::stc::{
        Code, solve_lambda, ternary_embed, ternary_embed_split, ternary_extract,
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
        let split = ternary_embed_split(&cover, &costs, &[], 7, Code::PRODUCT, 0)
            .expect("empty message embeds");
        let whole =
            ternary_embed(&cover, &costs, &[], 7, Code::PRODUCT).expect("empty message embeds");
        assert_eq!(split.lambda, zero_payload);
        assert_eq!(
            whole.lambda, zero_payload,
            "ternary_embed reports λ = {} for an empty message",
            whole.lambda
        );
    }

    /// Two ternary seeds give two pairs of layer matrices with nothing in common: seeds s and
    /// s ^ 3 must not swap the same two matrices between the layers (two_records.rs used 2 and 1).
    /// Each layer is read through the coder's reader: a stego vector whose second bits are `v`
    /// and whose least significant bits are 0 reads `H_second · v` in the second-bit layer, one
    /// whose least significant bits are `v` and second bits 0 reads `H_lsb · v` in the other.
    /// Shared matrices would read the same 64 bits from the same random `v`.
    #[test]
    fn distinct_ternary_seeds_share_no_layer_matrix() {
        let (n, k) = (4096, 64);
        let mut state = 0x5eed_u64;
        let v: Vec<i32> = (0..n)
            .map(|_| {
                state = state
                    .wrapping_mul(6_364_136_223_846_793_005)
                    .wrapping_add(1_442_695_040_888_963_407);
                ((state >> 33) & 1) as i32
            })
            .collect();
        // Value 2·v has second bit v and LSB 0; value v has LSB v and second bit 0.
        let in_second: Vec<i32> = v.iter().map(|&bit| 2 * bit).collect();
        let second = |seed| ternary_extract(&in_second, [k, 0], seed, Code::PRODUCT);
        let lsb = |seed| ternary_extract(&v, [0, k], seed, Code::PRODUCT);
        for (a, b) in [(2_u64, 1_u64), (0x10, 0x13), (7, 4)] {
            assert_ne!(
                second(a),
                lsb(b),
                "seed {a} second-bit layer is seed {b} LSB layer"
            );
            assert_ne!(
                lsb(a),
                second(b),
                "seed {a} LSB layer is seed {b} second-bit layer"
            );
        }
    }
}
