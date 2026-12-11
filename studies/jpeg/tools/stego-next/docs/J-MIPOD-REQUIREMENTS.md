# J-MiPOD model specification

This specification describes the non-side-informed J-MiPOD cost model in the research crate. The design was recorded on November 9, 2026. Comparisons with J-UNIWARD use matched images and a common STC encoder.

## 1. Scope

[`JMiPod`](../src/jmipod.rs) implements [`CostModel`](../src/model.rs) over JPEG luminance coefficients. The caller supplies the embedding policy, including
DC, zeros, and range limits, through `permitted`. JPEG I/O, STC, framing
and photo eligibility are handled elsewhere. The variance and smoothing stages are available through `fisher_information`.

- Cogranne, Giboulot and Bas, *Efficient Steganography in JPEG Images by
  Minimizing Performance of Optimal Detector*, IEEE TIFS 17:1328–1343, 2022,
  HAL record hal-03342645.
- Sedighi, Cogranne and Fridrich, *Content-Adaptive Steganography by
  Minimizing Statistical Detectability*, IEEE TIFS 11(2), 2016. MiPOD
  provides the 2×2 Wiener filter and trigonometric basis for estimating variance.

## 2. Licensing

The implementation is available under MIT or Apache-2.0 and is based on
the published equations. The CodeOcean capsules (7800700, 8552917, 9148499)
carry their own terms plus CC BY-NC-ND 4.0. The MATLAB `J_MIPOD.m` carries
CC BY-NC-SA 4.0 and an explicit restriction on practical data-hiding use.
Use neither source as the basis for a port. The conseal implementation is
under MPL-2.0. Install it in a separate environment and use its public
interface as an external reference. Translating its implementation would
retain its licence obligations.

The standard library is sufficient. Changes to dependencies require
review. The crate uses `#![forbid(unsafe_code)]`.

## 3. Interface

Preserve the interface in `src/model.rs`:

```rust
pub trait CostModel {
    fn costs(
        &self,
        plane: &DctPlane,          // quantized luminance coefficients and quantization table
        positions: &[usize],       // candidate coefficients, usually a keyed subset
        permitted: &[Permitted],   // one per position: None | Plus | Minus | Both
        payload_bits: f64,         // coded payload in these positions, including framing
    ) -> Result<Costs, CostError>; // one plus/minus cost per position; INFINITY prohibits a change
}
```

In `DctPlane`, block `(by, bx)` starts at `(by * blocks_wide + bx) * 64`.
The index within a block is `u * 8 + v` for frequency `(u, v)` in natural
order. The `quant` array uses that order.

Two additional functions expose the model for diagnostics and simulation.

```rust
pub fn change_probabilities(
    plane: &DctPlane, positions: &[usize], permitted: &[Permitted], payload_bits: f64,
) -> Result<(Vec<f64>, f64), CostError>;

pub fn fisher_information(
    plane: &DctPlane, positions: &[usize],
) -> Result<Vec<f64>, CostError>;
```

`change_probabilities` returns the per-direction probability `β` in caller order, followed by `λ`.

- Validate the plane and require nonzero quantization steps. Positions must
  be unique and in bounds, and `permitted` must align with `positions`.
  The respective errors are `CostError::Shape`, `CostError::Quantization`
  and `CostError::Permission`.
- For `Permitted::None`, exclude the position from the payload equation
  (`beta = 0`) and set both costs to `INFINITY`.
- Return `CostError::Unsupported` for `Permitted::Plus` and
  `Permitted::Minus`. J-MiPOD assumes changes in both directions.
  One-sided changes shift the mean, which creates a first-order effect
  absent from this model. The caller uses `None` and `Both`.
- For `Permitted::Both`, the two costs are equal.
- Return `CostError::Payload` if there are no `Both` positions, the payload is negative or nonfinite,   it reaches the ternary capacity `n·log2 3`, or the solver fails. With positive capacity, zero payload   returns `λ = 0` and the finite-cost floor for permitted positions.

## 4. Algorithm

The implementation uses `f64` and follows the TIFS 2022 equations with the corrections below.

1. **Decompression.** Dequantize with `c · q` and perform the orthonormal
   8×8 JPEG inverse DCT, using `(1/4)·C(u)·C(v)` and `C(0) = 1/√2`.
   Keep unrounded, unclipped, centered pixel values. Omit the 128 shift because it would change the global Wiener estimate at the zero-padded edge.
2. **Mean estimate.** Apply a sliding 2×2 Wiener filter following
   `wiener2(X, [2 2])` from MiPOD. For local mean `m`, local variance
   `s²`, and noise estimate `ν²` equal to the image-wide mean of `s²`,
   compute the residual `(X − m) · ν²/s²` when `s² > ν²` and `X − m` otherwise. The window includes rows `i` and `i+1` and columns `j` and `j+1`. Values beyond the block grid are zero.
