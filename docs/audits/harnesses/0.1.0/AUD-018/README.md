# AUD-018: JPEG study integrity checks

These checks exercise the JPEG study at `9e01047010cb0216c95efd1b4c573db5689589aa`. Read the [findings](../../../../../studies/jpeg/audits/0.1.0.md#aud-018) before interpreting the failures. The fixtures are synthetic; no scientific test is opened and no result about real detector accuracy is inferred.

## Inputs and environment

Run from the repository root on Linux x86-64 with CPython 3.14 and Rust 1.99.1. Use the audit's hash-pinned Python environment with NumPy, SciPy, Pillow, jpeglib, PyTorch, torchvision, timm and sealwatch. No original photographs, provider account, GPU, network access or writer is needed. The J-CRFW probe is built from the reviewed crate.

```bash
py=/path/to/hash-pinned-audit-python
crate=studies/jpeg/tools/stego-next
audit=docs/audits/harnesses/0.1.0/AUD-018
export CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
cargo +1.99.1 build --manifest-path "$crate/Cargo.toml" --locked --offline --example jcrfw_probe
"$py" -IB "$audit/study_checks.py"
cargo +1.99.1 test --manifest-path "$audit/rust-checks/Cargo.toml" --offline -- --test-threads=1
```

Leave all `REHEARSAL_*` variables unset. The Python checks create temporary JPEGs, JSON records, source lists and files. The Rust checks use only public API inputs. The probe fixture has an impossible declared layout and must not be run without the harness's bounded process environment on a production host.

## Expected result on the reviewed snapshot

`study_checks.py` runs 15 tests and exits 1 with 15 failed assertions and no test errors. Every assertion states the required behavior; the reviewed code demonstrates the defect instead. A crash outside an assertion, a skipped check or a different count needs investigation. The tests cover:

| Area | What the fixture proves on the reviewed snapshot |
| --- | --- |
| Flickr pins | An edited `upload` can be rebound to another JPEG or removed, after which the tool approves and rewrites the roster. Hard-link staging also succeeds with bytes that differ from its digest and leaves a stale `.part` on an otherwise clean rerun. |
| Download bounds | A ZIP member declared as 64 bytes inflates an 8 MiB payload before rejection, with about 22 MiB of traced Python allocations. Two synchronized CA-bundle creations raise `FileNotFoundError` in one worker. |
| Declaration integrity | Any 64-hex-character `requested_by` passes without a matching development record. `keep2`, which the screening excludes from finalist ranking, passes finalist validation. |
| Input contracts | Negative scene distance exits 0, duplicate variant names pass the writer's plan check, and the VISION replacement directory and its URL mapping are absent from roster regeneration. |
| Rust boundaries | The 144-byte J-CRFW fixture panics with `capacity overflow` instead of returning a normal error. |
| Regression adequacy | Changing the production training-list constant makes the scene-isolation regression skip. A base profile and two σ alternatives receive four fitting rows each while an unrelated candidate receives twelve, reproducing the earlier AUD-011-FUN002 finding. |
| Documentation | The manual run omits the pinned-originals tool and the pipeline reference still assigns every Flickr row a first-download receipt. |

`rust-checks` runs two tests and exits 101: the finite positive control passes, while `NEG_INFINITY` produces `Err(Infeasible)` instead of the required `Err(Input)` for a non-finite cost.

## Corrections

The SHA-256 values in the report are those of the harness as audited, which the commit that records AUD-018 holds. Five checks were corrected afterwards: four could not pass whatever the fix, and the finalist check could pass only by refusing every declaration that names no screening summary. Each still fails on the reviewed snapshot:

- `test_successful_hardlink_staging_matches_the_pin` asked a staged file to have a digest that no file has. It now requires staging to stop and leave no target.
- `test_an_existing_pin_cannot_be_rebound_to_other_bytes` and `test_an_existing_pin_cannot_be_silently_removed` compared the files after the run with those before the check's own edit of the list. They now require the tool to write nothing: the edited list and the approved roster stay as they are.
- `test_a_profile_excluded_from_screening_cannot_become_a_finalist` generated and checked the declaration without the screening summary it must be compared with. It now names a synthetic final summary in the declaration, checks the declaration against that summary, so that only the finalists can differ, and refuses an exit caused by an unknown argument.
- `test_writer_plan_refuses_duplicate_variant_names` required the same plan check to succeed and to fail. It now runs the plan check with distinct names as a control and requires the duplicate names to be refused.

On the remediated code, 14 of the 15 checks pass; the remaining one reproduces AUD-011-FUN002, which stays open. Both Rust checks pass.

The full audit report separately records the passing project suites, native builds, numerical oracles, fuzz campaign and integration smoke. Those results do not make the failing expectations above pass.

## Changes after the audit

- 18 December 2026, after the AUD-020 and AUD-021 remediation: `rust-checks/src/lib.rs` passes the
  height and segment of its calls, 1 and 1, as one `stc::Code` (the coders' new parameter type,
  AUD-021-API006); the assertions are unchanged. In `study_checks.py`,
  `test_added_rung_record_digest_must_resolve_to_a_request` gives its development record the rung
  statuses that request 0.0141 (pass at 0.01, fail from 0.02), because a record's `add_rungs` must
  now follow from its own statuses (AUD-020-API003); the digest check it makes is unchanged. On the
  remediated code the harness passes 14 of its 15 tests (AUD-011-FUN002 stays open) and the Rust
  checks 2 of 2.
