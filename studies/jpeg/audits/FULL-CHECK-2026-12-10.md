# December 10 follow-up code and command review

## Scope and decision

This review covers the 0.1.0 development checkout, including the JPEG Python pipeline, deployment and transfer scripts, the Rust research crate, and the documentation and manifests used by those programs. The starting inventory covered 145 non-ignored files. The SHA-256 of its sorted file-hash list was `9ddb1ed3fb2b223e43c1f6032d2399e3314943deb7610099aa9d2ae1d02ea361`. No Git commit was present at the start of the review. The external audits retain the findings and source fingerprints from their own snapshots.

The launch decision remains on hold. The tests used synthetic files and local CPU execution. Scientific confirmation, the use of calibrated thresholds in products, and destruction of the original results volume remain pending.

## Changes

| Area | Files | Change |
| --- | --- | --- |
| Hardware selection | `source_roster.py`, `watch.sh`, `gpu_stage.sh`, `screen_gpu.sh`, `confirm_stage.sh` | Use the device count reported by PyTorch. Reassign workers using the inherited CUDA mask's identifiers, including GPU UUIDs. Test an FP32 operation on each visible GPU during preflight. Require explicit CPU opt-in. End the development stage when a scoring job fails. |
| Stage inputs | `run_stage.sh`, `cpu_stage.sh`, `make_stego.py`, `scenes.py`, `census.py` | Validate stage names, archive names, worker counts and shard indices. Use the configured volume for local work and its status. Query free space for the configured work directory. Record the corpus digest in the scene cache and require three-component JPEGs in the census. |
| Development and confirmation | `admit.py`, `seal.py`, `bracket.py` | Record the input fingerprints and the bootstrap seed with the development result. Reject a changed calibration before sealing or confirmation. Accept an unavailable score as an inconclusive outcome after verification of the sealed job receipts. Require both declared pooling loads and all required seeds. Check CNN and D/E scoring and training generations before test access. Preserve the standard-method comparison flag when extending the bracket. |
| Training and scoring | `train.py`, `dctr_judge.py`, `dctr_fast.py`, `score_grid.py`, `export_model.py` | Bind CNN weights, training inputs, metrics and half-A scores in a completion receipt. Bind D/E checkpoints to their training receipts and verify the native feature output. Set the specified D/E default of 10,000 photos. Reject invalid scoring options and create the export model directly on CPU. |
| Result publication | `main_variants.py`, `science_index.py`, `pack.sh`, `pack_results.sh`, `fetch_results.sh` | Check the result against a separately retained deployment manifest. Require the declared corpus and trained models. Determine the required learning-curve artifacts from the chosen family and validation records. Verify the exact tar membership and contents before publication and before acknowledging a transfer. Restrict result extraction to expected regular files and keep test evidence out of development publications. |
| Input recovery | `merge_shards.py`, `wikimedia_list.py` | Reject conflicting or malformed shard records. Make the Wikimedia builder's local import work with isolated Python. |
| Rust arithmetic | `tools/stego-next/src/stc.rs` | Detect path-table size overflow and handle a failed allocation. Continue the multiplier search until it reaches numerical precision, including at the large cost scale in the regression fixture. |
| Tests and operations guidance | `rehearsal-kit/test_regressions.py`, `RUN.md`, `README.md`, `VAST.md`, `RUNPOD.md` | Cover CUDA masks, missing or changed archive inputs, unsafe tar members, and changed calibration before sealing. Document the package identity, manifest sidecar, and limits of the historical provider examples. |

## Code and command coverage

| Area | Paths reviewed | Evidence |
| --- | --- | --- |
| Dataset, writer and codecs | Roster builders and downloaders, `census.py`, `scenes.py`, `make_stego.py`, `windows.py`, `stego-core.rev` | Static trace through source identities, exposure and scene groups, JPEG I/O and the close/reopen path. Exact source-roster verification and synthetic file processing. |
| Learning and inference | CNN and classical screening, training and scoring, null and control checks, export | Static trace of training data, numerical preprocessing, model and scoring artifacts, and calibration. CPU and ONNX tests are limited to the configurations stated below. |
| Science | Pooling, admission and bracket, confirmation, targeted and secondary analysis, reference, report and figures | Static trace of A/B/test access and result generation. The regression breaks the recorded B scores before sealing. |
| Packaging and operations | All shell scripts, Python archive and import tools, published command examples | Syntax checks for 17 shell files. Local execution of package build, archive publication, retry and download paths. Provider transport checked with local command doubles. The historical server rehearsal exits before its archived command examples. |
| Rust crate | `src/`, `examples/`, `validation/`, Cargo manifest and lock | Static review of numerics, STC, input parsing and cross-target assumptions. Native Linux x86-64 checks only. |
| Data and guides | Manifests, policies, protocol, provider guides and versioned audit records | Parsed 10 JSON files and 29,298 records in six JSONL files. The four source manifests contained 29,271 rows. Historical evidence and dormant provider commands were read as records. |

## Executed checks

