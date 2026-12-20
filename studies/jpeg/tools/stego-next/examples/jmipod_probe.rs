//! Public-data driver for external numerical comparison and memory measurements.
//!
//! The fixture interchange is test-only: little-endian block width/height (u64),
//! 64 quantization steps (u16), then block-major quantized coefficients (i16).
//! Usage: jmipod_probe INPUT SELECTED_COUNT PAYLOAD_BITS OUTPUT [costs|all].
//! SELECTED_COUNT=0 selects every coefficient; DC positions are wet by default; `all` includes DC for a policy-matched oracle run.

use std::{
    error::Error,
    fs::File,
    io::{BufReader, BufWriter, Write},
    path::Path,
    process::ExitCode,
    time::Instant,
};
use stego_next::{
    jmipod::{JMiPod, change_probabilities},
    model::{BLOCK, CostModel, DctPlane, Permitted},
};

mod support {
    pub mod args;
    pub mod fixture;
}
use support::args::{arguments, exit, parse};
use support::fixture::{read_fixture, spread};

fn read_plane(path: &Path) -> Result<DctPlane, Box<dyn Error>> {
    let fixture = File::open(path)
        .map_err(Box::<dyn Error>::from)
        .and_then(|file| read_fixture(&mut BufReader::new(file)))
        .map_err(|error| format!("INPUT {}: {error}", path.display()))?;
    Ok(DctPlane {
        blocks_wide: fixture.blocks_wide,
        blocks_high: fixture.blocks_high,
        coefficients: fixture.coefficients,
        quant: fixture.quant,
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
    let args = arguments();
    let [input, selected, payload, output, mode @ ..] = args.as_slice() else {
        return Err("expected INPUT SELECTED_COUNT PAYLOAD_BITS OUTPUT [costs|all]".into());
    };
    let (costs_mode, include_dc) = match mode {
        [] => (false, false),
        [mode] if mode == "costs" => (true, false),
        [mode] if mode == "all" => (false, true),
        _ => return Err("the mode must be omitted, 'costs', or 'all'".into()),
    };
    let plane = read_plane(Path::new(input))?;
    let selected: usize = parse("SELECTED_COUNT", selected)?;
    let count = if selected == 0 {
        plane.coefficients.len()
    } else {
        selected.min(plane.coefficients.len())
    };
    let positions = (0..count)
        .map(|i| spread(i, plane.coefficients.len(), count))
        .collect::<Result<Vec<_>, _>>()?;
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
    let payload: f64 = parse("PAYLOAD_BITS", payload)?;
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
    let mut writer = BufWriter::new(
        File::create(output)
            .map_err(|error| format!("OUTPUT {}: {error}", Path::new(output).display()))?,
    );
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

fn main() -> ExitCode {
    exit("jmipod_probe", run())
}
