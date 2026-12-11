# December 11 remediation for AUD-014 and AUD-015

[AUD-014](kimi-AUD-014-2026-12-11.md) and [AUD-015](gemini-AUD-015-2026-12-11.md) describe their respective source snapshots. They share findings in writer provenance, JPEG preprocessing, null pairs, screening, controls and protocol wording. The records retain their original review status.

## Changes and dispositions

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

## Verification on the remediation

- Parsed 46 Python files and syntax-checked 17 shell scripts. The source roster passed verification against four published manifests.
- Twenty Python regressions and nine J-MiPOD validation tests passed. A generated bracket retained standard J-UNIWARD as eligible and added its requested rung. Native Rust formatting, Clippy across all targets and the targeted AC-limit policy test passed.
- A separate run on the final window and screening code generated and reopened the JPEG artifacts. The unchanged window recipe reused the same receipt, a changed request for selection maps was refused, and a second screening pass reused the verified features. The coin and hidden cases selected identical window coordinates.
- The local pipeline processed five synthetic JPEGs and verified seven bit-exact write/read-back cases. The small CNN and both classical ensembles trained, and the pinned SRNet produced finite scores. The pipeline retained twelve A/B score rows, generated ten figures and their CSVs, and ended with `nothing_to_confirm`. No held-out scoring or opening marker was produced.
- During development, a source fingerprint change invalidated classical features from an interrupted rehearsal. A second run also exposed a new-directory CSV assumption. The corrected rehearsal completed, and the regression suite distinguishes initial window creation from the disappearance of previously completed windows.
- The final deployment's 185 manifest entries matched their members. Package identity `76c3ee8bfe8c51da2db193bfcb96af97aa5921180ba797c23b64100cc982a65d`. Compressed archive SHA-256 `06209dfe4eb5c60a9e1a301b9e6c41926468a9e0918bf183a2398a61d823966b`. The writer remains pinned to `36c96f79413c68cd19d9b9b5b8433ddfeb21ecf9`.

The final package adds the stage-completeness, shard-takeover and model lineage checks. Those paths passed syntax or focused regression checks. The development seal from the synthetic run was checked again with the final code.

## Launch status

The full eligible census, CUDA rehearsal, calibrated ONNX decisions, licensed external control and managed cloud lifecycle remain unverified. Paid launch, scientific confirmation and calibrated detector distribution remain on hold.
