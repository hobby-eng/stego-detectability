# JPEG toolkit audit cross-check

This cross-check uses the 20 findings in the attached external report labelled AUD-012 and the 41 baseline findings and one follow-up regression in Kimi's completed AUD-013. The two reports overlap and use identifiers that also occur in older audits. The initial checkout inventory is recorded in `checkout-before.sha256`. All executions reported here used generated fixtures or existing public input manifests.

## External AUD-012

| Finding | Disposition |
| --- | --- |
| FUN001 | Standard J-UNIWARD is eligible under the agreed comparison. The optional A reference now reuses the same family. |
| BLD001 | Moved the historical v0/pm1 manifests into the audit record. Main packages use explicitly generated, validated manifests. |
| FUN002 | The writer requests the largest hidden record supported by the pinned core. The protocol now states its 8,192 coded-bit cap and 64-direction margin. |
| FUN003 | A capacity refusal for the selection map is a recorded unavailable outcome. D scores stay usable. E and S results without a map stay out of numerical estimates. |
| FUN004 | Screening training assigns one estimated pair per base profile and common photo. Sigma variants share this allotment. Missing random windows are handled within a profile. |
| FUN005 | Screening reads per-record distortion. The obsolete parameter sweep is excluded from the current deployment package. |
| FUN006 | Scene hashes apply EXIF orientation. The CPU stage invalidates old hashes before starting a new census. |
| API001 | Calibrated export is intentionally limited to sealed eligible checkpoints. The uncalibrated export remains available for diagnostics. |
| SEC001 | Managed execution remains blocked. An enforced whole-lifetime budget has not been demonstrated. |
| DOC001 | The external control remains deferred pending an approved corpus and rights record. |
| DOC002 | Updated the current protocol, runbook, package guide and reference entry point. Historical instructions remain dated in the audit record. |
| BLD002 | A deployment archive is published at a new path after its receipt is ready. Result archives use the existing final publication marker. |
| BLD003 | Current checks are identified separately from coverage measured on historical packages. |
| BLD004 | A stage requires a supplied hash-pinned wheelhouse and archives its exact lock. The production CPU and CUDA lock files are still external inputs. |
| FUN007 | Records the digest of the offline ImageNet weights and avoids recording the local path. |
| FUN008 | The exact edge slice is intentional. It keeps every visible block scoreable. Training crops are chroma-aligned. The release still needs edge-window parity fixtures across CPU and CUDA. |
| FUN009 | Resolves writer records by path and variant before counting capacity refusals. |
| ARC001 | Split writer argument processing from job execution. Kept the admission rule together under a documented length exception. |
| ARC002 | Added strict failure propagation in the relevant standalone checks. Recovery scripts with explicit status handling still require a separate shell-behaviour review. |
| DOC003 | The public summary accepts verified confirmation archives and writes only aggregate fields. Whole evidence archives remain private. |

## Kimi AUD-013

