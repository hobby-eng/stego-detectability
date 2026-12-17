# JPEG study change journal

The [audit record](audits/0.1.0.md) contains the original findings and verdicts. These entries record subsequent changes and verification.

<a id="december-10-cross-check"></a>

## December 10 audit cross-check

This cross-check uses the 20 findings in the attached external report labelled AUD-012 and the 41 baseline findings and one follow-up regression in the completed AUD-013. The two reports overlap and use identifiers that also occur in older audits. The initial checkout inventory is recorded in `checkout-before.sha256`. All executions reported here used generated fixtures or existing public input manifests.

### External AUD-012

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

### AUD-013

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


### Change inventory

Paths in this table are relative to `studies/jpeg/`, except the root README.

| Files | Changes |
| --- | --- |
| Root `README.md`, `README.md`, `RUN.md`, `PROTOCOL.md`, `TESTS.md` | Updated the run instructions, study scope, numerical reference, control gates and distinction between current checks and historical coverage. |
| `server/DESIGN.md`, `server/RUNPOD.md`, `server/VAST.md` | Aligned package, operating and reporting instructions with the current entry points and handoff receipts. |
| `server/families.json`, `server/variants.json` | Retained the original bytes under [archived families](data/legacy-families.json) and [archived variants](data/legacy-variants.json). Active manifests come from the finalist generator. |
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

### Verification evidence

The deployment package manifest has SHA-256 `93d6c8d2c89a13730022c557e08777df520bb52dc82bd1b09aec33b78657fbb6`. The archive SHA-256 is `4d00a27df05ca9dace36bbdef1e4beb1f8a76f5b48af23f11ca0d53f049a685f`. All 99 packaged study files matched the checkout. All 84 archived stego-core files matched Git commit `36c96f79413c68cd19d9b9b5b8433ddfeb21ecf9`. The two historical main manifests retained their original byte hashes after relocation.

