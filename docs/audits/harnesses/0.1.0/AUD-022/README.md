# AUD-022: verification of the AUD-020 and AUD-021 fixes

These checks belong to [AUD-022](../../../../../studies/jpeg/audits/0.1.0.md#aud-022), the full audit of commit
`fc245a351c00dfd3fb76c8701c375caeb1267d19`, which holds the fixes of `6dc894c` (the Rust crate) and `231da4e` (the study
pipeline, its tests and documents) for the findings of AUD-020 and AUD-021. Read the record before interpreting a result. The
fixtures are synthetic: no photograph, provider account, GPU or network is needed, and no scientific test is opened.

## Inputs and environment

Run from the repository root of a clone with its history (the scripts read earlier commits with `git archive` and `git show`),
on Linux x86-64 with Python 3.14 and the study's dependencies (NumPy, SciPy, Pillow 13.0.0 or later, jpeglib, PyTorch, timm,
sealwatch), GNU tar and coreutils. `CARGO_PROBE=1` needs Rust 1.99.1 with the crate's dependencies in the Cargo cache;
`GUARD_PROBE=1` needs a systemd user session. Leave every `REHEARSAL_*` variable unset; the scripts unset them too.

```bash
py=/path/to/study-python
audit=docs/audits/harnesses/0.1.0/AUD-022
python3 -I "$audit/core15.py"
bash "$audit/each_mutation.sh" "$py"
python3 -I "$audit/tests_on_base.py" "$py"
python3 -I "$audit/adapted_checks.py" "$py"
CARGO_PROBE=1 bash "$audit/run_probes.sh" "$py"
```

Every script works in temporary folders (`TMPDIR` or `/tmp`) and removes them; none writes in the repository. `run_probes.sh`
writes about 400 MB there.