| Finding | Disposition |
| --- | --- |
| FUN001 | Same as external FUN002. |
| FUN002 | Reconciled the method with the agreed product path. The primary experiment includes the actual saved JPEG. Chroma adjustments from required length keeping are validated and counted. Luminance-only detectors still use their declared inputs. |
| FUN003 | Reconciles exposure by recorded digest, current manifest identities and archive object, then excludes known scene groups. A historical file without a digest or matching source identity cannot be matched to an arbitrary renamed copy remotely. |
| FUN004 | Uses exact pinned CLI capacity text and explicit verification and operational outcomes. The pinned CLI supplies no machine-readable error enum, so full typed categorization remains open. |
| FUN005 | The standard family remains eligible. The optional descriptive reference no longer adds a second family or accepts another method. |
| FUN006 | Cross-method comparison uses development A. Held-out confirmation is restricted to the preregistered winners, bands and rungs. A held-out superiority comparison would require its own future plan and fresh data. |
| FUN007 | Mode 2 now requires the classical chi-square and DCTR checks at both screening loads for its own profile as well as the later neural null. The assigned photos determine classical support. |
| FUN008 | Tuned full sigma candidates participate in screening. The untuned standard is already prespecified for the main comparison. |
| FUN009 | Equalized by base profile as in external FUN004. |
| FUN010 | Neural null receipts identify score bytes, checkpoint and recipe. The seal retains the checkpoint and receipt digests. |
| FUN011 | Scoring recipes include the shared grid and preprocessing code, and completed GPU scores are keyed to that recipe. |
| FUN012 | The benchmark and protocol specify FP32 with TF32 disabled for the study reference. Production CUDA timings remain to be measured. |
| API001 | Recompute the frozen scoring recipe before calibrated export. |
| API002 | Preserve the frozen threshold and refuse CPU ONNX export on disagreement with the sealed B decisions. Scientific B-threshold parity still requires the real cohort. |
| API003 | Use checked arithmetic at the ternary STC output. Debug and release regressions cover the coefficient extremes. |
| API004 | Validate costs, payload and tolerance, and bound the refinement iterations. |
| API005 | Reject invalid SCA pixel values, probabilities and quantization tables before producing features. |
| BLD001 | Stronger checks bind archive role, package identity and development seal. A fully independent inventory for every dynamically selected training artifact remains open. |
| BLD002 | The index requires source inventories, table and preparation records, ensembles and held-out control data when controls are declared. |
| BLD003 | Stage supervision and archive receipt both require a package identity recorded independently of the package on disk. |
| BLD004 | Verify imported artifact paths against writer-defined locations and reject symlink aliases. |
| BLD005 | Reject malformed finalized shard rows. A torn final append remains recoverable. |
| BLD006 | Report and figure commands require verified current evidence by default. Local previews are explicitly marked. |
| BLD007 | Added a portable current regression suite to the checkout and package. Continuous integration on a remote runner remains unverified. |
| FUN013 | Writer validation and readback failures have distinct outcomes. |
| FUN014 | The main population explicitly requires a three-component JPEG. Greyscale can be validated in a separate experiment. |
| FUN015 | Secondary pooling is chosen across both declared loads on A, before B calibration. |
| FUN016 | Corrected the diagnostic curve for accelerating gains and prefer the retained 10,000-photo run if present. |
| FUN017 | Targeted rows are bound to their census, scene file and analysis recipe. |
| FUN018 | Screening count shifts use visible complete blocks. |
| API006 | Use checked image dimensions and range-check each window before converting its coordinates. |
| API007 | The example rejects incomplete coefficient/cost values and unrepresentable or oversized inputs. |
| API008 | Report the overall and matched estimands separately. |
| API009 | Require source resolution for every requested roster input before writing a regenerated roster. |
| BLD008 | Exclude unassigned writer and paired-score rows from assigned totals. Record the out-of-plan rows separately. |
| BLD009 | A, B and test volume counts scene representatives. |
| BLD010 | Package output is immutable by filename. Result publication clears its marker before replacing the archive. Cross-host failure injection has not been run. |
| BLD011 | Native Linux x86-64 was checked in debug and release. Cross-target and fuzz verification remain open. |
| SEC001 | Validate archive and stage names before remote command entry points. |
| DOC001 | Calibrated exports require and include the supplied weights-licence record with its digest. The rights review is an external prerequisite. |
| ARC001 | Same as external ARC001. |
| BLD012 | Fixed the undefined variable in the checkpoint receipt. Scoring uses the same recorded checkpoint bytes as the recipe. |


## Change inventory

Paths in this table are relative to `studies/jpeg/`, except the root README.

| Files | Changes |
| --- | --- |
| Root `README.md`, `README.md`, `RUN.md`, `PROTOCOL.md`, `TESTS.md` | Updated the run instructions, study scope, numerical reference, control gates and distinction between current checks and historical coverage. |
| `server/DESIGN.md`, `server/RUNPOD.md`, `server/VAST.md` | Aligned package, operating and reporting instructions with the current entry points and handoff receipts. |
| `server/families.json`, `server/variants.json` | Retained the original bytes under `audits/json/legacy-families.json` and `audits/json/legacy-variants.json`. Active manifests come from the finalist generator. |
| `server/build_photo_list.py`, `server/census.py`, `server/scenes.py`, `server/cpu_stage.sh` | Reject incomplete roster regeneration, reconcile exposure aliases, normalize EXIF orientation for scene grouping and invalidate incompatible scene and census inputs. |
| `server/main_variants.py`, `server/reference.py`, `server/curve.py` | Reuse the standard eligible finalist for the optional comparison on A, select pooling on A and retain the intended 10,000-photo curve point. |
| `server/make_stego.py` | Request the pinned writer's largest supported hidden record, invalidate old hidden-policy resumes and record capacity, validation, extraction and writer failures. Independently check length and chroma counts. |
| `server/screen_variants.py`, `server/screen-variants.json`, `server/screen.py`, `server/screen_cnn.py` | Generate a null pair for each Mode 2 profile at both declared loads, count support against assigned photos, read writer distortion, exclude padding, balance sigma exposure and rank tuned full profiles. |
| `server/null_net.py`, `server/admit.py`, `server/seal.py` | Require classical and neural null evidence for Mode 2, bind checkpoint and recipe, and create the test-opening marker only after scorer preflight. |
| `server/dctr_judge.py`, `server/logs.py`, `server/confirmation.py`, `server/secondary.py` | Preserve DCTR on selection-map refusals, record absent E and S observations without a fake score, validate receipts and use dependency-bound score recipes. |
| `server/score_grid.py`, `server/train.py`, `server/control.py`, `server/targeted.py`, `server/export_model.py` | Share scoring and export preprocessing, bind ONNX to the recipe and frozen threshold, record weight provenance, correct FP32 documentation and invalidate stale targeted rows. |
| `server/import_share.py`, `server/pack.sh`, `server/pack_results.sh`, `server/science_index.py` | Validate imported artifacts and journal recovery, publish immutable package names, verify report inputs and retain external-control and dependency-lock evidence. |
| `server/run_stage.sh`, `server/gpu_stage.sh`, `server/confirm_stage.sh`, `server/fetch_results.sh`, `server/fetch_loop.sh`, `server/guard.sh`, `server/vast_offers.sh` | Check the package before stage supervision, validate transfer names, align receipt generations and tighten relevant shell checks. |
| `server/final_report.py`, `server/report.py`, `server/figures.py` | Verify evidence before reporting, use assigned-case denominators and scene representatives, report overall and matched comparisons, and mark local previews. |
| `server/rehearsal-kit/local_smoke.py`, `server/rehearsal-kit/test_regressions.py` | Exercise reports and figures, check that test rows remain absent, and add focused synthetic regressions. |
| `tools/stego-next/src/stc.rs`, `tools/stego-next/examples/sca_dctr.rs`, `tools/stego-next/examples/two_records.rs` | Guard integer and lambda boundaries, reject malformed numeric input and cover changed invariants with local tests. |

