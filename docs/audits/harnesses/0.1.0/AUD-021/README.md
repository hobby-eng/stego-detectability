# AUD-021: JPEG study full audit checks with deep checks

These checks belong to [AUD-021](../../../../../studies/jpeg/audits/0.1.0.md#aud-021), the full audit of commit `4c1d0aa18e3dfcdacfb9979638e415b89bb110b9`, whose code is that of `aa81b0c`. Read the findings before interpreting a failure. The fixtures are synthetic: no photograph, provider account, GPU, network or writer is needed, and no scientific test is opened.

## Inputs and environment

Run from the repository root on Linux x86-64 with:

- Python 3.14 and the study's dependencies (NumPy, SciPy, Pillow, jpeglib, PyTorch, timm, sealwatch) for `study_checks.py`, `decision_mutants.sh` and `shuffle_tests.py`; the other Python scripts need only the standard library and `git`;
- Rust 1.99.1 for `rust-checks`, `reference`, `proofs` and `programs.sh`; nightly-2026-12-06 with the Miri component for `miri_tests.py`, and with cargo-fuzz 0.13.2 for `reference-fuzz`; Kani 0.68.0 for the proofs;
- a systemd user session: `miri_tests.py` runs each test in a transient scope with a memory limit, and the proof commands below use one too.

Leave every `REHEARSAL_*` variable unset. Give every Cargo command a target folder outside the repository, as below; the crates have their own lockfiles and build offline from the registry cache.

```bash
py=/path/to/study-python
audit=docs/audits/harnesses/0.1.0/AUD-021
build=$(mktemp -d)
export CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
"$py" -IB "$audit/study_checks.py"
cargo +1.99.1 test --offline --locked --manifest-path "$audit/rust-checks/Cargo.toml" --target-dir "$build/rust-checks" -- --test-threads=1
bash "$audit/programs.sh"
bash "$audit/decision_mutants.sh" "$py"
cargo +1.99.1 test --offline --locked --release --no-fail-fast --manifest-path "$audit/reference/Cargo.toml" --target-dir "$build/reference" -- --test-threads=1
cargo +1.99.1 test --offline --locked --release --manifest-path "$audit/proofs/Cargo.toml" --target-dir "$build/proofs"
python3 -I "$audit/lint.py"
python3 -I "$audit/history.py" --literals /path/to/private-literals.txt
"$py" -IB "$audit/shuffle_tests.py" studies/jpeg/server/rehearsal-kit/test_study_rules.py 1
```

The longer runs:

```bash
cargo +1.99.1 build --offline --locked --release --manifest-path "$audit/reference/Cargo.toml" --target-dir "$build/reference"
"$build/reference/release/aud021-reference" 21 342981 200000 200000 1500 3000
cd "$audit/proofs" && systemd-run --user --scope -q -p MemoryMax=6G -p MemorySwapMax=0 \
  cargo kani --target-dir "$build/kani" --harness proofs::binary_extract_matches_the_parity_check_matrix --exact; cd -
export MIRIFLAGS=-Zmiri-strict-provenance
python3 -I "$audit/miri_tests.py" --manifest studies/jpeg/tools/stego-next/Cargo.toml --target-dir "$build/miri" --out "$build/miri.tsv"
python3 -I "$audit/miri_tests.py" --manifest studies/jpeg/tools/stego-next/Cargo.toml --target-dir "$build/miri-i686" \
  --target i686-unknown-linux-gnu --timeout 600 --only stc --only wetpaper --only policy --only uerd --out "$build/miri-i686.tsv"
cargo +nightly-2026-12-06 miri test --locked --offline --manifest-path studies/jpeg/tools/stego-next/Cargo.toml \
  --target-dir "$build/miri-s390x" --target s390x-unknown-linux-gnu --example jcrfw_probe --example jmipod_probe -- --test-threads=1
```

The audit ran the host run as `--shard 1/2` and `--shard 2/2` side by side, 80 and 91 minutes, so about three hours unsharded; the i686 run took 48 minutes. To tell an emulated rounding error from undefined behaviour, rerun the failed tests with `--only NAME --logs DIR`, then with `MIRIFLAGS="-Zmiri-strict-provenance -Zmiri-deterministic-floats"`.

`history.py --literals` takes a local file of private strings (names, addresses, host names), one per line, which stays outside the repository; the script never prints them.

## What each part checks and the expected result on the reviewed commit

- `study_checks.py` runs 20 tests and exits 1 with 24 failed assertions (some tests use subtests) and no test errors. Every assertion states the required behavior; the reviewed code shows the defect instead.

| Class | What the tests show on the reviewed commit | Findings |
| --- | --- | --- |
| `NullTestChecks` | Forged classical and network null records pass the gate without their scores; a folded error of exactly 0.45 fails both null tests | AUD-021-API002, AUD-021-FUN002 |
| `BoundaryChecks` | A bound of exactly 1.5 pp (0.5 pp below the tolerance) keeps L*; an exact 1 pp gain counts as more than 1 pp | AUD-021-FUN003, AUD-021-FUN004 |
| `DeclarationChecks` | Screening declarations with `share` and `seed_of` load; a missing record replaces the curve family | AUD-021-API001, AUD-021-FUN005 |
| `RecordChecks` | The development record is rewritten after the test is opened; a failed write loses the previous record | AUD-021-FUN006, AUD-021-FUN007 |
| `OperationChecks` | Judge D hashes its inputs with no progress report; archive text reaches the terminal with control characters; the heat guard runs on a machine whose CPU sensor it cannot read | AUD-021-FUN001, AUD-021-SEC002, AUD-021-FUN008 |
| `EnvironmentChecks` | Pillow is older than 13.0 and the decoders turn its pixel limit off; the stop path installs `vastai`; the AUD-019 and AUD-020 records count 160 files where their fingerprints cover 159 | AUD-021-SEC001, AUD-021-BLD002, AUD-021-DOC005 |
| `CensusChecks` | An RGB-coded JPEG enters the training split; nine photos 64 bits apart end to end form one scene | AUD-021-FUN009, AUD-021-FUN010 |
| `BuildChecks` | Two source trees get one tools identity | AUD-021-BLD001 |
| `ReportChecks` | The practical threshold is printed as `2%` beside fractions; an empty plan is blamed on power that was reached | AUD-021-DOC004, AUD-021-FUN013 |

- `rust-checks` runs two tests and exits 101 with both failing: an empty ternary message reports λ = 0, and the ternary seeds `s` and `s ^ 3` (2 and 1, 0x10 and 0x13, 7 and 4) share both layer matrices (AUD-021-API007, AUD-021-API008).
- `programs.sh` builds `sca_dctr` and `photo_costs` in release into a temporary folder and exits 1: under a 19,500 KiB address-space limit `sca_dctr` aborts (exit 134) instead of refusing (exit 1), and both programs panic (exit 101) on an argument that is not UTF-8 (AUD-021-API003, AUD-021-API004). It exits 2 when the build fails.
- `decision_mutants.sh` copies `studies/jpeg/server` to a temporary folder, applies the 26 decision-rule mutations of `mutate_decision_rule.py` and runs `test_study_rules.py` and `test_regressions.py` on the copy. It exits 1: both suites pass with every rule changed (AUD-021-ARC001). It exits 2 when a mutation no longer applies. About four minutes.
- `reference/` is an independent reference for binary and ternary STC and the wet-paper solver, written from Filler, Judas and Fridrich (2011) and Fridrich, Goljan and Soukal (2004); it calls only the public API of `stego-next`. Its `cargo test` exits 101: in `tests/candidates.rs` five tests fail and the control `negative_overflow_without_a_wet_element_is_retried` passes (AUD-021-API009 to API012); `tests/known.rs` (2) and the 10 unit tests pass. The bulk driver `aud021-reference SEED BINARY TERNARY WET SECONDS MEDIUM` prints a tally per family and exits 1 while the candidates exist; a `MISMATCH` label other than the four candidates', or a known label other than AUD-020-API005 and API006, is new. With seed 21 and the counts above it reproduces the tallies of the audit record exactly. It decides refusals exhaustively up to 16 elements and 64 message bits; a larger refusal is printed (`medium refusal: ...`) and left unclassified. `--corpus DIR` replays a fuzz corpus and tallies the outcome classes it reaches.
- `reference-fuzz/` is a differential fuzz target over the same comparisons: `cargo +nightly-2026-12-06 fuzz run --fuzz-dir . --target-dir "$build/fuzz" differential -- -max_total_time=1800 -max_len=4096 -len_control=0 -timeout=10 -rss_limit_mb=2048`, from that folder. It aborts on any difference other than the known and candidate ones. No corpus is committed; the folder's `.gitignore` keeps the corpus, artifacts and coverage out.
- `proofs/` holds Kani harnesses (`src/proofs.rs`, with private code proved on verbatim copies in `src/verbatim.rs`). Run each harness alone, with a 6 GB limit and 15 minutes. Expected: `VERIFICATION:- SUCCESSFUL` for `ternary_bits_identify_the_change`, `magnitude_bit_separates_the_neighbours`, `columns_refuse_invalid_arguments`, `columns_set_the_documented_bits`, `trellis_indices_stay_in_bounds`, `binary_extract_matches_the_parity_check_matrix`, `pack_places_every_bit`, `plane_validation_accepts_exactly_consistent_shapes` and `policy_permits_exactly_the_documented_changes`; `VERIFICATION:- FAILED` for `binary_embed_with_an_empty_message_takes_negative_costs` (AUD-021-API009); the other twelve harnesses give no verdict within those limits and are gaps, not results. `cargo test` runs the exhaustive check of the retry scale, which Kani does not model, and passes.
- `miri_tests.py` lists the library tests and runs each alone under Miri (`MIRIFLAGS` as set; the audit used `-Zmiri-strict-provenance`), with a time limit (default 300 s) and a memory limit (default 4G) per test, and writes one line per test: passed, failed with Miri's first error, timed-out or out-of-memory. `--shard K/N`, `--target` and `--only` split the work, and `--logs DIR` keeps the whole output of every test that did not pass (added after the audit's full runs, for the reruns). Exit 1 when a test failed. On this commit, on x86-64, 33 of the 69 tests pass, 8 fail, 27 exceed 300 s and one exceeds 4G; the 8 fail only under Miri's emulated rounding error of `exp`, `ln`, `log2` and `powi` and pass with `-Zmiri-deterministic-floats` added to `MIRIFLAGS`. On i686 (`--timeout 600 --only stc --only wetpaper --only policy --only uerd`), 15 of 20 pass, 4 exceed the limit and `ternary_stc_can_use_free_moves` fails in the same way.
- `lint.py` checks the study's Python with the standard library only. It exits 0: no undefined name, `is` against a literal, duplicate key or redefinition; its warnings list the unused imports and the unused local of AUD-021-ARC002 among others, each to be read before it becomes a finding.
- `history.py` scans every commit and blob. It exits 0 on the reviewed history: the published commits are signed with UTC dates and no key, token, private literal or data file is present; its review lines name local backup refs with +0100 offsets, a `git@` remote, an accession number that looks like an address and large text records.
- `shuffle_tests.py SUITE SEED` runs one suite in a seeded random order; every suite passes in every order tried.
- `compare_trees.py FIRST SECOND` compares two output folders byte for byte. On two synthetic smoke runs it exits 1 with differences only in timings, absolute work paths, file modification times and the digests covering them; the decisions are identical (an observation of the record).
- `mutate_decision_rule.py` is the helper `decision_mutants.sh` uses; it refuses to run unless each mutation's text occurs exactly once.

A crash outside an assertion, a skipped test or another count needs investigation. The other findings are reproduced by the commands their report entries give.

## Mistakes kept in the evidence

The audit's own mistakes stay visible in its local evidence: the first `lint.py` run crashed on a tuple loop target and its log was overwritten by the rerun, which treated late binding as an error; the first `history.py` counted local-only refs and large text records as errors; the AUD-017 harness first ran without hiding CUDA; the first panic trace ran before `photo_costs` was built; the first fuzz-reach run named the sources by absolute path; one probe first ran without the record another probe leaves; the first boundary test asserted that L* stays, the opposite of protocol section 9.3; the first version of the reference counted overflowing gaps as rounding, which a test caught (its runs are kept as superseded); and the reference first panicked on a refusal at 380 elements, building a 64-bit mask for 174 rows, until it was changed to report such refusals unclassified; and the Rust checks were first not formatted with rustfmt, which the final format check caught.
