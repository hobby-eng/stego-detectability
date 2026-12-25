# JPEG detectability study

This study evaluates how well learned and targeted detectors distinguish original
JPEG photographs from paired versions carrying synthetic records. It uses
device-group partitions, whole-photo scores, thresholds set on clean calibration
photos, and a held-out confirmation plan.

## Status

Version 0.1.0 contains the development implementation of [protocol 3.9](PROTOCOL.md).
The main study, deletion of the source volume, calibrated model distribution and
release of confirmed findings remain on hold.

The latest audits and what waits:

- [AUD-020](audits/0.1.0.md#aud-020) and [AUD-021](audits/0.1.0.md#aud-021) were fixed in the [AUD-020 and AUD-021 remediation](CHANGES.md#aud-020-and-aud-021-remediation); [AUD-022](audits/0.1.0.md#aud-022) verified 77 of those 96 fixes and reopened 18.
- The fourteen findings of AUD-022 and the eighteen it reopened are fixed in the [AUD-022 remediation](CHANGES.md#aud-022-remediation) and wait for an independent re-audit.
- [AUD-023](audits/0.1.0.md#aud-023), a functional review of the pipeline and its guides, records forty findings, fixed in the [AUD-023 remediation](CHANGES.md#aud-023-remediation); they wait for an independent re-audit too.
- Still open: AUD-020-FUN014, the camera-identity review, and the external control's thresholds, provisional until they are fixed (`TODO.md`). The register in the [consolidated audit report](audits/0.1.0.md) lists every finding's status.
- The Flickr photos need their [separate fix](CHANGES.md#flickr-originals-and-download-retries): Flickr serves reduced copies in place of originals, so the fetcher refuses them and locally held originals are pinned and uploaded instead.

See the [JPEG protocol](PROTOCOL.md) for the experimental design.

## Study resources

- [Pipeline reference](server/DESIGN.md). Match code entry points to inputs and outputs.
- [Input manifests and rights](data/README.md). Identify the source lists, metadata and control corpus.
- [Run plan](RUN.md). Review the stages, archive history and resource estimates.
- [RunPod](server/RUNPOD.md) and [Vast.ai](server/VAST.md). Read the historical provider procedures.
- [Tests and coverage](TESTS.md). Review executable checks and their measured scope.
- [Consolidated audits](audits/0.1.0.md). Inspect findings and evidence by snapshot.
- [Change journal](CHANGES.md). Follow implementation and verification since the audits.

## Local checks

Run these commands from the repository root. The first uses only the Python
standard library and the tracked input manifests. The second uses the installed
Rust 1.99.1 toolchain to run the research crate's library tests. It requires
neither dataset files nor pretrained weights.

```sh
python3 -I studies/jpeg/server/source_roster.py
cargo +1.99.1 test --manifest-path studies/jpeg/tools/stego-next/Cargo.toml --locked --offline --lib
```

The crate covers transform-domain cost models and coding routines. The server
pipeline adds JPEG decoding, detector training, scoring and experiment
orchestration. See the [verification record](TESTS.md) for the scope of each check.

## Packaging the JPEG pipeline

The pack requires Bash, Python 3, Git, tar, zstd and flock. The packer reads the exact
commit in [stego-core.rev](server/stego-core.rev) from the adjacent `stego-core`
repository. Set `STEGO_CORE_REPO` to use a different checkout with that commit.

Place the [DDE Lab SRNet checkpoint](https://github.com/DDELab/deepsteganalysis/releases/tag/v0.1)
in `studies/jpeg/weights/jin_srnet.ckpt`. The expected SHA-256 is
`1562673ff66fe14e47244dbaadcd250ed8c77d57f1a0ca598d73e255c32214e3`.
Check the distribution terms before sharing the archive.

Build a package with `bash studies/jpeg/server/pack.sh /path/to/new-package.tar.zst`. The package receipt
covers the archive, while `PACK-FILES.sha256` covers each included source and input.
`PACK-IDENTITY` identifies that file manifest. The packer also writes the manifest as a separate `.files.sha256` file for independent result verification. Retain it with the package and archive receipt.

Server stages require `PYTHON_WHEELHOUSE` with an approved `requirements.lock`
and all of its wheels for the runner's Python ABI and CPU or CUDA environment.
The lock must pin and hash every dependency, including transitive dependencies,
and pin Pillow 13.0.0 or later: the stages, the census and the scene hashes refuse
an older Pillow, whose JPEG path has a known heap overflow (AUD-021-SEC001).
Use the same recorded wheel set whenever the same stage is resumed.

The repository holds two locks, which the package carries too:

| Lock | For | Checked |
| --- | --- | --- |
| [`cpu-cp314.lock`](server/requirements/cpu-cp314.lock) | CPython 3.14 on Linux x86-64 without a GPU: local checks, figures, a downloaded archive | Installed into a clean environment by `locked_python` on 25 December 2026; the census and decision-rule tests passed there |
| [`cu132-cp312.lock`](server/requirements/cu132-cp312.lock) | CPython 3.12 with CUDA 13.2: the image `VAST.md` pins, for the CPU and GPU stages | Resolved from the package indexes only; not yet installed or run |

Make the wheelhouse once, on a machine with the lock's Python and platform (for the stages, the first pod), and
keep it on the volume. From the unpacked package, or from `studies/jpeg/server`:

```sh
lock=cu132-cp312 index=cu132          # or cpu-cp314 and cpu
python3 -I -m pip download --only-binary=:all: --require-hashes --no-deps \
  --index-url https://pypi.org/simple --extra-index-url "https://download.pytorch.org/whl/$index" \
  -d /workspace/wheelhouse -r "requirements/$lock.lock"
cp "requirements/$lock.lock" /workspace/wheelhouse/requirements.lock
export PYTHON_WHEELHOUSE=/workspace/wheelhouse
```

To change a version, edit the `.in` file and make the lock again with the command in its header, adding the two
index options above; then record the new lock's SHA-256 with the run. A stage's archive keeps the lock it used as
`pod-logs/requirements-NAME.lock`, which must equal the file here.

EfficientNet pretraining uses a verified local checkpoint. Provide its path in `STEGO_IMAGENET_WEIGHTS` and its recorded digest in `STEGO_IMAGENET_SHA256`.

To package the primary comparison, generate the finalized manifests with `server/main_variants.py --screening` from the final screening summary, point `MAIN_VARIANT_DIR` to their directory, `SCREEN_SUMMARY` to that summary and `SCREEN_JMIPOD` to the `screen-jmipod.json` of the completed J-MiPOD follow-up. The packer refuses a main package that lacks one of the three; [section 5 of the run guide](RUN.md) gives the full commands. A package without this directory supports screening and local checks.

For a small local integration check, use the study's Python environment,
the pinned `stego-lab` binary and an empty output location. The study Python
environment also supports checking a downloaded confirmation archive. Set
`CHECK_PY` to its interpreter when running `fetch_results.sh`.

```sh
python3 -I studies/jpeg/server/rehearsal-kit/local_smoke.py \
  --lab /path/to/stego-lab --work /path/to/new-smoke-directory \
  --sca-tool /path/to/sca_dctr
```

The fixture generates synthetic JPEGs, compares a decoy pair, verifies the
saved files, trains a small CNN and records
an inconclusive confirmation. Two steps are optional: SRNet scores small input
windows when the pinned checkpoint is in `studies/jpeg/weights/`, and the CPU
ensembles of judges D and E train when `--sca-tool` is given. The line before
`SYNTHETIC SMOKE PASSED` names each of them as done or skipped. Keep the run with the package identity used for it.

Regenerating the base manifest `photos.jsonl` requires the public dataset tree, configured through
`PHOTO_ROOT`, and the CSAFE index files `csafe.json` and `csafe-index.json`,
configured through `PHOTO_LISTS` or stored in `.local/inputs/csafe/`.
Regeneration is a new roster. Preserve the hash-bound input lists used by
an existing run.

## Interpreting an experiment record

Report each result with its roster, cohort, writer and detector identities,
payload definition, calibration threshold and paired support. A rate in
coded bits per nonzero AC coefficient is distinct from application payload
bytes. A score depends on the trained detector and the input representation.
The confirmation estimate applies to eligible scene representatives with
paired scores under the stated carrier and detector conditions. The report
must also account for unavailable, refused and unscored cases.

A release-quality run requires one source-matched package, a fixed protocol
and roster, a verified rehearsal on the intended environment, and a
development seal recorded before opening the held-out test.

## Preparing the next protocol revision

Protocol 3.9 documents the legacy workflow. The current implementation must
be reviewed against the next protocol before the scientific run is frozen.

- Evaluate the outputs of a pinned stego-core build and preserve the recorded JPEG's luminance and color through the detector's input.
- Let unmodified J-UNIWARD enter Mode 1 selection and qualify as the winner under the same rules as the modified candidates.
- Keep separate roles for training, model selection, calibration, and confirmation. Assign related files and scenes together.
- Retain exact quantization tables, table selectors, and subsampling in the metadata inventory.
- Use FP32 with TF32 disabled as the numerical reference for the training pilot.
- Freeze input manifests, code, environment, and decision rules before the scientific run.
