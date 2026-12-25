# J-MiPOD implementation and validation

On November 10, 2026, two independent implementations were combined into
`src/jmipod.rs` and `src/jmipod/`. This is the JPEG cost model without side
information, exposed through `CostModel` in `src/model.rs`. On 32 public
photos, the two implementations agreed on Fisher information to within
1e-11. Differences in `β` were consistent with the payload solver's
tolerance. The historical comparison record retains the earlier source and evidence with SHA-256 checksums.

The implementation follows Cogranne, Giboulot and Bas, *Efficient
Steganography in JPEG Images by Minimizing Performance of Optimal Detector*,
IEEE TIFS 17:1328–1343, 2022, DOI 10.1109/TIFS.2021.3111713, and Sedighi,
Cogranne and Fridrich, *Content-Adaptive Steganography by Minimizing
Statistical Detectability*, IEEE TIFS 11(2):221–234, 2016,
DOI 10.1109/TIFS.2015.2486744. The source code of CodeOcean, Aletheia, and
conseal was not consulted. conseal 2026.11 was called through its public
interface as an external comparison.

## Implementation

The validation tables use **Prototype A** for the original tiled
implementation and **Prototype B** for the independent implementation with
the whole-image reference calculation.

| Component | Implementation | File |
|---|---|---|
| Input validation, overflow checks for `blocks_wide · blocks_high · 64`, position permutation | Prototype A's checks with a `u32` permutation (4 bytes per position) | `sampling.rs` |
| 64×64-block tiling | Estimate Wiener noise over the full image, then process only blocks around requested positions and only the required modes. From Prototype A. | `statistics.rs`, `sampling.rs` |
| Inverse DCT | Skip zero coefficients, as in Prototype B. | `sampling.rs` |
| Solver for λ | Prototype B's lookup of ternary entropy `H3` and its derivative, using Hermite splines with 64 knots per unit and a table built once per process. Solve in `ln λ` with Newton steps and a bisection fallback. Initialize from up to 65,536 coefficients. | `probability.rs` |
| Final exact passes | Compute each cost `ρ` without lookup, sum payload exactly, and take another Newton step if needed. | `probability.rs` |
| Output arrays | Write to a separate array, then reuse the `ln FI` buffer for `minus`, following Prototype A. | `jmipod.rs` |
| Public Fisher information | Expose `fisher_information` from Prototype B for future side-informed work. | `jmipod.rs` |
| Statistics and external agreement tests | Retain Prototype A's checks against conseal. | `statistics/tests.rs` |
| Whole-image reference | Retain Prototype B's direct calculation from the equations. | `reference.rs`, `tests.rs` |

## Model and numerical conventions

Four corrections to the printed TIFS formulas are used:

1. In (24), the projector is `P⊥ = I − H(HᵀH)⁻¹Hᵀ`.
2. Coefficient variances are the diagonal of `D Σ Dᵀ`. The paper prints `DᵀΣD`.
3. Equations (50)–(53) use the JPEG orthonormal DCT normalization
   `(1/4)·C(u)·C(v)`, with `C(0) = 1/√2`.
4. Equation (29) uses `f(β) = β / log2(1/β − 2)`. The paper prints `β·log2(β − 2)`.

The two implementations independently chose the same conventions for details
left unspecified in the papers. They also matched conseal on these points:

| Step | Convention |
|---|---|
| Decompression | Apply `c·Δ` and inverse DCT without rounding, clipping, or adding 128. The shift changes the Wiener noise estimate because of zero padding. |
| 2×2 Wiener filter | Rows `y, y+1` and columns `x, x+1`, zero padding beyond the edge. Take noise `ν²` as the mean local variance across the block grid. |
| Pixel variance | Use a 3×3 window and six cosine basis terms with `a + b ≤ 2`. Compute `σ² = ‖P⊥r‖²/3` from modes (1,2), (2,1), and (2,2). Replicate the border pixel outside the image. |
| Coefficient variance | `Σ D[u,x]² σ²_x` with lower bound `1e-10`. |
| Smoothing | `FI~ = Δ⁴ Σ w σ⁻⁴`; `w = [[1,3,1],[3,4,3],[1,3,1]]/20`. Replicate the border block so the unnormalized weights still sum to 20. |
| Probability and cost | `β/log2(1/β − 2) = λ/FI~`; `ρ = ln(1/β − 2)`. The common `1/λ` factor is immaterial to STC. |
| Bounds | `β ≥ 1e-300` and `ρ ≤ 690.78`. Infinite cost is reserved for prohibited positions. |

The target is `|Σ H3(β) − R| ≤ 1e-9 · max(R, 1)`.
If the final passes fall short of that target, accept an error within
`max(1 bit, 1e-6·R)`; otherwise return `CostError::Payload`.
A zero payload gives `λ = 0` and `β = 1e-300` for `Both`.
`Plus` and `Minus` return `Unsupported`; `None` has `β = 0`.
The output is bit-identical under permutation of input positions because
sums are accumulated in increasing position order.

