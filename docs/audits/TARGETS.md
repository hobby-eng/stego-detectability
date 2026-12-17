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
| `x86_64-unknown-linux-gnu`, debug and release | The study's helpers and research examples | Required | Native Linux with Rust 1.99.1: `cargo +1.99.1 fmt --check`, Clippy with `-D warnings` on all targets in both profiles, and `cargo +1.99.1 test --locked --all-targets` in both profiles: the library tests, the `sca_dctr` example test and the fixture-reader tests of `jcrfw_probe` and `jmipod_probe`. Count from the output that every suite ran. |
| `x86_64-unknown-linux-gnu`, fuzzing | Test only | Required | `cargo +nightly-2026-12-06 fuzz run input_parsers` with cargo-fuzz and AddressSanitizer; the fuzz crate has its own lockfile, which must stay unchanged, and is linted with Clippy like the crate. |

Not built: 32-bit targets, big-endian targets, Windows, macOS and WebAssembly. Position and size
arithmetic that depends on pointer width (the probes' position spread, the fixture reader's bound) is
written to give the same result on 32-bit targets, but none is claimed or run.

## Fuzzing and analysis budgets

- The fuzz target `input_parsers` covers the examples' readers of untrusted bytes: NPY arrays, raw
  value files, window corners, and the probes' raw DCT fixtures (header, research bound, short and
  trailing input) with their position arithmetic.
- Ordinary audit: the fuzz target for 5 minutes; Miri on the host for the targeted tests that finish
  in its time (the full library suite does not finish in 30 minutes).
- Before a claim of a new target or a release of the helpers: the fuzz target for 30 minutes, and
  AddressSanitizer on the host library tests with a nightly toolchain and `-Zbuild-std`.

## Permanent gaps

The study's Python pipeline is outside this file; its suites are listed in the test record. The
probes' fixtures are written from public photos by research scripts and are read only by research
examples, never by the study's stages.
