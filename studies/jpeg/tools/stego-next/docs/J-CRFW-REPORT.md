# J-CRFW implementation and validation

On November 10, 2026, two independent prototypes were combined in
`src/jcrfw.rs` and `src/jcrfw/`. The module implements J-CRFW and J-CRF
costs through the `CostModel` interface in `src/model.rs`. It is intended
for separate evaluation alongside J-UNIWARD and J-MiPOD, particularly at
large payloads. The local comparison record retains the earlier implementations,
measurements, review, and SHA-256 checksums.

The model follows Pan, Ni, Liu, Su and Huang, *Efficient JPEG image steganography
using pairwise conditional random field model*, Signal Processing 221:109493,
2024, DOI 10.1016/j.sigpro.2024.109493. The weighted objective was checked
against the ACM MM 2024 paper, DOI 10.1145/3664647.3681681. S-UNIWARD follows
Holub, Fridrich and Denemark, EURASIP JIS 2014:1, DOI 10.1186/1687-417X-2014-1.
The J-CRFW authors' code was unavailable. conseal was called through its public
interface as an external S-UNIWARD reference.

## Implementation

The final implementation combines a tiled iterative prototype and an independent
coordinate solver. The latter supplied the direct Python reference.

| Component | Implementation | File |
| --- | --- | --- |
| Input checks, 64×64-block tiles, global Wiener noise, inverse DCT that skips zeros, and payload solver | Shared with J-MiPOD. | `src/jmipod/` |
| 5×5 window, coefficient and block noise variances, and Pearson correlation | Tiled prototype, with the second prototype's sums over 19 residual coefficients. These sums avoid subtraction of fitted energy from total energy. | `jcrfw/statistics.rs` |
| S-UNIWARD weights | Convolution with 16 pixels of symmetric extension, including residuals outside the image. Checked against conseal. | `jcrfw/weights.rs` |
| Fixed-point iterations | Hold `β_j/β_i` fixed during each update. Use lookup for intermediate iterations and exact arithmetic for the final one. | `jcrfw.rs` |
| Costs in the region `β < 1e-300` | Solve the optimality condition with neighbours held fixed, without capping costs at 690.8. | `jcrfw.rs`, `jmipod/probability.rs` |
| Frequency profiles | `Paper75`, `Paper95`, `Uniform`, and `Auto` using estimated IJG quality. | `jcrfw.rs`, `jcrfw/weights.rs` |
| Diagnostics | Report energy, actual payload and optimality residuals in `Solution`. | `jcrfw.rs` |
| Dense Python reference | A 25×25 projector and a simultaneous KKT solve. S-UNIWARD follows conseal's boundary convention. | `validation/jcrfw_reference.py` |

Coordinate descent to a residual of 1e-9 changed the map by at most
5e-6 of its total mass on the public images at matched settings. It took
2–30 times longer and did not finish the 12 MP all-position case within
300 s. The merged implementation uses the iterative solver. The other
S-UNIWARD boundary treatment was also dropped because it differed from
conseal by tens of percent at the edges.

## Model

Start with J-MiPOD's Gaussian coefficient model. J-CRFW uses a 5×5 residual window with 19 degrees of freedom. Its coefficient variance `σ²` is expressed in quantization steps and floored at `1e-10`. For each horizontal or vertical block pair, Pearson correlation `ϱ` is estimated from the 64 spatial noise values, clipped to `±0.99` and shared across the block's frequency modes. The pairwise CRF energy
(equations 11, 16 and 22–24) is:

```text
E(β) = Σ_i a_i β_i² + 2 Σ_edges b_ij β_i β_j
a_i  = w_i/σ_i⁴ · [w_b + Σ_neighbours w_ij/(1 − ϱ_ij²)²]
b_ij = w_i w_ij ϱ_ij² / (σ_i² σ_j² (1 − ϱ_ij²)²)
```

Here `w_i` is the mode weight, `w_b` is the block weight, and `w_ij`
is the mean of two block weights. The constraint is `Σ H3(β) = R`.
The optimality condition is `a_i β_i + Σ_j b_ij β_j = λ ρ_i / ln 2`,
with `ρ = ln(1/β − 2)`. Start the neighbour ratios at `β_j/β_i = 1`,
then take them from the previous map. By default, stop when the map moves
by at most `1e-6` of its total mass. The default allows up to 59 table updates and one final exact update. `with_iterations(3)` requests two table updates and one final exact update for positive payloads.

For J-CRFW (section 4.2), sum the 64 S-UNIWARD pixel values of a block
(Daubechies 8, `σ = 1`). Average the two block weights for an edge.
Give the highest zigzag modes weight 5, with 16 such modes at quality
75 and three at 95. J-CRF uses unit weights.

The implementation keeps unrounded pixels centered at zero and includes
only edges within the image. An ineligible neighbour has `β = 0` but its
edge still contributes to `a_i`. The stopping rule and `Auto` profile
are implementation choices. `Auto` chooses the nearest IJG luminance table by the sum of absolute differences, with ties going to the lower quality. It linearly interpolates or extrapolates the two paper profiles, rounds, and clamps the number of high-weight modes to 0–16.

