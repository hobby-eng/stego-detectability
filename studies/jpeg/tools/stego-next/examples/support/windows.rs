//! The windows of `sca_dctr`: squares of [`WINDOW`] pixels whose top-left corners, in blocks,
//! are listed one per line.

use std::error::Error;

type Res<T> = Result<T, Box<dyn Error>>;

/// Pixels on each side of a window.
pub const WINDOW: usize = 512;

/// Bytes a corners file may spend per window: two block numbers of a JPEG file, a space and a
/// line end take at most 12; the rest leaves room for other spacing.
const LINE_BYTES: u64 = 64;

/// The distinct windows of an `h × w` photo, as block rows and block columns of their corners;
/// None when no window fits.
fn distinct(h: usize, w: usize) -> Option<(usize, usize)> {
    (h >= WINDOW && w >= WINDOW).then(|| ((h - WINDOW) / 8 + 1, (w - WINDOW) / 8 + 1))
}

/// The most bytes a corners file of an `h × w` photo may hold: a line per distinct window.
pub fn corners_size(h: usize, w: usize) -> u64 {
    let (rows, cols) = distinct(h, w).unwrap_or((0, 0));
    (rows as u64)
        .saturating_mul(cols as u64)
        .saturating_mul(LINE_BYTES)
        .saturating_add(LINE_BYTES)
}

/// The windows of `text`, one `ROW COL` line per window in blocks (blank lines are skipped), as
/// pixel offsets. Each window must lie inside the `h × w` photo, and the list may name no more
/// windows than the photo has distinct ones, so that it cannot ask for more feature memory than
/// the photo's own windows need. Errors name the line and the field.
pub fn window_corners(text: &str, h: usize, w: usize) -> Res<Vec<(usize, usize)>> {
    let (rows, cols) = distinct(h, w)
        .ok_or_else(|| format!("a {h} × {w} photo is smaller than a {WINDOW}-pixel window"))?;
    let most = rows.saturating_mul(cols);
    let mut places = Vec::new();
    for (index, line) in text.lines().enumerate() {
        // The fields are taken one by one and the rest only counted, so that a long malformed
        // line costs no memory beyond itself.
        let mut fields = line.split_whitespace();
        let number = index + 1;
        let (row, col) = match (fields.next(), fields.next(), fields.next()) {
            (None, ..) => continue,
            (Some(row), Some(col), None) => (row, col),
            (_, second, third) => {
                let count = 1 + usize::from(second.is_some()) + usize::from(third.is_some());
                return Err(format!(
                    "line {number}: expected two numbers, ROW COL, not {}",
                    count + fields.count()
                )
                .into());
            }
        };
        let block = |name: &str, text: &str| -> Res<usize> {
            text.parse()
                .map_err(|error| format!("line {number}: {name} {text:?}: {error}").into())
        };
        let (r, c) = (block("ROW", row)?, block("COL", col)?);
        if r >= rows || c >= cols {
            return Err(format!(
                "line {number}: a window at block ({r}, {c}) leaves the photo: rows 0 to {}, columns 0 to {}",
                rows - 1,
                cols - 1
            )
            .into());
        }
        if places.len() == most {
            return Err(
                format!("line {number}: more than the photo's {most} distinct windows").into(),
            );
        }
        places.try_reserve(1)?;
        places.push((r * 8, c * 8));
    }
    Ok(places)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A list longer than the photo's distinct windows is refused, whatever its lines repeat: a
    /// 512 × 512 photo has one window, a 528 × 520 photo six (3 × 2 corners).
    #[test]
    fn a_list_longer_than_the_distinct_windows_is_refused() {
        assert_eq!(window_corners("0 0\n", 512, 512).unwrap(), [(0, 0)]);
        assert_eq!(
            window_corners("0 0\n0 0\n", 512, 512)
                .unwrap_err()
                .to_string(),
            "line 2: more than the photo's 1 distinct windows"
        );
        let six: String = (0..3)
            .flat_map(|r| (0..2).map(move |c| format!("{r} {c}\n")))
            .collect();
        assert_eq!(window_corners(&six, 528, 520).unwrap().len(), 6);
        assert!(window_corners(&format!("{six}2 1\n"), 528, 520).is_err());
        assert_eq!(
            [
                corners_size(512, 512),
                corners_size(528, 520),
                corners_size(511, 4096)
            ],
            [128, 7 * 64, 64]
        );
    }

    /// Each malformed line is reported with its line number and field; blank lines are skipped.
    #[test]
    fn each_malformed_line_names_its_line_and_field() {
        let error = |text: &str, h, w| window_corners(text, h, w).unwrap_err().to_string();
        assert_eq!(
            error("0 0 0\n", 528, 520),
            "line 1: expected two numbers, ROW COL, not 3"
        );
        assert_eq!(
            error("\n5\n", 528, 520),
            "line 2: expected two numbers, ROW COL, not 1"
        );
        // A long line is counted, not collected.
        let long = "0 ".repeat(100_000);
        assert_eq!(
            error(&long, 528, 520),
            "line 1: expected two numbers, ROW COL, not 100000"
        );
        assert_eq!(
            error("x 0\n", 528, 520),
            "line 1: ROW \"x\": invalid digit found in string"
        );
        assert_eq!(
            error("0 -1\n", 528, 520),
            "line 1: COL \"-1\": invalid digit found in string"
        );
        assert_eq!(
            error("3 0\n", 528, 520),
            "line 1: a window at block (3, 0) leaves the photo: rows 0 to 2, columns 0 to 1"
        );
        assert_eq!(
            error("0 0\n", 511, 512),
            "a 511 × 512 photo is smaller than a 512-pixel window"
        );
        assert_eq!(window_corners("\n  \n1 1\n", 528, 520).unwrap(), [(8, 8)]);
    }
}
