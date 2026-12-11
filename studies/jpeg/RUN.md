# Running the JPEG study

The current package supports local rehearsals. The managed stages remain on hold. See the [study status](README.md#status) for the release conditions and the [pipeline reference](server/DESIGN.md) for the current stage contracts.

## 1. Prepare the package and verify the corpus

Pin the protocol, declared screening profiles, vetted photo roster, exposure register, dependency lock and initial checkpoints. Build a new archive with [pack.sh](server/pack.sh) and retain its SHA-256 and `PACK-IDENTITY`. The package includes the chosen stego-core commit. Use the roster and scene inventory to create the census before training. Keep the photo digests, scene groups, exclusions, and partition configuration with the census.

Set `EXPECTED_PACK_IDENTITY` for stage supervision to the recorded package identity before launching the package. Run the packaged [local smoke check](README.md#local-checks) before proceeding. The small CPU rehearsal exercises writing, independent readback, training and analysis without accessing scientific test data.

## 2. Screen candidates

The CPU screening runs `cpu_stage.sh` with `STAGE=screen`. The network screening runs `screen_gpu.sh` and keeps the CNN scores and pilot measurements. Screening uses the reserved development cohort. Rank the J-UNIWARD candidates and generate the J-MiPOD follow-up with the command in the screening summary. The package uses the pinned writer's STC settings.

Freeze the profile list and generate the main-stage `variants.json` and `families.json` with [main_variants.py](server/main_variants.py). The main comparison includes standard J-UNIWARD. Set `MAIN_VARIANT_DIR` to the generated files and `SCREEN_JMIPOD` to the retained follow-up manifest when building the main-stage package.

## 3. Train and analyse development

The GPU entry points require Linux and a CUDA-enabled PyTorch environment compatible with the local NVIDIA driver. They try an FP32 operation on each device visible to PyTorch and assign jobs in the order of the inherited `CUDA_VISIBLE_DEVICES` mask. Device names are diagnostic. Set `BATCH` and `SCORE_BATCH` to suit the available GPU memory. `ALLOW_CPU=1` permits CPU-only rehearsals.

The main CPU stage writes supported JPEGs, reopens them, verifies extraction and prepares the feature and window indexes. The GPU stage trains the judges, pools whole-photo window scores, chooses candidates on A, calibrates on B and records the development decision. Record missing cases and their denominators. Keep detector checkpoints, training lists, scores and provenance with the run.

Before confirmation, preserve the exact development seal outside the compute instance. The confirmation stage follows that seal's winning families, rungs and bands. The standard-method secondary comparison takes place on A. The held-out confirmation answers the frozen admission questions.

## 4. Retrieve and report

Set `EXPECTED_PACK_IDENTITY` to the identity recorded before execution, `EXPECTED_PACK_MANIFEST` to the local file ending in `.files.sha256` and, for confirmation, set `EXPECTED_DEV_SEAL` to the recorded development seal. Run [fetch_results.sh](server/fetch_results.sh) for the appropriate archive. It verifies the transfer and builds the scientific index before acknowledging the result.

For an unpacked archive, `science_index.py --work DIR --archive NAME --expected-package ID --package-manifest FILE` verifies the manifest and planned evidence. Also supply `--expected-seal SHA256` for confirmation and `--control` when the frozen plan includes external controls. Use `final_report.py --work DIR` and `figures.py --work DIR --stage dev` or `--stage confirm` on the verified archive. The tools recheck the inputs before using them. For local rehearsals, `--local-preview` labels the result as unverified.

Full archives remain private because they include per-photo evidence and operating metadata. Use `final_report.py --work DIR --public-summary FILE` to write the aggregate confirmation decisions. Verify model licences and export parity before any distribution of detector weights.

## Package history

The AUD-008 rehearsal package had SHA-256
`3acee67c48c5fa7c97d28f96a6ef31cde986bdb9c8b2d1f308cbf25cc7b02483`
and was retained as `real-stego-pack.tar.zst.bak-3acee67c`. The
November 24 package for protocol 3.9 added σ variants, the reference,
and the full Flickr list. Its SHA-256 was
`44800cacbf0bd85a2df25cfc65a8aa114c750ead38a280c2c6a79623096875f2`,
with PACK-IDENTITY
`6bf7b1d6b734365a98595e28f30f00f091a8ce4ad813c74c112cf9ab9030c4f2`.
The local end-to-end rehearsal used candidate `38489da0…`, which
differed in `rehearsal-kit/` and `VAST.md`. At the time of the note,
that candidate had not received an external review. Each rebuild
produces a new artifact and hash. Verify
`sha256sum -c real-stego-pack.tar.zst.sha256` both before transfer and
after upload when using a recorded package. [AUD-008 remediation](audits/0.1.0.md#aud-008-remediation)

The AUD-007 package was `7e5e2e1f`. The training failure-handling fix
entered `packs/real-stego-pack-1405046c.tar.zst`. The remediation record
contains the hashes, checks, and conditions for unattended rental.
[AUD-007 remediation](audits/0.1.0.md#aud-007-remediation)

## Historical implementation checks

The following table records the state at the time of the original
checks. It does not validate the relocated source or a paid run.

| Component | Stage | Recorded check |
| --- | --- | --- |
| `pack.sh` | 0 | Built the package. |
| `cpu_stage.sh` with `STAGE=screen` | 1, 3 | Passed in a clean container, including code and shard-count mismatches, absent helper, and interruption and resume during writing. Records matched the uninterrupted run. |
| `fetch_photos.py`, `census.py`, `merge_shards.py` | 1 | Exercised in version 2.5 and in a container. |
| `make_stego.py` | 1, 3, 5 | Exercised in rehearsals. |
| `pm1_ref.rs`, `wetpaper.rs` | 1, 3, 5 | Rule checks and readbacks 14/14 and 24/24. Hidden records up to 4 KB. |
| `screen_variants.py` | 1, 3 | Generated the lists. |
| `screen.py` | 1, 2, 3 | Two rehearsals, with the null test passing. |
| `screen_cnn.py`, `train.py`, `screen_gpu.sh` | 2, 6 | Synthetic CPU checks. The screening GPU pilot remained outstanding. |
| `main_variants.py` | 4 | Generated finalist lists. |
| Colour-aware `windows.py` | 5 | Exercised in a short main-stage rehearsal. |
| `gpu_stage.sh`, `curve.py` | 6 | Curve arithmetic, stage queue, and forced interruption and resume exercised. |
| `score_grid.py`, `dctr_fast.py`, `dctr_judge.py`, `admit.py`, `pm1_ref pmap` | 6, 7 | All 12 AUD-002 findings corrected and rechecked on the review cases. |
| `null_net.py`, `secondary.py`, `bracket.py`, `confirm_stage.sh`, `final_report.py` | 6–8 | Written November 13 and tested on synthetic data. A full main-stage container run remained outstanding in this record. |
| `control.py` | 5, 6 | Written November 13. All steps exercised on 20 substitute images. |
| `stc_sweep.py` and writer `height=`/`segment=` | 3, 4 | Written November 13. Read back 48 of 48 records. |
| `science_index.py`, `figures.py`, `fetch_loop.sh` and `final_report.py` denominators | 8 | Written November 24 for protocol 3.9. Checked on downloaded short-rehearsal output. |
| Starting weight records in `train.py` | 6 | Written November 24 and exercised on CPU in a PyTorch container. |

An earlier screening-path review identified and resolved 11 issues,
recorded in the local `review-1/REVIEW-BRIEF.md`. AUD-001 documented
28 findings and AUD-002 documented 12. The November 13 work to script
the remaining stages was recorded in `v3-parts/v3_5/CHANGES.md`.
[Audit record](audits/0.1.0.md) · [Rehearsal history](TESTS.md)

## Run records and operating rules

Document the rental budget and infrastructure, any decision to extend
training to 20,000 images, the bracket and development seal, the
authorization to open test, and the protocol publication. Retain the
package hashes, logs, corrected scripts, and downloaded results.
Rehearse each paid stage before its main run.

Use only public photographs and synthetic payloads. Open the held-out
test once after recording the bracket. Resume interrupted stages with
the same inputs and command. Verify the required download before
removing each stage's compute resources, and preserve the volume
until all final checks pass.
