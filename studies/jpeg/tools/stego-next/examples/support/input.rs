//! Bounded reading of the examples' input files. A file outside the size its arguments declare
//! is refused before it is read, with the argument, the path and both sizes in the message, and
//! memory is reserved fallibly, so that a file too large for the machine ends in an error.

use std::error::Error;
use std::fs::File;
use std::io::Read;
use std::path::Path;

type Res<T> = Result<T, Box<dyn Error>>;

/// The largest luminance plane a JPEG file can describe, in blocks on each side: ITU-T T.81
/// limits each dimension to 65,535 pixels, which round up to 8,192 whole blocks. The study's
/// programs take any photo the format allows, so this bound never refuses a photo the pipeline
/// admits.
pub const MAX_SIDE_BLOCKS: usize = 8_192;

/// The coefficients (or pixels) of a plane of `rows × cols` blocks: at least one block, and at
/// most [`MAX_SIDE_BLOCKS`] on each side.
pub fn coefficient_count(rows: usize, cols: usize) -> Res<usize> {
    let count = rows
        .checked_mul(cols)
        .and_then(|blocks| blocks.checked_mul(64))
        .filter(|_| (1..=MAX_SIDE_BLOCKS).contains(&rows) && (1..=MAX_SIDE_BLOCKS).contains(&cols));
    count.ok_or_else(|| {
        format!(
            "a plane of {rows} × {cols} blocks: each side must hold 1 to {MAX_SIDE_BLOCKS} blocks, as in a JPEG file"
        )
        .into()
    })
}

/// The bytes of the file `path`, given as argument `name`, which must hold `least` to `most`
/// bytes (equal bounds for an exact size). A regular file's size is checked before it is read;
/// a pipe's is not known in advance, and from any file reading stops one byte past `most`, so
/// that more bytes than declared are refused without being held.
pub fn read(name: &str, path: &Path, least: u64, most: u64) -> Res<Vec<u8>> {
    let place = || format!("{name} {}", path.display());
    let expected = if least == most {
        format!("{least} bytes")
    } else {
        format!("{least} to {most} bytes")
    };
    let file = File::open(path).map_err(|error| format!("{}: {error}", place()))?;
    let metadata = file
        .metadata()
        .map_err(|error| format!("{}: {error}", place()))?;
    let mut bytes = Vec::new();
    if metadata.is_file() {
        let length = metadata.len();
        if length < least || length > most {
            return Err(format!("{}: {length} bytes, expected {expected}", place()).into());
        }
        let length = usize::try_from(length).map_err(|error| format!("{}: {error}", place()))?;
        bytes
            .try_reserve_exact(length)
            .map_err(|error| format!("{}: {error}", place()))?;
    }
    file.take(most.saturating_add(1))
        .read_to_end(&mut bytes)
        .map_err(|error| format!("{}: {error}", place()))?;
    let read = bytes.len() as u64;
    if read < least || read > most {
        let size = if read > most {
            format!("more than {most}")
        } else {
            read.to_string()
        };
        return Err(format!("{}: {size} bytes read, expected {expected}", place()).into());
    }
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A file outside its declared size is refused before it is read, with the argument, the
    /// path and both sizes; a missing file names them too.
    #[test]
    fn files_outside_their_declared_size_are_refused() {
        let path = std::env::temp_dir().join(format!("stego-next-input-{}", std::process::id()));
        std::fs::write(&path, [7_u8; 10]).unwrap();
        let shown = path.display();
        assert_eq!(read("X.bin", &path, 10, 10).unwrap(), [7; 10]);
        assert_eq!(read("X.bin", &path, 0, 64).unwrap().len(), 10);
        assert_eq!(
            read("X.bin", &path, 11, 11).unwrap_err().to_string(),
            format!("X.bin {shown}: 10 bytes, expected 11 bytes")
        );
        assert_eq!(
            read("X.bin", &path, 0, 9).unwrap_err().to_string(),
            format!("X.bin {shown}: 10 bytes, expected 0 to 9 bytes")
        );
        std::fs::remove_file(&path).unwrap();
        assert!(
            read("X.bin", &path, 0, 9)
                .unwrap_err()
                .to_string()
                .starts_with(&format!("X.bin {shown}: "))
        );
    }

    /// A pipe's size is known only once it is read (a process substitution such as `<(cat
    /// y.bin)`): its bytes are checked against the bounds then, and reading stops one byte past
    /// them.
    #[test]
    fn pipes_are_read_up_to_their_bound() {
        let fifo = std::env::temp_dir().join(format!("stego-next-fifo-{}", std::process::id()));
        let made = std::process::Command::new("mkfifo")
            .arg(&fifo)
            .status()
            .unwrap();
        assert!(made.success());
        let write = |fifo: &Path| {
            let fifo = fifo.to_path_buf();
            std::thread::spawn(move || std::fs::write(fifo, [5_u8; 12]))
        };
        let writer = write(&fifo);
        assert_eq!(read("P.bin", &fifo, 12, 12).unwrap(), [5; 12]);
        writer.join().unwrap().unwrap();
        let writer = write(&fifo);
        assert_eq!(
            read("P.bin", &fifo, 0, 9).unwrap_err().to_string(),
            format!(
                "P.bin {}: more than 9 bytes read, expected 0 to 9 bytes",
                fifo.display()
            )
        );
        // The writer may see the pipe closed after the tenth byte.
        let _ = writer.join();
        std::fs::remove_file(&fifo).unwrap();
    }

    #[test]
    fn planes_are_bounded_by_the_jpeg_format() {
        assert_eq!(coefficient_count(2, 3).unwrap(), 384);
        assert_eq!(
            coefficient_count(1, MAX_SIDE_BLOCKS).unwrap(),
            64 * MAX_SIDE_BLOCKS
        );
        for (rows, cols) in [(0, 1), (1, 0), (MAX_SIDE_BLOCKS + 1, 1), (1, usize::MAX)] {
            assert!(coefficient_count(rows, cols).is_err(), "{rows} × {cols}");
        }
    }
}
