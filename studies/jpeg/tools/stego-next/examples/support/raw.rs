//! Raw little-endian value files, read whole.

use std::error::Error;

type Res<T> = Result<T, Box<dyn Error>>;

/// The values of `bytes`, `WIDTH` bytes each, decoded by `decode`. Bytes that do not make a
/// whole last value are an error; the output is reserved fallibly.
pub fn values<const WIDTH: usize, T>(
    bytes: &[u8],
    decode: impl Fn([u8; WIDTH]) -> T,
) -> Res<Vec<T>> {
    let (complete, extra) = bytes.as_chunks::<WIDTH>();
    if !extra.is_empty() {
        return Err(format!(
            "{} bytes do not make whole {WIDTH}-byte values",
            bytes.len()
        )
        .into());
    }
    let mut out = Vec::new();
    out.try_reserve_exact(complete.len())?;
    out.extend(complete.iter().copied().map(decode));
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn whole_values_decode_and_a_partial_one_is_refused() {
        assert_eq!(
            values(&[1, 0, 0xfe, 0xff], i16::from_le_bytes).unwrap(),
            [1, -2]
        );
        assert_eq!(
            values(&[1, 0, 2], i16::from_le_bytes)
                .unwrap_err()
                .to_string(),
            "3 bytes do not make whole 2-byte values"
        );
        assert!(values(&[], f64::from_le_bytes).unwrap().is_empty());
    }
}
