# AUD-017: JPEG experiment checks

These checks exercise the [JPEG study](../../../../../studies/jpeg/README.md) at `dcb643718d641143d311d401170fe6906c9f7043`. Read the [findings](../../../../../studies/jpeg/audits/0.1.0.md#aud-017) before interpreting the failures. This is a test of the experimental design and its implementation, not a detector benchmark.

## Inputs and environment

Use Linux x86-64, CPython 3.14, a disposable environment and a writable temporary directory on disk. Run from the repository root. The four source lists, exposure register, screening variants and Python modules are in `studies/jpeg/server/`. No original photographs, keys, pretrained weights, deployment, writer or GPU are needed. Only the installation step needs the wheel sources. The pins here are for this CPU check, not a replacement for the study's production lock.

```bash
audit=docs/audits/harnesses/0.1.0/AUD-017
tools="$HOME/Documents/bip_tools/workingspace/uv"
export TMPDIR="$HOME/Documents/bip_tools/tmp/stego-detectability-aud017"
export UV_CACHE_DIR="$tools/cache"
mkdir -p "$TMPDIR"
"$tools/0.13.10/uv" venv --python python3.14 "$tools/aud017-env"
py="$tools/aud017-env/bin/python"
"$tools/0.13.10/uv" pip install --no-config --require-hashes --only-binary=:all: \
  --python "$py" -r "$audit/requirements.txt"
export CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
"$py" -IB "$audit/study_checks.py"
```

Use an unused environment path for creation. On another system, set `tools` and `TMPDIR` to the corresponding local directories. Leave all `REHEARSAL_*` variables unset. The checks create and remove temporary JPEGs, tensors, a small CPU model, manifests and score files. The full calculation includes the ordinary double bootstrap and can take several minutes.

## Reading the result

On the reviewed commit the command exits **1**: 16 test methods, 13 failed assertions across eight methods, no test errors. Subtests account for multiple assertions in one method. These are regression expectations, including stronger safeguards where the protocol is underspecified. They must not be inverted to make the baseline green. The process exits 0 only if all expectations hold. An import failure, traceback outside an assertion, or a different failure count needs investigation.

| Check | What runs and where it stops |
| --- | --- |
| Assignment | The real planner sees 12,000 synthetic paths. The writer version reply is simulated. A Python call hook captures the actual dispatch arguments before any writer work. An independent hash partition supplies the expected sets. |
| Scene isolation | Eight generated JPEGs pass through `scenes.py` and `census.py`. The test checks quarantine, then varies the synthetic prefix length, inspects pilot fitting and validation assignments and checks the four null-fold matrices using scene markers. It trains neither the CNN pilot nor a null classifier. |
| Training | `train.py` trains EfficientNet-B0 for one epoch on generated coefficient arrays. The check verifies the receipt, A-only validation and the relationship between processed pairs and claimed training photos. |
| Statistical decisions | Synthetic score files exercise the grid, pooling, ties, paired support, the 999/1,000 B boundary and the curve. A separate band with no B images of its own uses the global B threshold, as specified in protocol 3.9. A four-judge case goes through `development()` and `seal.plan()` only. Tying the single positive with its cover gives a negative control for `informative()`. |
| Confirmation | A separate synthetic proposal goes through `admit.confirmation()` with scores for three parts. A small receipt fixture tests `Confirmation.receipt()` with repeated, missing, conflicting and mismatched rows. Neither fixture creates a valid deployment seal or opens a scientific test. |
| Declarations | Generated and deliberately altered manifests exercise the common cap, standard finalist and permitted subdivisions. The altered manifests are not claimed to be normal generator output. |

For the eight passing controls alone, use the same environment:

```bash
"$py" -IB "$audit/study_checks.py" \
  StudyChecks.test_roster_identifiers_and_exposure_paths \
  StudyChecks.test_representatives_are_chosen_before_scores_and_exposure_follows_bytes \
  StudyChecks.test_score_grid_and_false_alarm_edges \
  StudyChecks.test_excess_can_reject_but_poor_support_cannot_admit \
  StudyChecks.test_partial_b_calibration_is_distinct_from_matched_a_support \
  StudyChecks.test_a_separate_quality_band_uses_global_b_calibration \
  StudyChecks.test_confirmation_stops_at_the_first_nonpass_and_respects_power \
  StudyChecks.test_confirmation_receipts_bind_test_rows_to_the_input_and_cohort
```

Expected: `Ran 8 tests`, `OK`, exit 0. Python can also report unclosed readers in the study code. Counts and decisions are the comparison points; temporary paths, timing, weights and command-log hashes are not portable.

To isolate the single-pair finding, run `"$py" -IB "$audit/study_checks.py" StudyChecks.test_one_pair_cannot_establish_a_family_positive_control`. Expect exit 1 on the reviewed code, one matched pair, `control gate True power True`, three jobs, and a non-informative tied control.

## Changes after the audit

- 18 December 2026: `requirements.txt` pins Pillow 13.0.0 (the CPython 3.14 x86-64 wheels, regular and free-threaded, with their PyPI SHA-256) instead of 12.1.1, which carries 98 known advisories, among them a heap overflow in its JPEG draft path (AUD-021-SEC001). The study code refuses an older Pillow before it opens a photo. Nothing else in this folder changed.