- Parsed 46 Python files and syntax-checked 17 shell scripts. Invoked 34 Python command-line interfaces with `--help` under isolated Python. Verified the four source manifests against the frozen source roster.
- Exercised local CPU opt-in and the required-CUDA failure path. Unit tests simulated unmasked GPUs and inherited ordinal and UUID masks. No physical CUDA device was available.
- Ran a stage that failed once, retried and completed. Verified its attempt count, outcome, and restart behavior. Checked stage-name rejection, the managed execution hold, and exit-code propagation from the thermal guard. Sending TERM to the local supervisor killed and reaped its child and recorded exit 143. Changing the local volume moved the work path used by the closed-stage guards.
- Published a synthetic diagnostic archive with a space in an artifact name. Verified its members and hashes. Fetched the archive, verified the acknowledgment and repeated the fetch using local SSH and SCP doubles. Exercised all three Vast offer query roles and direct SSH response parsing with a local CLI double. The locally installed Vast CLI 1.11.0 accepted the relevant command help queries. A separate fixture added a bracket rung, retained the standard-method comparison, and packaged the finalist declarations. Packaging refused the same declarations when the screening follow-up manifest was absent. RunPod and Vast service behavior was not exercised.
- Ten Python regressions and nine J-MiPOD validation tests passed on the changed code. Further exact-package results are recorded below.

## Open findings and evidence gaps

| Priority | Area | Remaining work or evidence |
| --- | --- | --- |
| Launch blocker | Provider lifecycle | The managed stages enforce a local hold. The whole-lifetime budget still needs independent enforcement across compute, storage and transfer. Actual remote startup, monitoring, interruption, stop and billing behavior remains untested. |
| Launch blocker | Production data | Verify the complete eligible corpus, scene/device allocation and required coverage at the calibration and test operating points. The external control corpus remains deferred. |
| Medium | Writer and feature reuse | Some window and screening caches still use path-derived names or presence checks without a per-file identity. Confirm restart consistency for replacement JPEGs, partial cache writes and old aggregate screening outputs. |
| Medium | Screening and null evidence | CNN ranking checks that score files cover the same assessment paths. It still needs to recompute the ranking values from the saved per-case scores. Review the paired window joins used by the neural null test. |
| Medium | Analysis and reporting | Verify targeted and secondary denominators after per-band test output. The quality summary CSV needs all numeric inputs needed to redraw its plots. Establish a separate frozen plan before using the test to claim superiority of a modification. |
| Medium | External control | The currently deferred control needs a verified score order and a paired resampling check before activation. |
| Medium | Reference reporting | The standard method can compete in the registered main comparison. A separate reference-test result requires its own approved sealed scoring plan. |
| Medium | Resume and export | Review resume identities for changes in batch sizes or backend. An ONNX CPU score comparison does not establish threshold agreement for a calibrated detector on a representative JPEG set. |
| Medium and low | Rust and compatibility | The Rust audit found further boundary cases in example input arithmetic, intermediate indices on 32-bit targets and the interpretation of the wet-paper rank estimate. Native x86-64 test results do not cover these targets or the full parameter domain. |
| Low | Operations documentation | Historical runbook recipes include hardware and provider assumptions. Provider-side transfer and observer helpers assume the remote mount is at `/workspace`. Current launch instructions need verification on that deployment after the managed hold is lifted. |

The audit used no paid GPU resources. No scientific test was opened.

## Package identity and independent review

The SHA-256 of the sorted checkout file-hash list before adding this review was `6149583447e2b1cc553157032b362a39ee8f6a474725c3ce7c760f3a59d04907`. The final deployment package identity was `0708ba94e78a5f54f99942a805a5b72a66a1dc356278acdff2e87aff908dc3ba` and the compressed archive SHA-256 was `6b50a2be4761eab519ce04e4822baf345f0dc8a5023c1d8bd09273ca025704b8`. Its manifest verified after extraction. It pins stego-core commit `36c96f79413c68cd19d9b9b5b8433ddfeb21ecf9`.

Independent reviewers examined the dataset and statistics, learning and model export, archive and operational paths, and Rust implementation. A follow-up scientific review found three issues in the first patch. Confirmation now defaults to the recorded seed, the seal checks that CNN scores identify the checkpoint and that both scoring and training receipts match each D/E ensemble, and altered learning-curve support is limited to marked rehearsals. A local CLI replay with development seed 23 rejected an explicit seed of 24, accepted the recorded seed when no seed was passed, and refused to replace a completed decision. The replay wrote no test opening marker. The reviewer verified that stale D and E receipts stop confirmation before creating the opening marker. The reviewer also checked CPU and GPU screening evidence without site packages and confirmed that a changed checkpoint was rejected.

Rust formatting and Clippy with warnings denied passed. The research crate passed 66 tests in debug and 66 in release on x86-64 Linux. Its Rust sources and examples match the final package byte for byte.

## Synthetic pipeline outcome

Five generated JPEGs produced seven written files with bit-exact recovery through the pinned writer. The rehearsal trained the small EfficientNet model, exercised the pinned SRNet checkpoint, and trained both classical ensembles. The initial launcher ended with status 143 after writing the D/E weights and score files. The resumed scorer found no missing assignments. Read-back found eight A scores and four B scores. The final package ran the analysis, verified the seal, returned `nothing_to_confirm`, and generated ten plots with ten corresponding CSV files. No test score or test opening marker was present.

The training binaries and the model, writer, and scoring code used before resuming matched the final deployment package. The last patch changed the seal, the archive index and their regression tests. Those files were checked on the final package through the resumed analysis, the package and archive tests, and the independent seal review.

The final package also exported the synthetic model to ONNX. The largest absolute score difference from PyTorch was `1.4901161193847656e-07` across the generated probes and two JPEG fixtures. This comparison used the CPU export without production thresholds. CUDA behavior, a representative operating-point comparison and cloud lifecycle remain unverified.
