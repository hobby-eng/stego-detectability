//! Public-data numerical/benchmark harness for the independent J-CRFW model.
//! Input: u64 LE block width/height, 64 u16 LE quantizers, block-major i16 LE DCTs.
use std::{
    env,
    error::Error,
    fs::File,
    io::{BufReader, Read},
    time::Instant,
};
use stego_next::{
    jcrfw::{FrequencyProfile, JCrfw},
    model::{DctPlane, Permitted},
};

type Failure = Box<dyn Error>;
fn word<const N: usize>(reader: &mut impl Read) -> Result<[u8; N], Failure> {
    let mut bytes = [0; N];
    reader.read_exact(&mut bytes)?;
    Ok(bytes)
}
fn read_plane(path: &str) -> Result<DctPlane, Failure> {
    let mut reader = BufReader::new(File::open(path)?);
    let blocks_wide = usize::try_from(u64::from_le_bytes(word(&mut reader)?))?;
    let blocks_high = usize::try_from(u64::from_le_bytes(word(&mut reader)?))?;
    let count = blocks_wide
        .checked_mul(blocks_high)
        .and_then(|n| n.checked_mul(64))
        .ok_or("dimension overflow")?;
    let mut quant = [0; 64];
    for q in &mut quant {
        *q = u16::from_le_bytes(word(&mut reader)?);
    }
    let mut coefficients = Vec::with_capacity(count);
    let mut chunk = [0; 16_384];
    while coefficients.len() < count {
        let size = (count - coefficients.len()).min(chunk.len() / 2) * 2;
        reader.read_exact(&mut chunk[..size])?;
        for pair in chunk[..size].as_chunks::<2>().0 {
            coefficients.push(i16::from_le_bytes([pair[0], pair[1]]));
        }
    }
    if reader.read(&mut [0])? != 0 {
        return Err("trailing input".into());
    }
    Ok(DctPlane {
        blocks_wide,
        blocks_high,
        coefficients,
        quant,
    })
}
fn main() -> Result<(), Failure> {
    let args: Vec<_> = env::args().skip(1).collect();
    if args.len() != 4 {
        return Err(
            "usage: jcrfw_probe coefficients.bin auto|75|95|uniform bpnzAC positions|all".into(),
        );
    }
    let plane = read_plane(&args[0])?;
    let profile = match args[1].as_str() {
        "75" => FrequencyProfile::Paper75,
        "95" => FrequencyProfile::Paper95,
        "uniform" => FrequencyProfile::Uniform,
        "auto" => FrequencyProfile::Auto,
        _ => return Err("unknown profile".into()),
    };
    let rate: f64 = args[2].parse()?;
    let eligible = plane.coefficients.len() / 64 * 63;
    let count = if args[3] == "all" {
        eligible
    } else {
        args[3].parse::<usize>()?.min(eligible)
    };
    if count == 0 {
        return Err("empty selection".into());
    }
    let positions: Vec<_> = (0..count)
        .map(|i| {
            let ac = i * eligible / count;
            ac / 63 * 64 + ac % 63 + 1
        })
        .collect();
    let permitted: Vec<_> = positions
        .iter()
        .map(|&i| {
            // Both moves stay inside the 8-bit JPEG range |q| <= 1023, for either sign.
            if (-1022..=1022).contains(&plane.coefficients[i]) {
                Permitted::Both
            } else {
                Permitted::None
            }
        })
        .collect();
    let nz = positions
        .iter()
        .zip(&permitted)
        .filter(|(i, p)| **p == Permitted::Both && plane.coefficients[**i] != 0)
        .count();
    let payload = rate * nz as f64;
    let begin = Instant::now();
    let solution =
        JCrfw::new(profile).change_probabilities(&plane, &positions, &permitted, payload)?;
    let elapsed = begin.elapsed().as_secs_f64();
    let mut checksum = 0.0;
    for (i, beta) in solution.beta.iter().enumerate() {
        checksum += beta * ((i % 997) + 1) as f64;
    }
    println!(
        "{{\"positions\":{count},\"nonzero_ac\":{nz},\"bpnzac\":{rate},\"payload\":{payload},\"entropy\":{},\"lambda\":{},\"energy\":{},\"iterations\":{},\"converged\":{},\"kkt_residual\":{},\"kkt_max\":{},\"seconds\":{elapsed},\"checksum\":{checksum}}}",
        solution.entropy_bits,
        solution.lambda,
        solution.energy,
        solution.iterations,
        solution.converged,
        solution.kkt_residual,
        solution.kkt_max
    );
    Ok(())
}
