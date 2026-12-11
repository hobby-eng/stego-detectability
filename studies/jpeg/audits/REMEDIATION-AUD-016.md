# AUD-016 remediation

Work on the 0.1.0 JPEG study following the [11 December 2026 audit](kimi-AUD-016-2026-12-11.md). The historical report remains bound to the source it reviewed.

## Changes by finding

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
| ARC001 | Add a [parser fuzz target](../tools/stego-next/fuzz/Cargo.toml) and its own lockfile. Release CI is outside the local test record. |
| ARC002 | Exercise DCTR and SCA-DCTR feature values against a Sealwatch DCTR vector and the independent NumPy implementation of SCA-DCTR. Include bin rounding checks. |
| ARC003 | Separate loading assessment features from screening orchestration and record the file-level size exception. The remaining conversion of supervised shell entry points to uniform strict mode is open. |
| DOC001–DOC003 | Update the audit links, current-writer description, null-gate notes and Flickr eligibility rules. |

The local CPU smoke runs the SRNet inference check in a child process so that its allocator is released before DCTR and SCA-DCTR run. Existing unreceipted first-download inputs must be reacquired from their registered URLs. Prepared external-control directories from the earlier schema require a fresh preparation. The current control roster remains deferred.

## Launch status

Hold the full experiment and calibrated model distribution pending full-corpus admission, CUDA training, ONNX decision parity on B, external-control rights and an enforceable provider budget covering compute, storage and transfer. The local checks use generated JPEGs. They provide no estimate of real-world detector performance or an admissible payload.

## Local verification

- Python passed 28 pipeline regressions and nine J-MiPOD validation tests. The parser accepted all 46 Python files and `bash -n` accepted all 17 shell scripts. The changed documentation's 121 local link destinations resolved.
- Rust passed 69 library tests and the SCA-DCTR example test in both debug and release on `x86_64-unknown-linux-gnu`. Formatting, all-target Clippy and rustdoc with warnings denied passed.
- The parser fuzz target completed 50,000 runs in one second (seed 2297227021) with AddressSanitizer on the native GNU target. It started with two synthetic files and produced no crash artifacts. The run used a 20-second cap and a 1,200-byte input limit.
- The deployment archive verified all 189 manifest entries, including the exact study protocol. Package identity `c1b3e2a08c6ca2274f58bb850ace9ff7ec0136948b2f624dff83c09cf5de8d2d`. Archive SHA-256 `e6ce3fc58a37ad4a09ad4d02d98965ab5aea5615396f6a0e80eeb9bab196ea8a`. The package records `stego-core` commit `36c96f79413c68cd19d9b9b5b8433ddfeb21ecf9`.
- The CPU rehearsal used five generated JPEGs, seven successful write and read-back records, FP32 EfficientNet-B0 training, an SRNet forward pass with the pinned checkpoint, and DCTR/SCA-DCTR training and scoring. It sealed the development evidence, produced ten figures with CSVs and returned `nothing_to_confirm`. All 12 detector score rows belonged to A or B. The final rehearsal seal SHA-256 was `cff908e7eabefddb8e177bf8044507f207a0560b3e928603621639a52fa5f46e`.

Independent reviews checked the external-control lineage and Rust boundaries. Follow-up changes bind the starting weights and control model and quality, preserve the producer's feature recipe across CPU/GPU environments, and bind ensemble reuse to feature-chunk hashes. The GPU stage discards stale completion evidence before evaluation. Rust follow-ups validate NPY scalar byte order, reject oversized tile payloads before allocation and check padding bits, weighted-feature allocation and extreme but representable STC multipliers.

Prepared-array receipts conservatively fingerprint the control source. Editing that source changes the preparation identity. The score comparison uses fixed synthetic cases and leaves full data, provider operations and calibrated ONNX parity outside the local verification.

ONNX and ONNX Runtime were absent from the local analysis environment. The thermal governor paused the final verification bundle 51 times. The run completed with a recorded peak CPU temperature of 100 °C.

## Source publication

The development snapshot includes the current pipeline, the frozen source manifests and their rights notes, the protocol, the synthetic rehearsal and the audit records. Git excludes the retired server rehearsal and its three fixtures, the earlier ad hoc test list, downloaded images, model files, transient output, deployment archives, provider receipts and credentials. The retired files remain available in the local checkout.

The repository README identifies version 0.1.0 as preliminary and unsuitable for production testing.
