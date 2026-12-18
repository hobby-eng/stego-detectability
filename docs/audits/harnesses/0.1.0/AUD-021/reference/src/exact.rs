//! Exact sums of finite `f64` values.
//!
//! Every finite double is an integer multiple of 2^-1074 below 2^1024 in magnitude, so a
//! two's-complement fixed-point integer counting units of 2^-1074 holds any sum of up to 2^16
//! of them without rounding. Slow and simple on purpose: it only decides which of two sums is
//! smaller, which rounded floating-point sums cannot.

use std::cmp::Ordering;

/// Limbs of 64 bits: 2,176 bits hold 2^16 terms below 2^2098 units each, with the sign.
const LIMBS: usize = 34;

/// An exact sum of finite doubles, in units of 2^-1074.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Exact([u64; LIMBS]);

impl Default for Exact {
    fn default() -> Self {
        Self::ZERO
    }
}

/// Sign, integer mantissa and binary offset (in units of 2^-1074) of a finite double.
fn parts(value: f64) -> (bool, u64, u32) {
    let bits = value.to_bits();
    let negative = bits >> 63 == 1;
    let field = ((bits >> 52) & 0x7ff) as u32;
    let fraction = bits & ((1_u64 << 52) - 1);
    if field == 0 {
        // Subnormal (or zero): fraction × 2^-1074.
        (negative, fraction, 0)
    } else {
        // Normal: (2^52 + fraction) × 2^(field − 1075) = mantissa × 2^(field − 1) units.
        (negative, fraction | (1_u64 << 52), field - 1)
    }
}

impl Exact {
    /// The empty sum.
    pub const ZERO: Self = Self([0; LIMBS]);

    /// Adds a finite value exactly. Returns false (and leaves the sum unchanged) for a
    /// non-finite value.
    pub fn add(&mut self, value: f64) -> bool {
        if !value.is_finite() {
            return false;
        }
        let (negative, mantissa, offset) = parts(value);
        let limb = (offset / 64) as usize;
        let wide = u128::from(mantissa) << (offset % 64);
        let words = [wide as u64, (wide >> 64) as u64];
        let mut carry = 0_u64;
        for index in limb..LIMBS {
            let term = match index - limb {
                0 => words[0],
                1 => words[1],
                _ => 0,
            };
            if negative {
                let (first, borrow_a) = self.0[index].overflowing_sub(term);
                let (second, borrow_b) = first.overflowing_sub(carry);
                self.0[index] = second;
                carry = u64::from(borrow_a) + u64::from(borrow_b);
            } else {
                let (first, carry_a) = self.0[index].overflowing_add(term);
                let (second, carry_b) = first.overflowing_add(carry);
                self.0[index] = second;
                carry = u64::from(carry_a) + u64::from(carry_b);
            }
            if index > limb && carry == 0 {
                break;
            }
        }
        true
    }

    /// The exact sum of finite values; None if one is not finite.
    pub fn sum(values: impl IntoIterator<Item = f64>) -> Option<Self> {
        let mut total = Self::ZERO;
        for value in values {
            if !total.add(value) {
                return None;
            }
        }
        Some(total)
    }

    /// True when the sum is below zero.
    #[must_use]
    pub fn is_negative(&self) -> bool {
        self.0[LIMBS - 1] >> 63 == 1
    }

    /// The exact difference `self − other`.
    #[must_use]
    pub fn minus(&self, other: &Self) -> Self {
        let mut out = [0_u64; LIMBS];
        let mut borrow = 0_u64;
        for (index, slot) in out.iter_mut().enumerate() {
            let (first, borrow_a) = self.0[index].overflowing_sub(other.0[index]);
            let (second, borrow_b) = first.overflowing_sub(borrow);
            *slot = second;
            borrow = u64::from(borrow_a) + u64::from(borrow_b);
        }
        Self(out)
    }

    /// An approximation for reports: the nearest double of the top 128 bits (saturating to
    /// ±infinity above the double range).
    #[must_use]
    pub fn approximate(&self) -> f64 {
        let Some((negative, top, leading)) = self.leading() else {
            return 0.0;
        };
        // Units of 2^-1074; the top limb weighs 2^(64·top).
        let value = power_of_two(64 * top as i32 - 1074) * leading;
        if negative { -value } else { value }
    }

    /// `self / other` as a double, accurate to about 2^-50 relative even when both exceed the
    /// double range; NaN when `other` is zero.
    #[must_use]
    pub fn ratio(&self, other: &Self) -> f64 {
        let (Some((sign_a, top_a, lead_a)), Some((sign_b, top_b, lead_b))) =
            (self.leading(), other.leading())
        else {
            return if other.leading().is_none() {
                f64::NAN
            } else {
                0.0
            };
        };
        let value = lead_a / lead_b * power_of_two(64 * (top_a as i32 - top_b as i32));
        if sign_a == sign_b { value } else { -value }
    }

