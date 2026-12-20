# AUD-020: JPEG study full audit checks

These checks belong to [AUD-020](../../../../../studies/jpeg/audits/0.1.0.md#aud-020), the full audit of commit `aa81b0c3c6de52f78d38e3a3ab794b3daa22b26f`. Read the findings before interpreting a failure. The fixtures are synthetic: no photograph, provider account, GPU, network or writer is needed, and no scientific test is opened.

## Inputs and environment

Run from the repository root on Linux x86-64 with Python 3.14 and the study's dependencies (NumPy, SciPy, Pillow, jpeglib, PyTorch, timm, sealwatch) and Rust 1.99.1. GNU tar is needed for the sparse-archive check. Leave every `REHEARSAL_*` variable unset.

```bash
py=/path/to/study-python
audit=docs/audits/harnesses/0.1.0/AUD-020
export CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python3 -I "$audit/inventory.py"
python3 -I "$audit/links.py"
"$py" -IB "$audit/study_checks.py"
cargo +1.99.1 test --manifest-path "$audit/rust-checks/Cargo.toml" --offline -- --test-threads=1
```

The checks create their files in temporary folders and remove them. The sparse-archive check writes a 64 MiB sparse file there.

## What each script checks and the expected result on the reviewed commit

- `inventory.py` parses every tracked Python, shell, JSON and JSONL file, measures the CORE-15 limits (lines of code per file and per function, a Rust file's `#[cfg(test)]` module left out) and TOOL-02 (`set -euo pipefail` in every shell script), and lists the calls and commands a security review reads by hand. On the reviewed commit it exits 1: no file fails to parse and no CORE-15 limit is broken, but 13 shell scripts lack `set -e`, which the open findings AUD-011-ARC002, AUD-012-ARC002 and AUD-016-ARC003 already record.
- `links.py` resolves every relative Markdown link and anchor of the tracked documents. On the reviewed commit it exits 0: 530 relative links, none broken. Run in a scratch Git repository with one missing file and one missing anchor, it reports both and exits 1.
- `study_checks.py` runs 16 tests and exits 1 with 19 failed assertions (three tests use subtests) and no test errors. Every assertion states the required behavior; the reviewed code shows the defect instead.

| Class | Tests | Finding |
| --- | --- | --- |
| `ArchiveChecks` | A result archive's own `science-index.json` passes the report gate; a 10 KiB tar writes a 64 MiB sparse member | AUD-020-SEC001, AUD-020-SEC003 |
| `PhotoChecks` | A digest-less JPEG declaring 12,288 × 12,288 pixels reaches the decoder; a Flickr row with `..` is staged outside STAGE; a variant named `../../escaped` writes its claim outside the work tree; the census takes a version-1 scene inventory | AUD-020-SEC002, AUD-020-SEC006, AUD-020-SEC007, AUD-020-API004 |
| `DecisionChecks` | Rung variants with `share` and `seed_of` pass `--check`; an unconverged fine-tune of the rung leaves it passing; the null gate passes on an unconverged null network; a band without matched half-A photos keeps a rung pending; a bound of exactly 2 pp fails; an exact 1 pp P_E difference is a tie | AUD-020-API001, AUD-020-FUN001, AUD-020-FUN002, AUD-020-FUN003, AUD-020-FUN005, AUD-020-FUN006 |
| `WriterChecks` | A malformed second result turns the group's valid first result into an error; a resume hashes each finished file three times before its next progress step | AUD-020-FUN007, AUD-020-FUN004 |
| `PackageChecks` | A stage runs without `PACK-IDENTITY` when `EXPECTED_PACK_IDENTITY` is set; a stage runs with a file its manifest does not list | AUD-020-BLD001 |

- `rust-checks` runs four tests and exits 101 with four failures: binary STC returns a dearer embedding when mixed-sign costs overflow, ternary STC reports `Infeasible` for a feasible cover and `Capacity` at tiny uniform costs, and `uerd::distortions` panics on a position past the plane (AUD-020-API005, AUD-020-API006, AUD-020-API007, AUD-020-API008).

A crash outside an assertion, a skipped test or another count needs investigation. The other findings are reproduced by the commands their report entries give.

## Changes after the audit

The fixes of AUD-020 and AUD-021 changed the public API of `stego-next`: the binary and ternary
coders take one `stc::Code`, the constraint height and the segment together, instead of two
numbers (AUD-021-API006), and `uerd::distortions` returns a `Result` (AUD-020-API008).
`rust-checks/src/lib.rs` was adapted so that it builds; every assertion is unchanged.

- `binary_embed_keeps_the_cheapest_path_when_mixed_sign_costs_overflow` builds
  `Code::new(1, usize::MAX)`, the height 1 and the single trellis of its old call.
- `ternary_embed_finds_an_embedding_among_large_costs` and
  `ternary_embed_carries_a_payload_at_tiny_uniform_costs` pass `Code::PRODUCT`: height 10 and
  128 message bits per segment, the values of their old calls.
- `uerd_distortions_do_not_panic_outside_the_plane` needs no change: it still requires that the
  call does not panic, and the call now returns `Err(CostError::Permission)`.

On the fixed code the four checks pass and the command exits 0.

Two checks of `study_checks.py` were corrected so that a fix can pass them; each still fails on
`aa81b0c` on its original assertion:

- `test_a_declared_frame_size_is_bounded_before_the_decode` declares 16,384 x 16,384 pixels
  instead of 12,288 x 12,288. The frozen Flickr list holds an original of 169 MP and phone sensors
  reach 200 MP, so the fix bounds a frame at 220 MP, and 151 MP is a legitimate size. The check also
  records a call of `fetch_photos.decode_check`, the decoder the fix uses instead of `decodes`;
  without that the check would pass whatever reached the decoder.
- `test_declared_rungs_carry_no_undeclared_writer_keys` builds its screening summary with the rule
  of section 4.4 (`ranked_summary`), because the declaration check now refuses a summary whose
  finalists do not follow from its own rows (AUD-020-API002). The rung edits it checks are unchanged.