## Validation evidence

- The first published revision (`3c90e19`, 11 December 2026) has 31 J-MiPOD
  tests; later ones may have more, and the test command below with `--list`
  in place of `--test-threads=1` names those of a checkout. They cover conseal values
  on a 3×2 plane, agreement with the reference over six plane shapes
  including a tile boundary, the `1e-10` variance floor, payloads from
  1e-6 bits to near capacity, and permutation invariance.
- Over 19 images up to 2.6 MP and 38 runs at 0.05 and 0.4 bits per nonzero
  AC, the merged implementation agreed with Prototype A to 2.6e-9 in
  `β` and 2.7e-9 in `λ`.
- Over 32 images, Prototype B differed by up to 3e-4 in `β` under its
  one-bit payload tolerance. Fisher information agreed.
- Across the same 64 runs, the largest payload error was 1.7e-11 bits.
  The earlier implementation's error reached 4.5e-4 bits.
- Agreement with conseal matches both prototypes. The two differences
  come from its `Δ⁴/σ⁴ ≤ 1e10` bound in place of the
  `σ² ≥ 1e-10` floor, and its payload error. On ALASKA image 03339,
  conseal's `β` values carry 400 fewer bits than requested.

## Historical runtime and memory

The comparison of the merged implementation with the two prototypes used `JMiPod.costs` at 0.4 bits per nonzero AC, with DC
excluded, one thread, release mode, and Rust 1.99.1. Times are the best
process CPU time over three repetitions. CPU temperature ranged from
93–96 °C and frequency varied. Memory is the peak increase over resident
memory at call entry, including both output arrays. All three
implementations used the same test harness.

| Image | Positions | Merged, s | Prototype B, s | Prototype A, s | Merged, MB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Samsung 4000×3000 (quality ≈97) | 10,000 | 0.49 | 0.52 | 0.40 | 4.9 |
| | 100,000 | 0.65 | 0.56 | 0.81 | 5.6 |
| | 1,000,000 | 1.04 | 0.72 | 3.70 | 8.0 |
| | All 12 million | 2.39 | 1.98 | 44.1 | 188 (16.4 B/position) |
| Sony 7008×4672 (quality 100) | 10,000 | 1.21 | 2.80 | 1.51 | 6.5 |
| | 100,000 | 1.73 | 2.93 | 2.44 | 7.6 |
| | 1,000,000 | 2.17 | 3.61 | 8.05 | 20.8 |
| | All 32.7 million | 6.58 | 6.04 | 104.7–186.6 | 503 (16.1 B/position) |

On the 33 MP subsets the measured time is below the J-UNIWARD reference
of 6.2 s. On all positions, timing is close to Prototype B and peak memory
to Prototype A. Prototype B is faster on the 100,000- and 1,000,000-position
subsets of the 12 MP image. All three repetitions of each benchmark produced
identical output bytes.

For all positions, allow 8 bytes per position for `ln FI` and another 8 for
output, plus 4 bytes for the permutation when positions are out of order.
The estimate for 200 MP is approximately 3.2 GB in addition to the caller's
position list (1.6 GB) and coefficient plane (0.4 GB). This case was not measured.

## Verification limits

- Agreement with the model and conseal is numerical validation. Detectability
  and full embedding with STC require separate tests. Costs were checked for
  finiteness, symmetry and `β = 1/(2 + e^ρ)`.
- Images above 33 MP, including the 200 MP case, were not exercised.
- The RAW variant (SI-J-MiPOD) is pending. The `fisher_information` interface
  is available.
- As in conseal, the Wiener estimate includes padding in partial border
  blocks because `DctPlane` lacks visible dimensions. Its effect was not
  measured.
- [`DctPlane::validate`](../src/model.rs) checks both block-count and coefficient-count multiplication. The selection validator also checks both products before calling it.

## Reproducing the checks

From the crate directory, using the workspace Rust 1.99.1 toolchain:

```sh
cargo +1.99.1 fmt --check
cargo +1.99.1 clippy --locked --offline --all-targets -- -D warnings
cargo +1.99.1 test --locked --offline --lib jmipod -- --test-threads=1
```

These commands check the checkout they run in. The [verification record](../../../TESTS.md) holds dated results, each for the revision it names.

Run the external comparison on Linux with procfs available. Install [the hash-pinned reference dependencies](../validation/requirements-jmipod.txt) in a separate environment. Build the probe at `target/release/examples/jmipod_probe` and use [`jmipod_compare.py`](../validation/jmipod_compare.py) with a local manifest and a fresh output directory. Pass `--public-root` with your dataset location and retain the case paths and hashes from [the public fixture manifest](../validation/public-cases.json).
