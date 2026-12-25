# JPEG pipeline reference

The current writer is the pinned `stego-core` build. `make_stego.py` uses
`stego-lab` to write, close and reopen each JPEG, verifies its synthetic records,
and compares the recorded coefficient changes with a separate JPEG reader.
CNN scoring and SCA-DCTR take their inputs from those saved files.

This reference covers the current development workflow for protocol 3.9. The parent study directory contains the protocol, the prelaunch audit register and the evidence for the current launch hold.

## Execution stages

The server package defaults to `/workspace/real-stego` for working artifacts
and `/workspace/photos` for downloaded inputs. Start server stages through
[`run_stage.sh`](run_stage.sh), which supervises their entry points. Run
`fetch_loop.sh` and `fetch_results.sh` from the operator's checkout. The
run plan is `studies/jpeg/RUN.md` in the source repository.

| Stage | Entry points | Main artifacts |
| --- | --- | --- |
| Verify inputs and retrieve photos | [source_roster.py](source_roster.py), [fetch_photos.py](fetch_photos.py), [flickr_originals.py](flickr_originals.py) (on the computer that holds the Flickr originals) | Roster identity, pinned Flickr originals, download report with failure reasons and photo digests |
| Build the census and isolate related scenes | [scenes.py](scenes.py), [census.py](census.py), [base.py](base.py) | `scenes.json`, `census.csv`, exclusion and split records |
| Screen candidates on CPU | [cpu_stage.sh](cpu_stage.sh) with `STAGE=screen`, [screen.py](screen.py) | DCTR ranks, targeted diagnostics, mode-2 null test and screening summary |
| Refine screening on GPU | [screen_gpu.sh](screen_gpu.sh), [screen_cnn.py](screen_cnn.py) | Network ranks, per-pair scores and pilot resource measurements |
| Specify follow-up and main-stage inputs | [screen_variants.py](screen_variants.py), [main_variants.py](main_variants.py), [bracket.py](bracket.py) | Variant and family manifests, rungs and STC settings |
| Prepare finalist inputs and classical detectors | [cpu_stage.sh](cpu_stage.sh), [make_stego.py](make_stego.py), [windows.py](windows.py), [dctr_judge.py](dctr_judge.py) | Writer journal, capacity and change records, tiles, features, ensembles and development scores |
| Train networks and analyse development | [gpu_stage.sh](gpu_stage.sh), [train.py](train.py), [score_grid.py](score_grid.py), [admit.py](admit.py), [seal.py](seal.py) | Training recipes, checkpoints, score rows, development analysis and seal |
| Evaluate the frozen confirmation plan | [confirm_stage.sh](confirm_stage.sh), [admit.py](admit.py) | Held-out scores, decision, secondary analyses and archive receipt |
| Download and report | [pack_results.sh](pack_results.sh), `fetch_results.sh`, [science_index.py](science_index.py), [final_report.py](final_report.py), [figures.py](figures.py) | Verified archive members, result index, tables, figures and source CSVs |

## Corpus identity and cohort

Protocol 3.9 records 29,271 candidate paths in
four manifests, documented in `studies/jpeg/data/README.md` in the repository. The roster records digests for the lists.
The fetch stage checks an upstream hash or ZIP member CRC where provided.
IMAGINE rows and unpinned Flickr rows use first-download receipts. A pinned
Flickr original (kind `upload`, written by `flickr_originals.py`) is staged on
the photo volume beforehand and accepted only with its pinned SHA-256 and size.
These checks establish file identity for replay; eligibility depends on the
census and provenance.

The census records the device key, source, quantization quality estimate,
`exact` table-match flag, dimensions, coding mode, partition, group and
exclusion reason. A device key denotes a sensor unit where supplied by the
dataset and can denote a model elsewhere. The split reserves test devices
and divides the remaining validation devices into A and B. A is used for
model and pooling selection. Clean B scores set the operating thresholds.
The scene inventory and exposure list are used for quarantine. The primary
analysis selects one representative per scene and partition before scoring.

## Writers and representations

The pinned `stego-lab` writes each research JPEG. The pipeline closes and reopens the saved file, checks bit-exact extraction, and independently decodes the recorded coefficient planes. The main stage accepts the `variants.json` and `families.json` generated from the finalized screening decisions: they name the screening summary's SHA-256 and hold exactly its finalists, and every added rung's development record is kept in `requests/` beside them. Set `MAIN_VARIANT_DIR`, `SCREEN_SUMMARY` and `SCREEN_JMIPOD`, the completed J-MiPOD follow-up, when packaging those manifests ([run guide](../RUN.md)).

Writer records contain outcome, payload size, capacity and input/output SHA-256 digests. The retained NumPy change list stores a luminance coefficient index and its signed delta. Training and scoring use the luminance and chroma of the saved JPEG.

A window contains 64×64 blocks, or 512×512 pixels. Its key identifies the source photo and block coordinates. Saved training inputs retain the cover representation and the changes measured in the verified stego file.

## Detector inputs and outputs

| Protocol label | Detector | Input |
| --- | --- | --- |
| B1/B2 | EfficientNet-B4 with two training seeds | Decoded luminance and two chroma planes |
| C | SRNet initialized from the pinned Jin checkpoint | Decoded luminance |
| D | DCTR with a Kodovský ensemble | Filter-residual features from luminance |
| E | Selection-channel-aware DCTR with a Kodovský ensemble | Luminance features and estimated change probabilities |

Training records identify selected windows, settings, seed, initialization
and checkpoints. `score_grid.py` evaluates the full window grid, including
edge-aligned windows, and records max, mean and top-five mean per photo.
Training and scoring use FP32 with TF32 disabled. The production CUDA environment and full-resolution performance remain conditions of the study launch.

[The admission analysis](admit.py) measures detection excess
`E = TPR − FPR` over matched records at the clean-B threshold. Report the
assigned and paired denominators, the scope of the estimator, the model
and pooling choices, and the evidence for each load. A result that failed
eligibility, writing, readback or scoring does not count as a paired score.

## Confirmation and evidence

The development seal identifies the plan, effective partition rules, checkpoints and development scores. The independently recorded seal permits a single scoped confirmation. Every confirmation job records the identity of its validated score rows. The analysis and archive verifier check those receipts before accepting data.

The receiver supplies the recorded package identity, expected screening role and, for confirmation, the recorded development seal. Reports and figures recheck the archive manifest and its files before reading results. Full archives contain per-file records and operational metadata. The public summary uses an allowlist of aggregate decisions. Retain the effective configuration, dependency lock, model identities, expected artifacts and paired scores with the study record.

[export_model.py](export_model.py) can produce an ONNX file and detector
metadata. The export is an experimental artifact. Its checkpoint binding,
calibration and parity evidence require the checks in the prelaunch audit
before distribution or use in the product.

## Failure handling

The stage runner retries some interruptions and uses persisted stage state.
Writer refusals and per-image errors remain part of the experiment record.
The watchdog uses completed work and declared time limits; the observer
reads the stage and provider state. Verify shutdown and preserve the source volume while the audit hold is
open. Archive integrity verifies retrieved members. A separate completeness
check against the frozen run is required before deletion can be considered. The current operation scripts
have open termination and observer findings, and the study budget is a
planning ceiling rather than a provider-enforced limit.

Historical implementation notes and older rehearsal paths are retained in
the local research archive. See `studies/jpeg/TESTS.md` in the repository for
the checks tied to specific packages.
