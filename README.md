# Stego Detectability

[![Version 0.1.0](https://img.shields.io/badge/version-0.1.0-blue)](CITATION.cff)
[![First-party code license](https://img.shields.io/badge/license-MIT%20OR%20Apache--2.0-blue)](#license)

Stego Detectability is a research toolkit for training and evaluating steganalysis detectors. The JPEG study compares detectors on matched photographs at a prespecified false-alarm rate. The pipeline records the cohort, model settings and scores that support each experimental decision.

> [!WARNING]
> **Preliminary version 0.1.0. Unsuitable for production testing.**
>
> The JPEG protocol is provisional, and the latest audit, [AUD-022](studies/jpeg/audits/0.1.0.md#aud-022), places the full experiment,
> deletion of its source volume, calibrated model distribution and publication of confirmed results on hold. Its findings are fixed
> and wait for an independent re-audit. No trained detector or confirmed payload limit accompanies this snapshot.
> [JPEG XL research](research/jxl/README.md) records hypotheses, preliminary observations and a review of prior work.
> See the [JPEG study status](studies/jpeg/README.md#status).

[Python study code](studies/jpeg/server/) · [Rust research helpers](studies/jpeg/tools/stego-next/src/) · [Manual run guide](studies/jpeg/RUN.md) · [Documentation index](docs/README.md)

## Contents

- [What the toolkit does](#what-the-toolkit-does)
- [Start with a local check](#start-with-a-local-check)
- [Verification](#verification)
- [Citation](#citation)
- [License](#license)

## What the toolkit does

- Build a JPEG census and assign device groups to training, model selection, threshold
  calibration and held-out confirmation.
- Train EfficientNet-B4 and SRNet classifiers on image windows. Train ensembles on DCTR
  and selection-channel-aware DCTR features, which describe JPEG residual statistics.
- Aggregate window scores to the photograph level. Evaluate detection at a threshold
  calibrated on clean photographs and report support, exclusions and uncertainty.
- Generate result tables, plots and the CSV data behind them. Export a trained network to
  ONNX for a separately verified deployment.

Python runs the study and trains the detectors. The pinned `stego-core` build writes and reopens the test JPEGs through `stego-lab`. The `stego-next` crate contains research cost models and utilities for computing detector inputs. See [where the code lives](docs/README.md#source-code).

Each estimate applies to the input sources, writer and detectors evaluated in that study.
See the [protocol](studies/jpeg/PROTOCOL.md) and the [pipeline reference](studies/jpeg/server/DESIGN.md).

## Start with a local check

From the repository root, use Python 3 to verify the four included input manifests against
the recorded SHA-256 values.

```sh
python3 -I studies/jpeg/server/source_roster.py
```

The check is silent on success. It checks list bytes and requires no dataset, weights,
GPU or provider account. See the [JPEG study guide](studies/jpeg/README.md#local-checks)
for the Rust component check and packaging prerequisites.

## Verification

The [JPEG verification record](studies/jpeg/TESTS.md) describes the roster, Rust and synthetic pipeline checks. It also identifies the source snapshots for historical coverage measurements.

## Citation

Use [CITATION.cff](CITATION.cff) for the software. Cite the exact source revision or
archive digest, protocol revision and result record for any reported measurement.
List the relevant dataset and pretrained-model citations separately.

## License

The original software is available under the [MIT License](LICENSE-MIT) or the
[Apache License 2.0](LICENSE-APACHE), at your option. The SCA-DCTR adaptations retain
[DDE Lab's research and nonprofit terms](studies/jpeg/LICENSING.md).
Datasets, pretrained weights and other external material retain their own terms.