## Interface

- `JCrfw::new(FrequencyProfile)` selects J-CRFW with the supplied frequency
  profile. `JCrfw::default()` uses `Auto`. `JCrfw::unweighted()` uses J-CRF.
- `change_probabilities` returns a `Solution` with per-position `β` and
  `ρ`, `λ`, update count, `converged`, `entropy_bits`, energy, and two
  optimality residuals. `converged` records whether the last table update after the first met the map-movement criterion. It reports true on the zero-payload path. `kkt_residual` is the `β`-weighted mean residual
  and `kkt_max` is the maximum.
- The plane, position, permission and payload checks are shared with [J-MiPOD](J-MIPOD-REQUIREMENTS.md#3-interface). The two cost vectors from `CostModel::costs` are equal. A prohibited coefficient has zero probability and infinite cost.

The last payload solve targets `1e-9 · max(R, 1)` bits of error and accepts up to `max(1 bit, 1e-6·R)` if the exact passes end early. The subsequent uncapped cost correction can change the returned probabilities. Use `entropy_bits` to inspect their attained payload. A permitted position can have a probability that rounds to zero and a finite cost. At zero payload, the solver returns `λ = 0`, `β = 1e-300` and `ρ ≈ 690.8` for permitted positions without performing updates.

## Numerical validation

- Statistics and weights agree with the dense Python reference to 1e-12
  for global noise, eight coefficient variances, seven correlations, and
  six block weights. Global noise, variances, and the first correlation
  also match the earlier reference because that boundary treatment does
  not affect them.
- The solution after 400 updates agrees with a simultaneous SciPy KKT
  solution to 7e-10 for `β`. The default solution takes five updates and
  agrees to 7e-10 as well. Both satisfy the payload tolerance.
- With `n = 1…4`, `with_iterations(n)` agrees with the separately
  recomputed exact updates to 3e-14 in the map. The change to update
  `n+1` ranges from 5e-7 to 4e-3.
- S-UNIWARD matches conseal at 12 points and on the sum over a 40×36 image
  to 1e-8. conseal's constants carry about ten significant digits.
  Direct two-dimensional summation agrees to 1e-9.
- Costs above 690.8 solve the fixed-neighbour optimality condition to
  1e-12. The uncapped equation is solved to 1e-12 for
  `k = −60` through `k = 2000`.
- Additional checks compare the window to the paper's projector, verify
  the Gaussian variance estimate, and check statistics on subsets and
  the full plane. Permuted positions give bit-identical outputs. Effective
  Fisher information agrees with the paper's formula to 1e-12.

## Historical runtime and memory

The benchmark used a single thread in release mode, with process CPU
time including loading the coefficient plane. Thermal pauses and a
concurrent coefficient-generation job limited comparability. Raw timings
are recorded in the local `merged-v1.jsonl` comparison results.

| Input | Default | Three updates | Peak memory |
| --- | ---: | ---: | ---: |
| ALASKA 512×512 (quality 95), all positions, 0.1 and 0.4 | 0.25–0.85 s (5–26 updates) | 0.16–0.19 s | 22 MB |
| 2 MP (quality 99), 100,000 positions, 0.4 | 0.85 s | 0.79 s | 28 MB |
| 7 MP (quality 75), 100,000 positions, 0.4 | 1.9 s | 1.6 s | 48 MB |
| 12 MP, 100,000 positions, 0.4 and 1.2 | 2.4–2.6 s | 2.4 s | 69 MB |
| 33 MP, 100,000 positions, 0.4 | 6.5 s | 6.2 s | 156 MB |
| 12 MP, all 12 million positions, 1.2 | 13.1 s (9 updates) | 7.2 s | 435 MB |

Timing and memory remained within measurement noise and 0.1 MB of the
iterative prototype. An earlier measurement on the same 12 MP
all-position input took 21 s, illustrating the effect of thermal conditions.
Peak memory is about 36 bytes per position including the caller's inputs
and outputs.

## Verification limits

- Assess detectability in a separate matched study. The results here cover the cost model and solver.
- Direct agreement with the authors' implementation could not be tested.
  The chosen parameters absent from the paper and `Auto` at qualities
  other than 75 and 95 remain unverified.
- At the default stopping point, `kkt_max` is near 1 at positions with
  small `β` and strong coupling. They converge slowly and contribute
  little to the map and payload. The mean residual is about 1e-6. The
  downstream effect on STC and detectability was not measured.
- No image above 33 MP was measured. The full set of positions in a
  33 MP image was also not measured.

## Reproducing the checks

Run these checks from the crate directory. The Python reference needs NumPy and SciPy from [the reference environment](../validation/requirements-jmipod.txt).

```sh
cargo +1.99.1 test --locked --offline --lib jcrfw -- --test-threads=1
python -I validation/jcrfw_reference.py
```

The first published revision (`3c90e19`, 11 December 2026) has 15 J-CRFW tests. These commands check the checkout they run in; the [verification record](../../../TESTS.md) holds dated results, each for the revision it names.
