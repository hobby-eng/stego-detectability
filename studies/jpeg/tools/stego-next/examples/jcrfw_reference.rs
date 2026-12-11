//! Small synthetic output for the independent dense Python KKT reference
//! (`validation/jcrfw_reference.py`), with the updates run to convergence.
use stego_next::{
    jcrfw::{FrequencyProfile, JCrfw},
    model::{CostError, DctPlane, Permitted},
};

fn main() -> Result<(), CostError> {
    let plane = DctPlane {
        blocks_wide: 3,
        blocks_high: 2,
        coefficients: (0..384)
            .map(|i| ((i * 17 + i / 64) % 31) as i16 - 15)
            .collect(),
        quant: [2; 64],
    };
    let positions = [1, 65, 129, 257, 321, 55, 119, 5];
    let model = JCrfw::new(FrequencyProfile::Paper95).with_iterations(2000);
    println!("[");
    for (index, payload) in [0.4, 2.4, 8.0].into_iter().enumerate() {
        let answer =
            model.change_probabilities(&plane, &positions, &[Permitted::Both; 8], payload)?;
        println!(
            "{{\"payload\":{payload},\"beta\":{:?},\"lambda\":{},\"energy\":{},\"kkt_max\":{}}}{}",
            answer.beta,
            answer.lambda,
            answer.energy,
            answer.kkt_max,
            if index == 2 { "" } else { "," }
        );
    }
    println!("]");
    Ok(())
}
