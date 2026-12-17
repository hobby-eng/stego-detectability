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

The full audit report separately records the passing project suites, native builds, numerical oracles, fuzz campaign and integration smoke. Those results do not make the failing expectations above pass.
