# Targets of stego-detectability

What each Rust target of the repository is for, and how a check or an audit runs it, beyond the
workspace's audit guide, version 2, whose section 17, "Rust crates and native targets", applies to
the research crate `stego-next` in [studies/jpeg/tools/stego-next](../../studies/jpeg/tools/stego-next).
The audit reconciles this file with the crate's `Cargo.toml`, its fuzz manifest
[fuzz/Cargo.toml](../../studies/jpeg/tools/stego-next/fuzz/Cargo.toml), the
[test record](../../studies/jpeg/TESTS.md) and the [run guide](../../studies/jpeg/RUN.md), and reports a
mismatch. A report records the SHA-256 of this file.

The repository has no CI workflow and makes no release artifact of the crate: the study builds its
helpers from source on the machine that runs them (`pack.sh` packs the sources, the CPU stage builds
`sca_dctr` and `photo_costs`). Every check below runs by hand.

## Target matrix

| Target | Support | Audit runs it | Runner and minimum cases |
| --- | --- | --- | --- |
| `x86_64-unknown-linux-gnu`, debug and release | The study's helpers and research examples | Required | Native Linux with Rust 1.99.1: `cargo +1.99.1 fmt --check`, Clippy with `-D warnings` on all targets in both profiles, and `cargo +1.99.1 test --locked --all-targets` in both profiles: the library tests, the `sca_dctr` example test, and in each example that includes them the tests of the shared readers in `examples/support/` (arguments, bounded files, planes, raw values, window corners and the probes' fixtures). Count from the output that every suite ran. |
| `x86_64-unknown-linux-gnu`, fuzzing | Test only | Required | `cargo +nightly-2026-12-06 fuzz run input_parsers CORPUS fuzz/seeds/input_parsers -- -dict=fuzz/input_parsers.dict` with cargo-fuzz and AddressSanitizer, CORPUS the campaign's own folder; the fuzz crate has its own lockfile, which must stay unchanged, and is linted with Clippy like the crate. |

Not built: 32-bit targets, big-endian targets, Windows, macOS and WebAssembly. Position and size
arithmetic that depends on pointer width (the probes' position spread, the fixture reader's bound) is
written to give the same result on 32-bit targets, but none is claimed. Its tests, whose expected
values are computed in 128 bits, run under Miri on `i686-unknown-linux-gnu` as a check of that
arithmetic: `cargo +nightly-2026-12-06 miri test --target i686-unknown-linux-gnu --example
jmipod_probe -- support::fixture`.

## Fuzzing and analysis budgets

- The fuzz target `input_parsers` covers the readers of untrusted bytes that the examples share in
  `examples/support/`, the same code the programs run: NPY arrays (`npy.rs`, read by `tile_embed`),
  raw value files (`raw.rs`, through which `photo_costs`, `cost_border`, `uerd_check`, `two_records`
  and `sca_dctr` decode their inputs), window corners with their count and size bounds
  (`windows.rs`, read by `sca_dctr`), and the probes' raw DCT fixtures (`fixture.rs`: header,
  research bound, short and trailing input) with their position arithmetic. Opening files with
  their size bounds (`input.rs`, `plane.rs`) and the arguments (`args.rs`) are covered by unit
  tests, not by the fuzz target.
- Seeds and dictionary: `fuzz/seeds/input_parsers/` holds a valid NPY file of each shape the target
  reads (in format versions 1 and 2), a valid fixture, one with a trailing byte and one cut short,
  window corners within and beyond a photo's distinct windows, and the words of a position spread;
  `fuzz/input_parsers.dict` holds the NPY header's tokens. A campaign starts from both and grows a
  corpus of its own elsewhere.
- Reach: a campaign of 5 minutes from the seeds must reach at least 95 % of the lines of
  `support/fixture.rs`, `support/npy.rs`, `support/raw.rs` and `support/windows.rs`, and every
  campaign reports its reach. Measure it by replaying the corpus with `cargo fuzz coverage
  input_parsers CORPUS` and reading `llvm-cov report` for those four files, or with the
  major-release audit's tool, `deep-checks fuzz-coverage --fuzz-dir
  studies/jpeg/tools/stego-next/fuzz --nightly nightly-2026-12-06 --target-name input_parsers
  --source support/fixture.rs --source support/npy.rs --source support/raw.rs --source
  support/windows.rs --min-lines 95 --out FOLDER`, which replays `fuzz/corpus/input_parsers`.
  The floor sits below the reach of the first campaign from the seeds (161 of 163 lines, 98.8 %,
  where the major-release audit had measured 62.3 % of the first three files without seeds); the
  lines it leaves refuse a photo smaller than one window, which the target never builds and a
  unit test covers.
- Ordinary audit: the fuzz target for 5 minutes; Miri on the host for the targeted tests that finish
  in its time (the full library suite does not finish in 30 minutes).
- Before a claim of a new target or a release of the helpers: the fuzz target for 30 minutes, and
  AddressSanitizer on the host library tests with a nightly toolchain and `-Zbuild-std`.

## Permanent gaps

The study's Python pipeline is outside this file; its suites are listed in the test record. The
probes' fixtures are written from public photos by research scripts and are read only by research
examples, never by the study's stages.
