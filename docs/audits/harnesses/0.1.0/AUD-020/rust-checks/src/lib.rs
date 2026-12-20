//! AUD-020 boundary checks against the public research-crate API at the reviewed snapshot.

#[cfg(test)]
mod tests {
    use stego_next::model::{BLOCK, Costs, DctPlane};
    use stego_next::stc::{Code, binary_embed, ternary_embed, ternary_extract};
    use stego_next::uerd;

    /// Binary STC promises the minimum total cost; mixed-sign costs near `f64::MAX` must not make
    /// the cheapest path overflow and lose to a dearer one.
    #[test]
    fn binary_embed_keeps_the_cheapest_path_when_mixed_sign_costs_overflow() {
        let m = f64::MAX;
        let costs = [-0.9 * m, -m, m, 0.5 * m, -0.9 * m];
        let stego = Code::new(1, usize::MAX)
            .and_then(|code| binary_embed(&[1; 5], &costs, &[1, 1, 0, 0], &[1; 5], code));
        // Flipping 2, 3 and 4 costs 0.6 M; flipping 2 alone costs M.
        assert_eq!(stego, Ok(vec![1, 1, 0, 0, 0]));
    }

    /// Ternary STC must not report a cover infeasible when a feasible embedding exists: two
    /// zero-cost sites among costs of 1e10 carry three bits once the LSB layer takes them all.
    #[test]
    fn ternary_embed_finds_an_embedding_among_large_costs() {
        let n = 102;
        let (mut plus, mut minus) = (vec![1e10; n], vec![1e10; n]);
        for i in [84, 59] {
            plus[i] = 0.0;
            minus[i] = 0.0;
        }
        let message = [1_u8, 0, 1];
        let result = ternary_embed(
            &vec![0; n],
            &Costs { plus, minus },
            &message,
            12,
            Code::PRODUCT,
        );
        let read = result.and_then(|t| ternary_extract(&t.stego, t.layer_bits, 12, Code::PRODUCT));
        assert_eq!(read, Ok(message.to_vec()));
    }

    /// The payload solver must not depend on the scale of the costs: 64 elements of equal tiny cost
    /// carry 8 bits as easily as 64 elements of cost 1.
    #[test]
    fn ternary_embed_carries_a_payload_at_tiny_uniform_costs() {
        let message = [1_u8, 0, 1, 1, 0, 0, 1, 0];
        for cost in [1.0, 1e-308] {
            let costs = Costs {
                plus: vec![cost; 64],
                minus: vec![cost; 64],
            };
            let read = ternary_embed(&[0; 64], &costs, &message, 3, Code::PRODUCT)
                .and_then(|t| ternary_extract(&t.stego, t.layer_bits, 3, Code::PRODUCT));
            assert_eq!(read, Ok(message.to_vec()), "cost {cost:e}");
        }
    }

    /// A public cost function refuses positions outside the plane instead of panicking.
    #[test]
    fn uerd_distortions_do_not_panic_outside_the_plane() {
        let plane = DctPlane {
            blocks_wide: 2,
            blocks_high: 2,
            coefficients: vec![1; 4 * BLOCK],
            quant: [3; BLOCK],
        };
        let outcome = std::panic::catch_unwind(|| uerd::distortions(&plane, &[4 * BLOCK]));
        assert!(
            outcome.is_ok(),
            "uerd::distortions panicked on a position past the plane"
        );
    }
}
