//! Public-data numerical/benchmark harness for the independent J-CRFW model.
//! Input: a raw DCT fixture (`support/fixture.rs`): u64 LE block width/height, 64 u16 LE
//! quantizers, block-major i16 LE DCTs.
use std::{error::Error, fs::File, io::BufReader, path::Path, process::ExitCode, time::Instant};
use stego_next::{
    jcrfw::{FrequencyProfile, JCrfw},
    model::{DctPlane, Permitted},
};

mod support {
    pub mod args;
    pub mod fixture;
}
use support::args::{arguments, exit, parse};
use support::fixture::{read_fixture, spread};

type Failure = Box<dyn Error>;
fn read_plane(path: &Path) -> Result<DctPlane, Failure> {
    let fixture = File::open(path)
        .map_err(Failure::from)
        .and_then(|file| read_fixture(&mut BufReader::new(file)))
        .map_err(|error| format!("coefficients.bin {}: {error}", path.display()))?;
    Ok(DctPlane {
        blocks_wide: fixture.blocks_wide,
        blocks_high: fixture.blocks_high,
        coefficients: fixture.coefficients,
        quant: fixture.quant,
    })
}
fn main() -> ExitCode {
    exit("jcrfw_probe", run())
}

fn run() -> Result<(), Failure> {
    let args = arguments();
    let [input, profile, rate, selection] = args.as_slice() else {
        return Err(
            "usage: jcrfw_probe coefficients.bin auto|75|95|uniform bpnzAC positions|all".into(),
        );
    };
    let plane = read_plane(Path::new(input))?;
    let profile = match parse::<String>("profile", profile)?.as_str() {
        "75" => FrequencyProfile::Paper75,
        "95" => FrequencyProfile::Paper95,
        "uniform" => FrequencyProfile::Uniform,
        "auto" => FrequencyProfile::Auto,
        other => return Err(format!("unknown profile {other:?}").into()),
    };
    let rate: f64 = parse("bpnzAC", rate)?;
    let eligible = plane.coefficients.len() / 64 * 63;
    let count = if selection == "all" {
        eligible
    } else {
        parse::<usize>("positions", selection)?.min(eligible)
    };
    if count == 0 {
        return Err("empty selection".into());
    }
    let positions = (0..count)
        .map(|i| spread(i, eligible, count).map(|ac| ac / 63 * 64 + ac % 63 + 1))
        .collect::<Result<Vec<_>, _>>()?;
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
