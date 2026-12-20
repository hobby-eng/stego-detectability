//! The raw DCT fixtures of the J-MiPOD and J-CRFW probes: block width and height (u64, little
//! endian), 64 quantization steps (u16), then the block-major quantized coefficients (i16), and
//! nothing after them. A fixture is test input written from public photos; it is still read as
//! untrusted bytes, and the fuzz target `input_parsers` reads it too.

use std::{error::Error, io::Read};

type Res<T> = Result<T, Box<dyn Error>>;

/// The research bound: 200 million coefficients, a photo of about 200 megapixels.
pub const MAX_COEFFICIENTS: usize = 200_000_000;

/// A fixture as read, before it becomes a `DctPlane`.
pub struct Fixture {
    pub blocks_wide: usize,
    pub blocks_high: usize,
    pub quant: [u16; 64],
    pub coefficients: Vec<i16>,
}

fn word<const N: usize>(reader: &mut impl Read) -> Res<[u8; N]> {
    let mut bytes = [0; N];
    reader.read_exact(&mut bytes)?;
    Ok(bytes)
}

/// Reads a fixture. The header's shape must hold between 1 and [`MAX_COEFFICIENTS`]
/// coefficients; memory grows with the coefficients actually read, never with the header alone.
pub fn read_fixture(reader: &mut impl Read) -> Res<Fixture> {
    let blocks_wide = usize::try_from(u64::from_le_bytes(word(reader)?))?;
    let blocks_high = usize::try_from(u64::from_le_bytes(word(reader)?))?;
    let count = blocks_wide
        .checked_mul(blocks_high)
        .and_then(|n| n.checked_mul(64))
        .filter(|&n| (1..=MAX_COEFFICIENTS).contains(&n))
        .ok_or("the fixture's shape is empty or exceeds the 200-megapixel research bound")?;
    let mut quant = [0; 64];
    for q in &mut quant {
        *q = u16::from_le_bytes(word(reader)?);
    }
    let mut coefficients = Vec::new();
    let mut chunk = [0; 16_384];
    while coefficients.len() < count {
        let take = (count - coefficients.len()).min(chunk.len() / 2);
        reader.read_exact(&mut chunk[..take * 2])?;
        coefficients.try_reserve(take)?;
        coefficients.extend(
            chunk[..take * 2]
                .as_chunks::<2>()
                .0
                .iter()
                .map(|pair| i16::from_le_bytes(*pair)),
        );
    }
    if reader.read(&mut [0])? != 0 {
        return Err("the fixture has trailing bytes".into());
    }
    Ok(Fixture {
        blocks_wide,
        blocks_high,
        quant,
        coefficients,
    })
}

/// The `i`-th of `count` positions spread evenly over `len`: `i · len / count`, computed in
/// 128 bits so that it is the same on every pointer width.
pub fn spread(i: usize, len: usize, count: usize) -> Res<usize> {
    if count == 0 || i >= count {
        return Err("position outside the selection".into());
    }
    Ok(usize::try_from(i as u128 * len as u128 / count as u128)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture(wide: u64, high: u64, coefficients: usize, extra: usize) -> Vec<u8> {
        let mut bytes = [wide.to_le_bytes(), high.to_le_bytes()].concat();
        bytes.extend([1, 0].repeat(64 + coefficients));
        bytes.extend(vec![0; extra]);
        bytes
    }

    #[test]
    fn shapes_outside_the_bound_and_short_or_long_inputs_are_errors() -> Res<()> {
        let plane = read_fixture(&mut fixture(1, 2, 128, 0).as_slice())?;
        assert_eq!((plane.blocks_wide, plane.blocks_high), (1, 2));
        assert_eq!(plane.coefficients, vec![1; 128]);
        for (wide, high, coefficients, extra) in [
            (1, 0x03ff_ffff_ffff_ffff, 0, 0), // the header that panicked in a capacity overflow
            (0, 5, 0, 0),
            (u64::MAX, u64::MAX, 0, 0),
            (3_125_001, 1, 0, 0), // one block more than 200,000,000 coefficients
            (1, 2, 127, 0),
            (1, 2, 128, 1),
        ] {
            assert!(
                read_fixture(&mut fixture(wide, high, coefficients, extra).as_slice()).is_err()
            );
        }
        Ok(())
    }

    #[test]
    fn spread_positions_do_not_overflow() -> Res<()> {
        // 1041 × 1 blocks: i · len exceeds u32::MAX, which wrapped on 32-bit targets. The
        // expected values are computed in 128 bits too, so that the test runs on such a target.
        let len = 1041 * 64;
        assert_eq!(spread(len - 1, len, len)?, len - 1);
        let expected = 65_000_u128 * len as u128 / 66_000;
        assert_eq!(spread(65_000, len, 66_000)? as u128, expected);
        assert_eq!(expected, 65_614);
        assert_eq!(
            spread(usize::MAX - 1, usize::MAX, usize::MAX)?,
            usize::MAX - 1
        );
        assert!(spread(3, 10, 3).is_err());
        assert!(spread(0, 10, 0).is_err());
        Ok(())
    }
}