    /// Sign, index of the top non-zero limb of the magnitude, and the top two limbs as a double
    /// (top limb's units); None for zero.
    fn leading(&self) -> Option<(bool, usize, f64)> {
        let negative = self.is_negative();
        let magnitude = if negative {
            Self::ZERO.minus(self)
        } else {
            *self
        };
        let top = (0..LIMBS).rev().find(|&index| magnitude.0[index] != 0)?;
        let high = magnitude.0[top] as f64;
        let low = if top > 0 {
            magnitude.0[top - 1] as f64
        } else {
            0.0
        };
        Some((negative, top, high + low * power_of_two(-64)))
    }
}

impl PartialOrd for Exact {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

impl Ord for Exact {
    fn cmp(&self, other: &Self) -> Ordering {
        // Signed comparison: the top limb as i64, then the others as unsigned words.
        let top = (self.0[LIMBS - 1] as i64).cmp(&(other.0[LIMBS - 1] as i64));
        if top != Ordering::Equal {
            return top;
        }
        (0..LIMBS - 1)
            .rev()
            .map(|index| self.0[index].cmp(&other.0[index]))
            .find(|order| *order != Ordering::Equal)
            .unwrap_or(Ordering::Equal)
    }
}

/// 2^exponent as a double, by repeated doubling or halving (slow, exact while in range).
fn power_of_two(exponent: i32) -> f64 {
    let mut value = 1.0_f64;
    if exponent >= 0 {
        for _ in 0..exponent.min(1100) {
            value *= 2.0;
        }
    } else {
        for _ in 0..(-exponent).min(1100) {
            value *= 0.5;
        }
    }
    value
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn orders_sums_that_rounding_cannot() {
        // 1 + 2^-60 > 1 exactly, though both round to 1.0.
        let a = Exact::sum([1.0, 2_f64.powi(-60)]).unwrap();
        let b = Exact::sum([1.0]).unwrap();
        assert!(a > b);
        // MAX + MAX − MAX = MAX exactly, where floating point overflows.
        let c = Exact::sum([f64::MAX, f64::MAX, -f64::MAX]).unwrap();
        assert_eq!(c, Exact::sum([f64::MAX]).unwrap());
        // Subnormals: 5e-324 + 5e-324 = 1e-323.
        let d = Exact::sum([5e-324, 5e-324]).unwrap();
        assert_eq!(d, Exact::sum([1e-323]).unwrap());
        assert!(Exact::sum([-1.0, 0.5]).unwrap().is_negative());
        assert_eq!(Exact::sum([3.0, -3.0]).unwrap(), Exact::ZERO);
        assert_eq!(Exact::sum([f64::INFINITY]), None);
    }

    #[test]
    fn approximation_is_close() {
        for value in [1.0, -2.5, 1e300, -1e-300, 5e-324, f64::MAX] {
            let exact = Exact::sum([value]).unwrap();
            let back = exact.approximate();
            assert!(
                (back - value).abs() <= value.abs() * 1e-15,
                "{value} {back}"
            );
        }
        let twice = Exact::sum([f64::MAX, f64::MAX]).unwrap();
        assert_eq!(twice.approximate(), f64::INFINITY);
        // Ratios of sums beyond the double range stay accurate.
        let four = Exact::sum([f64::MAX; 4]).unwrap();
        assert!((twice.ratio(&four) - 0.5).abs() < 1e-15);
        let small = Exact::sum([0.4 * f64::MAX]).unwrap();
        assert!((small.ratio(&four) - 0.1).abs() < 1e-15);
        assert!((Exact::sum([-1.0]).unwrap().ratio(&four)).abs() < 1e-300);
        assert!(Exact::ZERO.ratio(&Exact::ZERO).is_nan());
    }

    #[test]
    fn random_sums_agree_with_integer_arithmetic() {
        // Integers below 2^40 sum exactly in i128; compare signs and orders.
        let mut state = 0x1234_5678_u64;
        for _ in 0..10_000 {
            let mut values = Vec::new();
            let mut total = 0_i128;
            for _ in 0..8 {
                state = state
                    .wrapping_mul(6_364_136_223_846_793_005)
                    .wrapping_add(1_442_695_040_888_963_407);
                let value = ((state >> 24) as i64 % (1 << 40)) - (1 << 39);
                values.push(value as f64);
                total += i128::from(value);
            }
            let exact = Exact::sum(values).unwrap();
            assert_eq!(exact.is_negative(), total < 0);
            assert_eq!(exact == Exact::ZERO, total == 0);
        }
    }
}
