//! Which coefficient changes the next JPEG profile allows.
//!
//! The rules are shared by every cost model so that comparisons use the same cover.

use crate::model::{BLOCK, CostError, DctPlane, Permitted};

/// Largest magnitude a baseline 8-bit JPEG AC coefficient may hold.
pub const AC_LIMIT: i16 = 1023;

/// Rule for coefficients that are zero or would become zero.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ZeroRule {
    /// Every AC coefficient may change by ±1, zeros included.
    Unrestricted,
    /// Zeros and unit magnitudes stay unchanged. At either AC limit only the inward direction is permitted.
    NoZeros,
    /// Zeros stay unchanged in modes with `u + v >= from`; everything else as `Unrestricted`.
    HighFrequencyZeros {
        /// Smallest `u + v` whose zeros are kept.
        from: u8,
    },
}

/// Permitted directions for each position: luminance AC only, DC unchanged, the format limits
/// respected, and zeros treated by `rule`.
pub fn permitted(
    plane: &DctPlane,
    positions: &[usize],
    rule: ZeroRule,
) -> Result<Vec<Permitted>, CostError> {
    plane.validate()?;
    positions
        .iter()
        .map(|&position| {
            let value = *plane
                .coefficients
                .get(position)
                .ok_or(CostError::Permission)?;
            Ok(one(position % BLOCK, value, rule))
        })
        .collect()
}

fn one(mode: usize, value: i16, rule: ZeroRule) -> Permitted {
    if mode == 0 || !(-AC_LIMIT..=AC_LIMIT).contains(&value) {
        return Permitted::None;
    }
    let frequency_sum = mode / 8 + mode % 8;
    let kept = match rule {
        ZeroRule::Unrestricted => false,
        ZeroRule::NoZeros => value.abs() <= 1,
        ZeroRule::HighFrequencyZeros { from } => value == 0 && frequency_sum >= usize::from(from),
    };
    if kept {
        return Permitted::None;
    }
    match (value < AC_LIMIT, value > -AC_LIMIT) {
        (true, true) => Permitted::Both,
        (true, false) => Permitted::Plus,
        (false, true) => Permitted::Minus,
        (false, false) => Permitted::None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dc_limits_and_zero_rules() {
        assert_eq!(one(0, 5, ZeroRule::Unrestricted), Permitted::None);
        assert_eq!(one(1, 0, ZeroRule::Unrestricted), Permitted::Both);
        assert_eq!(one(1, 0, ZeroRule::NoZeros), Permitted::None);
        assert_eq!(one(1, -1, ZeroRule::NoZeros), Permitted::None);
        assert_eq!(one(1, 2, ZeroRule::NoZeros), Permitted::Both);
        assert_eq!(one(1, AC_LIMIT, ZeroRule::NoZeros), Permitted::Minus);
        assert_eq!(one(1, -AC_LIMIT, ZeroRule::NoZeros), Permitted::Plus);
        assert_eq!(
            one(63, 0, ZeroRule::HighFrequencyZeros { from: 8 }),
            Permitted::None
        );
        assert_eq!(
            one(9, 0, ZeroRule::HighFrequencyZeros { from: 8 }),
            Permitted::Both
        );
        assert_eq!(one(5, AC_LIMIT, ZeroRule::Unrestricted), Permitted::Minus);
        assert_eq!(one(5, -AC_LIMIT, ZeroRule::Unrestricted), Permitted::Plus);
    }

    /// `permitted` on a two-block plane, by hand from the documented rule: the DC of either
    /// block never changes; zeros on the off-diagonal modes (1, 2), (2, 1) and (3, 0) of
    /// `u + v = 3` are kept from `from = 3` but not from 4, on (3, 3) of the second block from
    /// either; at ±AC_LIMIT only the inward change is permitted, and a value beyond it none.
    #[test]
    fn permitted_follows_the_documented_rule_on_a_plane() {
        use Permitted::{Both, Minus, None, Plus};
        let mut plane = DctPlane {
            blocks_wide: 2,
            blocks_high: 1,
            coefficients: vec![7; 2 * BLOCK],
            quant: [1; BLOCK],
        };
        let table: [(usize, i16, [Permitted; 4]); 17] = [
            (0, 5, [None, None, None, None]),
            (1, 0, [Both, None, Both, Both]),
            (9, 0, [Both, None, Both, Both]),
            (10, 0, [Both, None, None, Both]),
            (17, 0, [Both, None, None, Both]),
            (24, 0, [Both, None, None, Both]),
            (12, 1, [Both, None, Both, Both]),
            (33, -1, [Both, None, Both, Both]),
            (40, 2, [Both, Both, Both, Both]),
            (62, AC_LIMIT, [Minus, Minus, Minus, Minus]),
            (63, -AC_LIMIT, [Plus, Plus, Plus, Plus]),
            (61, AC_LIMIT + 1, [None, None, None, None]),
            (60, -AC_LIMIT - 1, [None, None, None, None]),
            (64, 0, [None, None, None, None]),
            (64 + 27, 0, [Both, None, None, None]),
            (64 + 16, 0, [Both, None, Both, Both]),
            (64 + 5, 3, [Both, Both, Both, Both]),
        ];
        for &(position, value, _) in &table {
            plane.coefficients[position] = value;
        }
        let positions: Vec<usize> = table.iter().map(|&(position, _, _)| position).collect();
        let rules = [
            ZeroRule::Unrestricted,
            ZeroRule::NoZeros,
            ZeroRule::HighFrequencyZeros { from: 3 },
            ZeroRule::HighFrequencyZeros { from: 4 },
        ];
        for (r, rule) in rules.into_iter().enumerate() {
            let expected: Vec<Permitted> = table.iter().map(|row| row.2[r]).collect();
            assert_eq!(
                permitted(&plane, &positions, rule),
                Ok(expected),
                "{rule:?}"
            );
        }
    }

    /// A position outside the plane and an invalid plane are refused.
    #[test]
    fn positions_outside_the_plane_are_refused() {
        let mut plane = DctPlane {
            blocks_wide: 1,
            blocks_high: 1,
            coefficients: vec![2; BLOCK],
            quant: [1; BLOCK],
        };
        let rule = ZeroRule::Unrestricted;
        assert_eq!(
            permitted(&plane, &[BLOCK], rule),
            Err(CostError::Permission)
        );
        assert_eq!(
            permitted(&plane, &[1, usize::MAX], rule),
            Err(CostError::Permission)
        );
        assert_eq!(permitted(&plane, &[], rule), Ok(vec![]));
        plane.quant[0] = 0;
        assert_eq!(permitted(&plane, &[1], rule), Err(CostError::Quantization));
        plane.coefficients.pop();
        assert_eq!(permitted(&plane, &[1], rule), Err(CostError::Shape));
    }
}