- The four input manifests passed source-roster verification. The checked tree parsed 46 Python files, 17 shell scripts and 10 JSON files.
- The Rust suite passed 65 tests in debug and 65 in release. Clippy passed across all targets with warnings treated as errors. The native SCA-DCTR fixture accepted valid input and rejected a zero quantization table, an out-of-range corner and an unrepresentable image size. It also refused negative and infinite probabilities and non-finite pixels. The pinned lab reproduced a genuine capacity refusal for a flat JPEG with keep2, and the scorer retained an unavailable-map outcome.
- Four checked-in Python regressions passed on the packaged source. Additional fixtures verified reference reuse, atomic opening of a synthetic test marker, retry after a torn shard append, rejection of unlisted report inputs, required classical null results at both loads, the increasing-gain curve case and coverage at odd block boundaries.
- The local export used the packaged exporter, ONNX 1.23.2 and ONNX Runtime 1.32.0. The maximum absolute score difference was `1.4901161193847656e-07` over the synthetic probes and two JPEG fixtures. The test wheels were verified against PyPI hashes and isolated from the research environment. [ONNX release](https://pypi.org/project/onnx/1.23.2/) · [ONNX Runtime release](https://pypi.org/project/onnxruntime/1.32.0/)
- The exact package completed a CPU smoke on five synthetic JPEGs. It passed seven write and extraction checks, CNN and D/E training and scoring, SRNet inference and seal verification. The seal opened no test plan. The score logs contained 12 A/B rows and the run wrote 13 figures with their CSV inputs. The B1 checkpoint and A/B rows matched the pre-refactor local run byte for byte.
- The AUD-013 synthetic JPEG with trailing data was replayed on the exact package. The recovered message matched, file length remained equal, and two changed chroma coefficients were independently verified and recorded. This exercises the declared full product path.
- The independent review prompted fixes for the prematurely opened test marker, missing selection-map receipts, open-bracket archive publication, shard restart and report input checks. The final package build also caught and removed a stale import of the retired reference constant.

The Linux laptop's thermal guard paused the smoke as needed. The scientific corpus, CUDA training, provider lifecycle, held-out test, calibrated ONNX decision parity and independent completeness of the production archive remain unverified. Local validation provides evidence for the exact cases above. The primary scientific run and calibrated model distribution remain on hold.

<a id="aud-014-and-aud-015"></a>

## December 11 remediation for AUD-014 and AUD-015

[AUD-014](audits/0.1.0.md#aud-014) and [AUD-015](audits/0.1.0.md#aud-015) describe their respective source snapshots. They share findings in writer provenance, JPEG preprocessing, null pairs, screening, controls and protocol wording. The records retain their original review status.

### Changes and dispositions

| Findings | Correction and scope |
| --- | --- |
| AUD-014-FUN001; AUD-015-FUN001 | The writer and window stages verify the retained JPEG, coefficient changes, map and source photo against writer receipts. A window index identifies its generated arrays. Resume checks the index, arrays, generation options and both writer inputs for a null pair. Preparation refuses older unverified caches. |
| AUD-014-FUN002; AUD-015-FUN002 | Colour input uses independent sampling factors and origins for Cb and Cr. Training anchors align with both chroma grids, and scoring uses the exact slice near the edge. The study rejects unsupported noninteger component strides in the census. Luminance-only whole-photo scoring needs no chroma geometry. |
| AUD-014-FUN003; AUD-015-FUN003 | Mode-2 null windows use the coin's selection map and compare the two written variants at the same coordinates. Identical inputs are omitted. Chroma-only modifications count for colour models. Luminance-only models require a luminance change. |
| AUD-014-FUN006/FUN007; AUD-015-FUN004/FUN005 | Screening features carry input and implementation fingerprints. Feature publication keeps the previous cache usable until a fully identified successor is published. CNN ranking is recomputed from saved scores and checked against the current window indexes and matched devices. The screening summary identifies its paired score archive. |
| AUD-014-FUN008; AUD-015-FUN006 | The external-control score receipt binds the scores, model and recorded photo order. Evaluation checks both models against the same ordered test cohort. The external corpus is still deferred. |
| AUD-014-FUN009/FUN010/FUN013; AUD-015-FUN007/FUN008/ARC001 | The standard `full` method is eligible under the same main admission rules. The optional pairwise comparison with it uses half A. A held-out superiority claim needs a prospectively declared comparison. The product writer uses STC height 10 and 128-bit segments. The obsolete sweep is outside the current launch sequence. The bracket checker recognizes the new window receipts and its evidence checks are split by purpose. |
| AUD-014-FUN011/API001; AUD-015 isolation | Development refuses pre-existing test scores, including targeted scores. Confirmation ignores appended test rows in the development digest only after checking the opening marker against the recorded seal. The seal binds training receipts and verifies their contents. The GPU stage requires the training parents, rung models and learning-curve runs before creating the seal. |
| AUD-014-BLD001/BLD002 | Torn helper records cause incomplete-shard recovery. The coordinator fences the old writer and recomputes the outstanding assignments from its own committed records. It retains the helper’s private tree for recovery evidence. Final reports reject conflicting duplicate writer records. |
| AUD-014-FUN004/FUN005; AUD-015-FUN009 | The report distinguishes writer I/O and cryptographic errors, explicit capacity refusals and ambiguous coder refusals. A verification failure before saving does not count as a written JPEG. The writer CLI currently gives the same coding reason for several underlying causes, so those results remain in their own category. |
| AUD-014-FUN012/FUN014/FUN015 and BLD005; AUD-015-FUN010/FUN011 | Missing numeric evidence keeps a requested rung open. Secondary reports record the bootstrap seed and calibrate on clean B across bands. Descriptive test summaries include band-specific decisions. Screening uses the resolution of one count if the reference has zero spread. Quality plot CSVs carry the actual plotted points. |
| AUD-014-API002/API003/API004; AUD-015-API001 | D/E reuse binds trainer code and version. Initial weights use immutable content addresses and are checked with their recorded model lineage. Calibrated export requires scoreable public JPEG fixtures. |
| AUD-014-API005–API008; AUD-015-API002 | Rust documentation describes model-generated wet directions, the J-MiPOD fallback tolerance and the AC limits. The NPY parser checks header, shape and byte-count arithmetic. The verification target matrix names the native platform used. |
| AUD-014-BLD003/BLD004/DOC001–DOC003; AUD-015-DOC001/DOC002 | Corrected transfer evidence, the D/E default, statistical wording and navigation. The public JPEG manifest has relative case paths and content hashes. The validation command accepts the local dataset root through `--public-root`. |
| AUD-015-SEC001 | The reported path interpolation in `vast_transfer.sh` already operates on absolute paths restricted by a character allowlist. Archive and provider identifiers are also restricted. The managed provider hold remains active. Live provider transport has no new verification record. |

### Verification on the remediation

- Parsed 46 Python files and syntax-checked 17 shell scripts. The source roster passed verification against four published manifests.
- Twenty Python regressions and nine J-MiPOD validation tests passed. A generated bracket retained standard J-UNIWARD as eligible and added its requested rung. Native Rust formatting, Clippy across all targets and the targeted AC-limit policy test passed.
- A separate run on the final window and screening code generated and reopened the JPEG artifacts. The unchanged window recipe reused the same receipt, a changed request for selection maps was refused, and a second screening pass reused the verified features. The coin and hidden cases selected identical window coordinates.
- The local pipeline processed five synthetic JPEGs and verified seven bit-exact write/read-back cases. The small CNN and both classical ensembles trained, and the pinned SRNet produced finite scores. The pipeline retained twelve A/B score rows, generated ten figures and their CSVs, and ended with `nothing_to_confirm`. No held-out scoring or opening marker was produced.
- During development, a source fingerprint change invalidated classical features from an interrupted rehearsal. A second run also exposed a new-directory CSV assumption. The corrected rehearsal completed, and the regression suite distinguishes initial window creation from the disappearance of previously completed windows.
- The final deployment's 185 manifest entries matched their members. Package identity `76c3ee8bfe8c51da2db193bfcb96af97aa5921180ba797c23b64100cc982a65d`. Compressed archive SHA-256 `06209dfe4eb5c60a9e1a301b9e6c41926468a9e0918bf183a2398a61d823966b`. The writer remains pinned to `36c96f79413c68cd19d9b9b5b8433ddfeb21ecf9`.

The final package adds the stage-completeness, shard-takeover and model lineage checks. Those paths passed syntax or focused regression checks. The development seal from the synthetic run was checked again with the final code.

### Launch status

The full eligible census, CUDA rehearsal, calibrated ONNX decisions, licensed external control and managed cloud lifecycle remain unverified. Paid launch, scientific confirmation and calibrated detector distribution remain on hold.

<a id="aud-016-remediation"></a>

## AUD-016 remediation

Work on the 0.1.0 JPEG study following the [11 December 2026 audit](audits/0.1.0.md#aud-016). The historical report remains bound to the source it reviewed.

### Changes by finding

| Finding | Change |
| --- | --- |
| FUN017 | Bind preparation to the source-archive receipts, preparation recipe, exact split, quantization tables and SHA-256 of all four coefficient arrays. Bind feature chunks, ensembles and CNN receipts to that generation. Before reuse or evaluation, verify the relevant bytes. |
| FUN001 | Record the declared URL and SHA-256 when fetching an unbound JPEG. A pre-existing file needs its download receipt, including when verifying an existing census. |
| FUN002 | Publish variant claims through an exclusive atomic link and compare competing requests to the authoritative claim. |
| FUN003 | Compare the scientific writer records for each photo and variant during shard merge and reporting. Only wall times are ignored. |
| FUN004 | Require the registered 4,000/1,000/5,000 BOSSbase split and 10,000 BOWS2 training images for production control. Recheck cohort and prepared identity at archive verification. |
| FUN005 | Keep the 1% primary false-alarm point. Below 1,000 clean B photos or 30 device groups, mark it inconclusive and keep the 5% point descriptive. |
| FUN006 | Reject duplicate public fixture basenames before exporting a detector. |
| FUN007, FUN008 | Document saved-JPEG read-back, writer outcomes and the role and precision of window maps. |
| FUN009 | Require closed intermediate rungs for all development finalists in the overall scope and each band before opening the test. |
| FUN010 | Validate the registered ladder, ordered intermediate rungs, variants, training and test declarations, and mandatory 0.2 control. |
| FUN011 | Require a coherent Mode 2 null twin and fail its null gate if the declaration is absent. |
| FUN012 | Derive the registered learning-curve family from the prescribed A-selection runs in both development and confirmation. |
| FUN013 | Report each method's assigned, matched, missing and refused counts alongside the common A cohort. |
| FUN014 | Break equal proposed loads with the worst judge's U. The margin and ROC-adjusted bound still govern rung decisions and the proposal guard. |
| FUN015, FUN016 | Clarify the archival sweep, the learning-curve diagnostic and the deferred rights status of the external control. |
| API001 | Validate tile and method names before writing; constrain real input and result paths and use exclusive staging files. |
| API002, API003, API006 | Use typed errors for invalid STC dimensions and non-bit input. Add error formatting and propagation support. |
| API004 | Limit the reflection and arbitrary-sigma implementation helpers to their validated internal callers. |
| API005 | Reject pixel inputs outside the finite range of the supported JPEG IDCT before calculating features. |
| API007 | Point crate metadata to bundled terms covering the DDE Lab adaptation. |
| BLD001 | Account for coding refusals and pre-save read-back failures and check that the disjoint outcomes sum to the assigned total. |
| BLD002 | Put the protocol in the package and archive. The independently retained package manifest binds the archived copy before acknowledgement and reporting. |
| BLD003, BLD004 | Describe the CPU-to-GPU stop policy and reproduce deployments from intact packages. Copy main declarations only during the main CPU stage and stop if the copy fails. |
| SEC001 | Restrict Vast transfer arguments to canonical paths below `/workspace` and check the remote paths before touching the destination's receipts or pruning. |
| ARC001 | Add a [parser fuzz target](tools/stego-next/fuzz/Cargo.toml) and its own lockfile. Release CI is outside the local test record. |
| ARC002 | Exercise DCTR and SCA-DCTR feature values against a Sealwatch DCTR vector and the independent NumPy implementation of SCA-DCTR. Include bin rounding checks. |
| ARC003 | Separate loading assessment features from screening orchestration and record the file-level size exception. The remaining conversion of supervised shell entry points to uniform strict mode is open. |
| DOC001–DOC003 | Update the audit links, current-writer description, null-gate notes and Flickr eligibility rules. |

The local CPU smoke runs the SRNet inference check in a child process so that its allocator is released before DCTR and SCA-DCTR run. Existing unreceipted first-download inputs must be reacquired from their registered URLs. Prepared external-control directories from the earlier schema require a fresh preparation. The current control roster remains deferred.

### Launch status

Hold the full experiment and calibrated model distribution pending full-corpus admission, CUDA training, ONNX decision parity on B, external-control rights and an enforceable provider budget covering compute, storage and transfer. The local checks use generated JPEGs. They provide no estimate of real-world detector performance or an admissible payload.

### Local verification

- Python passed 28 pipeline regressions and nine J-MiPOD validation tests. The parser accepted all 46 Python files and `bash -n` accepted all 17 shell scripts. The changed documentation's 121 local link destinations resolved.
- Rust passed 69 library tests and the SCA-DCTR example test in both debug and release on `x86_64-unknown-linux-gnu`. Formatting, all-target Clippy and rustdoc with warnings denied passed.
- The parser fuzz target completed 50,000 runs in one second (seed 2297227021) with AddressSanitizer on the native GNU target. It started with two synthetic files and produced no crash artifacts. The run used a 20-second cap and a 1,200-byte input limit.
- The deployment archive verified all 189 manifest entries, including the exact study protocol. Package identity `c1b3e2a08c6ca2274f58bb850ace9ff7ec0136948b2f624dff83c09cf5de8d2d`. Archive SHA-256 `e6ce3fc58a37ad4a09ad4d02d98965ab5aea5615396f6a0e80eeb9bab196ea8a`. The package records `stego-core` commit `36c96f79413c68cd19d9b9b5b8433ddfeb21ecf9`.
- The CPU rehearsal used five generated JPEGs, seven successful write and read-back records, FP32 EfficientNet-B0 training, an SRNet forward pass with the pinned checkpoint, and DCTR/SCA-DCTR training and scoring. It sealed the development evidence, produced ten figures with CSVs and returned `nothing_to_confirm`. All 12 detector score rows belonged to A or B. The final rehearsal seal SHA-256 was `cff908e7eabefddb8e177bf8044507f207a0560b3e928603621639a52fa5f46e`.

Independent reviews checked the external-control lineage and Rust boundaries. Follow-up changes bind the starting weights and control model and quality, preserve the producer's feature recipe across CPU/GPU environments, and bind ensemble reuse to feature-chunk hashes. The GPU stage discards stale completion evidence before evaluation. Rust follow-ups validate NPY scalar byte order, reject oversized tile payloads before allocation and check padding bits, weighted-feature allocation and extreme but representable STC multipliers.

Prepared-array receipts conservatively fingerprint the control source. Editing that source changes the preparation identity. The score comparison uses fixed synthetic cases and leaves full data, provider operations and calibrated ONNX parity outside the local verification.

ONNX and ONNX Runtime were absent from the local analysis environment. The thermal governor paused the final verification bundle 51 times. The run completed with a recorded peak CPU temperature of 100 °C.

### Source publication

The development snapshot includes the current pipeline, the frozen source manifests and their rights notes, the protocol, the synthetic rehearsal and the audit records. Git excludes the retired server rehearsal and its three fixtures, the earlier ad hoc test list, downloaded images, model files, transient output, deployment archives, provider receipts and credentials. The retired files remain available in the local checkout.

The repository README identifies version 0.1.0 as preliminary and unsuitable for production testing.

<a id="aud-017-remediation"></a>

## AUD-017 remediation

Work on the 0.1.0 JPEG study following the [16 December 2026 audit](audits/0.1.0.md#aud-017). The historical report remains bound to the source it reviewed (`dcb6437`). The protocol changes are recorded as the [amendments of 16 December 2026](PROTOCOL.md#amendments-of-16-december-2026) and wait for the freeze of protocol 3.10.

### Changes by finding

| Finding | Change |
| --- | --- |
| FUN001 | Give the shard index and count names of their own, so a variant's cap no longer replaces the shard count. `make_stego.py --check-plan` compares the joint writer log with the unsharded plan (exit 7: planned jobs without a record; exit 8: records outside the plan). The CPU stage runs it after merging the shares, and on a single pod, before any features; the first pod writes missing jobs once itself and checks again. A writer result retired for incomplete files no longer returns from a share's log at the next merge. |
| FUN002 | The census carries a `scene` column and quarantines a scene group spread over several devices of the training part, so the device cuts made later (assessment devices, network validation devices, null-test folds) keep a scene on one side. The screening list skips scenes of the common training list, and a larger training list skips the screening photos and their scenes. |
| FUN003 | The positive control at 0.2 needs the support a rung needs: 95 % of the assigned half-A photos matched and 30 devices. A rung held back by a missing control records why, overall and in each band; the development report prints the reasons of the whole cohort's rungs. |
| FUN004 | Every learning-curve run must have stopped on a plateau; otherwise there is no margin and no rung passes. The relaxed rehearsal mode keeps its exemption. An unreadable B1 validation record also gives no margin instead of stopping the analysis. |
| FUN005 | Every epoch trains on every pair, the last batch smaller when needed. `results.json` records the photos of the pairs used up to the chosen checkpoint (`photos.train`, `train_ids`), the photos with training windows (`photos.usable`) and the clean negatives used apart; the final report shows them side by side. |
| API001 | Main manifests need one positive integer training cap shared by every variant. An uncapped training selection leaves out the screening photos and their scenes. |
| API002 | Main manifests need exactly one standard J-UNIWARD finalist, `m1ju-full`, and refuse the retired `reference` and `judges` keys. Their remaining reads, in the pipeline and in the rehearsal bracket check, are removed. Not done: a check of the declared finalists against the screening decision, which the audit also recommended; the finalists remain as declared. |
| API003 | Intermediate rungs come only from the registered subdivisions of the original ladder (0.0141, 0.0316, 0.0707, 0.141) and only when a development record's own bracket (`add_rungs`, overall or in a band) requests them. `main_variants.py --extra` needs `--dev`, which `bracket.py` passes with the run's families. Each added rung keeps the SHA-256 of the record that requested it in the family's `added_rungs`; the manifest check refuses an intermediate rung without a well-formed entry. The check cannot tell a made-up digest: the record is in the results archive of its round. |
| DOC001 | The GPU scripts, the RunPod guide, the protocol and the trainer describe the fixed batch and the rerun with a smaller batch after running out of GPU memory. When the networks a decision reads (every finalist's rung networks, the mode-2 null networks and the registered curve family's curve runs) were trained with different batches, no rung passes: an otherwise passing rung becomes inconclusive. |
| DOC002 | Protocol section 5.1 separates the 46 upstream FloreView devices from the 42 unit keys in the list; section 9.3 counts 29,271 paths, reads a training expansion from the census and defines no external cohort. |
| DOC003 | The local decision record states the global B calibration rule. |
| ARC001 | Small readers and writers in `logs.py` close their files. Every `open()` in the server and rehearsal-kit modules, the archives that `np.load` and `zipfile` open, and the window tables of the feature and window writers now close explicitly. Short inline Python in the shell scripts still relies on process exit. |

A census written by the earlier code has no `scene` column and a narrower quarantine. Its recipe covers `census.py` and `base.py`, so the CPU stage stops at such a census until it and everything built on it are removed.

### Local verification

- The AUD-017 harness, unchanged, passed all 16 tests (exit 0; 13 failed assertions in 8 tests on `dcb6437`). It ran with `-X dev` and reported no unclosed file.
- `test_regressions.py` passed its 28 earlier tests and `test_study_rules.py` the 16 added for these fixes. Run as scripts, both fail on any unclosed file, their own or a server program's, and refuse `REHEARSAL_*` overrides. Mutated copies of the fixed code (shard count, plan exit statuses, scene filters and the quarantine key, control support, plateau, rung requests and their carry-over for each family, digest form and load type, records of added rungs that shrink or change, the merge of retired results and the joint log's precedence, the batch gate and the demotion of passing rungs inside the development analysis, overall and in a band, with its reasons and report line, the plateau check inside the margin, an unreadable validation record, a bracket round without the earlier records, the positive-integer cap, photos and negatives used in training up to the chosen epoch, the report's assignment column, line reading, unclosed files in the suite and in a child program) each failed a regression.
- Not covered by a regression: an interrupted share takeover, the stage scripts' shell paths (the first pod's fill-in run, a rerun after running out of GPU memory), and a comparison of two seeds' photo digests on real runs.
- Every server and rehearsal-kit module compiled, `bash -n` accepted every server shell script, and `source_roster.py` passed.
- Independent review rounds are recorded in the local working journal.

The checks use generated data on a CPU. They do not exercise real photos, CUDA training or a provider run.

## Flickr originals and download retries

Two launch blockers found on 8 December 2026 in the working notes and not covered by an audit finding. The protocol change is the [Flickr originals amendment](PROTOCOL.md#flickr-originals-16-december-2026), which waits for the freeze of protocol 3.10.

| Problem | Change |
| --- | --- |
| Flickr has answered anonymous requests for an original (`…_o.jpg`) with a reduced copy (about 1,024 pixels, no EXIF) since about 5 December. The fetcher accepted it, wrote a first-download receipt for it, and the census would have excluded every Flickr photo. Its download page (`photo_download.gne`) answered 429 and asked for the photo to be taken from its page when tried on 16 December, so it is no route for a script. | `fetch_photos.py` accepts a row that names a width and height only when the JPEG frame has them, in either orientation, and its EXIF names a camera make or model; the size alone would pass the copy of the 482 listed originals no larger than 1,024 pixels. Any other file fails as `not-original` and gets no receipt, and a kept file that fails the check is moved aside (`.not-original`), its receipt removed, before the photo is fetched again. The new `flickr_originals.py`, run where the originals are, first checks the lists against `source-roster.json`, then pins each original found by photo ID (complete, decodable, passing the same check): its row gets kind `upload`, its SHA-256 and size and nothing else, and the file is staged under the row's path for the photo volume. The list digest and the combined digest in `source-roster.json` follow, and `flickr_unpinned_sha256` records the digest of the list without its pins. The fetcher never downloads an `upload` row and reports a missing one as `not-uploaded`. |
| `curl --retry-all-errors` retried a 404 or 410 five times inside each of three attempts, minutes per removed photo and pass. | curl tries timeouts, refused connections and HTTP 408, 429, 500, 502, 503 and 504 again (honouring Retry-After); the fetcher tries other network errors, other 5xx and files that fail their check again. A 404 or 410 or a redirect to Flickr's "photo unavailable" image (`gone`) and any other 4xx fail at once. `fetch-report.json` gives each failure's reason and their counts; the CPU stage prints the counts with `PHOTO DOWNLOAD INCOMPLETE` and makes no further pass when every failure is permanent. The 1 % limit on missing photos is unchanged. |

### Local verification

- `test_photo_sources.py` (11 tests, synthetic JPEGs, no network) covers the retry classes and the "photo unavailable" redirect, copies of the wrong size or without EXIF camera tags and a rotated original, a reduced copy kept with an old receipt, EXIF in both byte orders, pinned uploads in the fetcher and in `source_roster.checked_photo`, the report's reasons, and `flickr_originals.py` on a synthetic server folder: pinned and left-out rows, staging and its rerun, the roster digests, lists that differ from the roster, a row changed beyond its pin, a run stopped between the list and the roster, a pinned original that changed and a copy that differs. Run against the fetcher of `dcb6437` all 11 fail; each of 30 mutated copies of the new code fails at least one test.
- Not covered: the CPU stage's shell loop that skips further passes, the real Flickr originals (they are on an external disk, not on the computer where this was written), the pinned count, and the behaviour of Flickr's servers, which answered 502 for the listed original and for `robots.txt` on 16 December; whether a removed photo still redirects to the "photo unavailable" image was not checked.

### Still to do before a launch

1. On the computer with the originals, run `python3 -I studies/jpeg/server/flickr_originals.py --originals DIR --stage STAGE --check`, then without `--check`, with STAGE on the same disk so that the files are linked, not copied. Review and commit the rewritten `photos-flickr.jsonl` and `source-roster.json`.
2. Decide what happens to the Flickr rows without a held original (about 2,585). As they are, they fail as `not-original` or `gone` and stop the CPU stage at the 1 % limit unless `ALLOW_PARTIAL=1` is set.
3. Measure the photos the AUD-017 scene rule removes from FloreView (`scenes.py` and the census on its photos) before the census is frozen.

## AUD-018 remediation

Work on the 0.1.0 JPEG study following the [17 December 2026 audit](audits/0.1.0.md#aud-018) of `9e01047`. The protocol changes are the [amendments of 17 December 2026](PROTOCOL.md#amendments-of-17-december-2026), which wait for the freeze of protocol 3.10.

### Changes by finding

| Finding | Change |
| --- | --- |
| FUN001 | `flickr_originals.py` no longer approves a Flickr list by its pin-free projection. Before it writes a list, the roster announces that list's SHA-256 (`flickr_pending_sha256`), and the last write removes the announcement. A rerun accepts a list that differs from the roster only when it is byte for byte the announced one, so an edited, rebound or removed pin, or a roster with a wrong combined digest, stops the run before it writes anything. A pinned original missing from the disk or changed there stops it as before. |
| FUN002 | `build_photo_list.py` lists the 46 VISION replacements (`vision-nat-replacements-2026-11-15`) with their source URLs and refuses to write a list that leaves out any photo of the frozen `photos.jsonl`. |
| SEC001 | No response is read past its limit: curl gets `--max-filesize` (the listed size, the requested ZIP range, or `MAX_PHOTO_BYTES`, 256 MiB, for a row without a size); the fetcher also stops curl once its file passes the limit, which a curl older than 8.4 does not do for a response without a length, and a file left larger is removed. Such a response fails as `too-large`, which is not tried again. A ZIP member is inflated at most one byte past its listed size, a truncated deflate stream fails, the CRC is computed in chunks and `jpeg_header` does not read a file larger than the limit. |
| API001 | The probes read their fixtures through one reader (`examples/support/fixture.rs`): a shape outside 1 to 200 million coefficients is an error before any allocation, and memory grows with the coefficients actually read. The 144-byte fixture of the audit now ends in an ordinary error. |
| API002 | The development record that requests an added rung is kept beside the declarations as `requests/SHA-256.json`. `main_variants.py` writes it, and carries the earlier records from beside `--families-in`; the manifest check resolves every `requested_by` to a kept record that requests that load for that family, overall or in a band. `pack.sh` packs the folder. The main CPU stage accepts a kept record only when it is the work folder's current `admit-dev.json` or a record an earlier round already kept there, so a record from another run or a made-up one is refused; it then copies the folder into the work folder, the only way records enter it, and the seal fingerprints it and checks the declarations with it. |
| API003 | `main_variants.py --screening SUMMARY` names the summary's SHA-256 in every family and accepts exactly its finalists: the two Mode 1 J-UNIWARD finalists, the J-MiPOD finalist, the Mode 2 finalist when its null test passed at 0.02 and 0.05, and standard J-UNIWARD. A summary without its J-MiPOD finalist is not final. `pack.sh` requires `SCREEN_SUMMARY` for a main package, the main CPU stage checks the declarations against `$WORK/screening/screen/summary.json`, and the seal does so before a confirmation. Bracket rounds keep the families' summary. |
| API004 | Each worker writes the CA bundle to a file of its own and publishes it whole, so workers that create it together all get it. |
| API005 | `scenes.py` keeps the distance 8 (`SCENE_DISTANCE`) and refuses one outside 0 to 64; the census refuses an inventory made with another distance or naming none, and the CPU stage's reuse check reads the same constant. |
| API006 | The writer refuses variants that share a name, in one manifest or across the comma-joined ones, before it plans or writes. |
| API007 | The probes spread their positions with 128-bit arithmetic (`spread`), which gives the same positions on every pointer width. |
| API008 | Binary STC refuses a NaN or negative infinite cost as an input error; positive infinity still marks a wet element. |
| BLD001 | Staging verifies the pinned SHA-256 of the staged file whether it was linked or copied, and of an existing link to the same file, before any list is written. |
| BLD002 | Staging removes a leftover `.part` file before anything else, also when the target is already a link to the original. |
| BLD003 | The fuzz target also reads the probes' fixtures and spreads positions. [TARGETS.md](../../docs/audits/TARGETS.md) records the crate's targets, runners and fuzz budgets. |
| BLD004 | The fuzz manifest pins `libfuzzer-sys = "=0.4.13"` and carries the crate's lint tables; its lockfile is unchanged. |
| ARC001 | The scene-isolation test asserts the protocol's training list of 10,000 photos instead of skipping when it differs. |
| ARC002 | The Rust comments describe the two merged implementations as A and B, the server scripts, messages and the curve record (`decide_20000`) state the decisions to record without naming who makes them, and the older notes of this file name no reviewing agent. |
| DOC001 | The run guide pins and stages the Flickr originals before the screening package, and the pipeline reference separates pinned Flickr originals from first-download receipts. The provider guides and READMEs package main and bracket deployments with `SCREEN_SUMMARY` and upload the `requests/` folder of a bracket. |

AUD-011-FUN002 (σ variants receive a third of a candidate's training pairs in the screening network) reproduces and stays open: equal exposure changes what the screening network trains on and its GPU time, a decision of its own.

### Local verification

- The AUD-018 harness passes 14 of its 15 tests; the one left is AUD-011-FUN002. Five of its checks were corrected so that a fix can pass them, as its README records; each still fails on `9e01047`. Its Rust checks pass 2 of 2.
- The AUD-017 harness, unchanged, still passes all 16 tests.
- `test_photo_sources.py` passes 17 tests, `test_study_rules.py` 20 and `test_regressions.py` 28. The synthetic end-to-end smoke (`local_smoke.py` with the pinned `stego-lab`) passed. The Rust crate passes `fmt`, Clippy with `-D warnings` in both profiles on all targets and the fuzz crate, and 74 tests with Rust 1.99.1; the fuzz target ran 6,052,244 inputs in 301 seconds without a crash.
- Not covered: the stage scripts' shell paths that copy `requests/` and pass the screening summary and the work folder, a packaged main stage end to end (the package needs the SRNet weights, which are not on the computer where this was written), and the real Flickr originals.

The checks use generated data on a CPU. They do not exercise real photos, CUDA training or a provider run.

## Follow-up review of 17 December 2026

An unfinished review of `3c00ea4` left a list of suspected defects and no report. Each was checked on its own; one, about trailing bytes in the probes' fixture reader, does not hold (the reader refuses a trailing byte, and a test shows it), and path aliases do not occur in the frozen lists. The rest are fixed:

| Problem | Change |
| --- | --- |
| The finalist check trusted the screening summary's own fields: a summary with no, one, a repeated or three Mode 1 finalists, with keep2 or full, or with a J-MiPOD finalist on another profile, was taken as the decision. | `screened_finalists` refuses a summary whose finalists break the rule of section 4.4: two distinct Mode 1 finalists other than keep2 and full (a σ variant of full competes), the J-MiPOD finalist on one of their base profiles, and a Mode 2 finalist of the binary coder. |
| Binary STC reported a feasible embedding infeasible when the finite costs summed past `f64::MAX`; `columns` panicked for a count no vector can hold. | When the cheapest path itself sums past `f64::MAX`, the embedding is repeated with every cost divided by a power of two, which is exact for normal costs; otherwise nothing changes. The count is refused as an input error, and an allocation the system refuses as out of memory. |
| The fetcher fully decoded a Flickr file before refusing it for its size or missing EXIF. | The size and EXIF check comes before the decode. |
| The fetcher looked at a transfer once a second. | It looks ten times a second; with a curl older than 8.4 a source can still write past the limit what it sends in that time, and the file is removed before anything reads it. |
| `guard.sh` left the processes its command started running after the command ended. | It stops what remains in the command's process group. |
| The J-MiPOD comparison's source identity left out the shared fixture reader. | `examples/support/fixture.rs` is part of it. |
| Photo paths were checked only for being distinct strings. | The roster check refuses a path that is absolute or has an empty, `.`, `..` or backslash part, and a path listed twice. |
| `two_records.rs` took the absolute value of an `i16` that may be `i16::MIN`; `wikimedia_list.py` named who set its size limit. | `unsigned_abs`; the docstring states the limit and its date. |

### Local verification

- `test_photo_sources.py` 18, `test_study_rules.py` 22 and `test_regressions.py` 28 tests pass; the J-MiPOD validation tests pass 10. The Rust crate passes `fmt`, Clippy with `-D warnings` in both profiles and 74 tests with Rust 1.99.1. The AUD-017 harness passes 16 of 16 and the AUD-018 harness 14 of 15 (AUD-011-FUN002 stays open).
- An independent review found no Medium or High problem; its one Low, an earlier rescaling that could tie tiny costs, led to the power-of-two retry above.
- Not covered: a curl older than 8.4, and the guard under real heat.

## Documentation structure

The prelaunch audits and the December 10 follow-up share one report and one JSON companion. The repository README links directly to the Python pipeline and Rust research helpers. The JPEG third-party notice is now beside the protocol and run guide.

The run guide lists the synthetic rehearsal and the scientific stage order, with the expected output files and the checks that bind the writer settings to the run.
