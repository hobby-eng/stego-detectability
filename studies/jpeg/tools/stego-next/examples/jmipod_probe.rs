//! Public-data driver for external numerical comparison and memory measurements.
//!
//! The fixture interchange is test-only: little-endian block width/height (u64),
//! 64 quantization steps (u16), then block-major quantized coefficients (i16).
//! Usage: jmipod_probe INPUT SELECTED_COUNT PAYLOAD_BITS OUTPUT [costs|all].
//! SELECTED_COUNT=0 selects every coefficient; DC positions are wet by default; `all` includes DC for a policy-matched oracle run.

use std::{
    error::Error,
    fs::File,
    io::{BufReader, BufWriter, Read, Write},
    time::Instant,
};
use stego_next::{
    jmipod::{JMiPod, change_probabilities},
    model::{BLOCK, CostModel, DctPlane, Permitted},
};

fn read_plane(path: &str) -> Result<DctPlane, Box<dyn Error>> {
    let mut reader = BufReader::new(File::open(path)?);
    let mut header = [0u8; 16];
    reader.read_exact(&mut header)?;
    let wide = usize::try_from(u64::from_le_bytes(header[..8].try_into()?))?;
    let high = usize::try_from(u64::from_le_bytes(header[8..].try_into()?))?;
    let count = wide
        .checked_mul(high)
        .and_then(|n| n.checked_mul(BLOCK))
        .ok_or("invalid fixture shape")?;
    if count == 0 || count > 200_000_000 {
        return Err("fixture exceeds the 200 MP research bound".into());
    }
    let mut quant = [0; BLOCK];
    for value in &mut quant {
        let mut bytes = [0; 2];
        reader.read_exact(&mut bytes)?;
        *value = u16::from_le_bytes(bytes);
    }
    let mut coefficients = Vec::with_capacity(count);
    let mut bytes = [0u8; 8192];
    while coefficients.len() < count {
        let take = (count - coefficients.len()).min(bytes.len() / 2);
        reader.read_exact(&mut bytes[..take * 2])?;
        coefficients.extend(
            bytes[..take * 2]
                .as_chunks::<2>()
                .0
                .iter()
                .map(|b| i16::from_le_bytes([b[0], b[1]])),
        );
    }
    if reader.read(&mut [0u8; 1])? != 0 {
        return Err("fixture has trailing bytes".into());
    }
    Ok(DctPlane {
        blocks_wide: wide,
        blocks_high: high,
        coefficients,
        quant,
    })
}

fn memory_kib(key: &str) -> Result<u64, Box<dyn Error>> {
    let status = std::fs::read_to_string("/proc/self/status")?;
    let line = status
        .lines()
        .find(|line| line.starts_with(key))
        .ok_or("memory counter missing")?;
    Ok(line
        .split_whitespace()
        .nth(1)
        .ok_or("invalid memory counter")?
        .parse()?)
}

fn run() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    if !(5..=6).contains(&args.len()) {
        return Err("expected INPUT SELECTED_COUNT PAYLOAD_BITS OUTPUT [costs|all]".into());
    }
    let (costs_mode, include_dc) = match args.get(5).map(String::as_str) {
        None => (false, false),
        Some("costs") => (true, false),
        Some("all") => (false, true),
        Some(_) => return Err("mode must be omitted, 'costs', or 'all'".into()),
    };
    let plane = read_plane(&args[1])?;
    let selected: usize = args[2].parse()?;
    let count = if selected == 0 {
        plane.coefficients.len()
    } else {
        selected.min(plane.coefficients.len())
    };
    let positions: Vec<_> = (0..count)
        .map(|i| i * plane.coefficients.len() / count)
        .collect();
    let permitted: Vec<_> = positions
        .iter()
        .map(|p| {
            if !include_dc && p % BLOCK == 0 {
                Permitted::None
            } else {
                Permitted::Both
            }
        })
        .collect();
    let payload: f64 = args[3].parse()?;
    let initial_rss = memory_kib("VmRSS:")?;
    let started = Instant::now();
    let (values, lambda, second) = if costs_mode {
        let result = JMiPod.costs(&plane, &positions, &permitted, payload)?;
        (result.plus, 0.0, Some(result.minus))
    } else {
        let (beta, lambda) = change_probabilities(&plane, &positions, &permitted, payload)?;
        (beta, lambda, None)
    };
    let elapsed = started.elapsed().as_secs_f64();
    let peak_rss = memory_kib("VmHWM:")?;
    let mut writer = BufWriter::new(File::create(&args[4])?);
    for value in &values {
        writer.write_all(&value.to_le_bytes())?;
    }
    writer.flush()?;
    // Keep both returned cost arrays alive through the memory reading.
    std::hint::black_box(&second);
    let quantity = if costs_mode { "costs" } else { "beta" };
    let lambda_json = if costs_mode {
        "null".to_owned()
    } else {
        format!("{lambda:.17e}")
    };
    println!(
        "{{\"quantity\":\"{quantity}\",\"positions\":{count},\"lambda\":{lambda_json},\"seconds\":{elapsed:.9},\"initial_rss_kib\":{initial_rss},\"peak_rss_kib\":{peak_rss},\"additional_peak_kib\":{}}}",
        peak_rss.saturating_sub(initial_rss)
    );
    Ok(())
}

fn main() -> Result<(), Box<dyn Error>> {
    run()
}
