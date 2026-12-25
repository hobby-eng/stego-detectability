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

<a id="aud-020-and-aud-021-remediation"></a>

## AUD-020 and AUD-021 remediation

Work on the 0.1.0 JPEG study following the [AUD-020 audit](audits/0.1.0.md#aud-020) of `aa81b0c` and the [AUD-021 audit](audits/0.1.0.md#aud-021) of `4c1d0aa`. The protocol changes are the [amendments of 18 December 2026](PROTOCOL.md#amendments-of-18-december-2026), which wait for the freeze of protocol 3.10. Open tasks that need a local machine or a project decision are in the repository's [TODO.md](../../TODO.md).

### Changes by finding

| Finding | Change |
| --- | --- |
| AUD-020-SEC001 | The report gate no longer trusts an index an archive brings. `science_index.py` refuses a member named `science-index.json` or another role's `MANIFEST-*.sha256`, removes any index before it unpacks or checks, and refuses a work folder without the index it wrote itself. `final_report.py` and `figures.py` take the expected package identity and, for a confirmation, the development seal (`--expected-package` and `--expected-seal`, or `EXPECTED_PACK_IDENTITY` and `EXPECTED_DEV_SEAL`), and refuse an archive of another package or seal. |
| AUD-020-SEC002 | Every photo's frame header is read before any decode, by a walker that streams the header segments: only baseline, extended sequential and progressive Huffman frames with one frame header and at most 220 million pixels (`MAX_PHOTO_PIXELS`; the frozen Flickr list's largest original has 169 MP) are decoded. Others fail as `unsupported-frame` in the fetcher, the census and the scene hashes. The decode check runs in a child process under a 4 GiB address-space limit. |
| AUD-020-SEC003 | `result_members` accepts only regular, non-sparse members whose sizes add up to no more than the archive, and a manifest of at most 64 MiB; unpacking checks each member's size. Before tarfile opens an archive, its raw headers are walked: a pax header (types x and X) or GNU long name over 64 KiB, a global pax header and a sparse member are refused, and pax records are parsed as tarfile parses them, padding included, with a size record refused, so that the walk sees every header tarfile reads. |
| AUD-020-SEC004 | `fetch_results.sh` no longer runs `sha256sum -c` on receipts the archive supplies; the scientific check reads the receipts under fixed names. |
| AUD-020-SEC005 | The IMAGINE CA bundle has a bare name. `openssl verify` checks the pinned intermediate against the system store before the bundle is written, and the bundle is named by the digest of its inputs, so a change of either rebuilds it. The pinned file must hold exactly one certificate, since curl would trust every one. |
| AUD-020-SEC006 | `source_roster.verified_manifest` checks every list path. `flickr_originals.py` checks the paths before it approves a list and resolves each staged file under the stage folder. |
| AUD-020-SEC007 | Variant, family and profile names must be plain path components (`screen_variants.plain_name`: letters, digits and `_.=,+-`, never `..`) in the writer's lists, the declaration check and the finalist check. |
| AUD-020-SEC008 | `watch_judge.py` shows every remote field escaped, accepts only known stage names, reads at most 1 MiB and alerts on a reply it cannot parse. `vast_address.sh` prints only a lowercase state word. |
| AUD-020-SEC009 | The external control sets an existing file aside (`.unverified`) before a first download instead of resuming it, reads each archive member up to a bound, and opens PGM images with the PPM decoder only. |
| AUD-020-API001 | The declaration check compares each rung variant with the exact dictionary the generator gives that rung (`main_variants.rung_variant`), so a key that changes the writer is refused. |
| AUD-020-API002 | The finalist rule is a module of its own (`screen_rule.py`). `screened_finalists` recomputes the ranking from the summary's rows, with the network's shares where the summary used the network, refuses a binary-coder Mode 1 finalist, and needs exactly one null-test row with a true or false outcome at each of 0.02 and 0.05. |
| AUD-020-API003 | A kept request record's rungs are recomputed from its own rung loads and statuses, overall and per band; a record made with a rehearsal's relaxed thresholds is refused. `bracket()` moved to `main_variants.py`. |
| AUD-020-API004 | The census refuses a scene inventory of another hash version or of another photo inventory. |
| AUD-020-API005 | When the finite absolute costs sum past `f64::MAX`, `binary_embed` divides every cost by a power of two before the trellis, which is exact while the costs stay normal, so mixed-sign costs keep the cheapest path. |
| AUD-020-API006 | The ternary coder never turns a finite cost into infinity: second-layer costs are divided by λ when they would overflow. When the first layer leaves the second unsolvable, the coder searches the cheapest first-layer change set that leaves it solvable (exhaustively up to 16 elements, else up to four retries), and the automatic coder tries every split that fits. |
| AUD-020-API007 | The payload solver reports a λ beyond `f64::MAX` as the new `StcError::Range`, not `Capacity`; the ternary coder solves for ln λ and reports λ = +∞. |
| AUD-020-API008 | `uerd::distortions` returns a `Result`, validates its plane and refuses positions outside it. |
| AUD-020-API009 | `wetpaper` has its own error type (`Input`, `Size`, `Memory`). Repeated positions and malformed targets are input errors, the limits of 32,768 bits and 65,536 free sites are checked before anything is allocated, and rows are reserved fallibly. |
| AUD-020-API010 | A J-MiPOD or J-CRFW solver that does not converge returns `CostError::Computation`; `Unsupported` is documented (more positions than a `u32` indexes). |
| AUD-020-API011 | The examples share a bounded reader (`examples/support/input.rs`: the size is checked before the read, a pipe is read up to its bound) and a plane reader that checks the plane and table sizes against the JPEG format's limit of 8,192 blocks per side. |
| AUD-020-FUN001 | A judge is inconclusive at a rung when the selected run or any fine-tune of that rung, of either seed, did not reach its plateau. |
| AUD-020-FUN002 | The Mode 2 null gate requires the null network to have stopped on its plateau. |
| AUD-020-FUN003 | A cell with no eligible photo, or a scored rung with no matched photo, is final and inconclusive; the seal's open rungs leave final cells out. |
| AUD-020-FUN004 | A resumed writer checks each kept record once per run and ticks per record and per cover hashed; the window resume and the screening features check each writer once and tick at least every 10 seconds, the window step also while it hashes the finished windows. |
| AUD-020-FUN005 | Decisions compare at a resolution of 10⁻¹² (`base.over`, `base.reaches`). Without widening the bound is U itself, so a bound of exactly 2 pp passes. |
| AUD-020-FUN006 | Finalists are tied only when their P_E differ by less than 1 pp. The rule takes its means and shares at the decision resolution, so that equal means share a place whatever order their terms were added in. |
| AUD-020-FUN007 | A writer group checks each change list's framing and map size before it parses it; an error in one variant marks that variant invalid and leaves the group's other results. |
| AUD-020-FUN008 | The CPU stage writes `census-partition.json`. Training refuses other partition settings and records its own, the GPU stage refuses `REHEARSAL_*` settings without `ALLOW_CPU=1` and a partition that differs, and the seal compares every run's partition with the census. |
| AUD-020-FUN009 | Training reads its rows in a fixed order (variant order, then key) and its negatives by key. |
| AUD-020-FUN010 | A calibrated export refuses fixtures that are census test photos, by path or digest. |
| AUD-020-FUN011 | Every machine checks a download with one decoder, jpeglib in a child process, and any libjpeg message fails the check. Bytes that match a published digest and do not decode cleanly fail as `damaged-jpeg`; a decoder that did not run or report is tried again. The decoding process gets no secret of the stage and no input. First-download receipts name the decoder. |
| AUD-020-FUN012 | The census reads the frame header with the streaming walker, with no 1 MiB cut. A photo it cannot read is a census row with its reason, and the census stops before writing when such photos exceed 1 %. |
| AUD-020-FUN013 | The camera-identity table's reasons apply to the Flickr list only. A model named without its make takes the make from the model's first word; where that is unknown the model key is excluded as `missing-camera-make`, and a photo with neither make nor model is `unknown:<set>`. ALASKA and Unsplash photos are test photos with diagnostic device keys. |
| AUD-020-FUN014 | Open. 811 of the Flickr list's 2,059 identities (2,569 rows) still lack a row in `camera-identities.tsv`; their review needs the originals, and `TODO.md` lists the steps. |
| AUD-020-FUN015 | `null_net.py` exits 2 when there are too few pairs and 3 for an error in its evidence; the GPU stage reports both as such, not as a failed test. |
| AUD-020-FUN016 | The public summary gives each decision a coded reason and, for an empty plan, why nothing was confirmed. |
| AUD-020-FUN017 | `guard.sh` runs its command in a cgroup of its own (a transient systemd user scope, or a child of an outer guard's cgroup) and freezes it whole while hot; when the command ends or the guard is stopped, everything left in the cgroup gets TERM, then KILL. Without a scope it falls back to the process group and says so. |
| AUD-020-FUN018 | Every stage takes a lock of its work folder (`watch.sh`, `lock_work`), shared only by the pods of one sharded CPU stage (its stage, shard count and package; one pod per shard) and by the two confirmation halves (one of each), and development and confirmation never share a folder. Development stages check the test's opening and the recorded seal at start and again before each step that deletes or replaces results; the GPU stage's deletion runs under the records' lock the opening takes. |
| AUD-020-FUN019 | `watch_pods.sh` reads its pods list on a descriptor of its own; polls and notifiers read `/dev/null`. |
| AUD-020-BLD001 | With `EXPECTED_PACK_IDENTITY` set, `run_stage.sh` refuses a folder without `PACK-IDENTITY` and one with an entry its manifest does not list (the listed files' folders and the build folders aside); optional inputs are read only when listed. Every Python call of the stages runs with `-I`, and `train.py` takes no module from the package folder before site-packages. |
| AUD-020-BLD002 | After a stage attempt, `run_stage.sh` stops its own and every registered process group (TERM, a grace, then KILL) before it deletes their records, and a busy runner lock says so. The confirmation's publication and pack steps run in process groups of their own under a time limit (`watch.sh`, `timed`). |
| AUD-020-BLD003 | The locked Python environment is named after its stage process and removed when the stage ends; environments of stages that are gone are removed at the next start, and the confirmation's publication reuses its parent's. |
| AUD-020-BLD004 | `jmipod_compare.py` binds the probe binary to its sources through the compiler's dependency file, refuses a binary older than a source, and compares the sources both ways on a resume. |
| AUD-020-BLD005 | The J-MiPOD comparison limits each case's attempts (`--attempts`, 3) and time (`--case-seconds`, 14,400) and records why a case stopped. |
| AUD-020-BLD006 | The CPU stage downloads rustup-init 1.29.3 from its archive address and checks its pinned SHA-256 before running it. |
| AUD-020-DOC001 | The protocol and the test notes no longer name a session as the source of a measurement or a folder named after one. |
| AUD-020-DOC002 | The screening's text says that the writer's change lists and stego JPEGs stay, since a resume and the assessment read them. `import_share.py` documents its exit 4 (records left behind, after which the first pod writes the missing photos itself) and loses its unreachable message branch. The CPU stage's header no longer offers `KEEP_STEGO` and `KEEP_SCREEN_CHANGES`, which nothing implemented, and says that the stego JPEGs and change lists must stay. |
| AUD-020-DOC003 | The RunPod guide pins the Flickr originals before it builds the package. |
| AUD-020-DOC004 | The figure index takes the tolerance and the learning margin from `admit.py` under their own names. |
| AUD-020-DOC005 | The finalist comparison gives each finalist's assigned, scored and capacity-refused photos and lists the cells it leaves out. |
| AUD-020-DOC006 | The descriptive table gives each threshold's half-B clean photos per size band. |
| AUD-020-DOC007 | Stale comments and pointers to local folders are removed from the crate; its description lists the whole crate. |
| AUD-020-DOC008 | `STOP_AFTER_CENSUS=1` stops the CPU stage after the census and the parts check, before any stego, and prints the exclusions by reason, the wide scene groups and the half-B warning; the run guide runs the census first. The setting is part of the CPU stage's recipe, so that the runner records the census run as a run of its own. |
| AUD-020-ARC001 | The 32-bit spread test computes its expected value in 128-bit arithmetic and checks the refusal of an empty range; it passes under Miri on i686. |
| AUD-020-ARC002 | J-UNIWARD and UERD costs are compared with conseal 2026.11 on a synthetic plane (within 10⁻¹¹ and 10⁻¹²), and the filter taps are pinned. |
| AUD-020-ARC003 | The dead copies of the pooling and denominator rules in `report.py` are removed; the report takes the false-alarm rate, the window side and the writer plan from the modules that decide them. |
| AUD-020-ARC004 | One copy of each helper (J-CRFW uses J-UNIWARD's filters; one compensated sum; one raw reader); every lint exception carries its reason. |
| AUD-020-ARC005 | `TESTS.md` and the Vast guide say what the packaged smoke runs and what it does not. `bracket_check.py` names the steps it checks, and a suite test runs its snapshot and second-start modes. |
| AUD-021-SEC001 | Pillow is 13.0.0 or later (libjpeg-turbo 3.2.0): `scenes.py`, `census.py` and the watcher's locked Python refuse an older one, the pixel limit is the fetcher's 220 million, and images open as JPEG only. The AUD-017 harness pins `pillow==13.0.0` with its hashes. |
| AUD-021-SEC002 | Archive member names and the pod's states reach the laptop's terminal escaped (`science_index.visible`); `fetch_loop.sh` prints only known states, else `unknown` or `oversized`, and checks the receipt and generation formats. An archive whose member or manifest names hold a control character is refused, and what the pod writes to standard error reaches the terminal as printable text. |
| AUD-021-SEC003 | Every poll reads a bounded reply: `fetch_results.sh` 256 bytes per value, `fetch_loop.sh` 256 KiB, `watch_pods.sh` and `watch_judge.py` 1 MiB, with an alert when a reply is larger. |
| AUD-021-API001 | The screening list must be the generator's own (`screen_variants.py --check` in packaging, the CPU stage and the screening GPU stage; the writer refuses another), and the J-MiPOD follow-up must be the list of the summary's Mode 1 finalists' base profiles. |
| AUD-021-API002 | Before the gate takes the null tests' verdicts, the admission recomputes the classical test from the archived pair scores and the network's judgement from the scores, census, scenes and receipts its record binds. |
| AUD-021-API003 | `sca_dctr` reads the window list first, bounded by the photo's distinct windows, reserves planes and features fallibly, and writes the features through a part file. |
| AUD-021-API004 | The programs parse their arguments as OS strings: a path that is not UTF-8 works, and a number that is not UTF-8 is an error. |
| AUD-021-API005 | Every refusal names its argument or file, with the line and field, and exits with status 1. |
| AUD-021-API006 | Every embed and extract function takes one `stc::Code` value (height 1 to 16, segment at least 1; `Code::PRODUCT`); the `*_with` variants are removed. |
| AUD-021-API007 | An empty message reports the multiplier of no change; `change_probabilities` returns a `Result` and refuses a λ or costs outside its domain. |
| AUD-021-API008 | Each ternary layer's seed is derived with SplitMix64 (`layer_seed`), so distinct seeds select distinct matrices. |
| AUD-021-API009 | With an empty message `binary_embed` changes every element of negative finite cost. |
| AUD-021-API010 | Wet elements skip forbidden transitions, so no NaN hides the cheapest path. |
| AUD-021-API011 | A split that has an embedding is not refused (the search of AUD-020-API006). |
| AUD-021-API012 | With no layer-one bits the least significant layer pays the cheaper of the two changes. |
| AUD-021-FUN001 | Judges D and E and the targeted tests tick when they start hashing and every 10 seconds. |
| AUD-021-FUN002 | Both null tests fold the error exactly from photo counts (`base.folded`, `base.vote_error`), so a folded error of 0.45 passes. |
| AUD-021-FUN003 | The L* guard is inclusive: a bound of 1.5 pp or more moves L* one rung down, overall and in a band. |
| AUD-021-FUN004 | A whole-photo gain of exactly 1 pp is not more than 1 pp. When the gain is more, the seal requires `decision-20000.json` with the gain and the decision and binds it, and the GPU stage says so; `curve.json` is labelled a window diagnostic. |
| AUD-021-FUN005 | The learning curve waits while any Mode 1 finalist lacks its record, and the GPU stage names what is missing. |
| AUD-021-FUN006 | Records are written under a lock (`logs.records_lock`); `admit.py --stage dev` and the screening summary refuse to replace a record once the test is opened or the development recorded, checked under the lock just before the write. The screening's pair scores, which the seal binds, are replaced with its summary after that check. |
| AUD-021-FUN007 | Records are replaced whole: written to a part file of their own, synced and renamed (`logs.replace_whole`). |
| AUD-021-FUN008 | `guard.sh` refuses to run (exit 2) on a machine without a readable CPU thermal zone (TCPU, TCPU_PCI or x86_pkg_temp) and lists the machine's CPU sensors; `CPU_SENSOR=FILE...` names one. The sensors in use are printed at start, and a sensor that stops reading counts as hot. |
| AUD-021-FUN009 | An RGB-coded JPEG is excluded by the census (`unsupported-jpeg-colour`) and refused by the writer before any write (`refused-format`). |
| AUD-021-FUN010 | Scene groups keep their linkage, so near-identical pairs stay together; each group's diameter is recorded, computed a few rows at a time, and a group wider than the distance is listed for the check after the census; the census recipe now covers the photo rules of `fetch_photos.py`. |
| AUD-021-FUN011 | The confirmation scores the processed and diagnostic test photos, one per scene within each group (`base.reported_photos`, `base.scored_photos`), as rows no decision reads: the scorers, the targeted tests and the confirmation's input checks take them. The report adds "Report groups on the test (descriptive)": for every judge at each confirmed rung, the primary cohort and each registered group (another CSAFE unit of a trained model, a model never seen in training, quality 99–100, progressive coding, processed, diagnostic) with E, TPR, FPR, photos, physical devices, model keys and an indicative mark; the definitions are in `report.py`. A full synthetic confirmation decides alike with and without those photos (`test_report_groups.py`). |
| AUD-021-FUN012 | Judges D and E train on 5,000 or 10,000 photos only, other counts only under rehearsal partition settings; the CPU stage refuses other counts and the seal binds the recorded one. |
| AUD-021-FUN013 | An empty confirmation plan is explained per mode and scope from the development record (`seal.empty_plan`): a failing or held-back rung, the L* guard moving L* below the ladder, or power. The confirmation stage and the report say it. |
| AUD-021-BLD001 | The tools' identity covers each source file's digest and path, the rustup-init version and the build commands; the built binaries' digests are recorded with their paths in the package and checked, where the running package keeps them, before reuse. |
| AUD-021-BLD002 | The Vast stop path calls the provider's API with curl, the instance key on curl's standard input, never on a command line or in a file, and needs its success reply; the CLI is no longer installed. |
| AUD-021-BLD003 | The fuzz target has 9 seeds and a dictionary; `TARGETS.md` sets a 95 % line-reach floor over the four reader files and says how to measure it. |
| AUD-021-DOC001 | `parts.py` writes the eligible photos per part, band and device kind (`census-eligibility.json`). The report adds an "Eligibility and exclusions" section: exclusions by reason, set, device and part, the quarantine groups with their sizes and composition, and physical units and model keys counted apart; the excluded photos of a device held out for the test count under the test. |
| AUD-021-DOC002 | An admission of the top rung states the open upper endpoint; the volume table adds the scene count and the published sets. The control's high-load criterion is checked against provisional values, a test P_E of at most 0.20 at quality 75 and 0.35 at quality 95; which values to fix is an open question in `TODO.md`. |
| AUD-021-DOC003 | The amendments register, as an implementation note, the constants and tie rules the review named. The review's full table of 34 rows was not retained, so the rows it did not name are not checked. |
| AUD-021-DOC004 | The comparison prints its threshold as "2 pp". |
| AUD-021-DOC005 | The AUD-019 and AUD-020 records say 159 files under their fingerprints. |
| AUD-021-ARC001 | `test_decision_rules.py` (28 tests, also run by `test_study_rules.py`) checks the registered decision rule against known answers worked out by hand, from closed forms or published tables: the threshold rank at n = 99, 100 and 1,000, the Mattner–Tasto and Clopper–Pearson bounds, the exact bound at α/2 per rate, the tolerance and the widening, coverage, power, the false-alarm corridor, model and pooling choice, informativeness, each margin branch, the bracket, L* overall and in a band, the winner, reported falls, bands, the confirmation's stop and alpha, the finalist rule with and without the network, both null tests, the test split and the fine-tune schedule. Each of the harness's 26 mutations, applied alone, fails at least one of its tests. On the code of `2ee3832` 9 of the 28 fail: five on their assertions (the boundaries fixed here and final cells) and four because the functions they test are new or moved. The mutation texts follow the code that moved (M01–M03, M19–M21, M23). |
| AUD-021-ARC002 | The unused imports and locals are removed, and so is the uncalled `setup_spent` of `confirm_stage.sh` and `screen_gpu.sh`, with its comment. |
| AUD-021-ARC003 | Library tests call `permitted` and the split coder, and ternary round trips use seeds with bit 1 set. |

### Still open

- AUD-020-FUN014: the camera-identity review above.
- The external control's thresholds are provisional until fixed before the control is activated (`TODO.md`).

### Local verification

- On the working tree, with the study's dependencies, on a CPU and synthetic data: `test_regressions.py` 67 tests, `test_study_rules.py` 71 (with the 28 of `test_decision_rules.py`), `test_photo_sources.py` 26, `test_report_groups.py` 6 and `test_operations.py` 13 pass, the heat guard's cgroup checks not skipped. Of the 115 test methods added, 95 fail on the code of `2ee3832`; the other 20 pass there by design: 19 fix decision rules that were already right (AUD-021-ARC001), one exercises `bracket_check.py`.
- Each of the 26 decision-rule mutations of the AUD-021 harness, applied alone, fails between 1 and 5 of the 28 tests of `test_decision_rules.py` (up to 17 subtests); with all 26 applied, `decision_mutants.sh` finds both suites failing.
- Audit harnesses: AUD-017 16 of 16; AUD-018 14 of 15 (AUD-011-FUN002 stays open), its Rust checks 2 of 2; AUD-020 16 of 16, its Rust checks 4 of 4; AUD-021 20 of 20, its Rust checks 2 of 2, the reference's 18 tests and the proofs' test. Each adapted check still fails on its audited commit, as the harness READMEs record.
- Rust crate, Rust 1.99.1: `fmt`, Clippy with `-D warnings` on all targets and 152 tests in debug and release pass; rustdoc with `-D warnings` is clean. The crate's work also ran the input-parser fuzz target for 300 seconds (3.1 million inputs, no crash, 98.8 % of the readers' lines reached), the reference comparison (seed 23, 600 seconds per family, every case agreeing), Kani (two harnesses that failed or gave no verdict at the audit now verify), Miri with strict provenance (46 of 59 tests pass, 13 time out, none fail) and cargo-mutants on the functions of the audit's survivors (213 mutants, 16 survive, each argued equivalent).
- The synthetic smoke (`local_smoke.py`, with `stego-lab` of the pinned stego-core and `sca_dctr` of this crate) passed; SRNet was skipped, its weights not being on this computer. Its report shows the new sections, and its figure index names the tolerance and the learning margin apart.
- ruff (F, E9, PLE) finds only the existing false positive in `screen.py` and two unused imports of the AUD-018 harness. ShellCheck no longer finds the uncalled `setup_spent`; the rewritten `guard.sh` adds style notes only.
- Two independent reviews of the Python and shell changes (CORE-53): the first found 12 problems (1 medium), the second 7 (1 medium); the second reviewer's check of their fixes found 4 more (1 medium), and its check of those fixes 3 low ones. All are fixed in the changes above. The Rust crate had its own independent review.
- Not covered: CUDA training, a provider run and the Vast API's real reply, real photos and the Flickr originals, the rustup-init download (the stage checks the SHA-256 published for 1.29.3), and `pip-audit`, which needs the network.

The checks use generated data on a CPU. They do not exercise real photos, CUDA training or a provider run.

<a id="aud-022-remediation"></a>

## AUD-022 remediation

Work on the 0.1.0 JPEG study following the [AUD-022 audit](audits/0.1.0.md#aud-022) of `fc245a3`: its fourteen findings and the eighteen AUD-020 and AUD-021 findings it reopened.

### Changes by finding

| Finding | Change |
| --- | --- |
| AUD-022-FUN001, AUD-020-API002 | A Mode 2 null-test row without an outcome is a null test the screening could not support: it does not pass, Mode 2 goes no further and the other finalists are declared. A row with a non-boolean outcome, a missing or a repeated row are still refused. `screen.py` now writes `passes: false` with the reason (`unsupported`) when too few photos are paired, too few devices remain, a fold is too small or a fold's ensemble failed. The amendment of 17 December states the rule. |
| AUD-022-FUN002 | The heat guard runs its command in a child cgroup of its own cgroup wherever it may make one and move a process into it, so that the caller's memory limit and a freeze of the caller hold for the command. Only where it may not does it use a transient systemd user scope, which gets the lowest memory and swap limits of the guard's cgroup and its ancestors; the guard says at the start that a freeze of the caller does not reach that scope. A test checks that the command runs in a child of its caller's cgroup. |
| AUD-022-FUN003 | Every sealed development record is written through `logs.write_sealed`: under the records lock, after checking just before the write that the test is closed and the development seal unrecorded, and whole. This covers `dev-seal.json` (seal.py), the null network's record, `curve.json`, `runs/control.json` and `control.md`, `secondary-A`, and the `.recipe` and `.model` files of the network, D, E and targeted scores (`score_grid.py`, `dctr_judge.py`, `targeted.py`). The nothing-to-confirm record of the confirmation and `secondary-test` are written whole. `null_net.py` exits 3, not the failed-test code, when its record may not be replaced or cannot be written. |
| AUD-022-FUN004 | The seal requires `census-partition.json` and compares the partition of every `runs/*/results.json` the analysis read: the planned models', the learning curve's and the null networks'. The external control's runs train on its registered BOSSbase/BOWS2 split, not on the census, and are left out. |
| AUD-022-FUN005 | `parts.eligibility` decides a test-only device as the census does: a primary photo in the test, or one that cannot train and was excluded only after the split (`census.AFTER_SPLIT`). Its exclusions count under the test. The census's `small` exclusion no longer replaces an earlier reason, so a photo excluded before the split keeps the reason that tells the two apart. |
| AUD-022-FUN006 | An earlier file of a source without a published digest that the fetcher does not keep (one failing the strict decode check, or without its receipt) is moved aside as `.not-kept` with its receipt removed before the photo is downloaded again, as a `.not-original` file is. A photo that cannot be acquired is a reported failure and no longer stops the receipt step. |
| AUD-022-API001 | `sca_dctr` takes at most three fields of a corners line and counts the rest without collecting them: a long malformed line ends with exit 1 and its count, whatever the memory. |
| AUD-022-API002 | The figure index, the tolerance line and its caption take the tolerance from the record: `admit.REGISTERED_TOLERANCE` (0.02), or `REHEARSAL_TOLERANCE` for a relaxed record, never the reporting machine's rehearsal switch. |
| AUD-022-BLD001 | The J-MiPOD comparison records the jobs that have exited before it ends overdue ones, and `end_overdue` stops only jobs still running past the limit. A test covers a job that exited before the supervisor's pass. |
| AUD-022-DOC001 | Each AUD-021 mutation whose code the fixes moved keeps its text of the reviewed commit beside the later one; the form that occurs exactly once is applied. `decision_mutants.sh` applies all 26 on 4c1d0aa again, and the harness README says so. |
| AUD-022-DOC002 | `StcError::Infeasible` says when a refusal is proved (the binary coder, a ternary cover of at most 16 elements) and when it means only that the coder's attempts failed; its message is "the coder found no assignment for the message". |
| AUD-022-DOC003 | The status sections of the repository and JPEG READMEs name AUD-020 to AUD-022, their remediation and what still waits for review. |
| AUD-022-ARC001 | The two test modules are split by subject (`test_laptop_tools.py`, `test_decision_records.py`, `test_census_rules.py`, `test_declarations.py`), and `census.main` and `science_index.main` are split into named steps (`arguments`, `flickr_identity_reason`, `exposure_exclusions`, `transfer_check`). No file is over 800 lines of code and no function over 150. |
| AUD-022-ARC002 | `test_decision_answers.py` adds known answers for the seventeen rule changes: the informativeness thresholds, the support and calibration minimums, the bootstrap's quantile, rounds and weighted threshold rank, the ROC guard's rounding and tie fraction, the network null test's recomputation, both null tests' device minimums and criterion, final cells, the coverage studies and the resolution of `over` and `reaches`. |
| AUD-020-ARC003 | `FALSE_ALARMS`, `MIN_B_PHOTOS` and `MIN_B_DEVICES` are defined once, in `base.py`; `admit.py`, `parts.py` and `report.py` import them. |
| AUD-020-BLD001 | Every server module appends its folder after the installed packages, so that no module planted beside it stands in for an installed one; `train.py` keeps the folder last. The operations test plants jpeglib, SciPy and Pillow too. |
| AUD-020-BLD002 | The runner stops every process of each recorded group's session as well as the group itself, so that a command that moved into a process group of its own inside the stage, as `timeout` does, no longer outlives the attempt or holds the runner's lock. |
| AUD-020-DOC001 | `TODO.md` and the change journal no longer name an agent or a person as the source of a decision. |
| AUD-020-DOC002 | The CPU stage and the RunPod guide say that the change lists stay on the volume and that the archive names their hashes (`CHANGES=1` packs them). |
| AUD-020-DOC005 | The comparison of finalists counts its three coverage columns on one base: the finalist's assigned photos of the half-A cohort, how many of them have a stego score and how many of them the writer refused for capacity, as counts. |
| AUD-020-FUN007 | A writer group's save step keeps a variant's three files whole or none, and an `OSError` other than ENOSPC in one variant's save is that variant's error; the variants before it keep their results. |
| AUD-020-FUN010 | `export_model.py --fixtures` requires `--work`, whose census names the held-out test photos a fixture must not be, for a calibrated and an uncalibrated export alike. |
| AUD-020-FUN015 | `null_net.py` exits 1 only for a failed test: any other error, of its evidence (conflicting score rows, a receipt without statistics, a census without its band column, a missing `families.json`) or of its record's write, exits 3. |
| AUD-020-FUN016 | A null-test failure publishes `null-test-fails` and a power shortfall `power-not-reached`, each with its note, in the public summary. |
| AUD-020-SEC002, AUD-021-SEC001 | The header walker refuses a stuffed zero (`FF 00`) or any reserved code below `C0` as a marker: a frame hidden behind it no longer passes the frame check, and the file is not a complete JPEG. |
| AUD-020-SEC009 | A BOSSbase member is read through `z.open` up to the PGM limit and refused when its compressed size exceeds what its declared size could need or it inflates past it; a BOWS2 archive's headers are walked as a stream first, skipping data only where tarfile does, and a pax header or long name over 64 KiB, a pax size record, a sparse member, a global header or a non-regular header with data of its own is refused before tarfile reads it. |
| AUD-021-API005 | `tile_embed` and `two_records` name the argument and the path in every file error. |
| AUD-021-DOC003 | The implementation note says that a study bound of zero width counts as a ratio of 0 when it covers the true value and 10 when it misses it. |
| AUD-021-FUN009 | The census treats the component ids R, G, B as RGB coding whatever segments come with them, a JFIF segment included, as the writer's decoder reads them. |
| AUD-021-SEC002 | Every line the pod writes to standard error reaches the terminal and the log prefixed with `pod: `, so that none passes for a line of `fetch_results.sh` or `fetch_loop.sh`. |
| AUD-021-SEC003 | `fetch_results.sh` copies only the archive: its receipt is read as a bounded value and written locally, and the stage manifest reply is held to 4,096 bytes and refused past them. |

### Structure

The rehearsal kit now has a test module per subject; `pack.sh` packs all of them.

### Still open

- AUD-020-FUN014: the camera-identity review.
- The external control's thresholds are provisional until fixed before the control is activated (`TODO.md`).

### Local verification

- On the working tree, with the study's dependencies (Pillow 13.0.0), on a CPU and synthetic data: `test_regressions.py` 41 tests, `test_laptop_tools.py` 10, `test_decision_records.py` 21, `test_study_rules.py` 50 (with the 28 of `test_decision_rules.py`), `test_census_rules.py` 7, `test_declarations.py` 14, `test_photo_sources.py` 29, `test_report_groups.py` 6, `test_operations.py` 14 (the guard's cgroup checks not skipped) and `test_decision_answers.py` 14 pass, and so do the J-MiPOD comparison's 16 tests.
- The AUD-022 harness's probes, run on a copy of the working tree with the guard and corners-line probes enabled: every defect line reads `not reproduced` but AUD-022-FUN006's. Its roster holds the one stale photo only: the photo is now moved aside, and the receipt step then has no photo left, which it refuses (and losing one photo of one is past the 1 % budget anyway); with a second photo it passes, as a regression test checks.
- Each of the seventeen rule changes of AUD-022-ARC002 (twenty edits, three of them in two places), applied alone, fails a test of `test_decision_answers.py`. The AUD-021 harness's `decision_mutants.sh`, with the harness of this tree, applies all 26 mutations on `4c1d0aa` again and exits 1 there, as its README states.
- CORE-15, counted as the AUD-022 harness counts it: no file over 800 lines of code and no function over 150.
- Rust crate, Rust 1.99.1: `fmt`, Clippy with `-D warnings` on all targets and the library and example tests pass.
- An independent review of the changes found one medium problem (the control's tar walk skipped data where tarfile does not) and six low ones (two sealed writers outside the helper, exit 1 on a failed record write, the control runs in the seal's partition check, a reason the census's `small` exclusion replaced, the figure caption, an unused guard export and an overstated guard test); all are fixed above, with tests.
- Not covered: CUDA training, a provider run, real photos and `pip-audit`, which needs the network.

## Supply-chain check of 20 December 2026

`pip-audit` 2.10.1 was run against OSV on 20 December 2026, after the AUD-020 and AUD-021 remediation; it is the check that both remediation records above list as not covered, and the part of AUD-021-SEC001 that AUD-022 found unrun. It finds no known vulnerability:

- in the Python environment the remediation's checks ran in: 41 packages, among them Pillow 13.0.0, torch 2.14.1+cpu, torchvision 0.29.1+cpu, NumPy 2.3.5, SciPy 1.18.1, jpeglib 1.0.2, timm 1.0.32 and sealwatch 2026.6, none skipped;
- in the pinned requirements of the AUD-017 harness, whose torch and torchvision lines name URLs and are covered by the environment above;
- in the J-MiPOD comparison's requirements (`tools/stego-next/validation/requirements-jmipod.txt`).

The advisories AUD-021 listed for Pillow 12.1.1 are fixed in 13.0.0. No dependency pin has changed since. Advisories published after 20 December 2026 are not covered.

<a id="aud-023-remediation"></a>

## AUD-023 remediation

Work on the 0.1.0 JPEG study following the [AUD-023 audit](audits/0.1.0.md#aud-023) of `8a65590`: its forty findings.

### Changes by finding

| Finding | Change |
| --- | --- |
| AUD-023-FUN001 | `figures.py` removes only its own files by their exact names; another CSV in the folder stays. |
| AUD-023-FUN002 | One acceptance check (`accept_photo` in `fetch_photos.py`) decides on a new download, a kept file and an upload, for rows with SHA-256, SHA-1 or CRC too, and `source_roster.py` uses it. A clean decode is recorded in `decode-checks.jsonl` by the bytes' SHA-256 and the decoder's version and is not repeated for them. Listed bytes that are refused stay where they are, so that every pass names the same reason. PROTOCOL.md states the rule (section 5.1 of the pending amendments). |
| AUD-023-FUN003 | A decoder that does not start or runs out of time refuses nothing: the photo keeps its place and its receipt, is reported as a failure and is tried again. The receipt step leaves out every photo the last fetch reported as failed, so that a decoder that stays silent on one photo does not stop the stage. |
| AUD-023-FUN004 | `progressive-published-100` is a diagnostic set by name, and a rebuilt list that changes the group or `train_ok` of a frozen photo is refused, with the photos named. |
| AUD-023-FUN005 | The guard watches to the end every sensor that reads at the start. One that stops reading pauses the command until it reads again, whatever the others show. Readings are compared in millidegrees. |
| AUD-023-FUN006 | The guard's state changes only when the kernel took the request to pause or resume; a refused one is reported once and tried again every 2 s while the command lives. |
| AUD-023-FUN007 | `watched` and `supervised` look at the process again before the time limit: a command that has ended keeps its own status. |
| AUD-023-FUN008 | `watched` counts idle time from the start of the current run when the log is older. |
| AUD-023-FUN009 | `fetch_loop.sh` gives every poll, transfer and pause the time left before `MAX_HOURS` and no more. |
| AUD-023-FUN010 | `jmipod_compare.py` counts the jobs that have ended before it stops any, for memory or on cancellation. |
| AUD-023-FUN011 | `jmipod_compare.py` writes `progress.json` again after the exits are handled and when it stops, so that it agrees with `summary.json`. |
| AUD-023-API001 | `wikimedia_list.py` takes an API error for a failure, in a fresh reply and in a cached page: a temporary one is repeated a limited number of times, a final one stops the run and leaves the earlier list. An empty category stays a valid answer. |
| AUD-023-API002 | `watch_pods.sh` reads a last line without a line break; with `ONCE=1` it exits 2 when the list cannot be read, names no pod or has a refused line. |
| AUD-023-API003 | `source_roster.py --stage-recipe` without `--work` is a usage error (exit 2). |
| AUD-023-API004 | `run_stage.sh`, `fetch_loop.sh` and `watch_judge.py` take the same stage names, of at most 64 characters. |
| AUD-023-API005 | `import_share.py` and `merge_shards.py` compare records by one table of rules, the old capacity log's included; the help of `make_stego.py` no longer names a capacity log it does not write. |
| AUD-023-API006 | `import_share.py` documents its codes: 1 for a log that does not read, a conflict or a file that does not match its receipt, 2 for an `owner.json` that is missing, unreadable, no object or another start's, 4 for records left behind. |
| AUD-023-API007 | `parts.py` takes exactly one path; any other call is a usage error (exit 2) and writes nothing. |
| AUD-023-BLD001 | `locked_python` makes and checks the environment under `setup`, within `SETUP_MINUTES`, with its output in `python-env.log`. |
| AUD-023-BLD002 | The CPU stage's markers, the GPU stage's records of a failed run and the fingerprints of the code are written by `write_marker`, which checks the write, the rename and the content and lets several pods write the same text at once; a stage that cannot write its marker ends with an error before it reports success. |
| AUD-023-BLD003 | The Markdown of the admission analysis and the reference comparison is written before their JSON, a rerun removes the earlier JSON first, and the GPU stage needs both. |
| AUD-023-BLD004 | `figures.py` withdraws the stage's index first and writes the new one last, whole; the flow figures carry the stage's name, so that the two stages share no file. |
| AUD-023-BLD005 | A census that cannot be summed up for the check stops the CPU stage with exit 2, the paths and the reason. |
| AUD-023-BLD006 | An export with `CHANGES=1` removes the list of changes an earlier export left. |
| AUD-023-DOC001 | The census's last line counts all exclusions and, apart from them, the photos an editor touched and how many of those are left out. |
| AUD-023-DOC002 | Every wide scene group is written to `wide-scenes.csv`, which the log and RUN.md name; the log still shows the largest twenty. |
| AUD-023-DOC003 | The fetcher's progress line gives the volume of the rows gone through and, apart from it, the volume and speed of the downloads; `fetch-report.json` has `downloaded_bytes`. |
| AUD-023-DOC004 | The texts of `fetch_photos.py` and `flickr_originals.py` name what they need: Linux, jpeglib, curl and openssl. |
| AUD-023-DOC005 | RUNPOD.md names `FETCH_IDLE_MINUTES` and the three grounds for going on, and the stage's message says which one holds. |
| AUD-023-DOC006 | `watch_pods.sh` and both guides describe all six fields; a line in which a field cannot be told is not polled and raises an alert. |
| AUD-023-DOC007 | Messages name the logs that the commands write, and the comments on the Rust builds match them. |
| AUD-023-DOC008 | RUN.md hashes `sca_dctr` only in the variant that builds it. |
| AUD-023-DOC009 | README.md and DESIGN.md name `SCREEN_JMIPOD` among the inputs of the package and link the full example. |
| AUD-023-DOC010 | README.md says that the smoke checks the SRNet weights only when they are given, and `local_smoke.py` lists the steps done and skipped. |
| AUD-023-DOC011 | The J-MiPOD and J-CRFW reports bind their numbers of tests to the runs they come from and link the commands for the current checkout. |
| AUD-023-ARC001 | The figure index hashes each source once, in blocks. |
| AUD-023-ARC002 | The AUD-022 harness names the exit codes each probe may have and prints `DID NOT RUN` for any other and for the checks that read its output. |
| AUD-023-ARC003 | The AUD-022 harness runs the unchanged tests first and counts a mutation as caught only when a test ran and failed. |
| AUD-023-ARC004 | `server/requirements/` holds a lock with hashes for the CPU stage (CPython 3.14) and one for the CUDA stages (CPython 3.12, CUDA 13.2); README.md, RUNPOD.md and VAST.md say how to make the wheelhouse from them. |
| AUD-023-ARC005 | `run_server(..., code=N)` in `suite.py` checks a child program's status before anything reads its files and shows the program, the code and a bounded part of its standard error. |

Found on the way: the image that VAST.md pins has pip but no `ensurepip` (its package list, read without starting it), so `python3 -m venv` would fail there and no stage could start. `locked_python` now makes the environment without pip on such an image and installs with the system's pip.

### Structure

The rehearsal kit has two new modules: `test_operation_limits.py` for the guard, the watchdog, the setup time, the markers and the download loop, and `test_source_tools.py` for the photo sources, the shard records, the command-line contracts, the figures' files and the pod list. `pack.sh` packs both.

### Still open

- AUD-020-FUN014: the camera-identity review.
- The external control's thresholds are provisional until fixed before the control is activated (`TODO.md`).
- Pillow 13.0.0, which both locks pin, has an advisory of 22 December 2026 without a fixed version: CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9), a crash in ImageMath on one integer division. The study does not use ImageMath. The other packages of the two locks (44 and 57) have no entry in OSV on 25 December 2026.

### Local verification

- On the working tree, with Python 3.14.4 and the study's dependencies, on a CPU and synthetic data: `test_regressions.py` 41 tests, `test_laptop_tools.py` 10, `test_decision_records.py` 21, `test_study_rules.py` 50 (with the 28 of `test_decision_rules.py`), `test_decision_answers.py` 14, `test_census_rules.py` 7, `test_declarations.py` 14, `test_photo_sources.py` 29, `test_report_groups.py` 6, `test_operations.py` 14, `test_operation_limits.py` 16, `test_source_tools.py` 18 and `test_jmipod_compare.py` 19 pass.
- The new tests fail on the code of `8a65590`, but for one of `test_source_tools.py` that pins behaviour the audit did not question.
- The synthetic smoke (`local_smoke.py`, with a `stego-lab` built from stego-core on 10 December and `sca_dctr` of this crate) passed with both optional steps done: SRNet and judges D and E.
- The CPU lock: its wheels, downloaded with `--require-hashes`, installed into a clean environment through `locked_python`; `pip check` is clean, and the census and decision-rule tests pass there. The CUDA lock was only resolved.
- The AUD-022 harness on this tree: `each_mutation.sh` runs its unchanged tests and catches all 26 mutations; `run_probes.sh`, run on this tree's files, reads `not reproduced` for every defect, its two optional probes left out.
- CORE-15, counted as the AUD-022 harness counts it: no function over 150 lines of code and no file over 800 but `admit.py`, whose exception is written on its first line.
- An independent review of the changes (CORE-53) found nine defects in them, all fixed above. Tests cover the main ones: a photo whose decoder stayed silent stopped the receipt step, two pods that wrote one marker at once refused each other, a refused upload was called missing on the next pass, the guard ended when the ACPI zone was lost before its first measurement, and a case that ended just before a cancellation was recorded as unfinished.
- No Rust source changed. Not covered: the CUDA lock's installation, CUDA training, a provider run, real photos and the change of a real sensor.

## Documentation structure

The prelaunch audits and the December 10 follow-up share one report and one JSON companion. The repository README links directly to the Python pipeline and Rust research helpers. The JPEG third-party notice is now beside the protocol and run guide.

The run guide lists the synthetic rehearsal and the scientific stage order, with the expected output files and the checks that bind the writer settings to the run.