The two external audit records retain their original snapshot findings and are separate from this remediation. Independent code reviews caught the scoring receipt regression, missing map receipt handling and an archive regression with an open bracket. The remediation addresses those paths and uses one acknowledgement format for direct and supervised stages.

## Verification evidence

The deployment package manifest has SHA-256 `93d6c8d2c89a13730022c557e08777df520bb52dc82bd1b09aec33b78657fbb6`. The archive SHA-256 is `4d00a27df05ca9dace36bbdef1e4beb1f8a76f5b48af23f11ca0d53f049a685f`. All 99 packaged study files matched the checkout. All 84 archived stego-core files matched Git commit `36c96f79413c68cd19d9b9b5b8433ddfeb21ecf9`. The two historical main manifests retained their original byte hashes after relocation.

- The four input manifests passed source-roster verification. The checked tree parsed 46 Python files, 17 shell scripts and 10 JSON files.
- The Rust suite passed 65 tests in debug and 65 in release. Clippy passed across all targets with warnings treated as errors. The native SCA-DCTR fixture accepted valid input and rejected a zero quantization table, an out-of-range corner and an unrepresentable image size. It also refused negative and infinite probabilities and non-finite pixels. The pinned lab reproduced a genuine capacity refusal for a flat JPEG with keep2, and the scorer retained an unavailable-map outcome.
- Four checked-in Python regressions passed on the packaged source. Additional fixtures verified reference reuse, atomic opening of a synthetic test marker, retry after a torn shard append, rejection of unlisted report inputs, required classical null results at both loads, the increasing-gain curve case and coverage at odd block boundaries.
- The local export used the packaged exporter, ONNX 1.23.2 and ONNX Runtime 1.32.0. The maximum absolute score difference was `1.4901161193847656e-07` over the synthetic probes and two JPEG fixtures. The test wheels were verified against PyPI hashes and isolated from the research environment. [ONNX release](https://pypi.org/project/onnx/1.23.2/) · [ONNX Runtime release](https://pypi.org/project/onnxruntime/1.32.0/)
- The exact package completed a CPU smoke on five synthetic JPEGs. It passed seven write and extraction checks, CNN and D/E training and scoring, SRNet inference and seal verification. The seal opened no test plan. The score logs contained 12 A/B rows and the run wrote 13 figures with their CSV inputs. The B1 checkpoint and A/B rows matched the pre-refactor local run byte for byte.
- Kimi’s synthetic JPEG with trailing data was replayed on the exact package. The recovered message matched, file length remained equal, and two changed chroma coefficients were independently verified and recorded. This exercises the declared full product path.
- The independent review prompted fixes for the prematurely opened test marker, missing selection-map receipts, open-bracket archive publication, shard restart and report input checks. The final package build also caught and removed a stale import of the retired reference constant.

The Linux laptop's thermal guard paused the smoke as needed. The scientific corpus, CUDA training, provider lifecycle, held-out test, calibrated ONNX decision parity and independent completeness of the production archive remain unverified. Local validation provides evidence for the exact cases above. The primary scientific run and calibrated model distribution remain on hold.
