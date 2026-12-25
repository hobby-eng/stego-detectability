# Run the JPEG study by hand

Start with the synthetic CPU rehearsal. It exercises the writer, detector training,
scoring, sealing and reporting on generated JPEGs. The full study remains on hold.
See the [launch prerequisites](README.md#status) before preparing a scientific run.

## 1. Set up the local rehearsal

Run the commands in Bash from the root of this repository. Install the Rust
toolchains and use a Python environment with the study dependencies. Select the
interpreter explicitly. For a reproducible environment, use the approved
`requirements.lock` and corresponding CPU or CUDA wheels described in the
[packaging prerequisites](README.md#packaging-the-jpeg-pipeline).

~~~bash
set -euo pipefail
study=$(pwd -P)
core=$(cd "${STEGO_CORE_REPO:-$study/../stego-core}" && pwd -P)
study_python=/absolute/path/to/study-venv/bin/python
mkdir -p "$study/.local"
rehearsal=$(mktemp -d "$study/.local/jpeg-rehearsal.XXXXXX")

pin=$(cat "$study/studies/jpeg/server/stego-core.rev")
test "$(git -C "$core" rev-parse HEAD)" = "$pin"
test -z "$(git -C "$core" status --porcelain)"
"$study_python" -I "$study/studies/jpeg/server/source_roster.py"

cargo +1.100.1 build --locked --release \
  --manifest-path "$core/Cargo.toml" --target-dir "$rehearsal/core-target" \
  -p stego-lab
cargo +1.99.1 build --locked --release \
  --manifest-path "$study/studies/jpeg/tools/stego-next/Cargo.toml" \
  --target-dir "$rehearsal/helpers-target" --example sca_dctr

lab="$rehearsal/core-target/release/stego-lab"
sca_tool="$rehearsal/helpers-target/release/examples/sca_dctr"
"$lab" --version
printf '%s\n' "$pin" > "$rehearsal/stego-core-commit.txt"
tools=("$lab")
[ ! -x "$sca_tool" ] || tools+=("$sca_tool")
sha256sum "${tools[@]}" > "$rehearsal/tools.sha256"
~~~

The roster check is silent on success. The revision and clean-checkout checks
must pass before building. Use an adjacent checkout at the pinned commit to
reproduce the study. The lab version line and saved binary hashes identify the
executables used in this rehearsal.

## 2. Run the test and check each output

The rehearsal generates its own photographs in `$rehearsal/run/photos/`. Use
the optional [pinned SRNet checkpoint](README.md#packaging-the-jpeg-pipeline) to
exercise SRNet inference as well.

~~~bash
"$study_python" -I "$study/studies/jpeg/server/rehearsal-kit/local_smoke.py" \
  --lab "$lab" --sca-tool "$sca_tool" --work "$rehearsal/run" \
  2>&1 | tee "$rehearsal/smoke.log"
~~~

| Order | What the rehearsal runs | Where to look | Expected result |
| --- | --- | --- | --- |
| 1 | `main_variants.py` and `scenes.py` | `variants.generated.json`, `families.generated.json`, `scenes.json` | The generated manifests validate and the five synthetic photos receive scene records. |
| 2 | `make_stego.py` with `stego-lab` | `stego.jsonl` | Seven records with `status=ok` and successful saved-file read-back. |
| 3 | `windows.py`, `train.py` and `score_grid.py` | `windows/`, `runs/`, `scores/` | The small CPU CNN trains for one epoch in FP32. Its score rows refer to A and B. |
| 4 | `targeted.py` and `dctr_judge.py` | `targeted/`, `dctr/` and `scores/` | The targeted measurements, DCTR ensemble and SCA-DCTR ensemble finish. |
| 5 | `admit.py` and `seal.py` | `admit-dev.json`, `dev-seal.json`, `admit-confirm.json` | The seal checks, confirmation records `nothing_to_confirm: true`, and the score files contain no test rows. |
| 6 | `final_report.py` and `figures.py` | `final-report.md`, `figures/` | The report and ten figures with CSVs are present. The log ends in `SYNTHETIC SMOKE PASSED`, after a line that names each optional step as done or skipped. |

To check the CNN path alone, leave out `--sca-tool "$sca_tool"` and skip the
`sca_dctr` build; `tools.sha256` then names `stego-lab` only. That run omits training and scoring for D and E. The rehearsal
uses fixture-sized cohorts, so its metrics are unsuitable for scientific use.

## 3. Verify the writer and the settings

The study's [stego-core.rev](server/stego-core.rev) names the exact writer commit.
[pack.sh](server/pack.sh) takes the sources from that Git revision and records it
in the unpacked package at `stego-core/COMMIT`. The package manifest binds the
writer sources and the declared variant lists. In the files produced by the CPU
stage, `tools.hash` identifies the build inputs. Record the built lab's SHA-256
alongside the package identity before continuing.

[make_stego.py](server/make_stego.py) passes the selected `MODE/RULE/MODEL`
profile and tuning options, the requested coded rate, the hidden-share setting
and the fixture seed to `stego-lab`. The lab parses the profile through
`stego-core` and calls its writer and extractor. `stego.jsonl` records the
requested profile and the writer's observed measurements, including the coded
rate and extraction result. The variant claim also binds the definition to the
lab executable.

To compare with a particular StegoCode build, record the core commit and
effective settings from that build. Match the mode, rule, cost model, tuning,
length policy and payload definition with the corresponding research variant.
A shared commit identifies the implementation. The profile and test case
identify the settings. Record any study-specific overrides and reproduce the
comparison with public fixture images. The lab derives keys and synthetic
records from fixture seeds. The application has its own key and message
inputs, so comparisons must use the same relevant settings and input
conditions.

The Python code trains the detectors. The optional `photo_costs` utility helps
select windows. The `sca_dctr` utility calculates the feature vectors that
Python uses to train D and E. These utilities work on detector inputs after the
writer has produced the JPEG.

## 4. Place the real photographs and freeze the inputs

This section and the following stages describe the scientific sequence after
the launch prerequisites are met. Use the same persistent volume through
screening, training and confirmation. The runner's default volume is
`/workspace`.

~~~bash
set -euo pipefail
export VOLUME=/workspace
export PHOTOS="$VOLUME/photos"
export WORK="$VOLUME/real-stego"
export PYTHON_WHEELHOUSE=/absolute/path/to/approved-wheelhouse
export STEGO_IMAGENET_WEIGHTS=/absolute/path/to/frozen-imagenet-checkpoint
export STEGO_IMAGENET_SHA256=sha256-from-the-starting-weight-record
mkdir -p "$PHOTOS"
~~~

Each `path` in the [four source manifests](data/README.md) is relative to
`$PHOTOS`. Keep those directories and filenames. For example, the path
`csafe-2026-11-09/iPhone14/iPhone14/iPhone14_1/natural/wide/IMG_0440.JPG`
goes under `$PHOTOS/csafe-2026-11-09/` with the remaining path preserved.
Keep each original JPEG in its downloaded form. For files without a published content digest, the
[fetcher](server/fetch_photos.py) records the source URL and downloaded bytes
together. This receipt is required even if a matching filename already exists
locally. A file already in place passes the same checks as a new download, and
`$PHOTOS/decode-checks.jsonl` records which bytes the decoder has accepted. Place an unrelated photo collection in a separate volume and give it
a prospective roster, device grouping and exposure assessment.

Flickr no longer serves originals to a script, so the Flickr originals held
locally are pinned before the screening package is built. On the computer with
the originals, run [flickr_originals.py](server/flickr_originals.py) with
`--check` first and then without it, with the stage folder on the same disk.
Review and commit the rewritten `photos-flickr.jsonl` and `source-roster.json`.
Then copy the staged `flickr/` tree onto the photo volume; for a remote volume,
see step 5 of the [RunPod guide](server/RUNPOD.md). The fetcher never downloads
a pinned row and fails it as `not-uploaded` when its file is missing or differs.

~~~bash
originals=/absolute/path/to/flickr-originals
flickr_stage=/absolute/path/to/flickr-stage
"$study_python" -I "$study/studies/jpeg/server/flickr_originals.py" \
  --originals "$originals" --stage "$flickr_stage" --check
"$study_python" -I "$study/studies/jpeg/server/flickr_originals.py" \
  --originals "$originals" --stage "$flickr_stage"
tar -C "$flickr_stage" -cf - flickr | tar -C "$PHOTOS" -xf -
~~~

The CPU stage runs the roster verification, downloader, scene grouping and
census in that order. Watch `$WORK/fetch.log`, `$PHOTOS/fetch-report.json`,
`$WORK/scenes.log` and `$WORK/census.log`. Make the census with a first
start of the screening CPU stage (section 5) with `STOP_AFTER_CENSUS=1`. It
stops after the census and the parts check, before any stego. Its log lists
the exclusions by reason in `census.csv`, the twenty largest scene groups wider
than the hash distance and the part sizes from `parts.log`.
`$WORK/wide-scenes.csv` lists every wide group, one row per photo with the
group's number, size and diameter. Check the photo digests, `photos-used.jsonl`,
`scenes.json` and `census.csv`. Check a sample of the scene groups and every
group in `wide-scenes.csv`. Review missing sources, exclusions, device counts, quality bands
and A/B support. Keep the registered eligibility and calibration requirements.
Then start the stage again without `STOP_AFTER_CENSUS`; it keeps this census.
`STOP_AFTER_CENSUS` is part of the stage recipe, so the runner records the
census run as a stage of its own that ended, and the later start is a new run
rather than the finalization of that one. A census run that ends stops a
provider machine like any finished stage unless `STOP_WHEN_DONE=0`.
If the corpus or receipt changes, create a fresh work directory and recreate
the census.

Build the screening archive on the source machine from the repository root.
Prepare the [pinned checkpoints and wheelhouse](README.md#packaging-the-jpeg-pipeline)
first.

~~~bash
mkdir -p .local
bash studies/jpeg/server/pack.sh "$PWD/.local/jpeg-screen.tar.zst"
(cd .local && sha256sum -c jpeg-screen.tar.zst.sha256)
sha256sum .local/jpeg-screen.tar.zst.files.sha256
~~~

Retain the archive checksum and its separate `.files.sha256` sidecar. The
SHA-256 of that sidecar is the independently recorded
`EXPECTED_PACK_IDENTITY`. Transfer the archive and its archive checksum to the run volume. Verify the archive bytes before unpacking it into an empty directory. Keep the independent identity on the source machine.

~~~bash
(cd "$VOLUME" && sha256sum -c jpeg-screen.tar.zst.sha256)
mkdir "$VOLUME/deploy-screen"
tar --zstd -xf "$VOLUME/jpeg-screen.tar.zst" -C "$VOLUME/deploy-screen"
cd "$VOLUME/deploy-screen/real-stego-pack"
export EXPECTED_PACK_IDENTITY=sha256-from-the-source-machine
test "$(cat PACK-IDENTITY)" = "$EXPECTED_PACK_IDENTITY"
test "$(sha256sum PACK-FILES.sha256 | cut -d' ' -f1)" = "$EXPECTED_PACK_IDENTITY"
sha256sum --quiet --strict -c PACK-FILES.sha256
test -z "$(find . ! -type d ! -path ./PACK-FILES.sha256 ! -path ./PACK-IDENTITY | LC_ALL=C sort |
  LC_ALL=C comm -23 - <(cut -c67- PACK-FILES.sha256 | LC_ALL=C sort))"
~~~

The last test finds files that the manifest does not list. `run_stage.sh`
repeats these checks at every start. With `EXPECTED_PACK_IDENTITY` set it
refuses a folder without `PACK-IDENTITY`. It also refuses any entry that the
manifest does not list, apart from the folders of listed files and the build
folders `stego-core/target` and `stego-next/target`. It first removes Python's
`__pycache__` folders, which the stages create again.

## 5. Run screening, the main analysis and confirmation in order

Run the commands in the directory of the stated verified package. The
examples run in the foreground and retain a log. On a local Linux run,
the `-` argument tells [run_stage.sh](server/run_stage.sh) to leave archive
handoff to the operator. The stage scripts still create their result
archives. The managed provider guard and the hold still apply.

~~~bash
# In the screening package: the census first, then, after its check (section 4), the screening.
STOP_AFTER_CENSUS=1 STAGE=screen bash run_stage.sh screen_cpu - cpu_stage.sh \
  2>&1 | tee "$VOLUME/screen_cpu-census.log"
STAGE=screen bash run_stage.sh screen_cpu - cpu_stage.sh \
  2>&1 | tee "$VOLUME/screen_cpu.log"
~~~

1. **CPU screening.** Check `$WORK/screening/screen/summary.json`, the saved pair
   scores and refusal counts. The successful log says `screening done`.
2. **GPU screening.** Once the CPU results and cohort checks are complete, run:

   ~~~bash
   bash run_stage.sh screen_gpu - screen_gpu.sh \
     2>&1 | tee "$VOLUME/screen_gpu.log"
   ~~~

   Check `$WORK/screening/cnn/cnn_ranking.json` and
   `pilot.json`. The log says `screening with the network ranking done`.
   Use the recorded CUDA, FP32, throughput and memory values to judge the
   actual run configuration.
3. **J-MiPOD follow-up.** Run the exact generator command printed under
   “Next, the J-MiPOD run of these two” in
   `$WORK/screening/screen/summary.md`, from the verified package directory
   on the source machine or with the matching `screen_variants.py`. Retain
   `screen-jmipod.json`. Build a fresh screening package with
   `SCREEN_JMIPOD=/absolute/path/to/screen-jmipod.json` and
   `SCREEN_SUMMARY=/absolute/path/to/screening/screen/summary.json`, a copy of
   the summary that printed the command: the packer refuses a follow-up that is
   not the list of that summary's Mode 1 finalists' base profiles. Verify the
   package, update the expected package identity, and unpack it into a new deployment
   directory. Rerun the screening CPU stage on the same volume with the
   fresh package. Check the finalized summary before choosing the main
   finalists.
4. **Main declarations.** Declare the finalists of the final screening
   summary, one `--finalist 'MODEL|PROFILE'` per candidate: its two Mode 1
   J-UNIWARD finalists, its J-MiPOD finalist and, only when its classical null
   test passed at both 0.02 and 0.05, its Mode 2 finalist. The generator adds
   standard J-UNIWARD, names the summary's SHA-256 in every family and refuses
   any other set. Use a copy of `$WORK/screening/screen/summary.json` from the
   verified screening archive. Run the following on the source machine, with
   the actual selected values in place of the placeholders. Review the matched
   support, device count and four-fold coverage for each load.

   ~~~bash
   mkdir -p "$study/.local/main-variants"
   screening_summary=/absolute/path/to/screening/screen/summary.json
   "$study_python" -I "$study/studies/jpeg/server/main_variants.py" \
     --finalist 'MODEL|PROFILE' --screening "$screening_summary" \
     --variants "$study/.local/main-variants/variants.json" \
     --families "$study/.local/main-variants/families.json"
   MAIN_VARIANT_DIR="$study/.local/main-variants" \
     SCREEN_JMIPOD=/absolute/path/to/screen-jmipod.json \
     SCREEN_SUMMARY="$screening_summary" \
     bash "$study/studies/jpeg/server/pack.sh" "$study/.local/jpeg-main.tar.zst"
   ~~~

   The main CPU stage checks the declarations again against
   `$WORK/screening/screen/summary.json` on the volume, and the development
   seal does so before a confirmation.

   Verify and unpack the main archive into a fresh directory using the same
   checks as for the screening package. Keep the same data volume and update
   `EXPECTED_PACK_IDENTITY` to the independently recorded main identity.
5. **Main CPU preparation and development training.** Record the planned
   `DCTR_TRAIN_PHOTOS` count before this stage. Use 10,000 unless the measured
   screening ensemble times put its additional cost above $30 relative to
   2,500 photos. The protocol uses 5,000 in that case. Set the recorded value
   explicitly in the main package directory.

   ~~~bash
   case "${DCTR_TRAIN_PHOTOS:-}" in
     5000|10000) export DCTR_TRAIN_PHOTOS ;;
     *) printf '%s\n' 'Set DCTR_TRAIN_PHOTOS to the recorded count.' >&2; exit 2 ;;
   esac
   STAGE=main bash run_stage.sh main_cpu - cpu_stage.sh \
     2>&1 | tee "$VOLUME/main_cpu.log"
   ~~~

   Check `$WORK/stego.jsonl`, `windows/`, `dctr/` and `targeted/` after CPU
   preparation. Record the production-run lab identity from the main package
   together with the approved variants:

   ~~~bash
   cat stego-core/COMMIT
   sha256sum stego-core/target/release/stego-lab variants.json families.json \
     > "$VOLUME/main-writer.sha256"
   ~~~

   From `stego.jsonl`, compare the successful writer's `stats.profile`,
   `stats.rate_coded` and extraction result to the declared case. When the
   application's commit or effective profile cannot be recovered, report the
   measured core revision and study variant as the scope of the result.

   Once those CPU checks pass, start the development GPU stage:

   ~~~bash
   bash run_stage.sh main_gpu - gpu_stage.sh \
     2>&1 | tee "$VOLUME/main_gpu.log"
   ~~~

   The GPU stage keeps checkpoint receipts and analyses under
   `$WORK/runs/` and `$WORK/scores/`. Check the census and denominators,
   the null gate, learning curve and `admit-dev.json`. The GPU stage finishes
   with `dev-seal.json` and the development archive if its required evidence
   is complete. Keep development scores in A and B.
6. **Bracket.** When the development report asks for additional rungs, use
   [bracket.py](server/bracket.py) with the existing variants and families.
   Write the extended declarations to a new directory, rebuild the full
   package and repeat the main CPU/GPU steps for the added rungs. A pending
   rung for any eligible finalist blocks confirmation. The development record
   that requests each added rung is copied into `requests/` beside the new
   declarations and named by its SHA-256, together with the earlier records
   from `requests/` beside `--families-in`. `pack.sh` packs that folder; the
   manifest check, the CPU stage and the seal resolve every `requested_by` to
   its record. The families keep the screening summary they name.

   ~~~bash
   mkdir -p "$study/.local/bracket-variants"
   "$study_python" -I "$study/studies/jpeg/server/bracket.py" \
     --dev "$WORK/admit-dev.json" --variants-in "$WORK/variants.json" \
     --families-in "$WORK/families.json" \
     --variants "$study/.local/bracket-variants/variants.json" \
     --families "$study/.local/bracket-variants/families.json"
   ~~~

7. **Held-out confirmation.** If the whole-photo gain (`margin.gain` in
   `admit-dev.json`) is more than one percentage point (`margin.decide_20000`
   is true), record the decision on expanding training before authorizing the
   development seal, in `$WORK/decision-20000.json`: `{"gain": GAIN, "decision":
   "keep-10000"}` or `"expand-20000"`, with the record's own gain. The seal is
   refused until the file is there and binds it. Check `dev-seal.json` with `seal.py check
   --work "$WORK"`. Record the exact seal digest independently of the compute
   machine. After authorizing that seal, put its SHA-256 in
   `$VOLUME/RECORDED-dev`. Run the last command from the package that
   produced the authorized seal.

   ~~~bash
   export EXPECTED_DEV_SEAL=sha256-from-the-independent-record
   "$study_python" -I seal.py check --work "$WORK"
   test "$(sha256sum "$WORK/dev-seal.json" | cut -d' ' -f1)" = "$EXPECTED_DEV_SEAL"
   printf '%s\n' "$EXPECTED_DEV_SEAL" > "$VOLUME/RECORDED-dev"
   bash run_stage.sh confirm - confirm_stage.sh \
     2>&1 | tee "$VOLUME/confirm.log"
   ~~~

   Observe `admit-confirm.json`, `confirm.decided` and `results-confirm.tar`
   when final evidence is available. An empty confirmation plan reports
   `nothing_to_confirm` without opening test scores. If the seal or an input
   check fails, keep the original state and inspect the reported error.

For live progress, inspect `$VOLUME/status/<stage>.json`, the stage log and
`$WORK/progress/`. For example, from a second terminal on the same host:

~~~bash
python3 -m json.tool "$VOLUME/status/main_gpu.json"
tail -f "$VOLUME/main_gpu.log"
~~~

A failed or incomplete stage calls for investigation of its
last log entry. Resume with the same package, volume, corpus and settings.
When the supervisor records a terminal failure or exhausts its attempt budget,
stop the runner and correct the cause. Keep the existing status and logs and
archive only its `<stage>.attempts` record before starting the same command
again. For example, after resolving a terminal failure of the main GPU stage:

~~~bash
mv "$VOLUME/status/main_gpu.attempts" \
  "$VOLUME/status/main_gpu.attempts.$(date -u +%Y%m%dT%H%M%SZ).saved"
~~~

## 6. Verify the result and make the report

For a locally available archive, use [science_index.py](server/science_index.py)
from the exact deployment package that produced the archive. Use that package
manifest and its independently recorded identity. For confirmation also supply the independently recorded seal. Start with a fresh
verification directory on a machine where the original evidence remains
available.

~~~bash
verified_pack=/absolute/path/to/the/verified/real-stego-pack
mkdir -p "$study/.local"
verified=$(mktemp -d "$study/.local/verified-confirm.XXXXXX")
(cd "$VOLUME" && sha256sum -c results-confirm.tar.sha256)
"$study_python" -I "$verified_pack/science_index.py" \
  --work "$verified" --archive confirm --unpack "$VOLUME/results-confirm.tar"
"$study_python" -I "$verified_pack/science_index.py" \
  --work "$verified" --archive confirm \
  --expected-package "$EXPECTED_PACK_IDENTITY" \
  --package-manifest /absolute/path/to/final-package.tar.zst.files.sha256 \
  --expected-seal "$EXPECTED_DEV_SEAL"
"$study_python" -I "$verified_pack/final_report.py" --work "$verified" \
  --expected-package "$EXPECTED_PACK_IDENTITY" --expected-seal "$EXPECTED_DEV_SEAL"
"$study_python" -I "$verified_pack/figures.py" --work "$verified" --stage confirm \
  --expected-package "$EXPECTED_PACK_IDENTITY" --expected-seal "$EXPECTED_DEV_SEAL"
~~~

The report tools take the package identity and the development seal recorded
independently of the compute machine, and refuse a folder whose verified archive
is of another package or seal.

Set `EXPECTED_DEV_SEAL` to the independently recorded digest before running the
verification block. For development, substitute `full` for the archive name,
omit `--expected-seal` and run `figures.py --stage dev`. For screening,
substitute `screen`, omit `--expected-seal` and supply `--screen-role cpu` or
`--screen-role gpu` on the verification call. Finish the screening check
after `science_index.py`. Supply `--control` if the frozen study included the
external control. For remote archives, [fetch_results.sh](server/fetch_results.sh)
checks the archive before it acknowledges the result.

Look for `complete: true` and `verified: true` in `science-index.json`. Retain
the receipts, full private archive, the report and the figures with CSVs. Keep
the source volume until the independent verification succeeds. Use
`final_report.py --work DIR --public-summary FILE` for aggregate confirmation
decisions. Apply the model licensing and ONNX parity requirements before
distributing trained models.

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