3. **Pixel variance.** Use a `q × q` window with `q = 3` around each
   residual vector `r`. Fit six two-dimensional cosine basis functions
   `(a, b)` with `a + b ≤ d − 1`, where `d = 3` and
   `N_d = d(d+1)/2 = 6`. Estimate `σ² = ‖P⊥ r‖² / (q² − N_d)`.
   The corrected projector in (24) is `P⊥ = I − H(HᵀH)⁻¹Hᵀ`; the
   expression `(HᵀH)⁻¹Hᵀ` is not the projector. Compute the residual energy directly from the three orthogonal modes `(1,2)`, `(2,1)` and `(2,2)`. Use symmetric extension at the edge, which repeats the border pixel in this one-pixel margin.
4. **DCT variance.** For each block and mode `u`, use
   `var(c_u) = Σ_x D[u, x]² · σ²_x` over all 64 pixels. The paper prints
   the transposed form `DᵀΣD`, and its normalization in (50)–(53) differs
   from the orthonormal DCT. Apply a floor of `1e-10` in the DCT domain.
5. **Smoothed Fisher information.** Compute
   `FI~_u = Δ_u⁴ · Σ_{i,j ∈ {−1,0,1}} w_{ij} · var(c_u)⁻²` at the same
   frequency in neighbouring blocks, using
   `w = (1/20)·[[1,3,1],[3,4,3],[1,3,1]]`.
   The quantization step at mode `u` is `Δ_u`. Replicate the border block when a neighbour falls outside the grid.
6. **Change probability.** For `Both`, solve `beta = f⁻¹(λ / FI~)` for
   `beta ∈ (0, 1/3)`, with `f(x) = x / log2(1/x − 2)`. Equation (29)
   prints `x·log2(x − 2)`; the corrected form follows from the derivative
   of (28) and agrees with (34). Solve for `ln λ` using the entropy table, Newton steps and bisection when needed. The target is `Σ H3(beta) = payload_bits`, with
   `H3(x) = −2x·log2 x − (1 − 2x)·log2(1 − 2x)`.
   The exact passes target `1e-9 · max(payload_bits, 1)` bits of error and accept up to `max(1 bit, 1e-6·payload_bits)` if they stop early. The inverse is evaluated iteratively, with a `1e-300` probability floor for finite permitted costs.
7. **Cost.** Return `plus = minus = ρ`, with `ρ = ln(1/beta − 2)`.
   Reject NaNs. Reserve infinity for prohibited changes.

## 5. Data volume and memory

The original memory plan used 200 MP as a sizing case. A full-image `f64` array at that size would occupy about 1.6 GB. The validation report records measurements up to 33 MP.

- Estimate Wiener noise over the entire padded block grid. Then process the blocks around selected positions in overlapping 64×64-block tiles. Working memory scales with the selected positions and bounded tile buffers.
- The historical report includes 12 MP and 33 MP timings and memory measurements for full selections and subsets. Its J-UNIWARD reference for a 33 MP subset was 6.2 s.
- Require bit-identical output for repeated inputs and equivalent
  permutations of the position list.

## 6. Acceptance tests

Unit tests:

- Verify `D·Dᵀ = I` to 1e-12.
- Compare a small Wiener-filter example with a manual calculation.
- Verify that `P⊥` is symmetric and idempotent and that the variance
  estimate is within 5% on synthetic Gaussian noise (σ = 2, 512×512).
- Verify that smoothing weights sum to 1.
- Verify `f(f⁻¹(y)) = y` to relative error at most 1e-12 across the tested range.
- Verify that the solved `λ` meets the payload target and that `beta`
  does not decrease as the payload increases.
- Check symmetric, finite costs for `Both`, infinite costs for `None`,
  and the `Shape`, `Permission`, `Payload`, and `Unsupported` error paths.

Run the external comparison outside `cargo test`:

- Use conseal's TIFS J-MiPOD in a separate virtual environment.
- Use at least 20 JPEGs from the public dataset root, with quality 75–98
  and examples at 95–98.
- Evaluate 0.05 and 0.4 bits per nonzero AC coefficient. Include every
  coefficient as a position, prohibiting DC with `None` where the external
  interface permits it. Document differences in eligibility.
- Compare `beta` maps and `λ` using median and 99th-percentile relative
  errors and correlation. Target median below 1e-3 and 99th percentile
  below 5e-2. If they differ, examine Wiener alignment and the basis,
  and document the cause.

The [validation report](J-MIPOD-REPORT.md#reproducing-the-checks) gives the current commands and links to their recorded status.

## 7. Validation report

The [implementation report](J-MIPOD-REPORT.md) records the source equations,
the choices the papers leave unspecified, including Wiener alignment,
window boundaries, smoothing, solver accuracy and numerical floors,
the comparison values, timing, peak memory, and untested cases.

## 8. Deferred RAW variant

For a future side-informed model the uncompressed input supplies
`e = c/Δ − round(c/Δ)`. The permitted direction is `sign(e)`, the
Fisher information factor is `(1 − 2|e|)⁴`, and the payload uses binary
entropy `H2`. Keep variance estimation and smoothing reusable.

## 9. Reproduction environment

The current Rust checks use toolchain 1.99.1. Use public photographs and synthetic payloads for numerical comparisons. The external oracle dependencies are hash-pinned separately in [the requirements file](../validation/requirements-jmipod.txt).