`run_probes.sh`, `each_mutation.sh` and two of the probes' expectations were changed after the audit, for AUD-023-ARC002 and
AUD-023-ARC003 of [AUD-023](../../../../../studies/jpeg/audits/0.1.0.md#aud-023): a probe or a mutation run that did not run to
its end is no longer taken for an answer. The digests in the audit's JSON record are of the files as the audit left them.

## What each script checks and the expected result on the reviewed commit

- `tests_on_base.py PYTHON [BASE] [HEAD]` runs the six rehearsal-kit modules of HEAD (default `fc245a3`) against the server
  folder of BASE (default `2ee3832`, the commit the fixes start from), with HEAD's `screen_rule.py`, which `suite.py` imports.
  Every test method HEAD adds must fail on BASE, except the twenty it lists: nineteen pin decision rules that were already
  right and one exercises `bracket_check.py`. Expected: one `ok` line per new test (115), the summary
  `test_regressions 39 new, 38 fail on 2ee3832; test_study_rules 21 new, 21 fail …; test_decision_rules 28 new, 9 fail …;
  test_photo_sources 8 new, 8 fail …; test_report_groups 6 new, 6 fail …; test_operations 13 new, 13 fail …`, exit 0. About
  three minutes.
- `adapted_checks.py PYTHON` runs the AUD-018, AUD-020 and AUD-021 harnesses, as the current commit holds them, against the
  study folders of the commits they audited (9e01047, aa81b0c, 4c1d0aa), with `GIT_DIR` pointing at this repository: every test
  must fail there as each audit recorded, and each check adapted after its audit must fail on its original assertion; then
  AUD-021's `decision_mutants.sh` must exit 1 on 4c1d0aa, as its README states. Expected on `fc245a3`: eight `ok` lines and one
  `BAD` line, `decision_mutants.sh on 4c1d0aa exits 2`, exit 1 (AUD-022-DOC001: the adapted mutation texts no longer occur in
  the audited code).
- `core15.py [BASE] [HEAD]` measures CORE-15 (800 lines of code per file, 150 per function, comments, docstrings and blank lines
  left out, `long: <reason>` on a file's first line as the written exception) for every Python file of HEAD, with the AUD-020
  inventory's counting, and gives each size at BASE. Expected on `fc245a3`: four limits broken (`test_regressions.py` 1,215 and
  `test_study_rules.py` 1,192 lines of code; `census.main` 183 and `science_index.main` 154), exit 1 (AUD-022-ARC001).
- `each_mutation.sh PYTHON` applies each of AUD-021's 26 decision-rule mutations (`../AUD-021/mutate_decision_rule.py`) alone
  to a copy of `studies/jpeg/server` and runs `test_decision_rules.py` on it. The unchanged copy must pass first. A mutation is
  `caught` only when the suite ran the same number of tests and at least one assertion failed; `NOT CAUGHT` is a suite that
  passed, `NOT SHOWN` one that ended in any other way. Expected: `unchanged: exit 0`, 26 lines `caught` (1 to 17 failed checks),
  `26 mutations`, exit 0. About three minutes.
- `run_probes.sh PYTHON` runs the reproductions in `probes/` on a copy of HEAD's `studies/jpeg` and prints one line per defect:
  `reproduced`, `not reproduced`, or `DID NOT RUN` with the end of its output when a probe did not run to its end. It exits 3
  when a probe did not run, else 1 while any defect reproduces, 0 when none does, 2 when the copy cannot be made.
  Expected on `fc245a3`: every line `reproduced`, the two optional probes `skipped` unless enabled, exit 1.

| Probe | What it shows on the reviewed commit | Finding |
| --- | --- | --- |
| `null-row/` | A screening summary whose Mode 2 null row at 0.05 has no outcome (1,890 of 2,000 photos paired) makes `main_variants.py` refuse the Mode 1, J-MiPOD and standard finalists | AUD-022-FUN001 |
| `guard-limits/` (`GUARD_PROBE=1`) | Under `guard.sh`, a 300 MiB allocation succeeds inside a service limited to 150 MiB, and freezing the caller leaves the command running | AUD-022-FUN002 |
| `sealed-writers/` | `seal.py write` replaces `dev-seal.json` after the test is opened and after the development is recorded; `null_net.py` replaces its record | AUD-022-FUN003 |
| `seal-partition/` | A learning-curve run with other partition settings passes the seal | AUD-022-FUN004 |
| `eligibility-part/` | The exclusion of a device held out for the test is counted under training | AUD-022-FUN005 |
| `stale-photo/` | A digest-less photo from an earlier acquisition that fails the strict decode check stops the receipt step | AUD-022-FUN006 |
| `corners-line/` (`CARGO_PROBE=1`) | A 12,800,001-byte corners line makes `sca_dctr` abort (exit 134) under a 64 MiB address-space limit | AUD-022-API001 |
| `overdue/` | A J-MiPOD case that exited within its limit is ended as overdue | AUD-022-BLD001 |
| (text) | `StcError::Infeasible` promises that no assignment exists; the repository README calls AUD-017 the latest prelaunch audit | AUD-022-DOC002, AUD-022-DOC003 |
| `jpeg-walker/` | A stuffed zero before the header hides a 20,000 × 20,000 frame and a lossless SOF3 frame from `frame_problem` | AUD-020-SEC002, AUD-021-SEC001 |
| `control-archives/` | A BOSSbase member declared as 1,000 bytes is inflated to 400 MiB before its CRC is refused | AUD-020-SEC009 |
| `pod-stderr/` | A line the pod writes to standard error appears in `fetch_loop.sh`'s own format | AUD-021-SEC002 |
| `pod-replies/` | A 100 MiB manifest reply is kept and copied into `vast-manifests` | AUD-021-SEC003 |
| `census-rgb/` | An RGB-coded JPEG with a JFIF APP0 is a training photo for the census and refused by the writer | AUD-021-FUN009 |
| `group-oserror/` | An `OSError` in a writer group's second variant turns the first variant's valid result into an error | AUD-020-FUN007 |
| `null-exit/` | Four evidence errors of the null network exit 1, the failed-test code | AUD-020-FUN015 |
| `public-reasons/` | A null-test failure and a power shortfall publish the same reason, `not-admitted` | AUD-020-FUN016 |
| `train-shadow/` | `train.py` runs a `jpeglib.py` planted in its folder | AUD-020-BLD001 |
| `timeout-group/` | A `timeout` inside a stage keeps a process group that outlives the stopped attempt and holds the runner lock | AUD-020-BLD002 |
| (text) | `TODO.md` names an agent, `CHANGES.md` the owner's decision; two texts still say the change lists may be deleted; `report.py` copies the calibration rule; the amendment states the zero-width coverage rule wrongly | AUD-020-DOC001, AUD-020-DOC002, AUD-020-ARC003, AUD-021-DOC003 |

The probes are the reviews' own scripts; each takes the folder it reads as an argument and writes beside itself or in a folder it
is given, which is why the driver runs them from a copy. A probe can also be run alone: copy `probes/` to a scratch folder and
pass it the copied tree, as `run_probes.sh` does. The guard probe makes the kernel kill two 300 MiB allocations inside services
limited to 150 MiB, on purpose; a desktop may report that an application was stopped for memory.

Not in the driver, kept in the audit's local evidence: the synthetic confirmation behind AUD-022-API002 (the figure index under
`REHEARSAL_ADMIT_RELAXED=1`), the seventeen further decision-rule mutations of AUD-022-ARC002, the messages of `tile_embed` and
`two_records` (AUD-021-API005), and the equivalence probe of the seven mutants that survive the targeted mutation run.

A crash outside an expected line, or another count, needs investigation.
