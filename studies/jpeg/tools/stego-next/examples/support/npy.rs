use std::error::Error;

pub fn npy_i16(bytes: &[u8], shape: &[usize]) -> Result<Vec<i16>, Box<dyn Error>> {
    if bytes.get(..6) != Some(b"\x93NUMPY".as_slice()) {
        return Err("not an npy file".into());
    }
    let short = "truncated npy header";
    let (header_len, start): (usize, usize) = match bytes.get(6) {
        Some(1) => {
            let b = bytes.get(8..10).ok_or(short)?;
            (usize::from(u16::from_le_bytes([b[0], b[1]])), 10)
        }
        Some(2 | 3) => {
            let b = bytes.get(8..12).ok_or(short)?;
            (u32::from_le_bytes([b[0], b[1], b[2], b[3]]) as usize, 12)
        }
        _ => return Err("unsupported NPY version".into()),
    };
    let header_end = start.checked_add(header_len).ok_or(short)?;
    let header = String::from_utf8_lossy(bytes.get(start..header_end).ok_or(short)?);
    let field = |name| {
        header
            .split_once(name)
            .and_then(|(_, rest)| rest.trim_start().strip_prefix(':'))
            .and_then(|value| value.split_once(',').map(|(value, _)| value.trim()))
    };
    if field("'descr'") != Some("'<i2'") || field("'fortran_order'") != Some("False") {
        return Err("expected C-order little-endian int16".into());
    }
    let dimensions = header
        .split_once("'shape'")
        .and_then(|(_, text)| text.split_once('('))
        .and_then(|(_, text)| text.split_once(')'))
        .map(|(text, _)| text)
        .ok_or("missing NPY shape")?
        .split(',')
        .map(str::trim)
        .filter(|value| !value.is_empty())
        .map(str::parse::<usize>)
        .collect::<Result<Vec<_>, _>>()?;
    if dimensions != shape {
        return Err(format!("expected shape {shape:?}").into());
    }
    let count = shape
        .iter()
        .try_fold(1_usize, |n, &axis| n.checked_mul(axis))
        .ok_or("NPY shape overflows")?;
    let expected_bytes = count.checked_mul(2).ok_or("NPY size overflows")?;
    let data = bytes.get(header_end..).ok_or(short)?;
    if data.len() != expected_bytes {
        return Err(format!("expected {count} values").into());
    }
    Ok(data
        .as_chunks::<2>()
        .0
        .iter()
        .map(|pair| i16::from_le_bytes([pair[0], pair[1]]))
        .collect())
}
