# Verification record

Historical rehearsal logs and coverage files remain in the local research archive. The current checkout can run the roster verifier, the Rust suite and the packaged synthetic smoke command from the JPEG guide.

## Current component checks

These are the commands for the current checkout, not results; the dated sections below hold results. Run `python3 -I studies/jpeg/server/rehearsal-kit/test_regressions.py` with the study dependencies to check scene orientation, exposure aliases, archived evidence and missing selection maps; since AUD-020 and AUD-021 also the report gate's archive checks (an index or manifest the archive brings, sparse or oversized members, the expected package and seal) and the report's published reasons, open upper endpoint and eligibility tables. Run `test_laptop_tools.py` for the laptop tools' bounded and escaped replies, the provider's addresses and the external control's downloads, and `test_decision_records.py` for the decision records (fine-tunes and the null network at their plateau, exact boundaries, the 20,000-photo decision, final cells, the records lock and whole writes, recomputed null tests, the seal's partition checks). Run `python3 -I studies/jpeg/server/rehearsal-kit/test_study_rules.py` to check the rules fixed after AUD-017 and AUD-018: the writer plan of sharded pods and its exit statuses, unique variant names, canonical photo paths, the guard's process group, the scene distance, the merge of retired writer results, scene-separated training and screening lists and the census quarantine, main manifest caps, finalists bound to the screening summary, bracket rungs resolved to their kept requesting records over two bracket rounds, roster regeneration, the support of the positive control, finished learning-curve runs, one batch for every network and the rungs the development analysis holds back, the photos and negatives a training run used at its chosen epoch, the final report's training table and line reading. Since AUD-020 and AUD-021, `test_census_rules.py` checks the census's long headers, unreadable and RGB-coded photos (R, G, B component ids with or without JFIF), camera-less and diagnostic photos, its scene inventory and the diameter of scene groups, and `test_declarations.py` the declarations: plain names, the generator's screening list, exact rung variants, finalists and request records recomputed from their rows (a Mode 2 null row without an outcome does not pass); the writer's resume and group results, the writer's refusal of an RGB-coded cover, the tools' identity and the judges' progress while they hash. `test_study_rules.py` also runs `test_decision_rules.py`, which checks the registered decision rule against known answers worked out by hand, from closed forms or published tables: the threshold rank, the exact bounds, the rung, margin, coverage, power, bracket, L*, winner and confirmation rules, the finalist rule, both null tests, the test split and the fine-tune schedule; each of the 26 rule mutations of the AUD-021 harness (`decision_mutants.sh`) fails at least one of its tests. `test_decision_answers.py` adds known answers for the constants and boundaries those tests left free (AUD-022-ARC002): the informativeness thresholds, the support and calibration minimums, the bootstrap's quantile, rounds and weighted threshold rank, the ROC guard's rounding and tie fraction, the network null test's recomputation, both null tests' device minimums and criterion, final cells, the coverage studies and the decision resolution of `over` and `reaches`; each of the seventeen rule changes of AUD-022 fails one of them. Run `python3 -I studies/jpeg/server/rehearsal-kit/test_photo_sources.py` to check photo retrieval without network: which download failures are tried again, the limits on responses and ZIP inflation, the shared CA bundle, the refusal of a reduced Flickr copy, pinned Flickr originals in the fetcher and `flickr_originals.py` (edited or removed pins, a stopped run, staged bytes), and the reasons in the fetch report; since AUD-020 and AUD-021 also the frame header read before any decode (unsupported and oversized frames), one decoder with or without djpeg, a published file that does not decode cleanly, the CA bundle chained to a system root, list paths that climb out of the stage, and the Pillow floor. Run `python3 -I studies/jpeg/server/rehearsal-kit/test_report_groups.py` (about a minute) to check the report groups of protocol section 5.3: two sealed synthetic confirmations, with and without processed and diagnostic test photos, decide alike while the one with them scores and reports them by group; a missing or changed reported row is refused like a cohort row; each test photo falls in the groups its census row names; and the group table flags scores above the frozen threshold and marks small groups indicative. Run `python3 -I studies/jpeg/server/rehearsal-kit/test_operations.py` to check the operation scripts on stub stages, without network, GPU or photos: the heat guard freezes and stops what its command starts in another session through a cgroup of its own, by default a child of its caller's cgroup, which a test checks, so that the caller's memory limit and freeze still hold (the AUD-022 harness's guard probe checks both) and refuses a machine whose CPU sensor it cannot read unless one is named; every stage locks its work folder, a development stage does not start once the seal is recorded, and the development analysis is kept once the test is opened; a package runs only with its identity file and the entries its manifest lists, the stage scripts run Python isolated, and `source_roster.py` and `train.py` take torch, timm, jpeglib, NumPy, SciPy and Pillow from the installed packages even with a planted module beside them (every server module appends its folder after the installed packages); nothing of an attempt outlives it, a timed confirmation step stops its whole process group, repeated starts leave at most one Python environment, and the CPU stage stops after the census when asked. The cgroup checks are skipped where the guard has neither a systemd user scope nor a delegated cgroup v2 subtree. Since AUD-023, `test_operation_limits.py` (about 90 seconds) checks the same scripts at their limits: a sensor that is lost or a threshold a millidegree away, a refused pause or resume, a command that ends at its deadline, a rerun with an old log, a slow installer inside the setup time, markers that cannot be written, the reasons the stages print and the logs they name, and a download loop near its deadline. `test_source_tools.py` checks the photo sources and small tools: one acceptance rule for new, kept and uploaded photos, a decoder without an answer, the roles of the frozen list, errors of the Commons API, shard records and refusal codes, command-line arguments, the files a figures run may replace, the pod list and the Python locks. Run as scripts, these suites fail on any unclosed file, their own or a server program's, and refuse `REHEARSAL_*` overrides (`suite.py`). These suites use only synthetic records and images. The packaged smoke (`local_smoke.py`) runs the pipeline's Python steps on generated photos, with a census and variants written for it that the production checks would refuse; it does not run `run_stage.sh`, the stage scripts, `watch.sh` or `pack.sh`, so it does not check the orchestration.

The local roster verifier checks the four manifests and their combined digest. The Rust crate has native debug and release gates on Linux x86-64 with Rust 1.99.1. The independent J-CRFW oracle and J-MiPOD recovery tests use synthetic inputs. The packaged JPEG smoke uses generated images and a small CPU training run. See the [JPEG guide](README.md#local-checks) and [J-CRFW report](tools/stego-next/docs/J-CRFW-REPORT.md#reproducing-the-checks) for commands.

Coverage below applies to the named historical packages and scopes. The CUDA study, scientific confirmation and calibrated ONNX distribution require separate verification.

## AUD-008 launch candidate, 17 November 2026

Pack `3acee67c` passed 26 probe groups and an integrated CPU screening and restart check. Coverage was 2,632 of 6,698 Python statements (39.3%). The marker for a verified Vast transfer lives on the laptop. The fixture checks the persisted retry budgets and exercises both the regular and compact disk manifests. The fresh smoke check reused public input windows and trained its own model. The separate 26-step full Docker rehearsal below belongs to an earlier package. [AUD-008 results and launch conditions](audits/0.1.0.md#aud-008-remediation) · Coverage by file (archived as `rehearsal/coverage/out-3acee67c/report.txt`).


## Readiness fixes and the Flickr roster, 16 November 2026

The readiness review of pack `ab590696` (`rehearsal/vast-support/READINESS-ab590696.en.md`) reproduced
a stale destination certified after a failed copy, an idle instance after a failed first stage of a chain,
a refused stop taken for success, a stale ssh address, a rehearsal that could not be resumed, an empty
network pilot taken for a finished one, and a test that could be opened while a bracket rung was pending.
Each now has a regression case:

- `rehearsal/vast-support/vast_probe.sh`, 51 checks: a refused stop, a failed chain stage that stops the
  instance, the manifest made before the download, a failed copy that is not checked, an older snapshot on
  the destination that gets no receipt, a stopped source checked only against the laptop's manifest record,
  the address and state from the instance's current record, a stopped instance confirmed by the watcher,
  the offers' rental duration, the pilot's completeness and the open-bracket gate. Run on the scripts from
  before these fixes (the archived copy of the scripts as they stood before them), 24 of the 51 fail.
- `rehearsal/vast-support/rehearsal_driver_probe.sh`, 8 checks in a clean container on stand-in stages:
  no CUDA, a failed stage resumed with `FROM=N`, the test device kept across tries, an archive that cannot
  be made. On the driver from before (`before-driver-0116/`), 7 of the 8 fail.
- `py_fixes_probe.py` now writes a whole pilot in the new format; `control.py` checks the sizes of its parts
  whenever BOSSbase holds enough images for the split.

Protocol version 3.8 adds the Flickr list (`photos-flickr.jsonl`, a draft of 207 rows) as a fourth manifest
for training and test; the roster tests pass 8 of 8, and the list check of AUD-005 passes 5 of 5 on 21,326
paths. All 25 probe groups pass on pack `c37977eb` (source fingerprint `1ec7d4787e506e74`; records
`rehearsal/coverage/out-c37977eb/`): 2,405 of 6,513 Python statements
(36.9 %). The 26-step Docker pass on `c37977eb` started at 02:18 on 16 November
(`rehearsal/docker-main/final-pass-2026-11-16-c37977eb.log`).

## Restored inventory, control configuration and server rehearsal, 15 November 2026

Protocol version 3.7 restores the 21,119-path inventory of version 3.5 and approves the external control
(BOSSbase 1.01, BOWS2). Its four archives answered with the sizes the code expects (HTTP 200, 15 November).
`source_roster.py` now lets the sources named in `first_download_sets` (IMAGINE, whose rows carry no
digest) be fixed by the photo receipt at the first download. The roster tests
(`rehearsal/source_roster/check.py`) pass 8 of 8; the new one fails on the code from before
(`before-first-download/`). The list check of AUD-005 (`rehearsal/exclusion/check_lists.py`) passes 5 of 5
on the restored lists: no path, address or SHA-256 twice, and 510 exposed photos for the census to take out
of the test.

All 24 probe groups pass on pack `691333ee` (source fingerprint `fa6c40fc47cb1be9`): 2,395 of 6,480 Python
statements (37.0 %). Records: `rehearsal/coverage/out-691333ee/`. Pack `ab590696` adds only the server
rehearsal (`rehearsal-kit/`, outside the code fingerprint) and its section of `VAST.md`. Its list step and
roster were checked on the laptop against `source_roster.py`. The script itself needs a GPU and has not run
yet.

## Vast.ai as the main target, 15 November 2026

Pack `7480a18f` (source fingerprint `210e02e8620d07bb`) makes Vast.ai the main target. A stage now takes its
cores and memory from the container's cgroup limits, not from `nproc`. Before a Vast instance stops,
`run_stage.sh` writes a SHA-256 manifest and an inventory of its disk, and nothing goes to the stage's log
after that. `vast_transfer.sh` checks a copy against both, checks that the source did not change during the
copy, copies the disk of an instance that no longer starts (`STOPPED_SOURCE=1`), and deletes stale entries
on the destination only with `PRUNE=1`. `fetch_results.sh` and `watch_pods.sh` accept `vast:ID`, and
`vast_offers.sh` lists offers and prints the rent command without renting.

All 24 probe groups pass. `vast_probe.sh` has 32 checks. Run against the scripts from before these changes
(`rehearsal/vast-support/before-vast2/`), 21 of them fail. Run against the intermediate runner that still
wrote to the log after the manifest (`before-logfix/`), exactly that check fails. Coverage.py measured
2,395 of 6,477 Python statements (37.0 %); the figure did not change because the changes are in shell.
In a container limited with `docker run --cpus=3 --memory=2g` (Ubuntu 24.04), the new functions returned 3
cores and 2 GB while `nproc` returned 16. The stand-ins replace `vastai`, `ssh`, `scp` and `runpodctl`. No
Vast machine was rented, so a real copy, stop, restart and CUDA on Vast are still unproven. Records:
`rehearsal/coverage/out-7480a18f/`.

## Vast.ai support, 15 November 2026 (pack 6bc35ce1)

Pack `6bc35ce1` (source fingerprint `48d1e59948651b3c`) adds Vast.ai beside RunPod: `provider.sh` (which
cloud, how the machine stops), `vast_transfer.sh` (instance-to-instance copy proved by a SHA-256 manifest)
and `VAST.md`. All 24 probe groups pass on it, `vast_probe.sh` among them (13 checks: provider detection,
the stop of a Vast instance and of a RunPod pod, `run_stage.sh` stopping a Vast instance, a copy cut off and
resumed, a damaged file refused, a busy or stopped machine handled), and the roster check (7 tests).
Coverage.py measured 2,395 of 6,477 Python statements (37.0 %); the run was made just before a one-line
shell change in `run_stage.sh` (it now refuses to start without `provider.sh`), after which the two groups
that run it passed again (`aud006_probe.sh` 29 checks, `vast_probe.sh` 13). The stand-ins replace
`vastai`, `ssh` and `runpodctl`: no Vast account or machine was used, so a real copy, a real stop and
CUDA on Vast are still to be checked on a pair of machines. Records: `rehearsal/coverage/out-29d11389/`.

## Source inventory preflight, 15 November 2026

Seven local regression tests passed with synthetic files. They check source-list digests, independent workspace identity, source SHA-256/SHA-1 and ZIP CRC, refusal of mismatched media, frozen membership after a partial download, loss of the receipt with an existing census, and deferred external-control material. Coverage.py reported 124 statements, seven missed, 54 branches and two partial branches (95% combined coverage) for server/source_roster.py. All seven changed server shell entry points parsed successfully. The checked source roster contains 18,150 paths. The rehearsal reported below predates this amendment. No paid or scientific run was used for these checks.



## Local 26-step rehearsal on 15 November 2026

All 26 operational steps passed on pack `1405046c` in isolated Linux namespaces. The retry after a killed trainer kept 15 completed fits intact. A clean repeat kept all 37 existing fits. Adding a rung produced three new fits. Transfer checks covered interruption before acknowledgement, archive and member corruption, and a stale confirmation receipt. The regression probe passed 29 checks. Both logical workers shared one Linux host. CPU models and relaxed scientific thresholds exercised the control flow. CUDA, cross-host storage and the production detector outcomes require their own evidence.

Step logs, archive hashes and limitations (archived as `rehearsal/short26-main-1405046c-tp_z69_b/RESULTS.md`) · Machine-readable evidence (archived as `rehearsal/short26-main-1405046c-tp_z69_b/RESULTS.json`)

## Docker final pass on 16 November 2026 (pack c37977eb)

All 26 steps of `rehearsal/docker-main/final_pass.sh` exited 0 on pack `c37977eb5473e0b8…0c62`, which did not change during the pass (step 26). Steps 1 to 7 ran first. The rehearsal was interrupted during step 16 and resumed from that step. Steps 22 (`shards-refused`) and 25 (`shards-main`) failed twice, each time on the harness, not on the pack: `shards.sh` seeds the main-stage work folder with what the screening leaves, and it left out the source roster's identity (`source-roster.sha256`), then the photo receipt (`photo-digests.json`). The roster checks of protocol 3.8 rightly refused that folder. With both copied, the two scenarios passed. Logs: `rehearsal/docker-main/final-pass-2026-11-16-c37977eb*.log`, the step logs in `rehearsal/docker-main/final-pass/`, and the failed attempts in `final-pass-c37977eb-first-22-25/` and `final-pass-c37977eb-second-22-25/`.

## Historical coverage for package 7e5e2e1f

Pack `7e5e2e1f`, local script fingerprint `f10b6576a4f7f76b`, Linux x86_64. All **23 groups** passed. Coverage.py measured **2,392/6,344 Python statements (37.7%)**. The AUD-007 group includes 13 small regression scenarios. Separate offline container tests checked ownership transfer and crash recovery through the shipped entry points.

Per-file line coverage (archived as `rehearsal/aud007-fixes/results/final/report.txt`) · Group log (archived as `rehearsal/aud007-fixes/results/final.log`) · [Archive and limitations](audits/0.1.0.md#aud-007-remediation)

The historical commands were `bash rehearsal/coverage/run_coverage.sh` with `COVERAGE_OUT` set to a fresh absolute directory, and `bash rehearsal/aud007-fixes/container_recovery.sh` for the focused container check. The retained harnesses require their corresponding package and local fixtures.

## Historical measurement for 6f5d4138

- Date: 15 November 2026.
- Source: `server/` with fingerprint `c56c0870599caeb5`, the first 16 hex digits of the SHA-256 over the
  sorted `sha256sum` lines of `server/*.py` and `server/*.sh`. Four scripts used on the laptop are excluded from the server pack. The complete local fingerprint and the shipped subset have distinct values.
- Platform: Linux 7.0.0-43-generic x86_64 (the laptop). Python 3.14.4 in `tmp/stego-gpu/venv`.
- Tool: coverage.py 7.17.3, line coverage, statements of `server/*.py`. Backup copies (`*.bak-*`) that
  the probes load as the "before" code are left out.
- Command, from `tmp/real-stego`:

      run-capped --mem 3000M --time 60m -- bash rehearsal/coverage/run_coverage.sh

  The records are in `rehearsal/coverage/out/`: `report.txt` (per file), `coverage.json`, and one log per
  probe.

**Result: 2,267 of 6,269 statements, 36.2 %.**

| File | Statements | Missed | Covered |
| --- | --- | --- | --- |
| admit.py | 654 | 252 | 61.5 % |
| base.py | 226 | 39 | 82.7 % |
| census.py | 156 | 125 | 19.9 % |
| common.py | 23 | 6 | 73.9 % |
| control.py | 409 | 279 | 31.8 % |
| dctr_judge.py | 373 | 151 | 59.5 % |
| final_report.py | 323 | 11 | 96.6 % |
| logs.py | 28 | 0 | 100.0 % |
| make_stego.py | 833 | 583 | 30.0 % |
| null_net.py | 84 | 66 | 21.4 % |
| report.py | 122 | 106 | 13.1 % |
| score_grid.py | 150 | 111 | 26.0 % |
| screen.py | 535 | 215 | 59.8 % |
| seal.py | 132 | 112 | 15.2 % |
| stc_sweep.py | 122 | 48 | 60.7 % |
| targeted.py | 181 | 74 | 59.1 % |
| train.py | 350 | 306 | 12.6 % |
| windows.py | 199 | 156 | 21.6 % |
| workdone.py | 14 | 7 | 50.0 % |

The probes reach none of these files: bracket.py, build_photo_list.py, curve.py, dctr_fast.py, evaluate.py,
fetch_photos.py, import_share.py, main_variants.py, merge_shards.py, parts.py, scenes.py, screen_cnn.py,
screen_variants.py, secondary.py, watch_judge.py (run by its probe as a child), wikimedia_list.py.
Together they have 1,355 statements.

## Suites run

All 22 probes passed. The checks are the probes' own counts.

| Probe | Checks |
| --- | --- |
| imports_probe.py | 3 |
| null_gate_probe.py | 10 development and 5 confirmation cases |
| bracket_stc_probe.py | 15 |
| seal_probe.py | 28 |
| feature_cache_probe.py | 27 |
| helper_fence_probe.py | 18 |
| stall_probe.py | 22 |
| stc_sweep_probe.py | 26 |
| average_bound_probe.py | 104 |
| cohort_probe.py | 29 |
| trellis_plan_probe.py | 104 |
| assess_regress.py | 15 |
| jsonl_stream_probe.py | 21 |
| py_fixes_probe.py (AUD-004, AUD-005) | 29 |
| census_probe.py (exclusion of exposed test photos) | 8 |
| aud005_probe.py (AUD-005) | 26 |
| dctr_marker_probe.sh | 23 |
| launch_failure_probe.sh | 68 |
| setup_deadline_probe.sh | 56 |
| cancel_probe.sh (AUD-004) | 9 |
| pack_claim_probe.sh (AUD-004, AUD-005) | 44 |
| aud006_probe.sh (AUD-006: watchdog, lease, failed parent, runner, observer) | 25 |

The AUD-004 probes were also run against the code from before those fixes (`rehearsal/aud004-fixes/before/`).
There they fail as expected: 9, 32 and 18 problems. `census_probe.py` fails 7 of its 8 checks on the census
before the exclusion, `aud005_probe.py` fails on the code before the AUD-005 fixes from its first checks, and
`aud006_probe.sh` fails 22 of its 25 checks on the code before the AUD-006 fixes.

## What the number does not cover

- **Shell scripts.** The stage scripts, `watch.sh`, `pack_results.sh`, `guard.sh` and the others are
  tested by the shell probes above. Their coverage is not measured: no shell coverage tool (kcov,
  bashcov) is installed on this machine.
- **Child processes.** A probe that starts a server script as `python3 -I script.py` gets no
  measurement from that child. `-I` ignores the environment variables that would carry it. This is
  why `seal.py` and `train.py` read low although probes exercise them: `seal_probe.py`
  runs `seal.py` and `admit.py` as children, `py_fixes_probe.py` runs `train.py --identity` as one,
  and `census_probe.py` runs `census.py` as one.
- **The container rehearsals.** The full pass (26 steps in Docker; on pack cbc27193, logs in
  `rehearsal/docker-main/`; on pack 3539ac7d it stopped at step 6 on a fault of the AUD-005 fixes, fixed since;
  on pack 6f5d4138 started on 15 November at 08:45) runs every stage end to end on a small set of public photos. That run is
  not measured for coverage. The confirmation's GPU half was rehearsed again on the AUD-004 fixes
  (`rehearsal/aud004-fixes/confirm-gpu-*.log`).
- **GPU code paths.** No GPU on the laptop. Training and scoring run on the CPU (`ALLOW_CPU=1`) with a
  small network.

## Earlier results

- 15 November 2026, source `32eb521103610291` (the AUD-006 fixes before the tiny-rehearsal list fix): 22
  probes passed, 2,265 of 6,267 statements, 36.1 %.
- 15 November 2026, source `240171a766d37e25` (pack 3539ac7d, before the AUD-006 fixes): 21 probes
  passed, 2,239 of 6,168 statements, 36.3 %.
- 15 November 2026, source `e6b97627d3d537a5` (before the AUD-005 fixes): 19 probes passed, 2,135 of
  6,082 statements, 35.1 %.
- The probe runs of 14 November 2026 (`rehearsal/aud003/run-probes-ready-5*.log`) had no coverage
  measurement.
