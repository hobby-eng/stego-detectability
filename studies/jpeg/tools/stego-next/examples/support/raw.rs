use std::error::Error;

type Res<T> = Result<T, Box<dyn Error>>;

pub const WINDOW: usize = 512;

pub fn values<const WIDTH: usize, T>(
    bytes: &[u8],
    decode: impl Fn([u8; WIDTH]) -> T,
) -> Res<Vec<T>> {
    let (complete, extra) = bytes.as_chunks::<WIDTH>();
    if !extra.is_empty() {
        return Err("input ends with an incomplete value".into());
    }
    Ok(complete.iter().copied().map(decode).collect())
}

/// Reads the windows' corners (blocks) and checks that each lies inside the photo: pixel offsets.
pub fn window_corners(text: &str, h: usize, w: usize) -> Res<Vec<(usize, usize)>> {
    let mut places = Vec::new();
    if h < WINDOW || w < WINDOW {
        return Err("image smaller than a window".into());
    }
    for line in text.lines().filter(|line| !line.trim().is_empty()) {
        let mut it = line.split_whitespace();
        let (r, c): (usize, usize) = (
            it.next().ok_or("corner")?.parse()?,
            it.next().ok_or("corner")?.parse()?,
        );
        if it.next().is_some() || r > (h - WINDOW) / 8 || c > (w - WINDOW) / 8 {
            return Err(format!("window at ({r}, {c}) outside the photo").into());
        }
        places.push((r * 8, c * 8));
    }
    Ok(places)
}
