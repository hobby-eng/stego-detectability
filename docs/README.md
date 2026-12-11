# Documentation

The [JPEG study guide](../studies/jpeg/README.md) covers project status, local checks and packaging. The software version is 0.1.0. Protocol 3.9 is the JPEG study design carried by this snapshot.

## Source code

- [Python study pipeline](../studies/jpeg/server/). Census, workload generation, training, scoring and reports.
- [Rust research helpers](../studies/jpeg/tools/stego-next/src/). The `stego-next` crate contains numerical models and prototype coding routines. Its `sca_dctr` example computes feature vectors used by detectors D and E. Its `photo_costs` example supplies optional window-selection maps.
- [Pinned JPEG writer revision](../studies/jpeg/server/stego-core.rev). The `stego-lab` CLI built from this `stego-core` revision writes the study JPEGs and verifies extraction. The classifier training runs in Python.

## JPEG study

- [Study protocol](../studies/jpeg/PROTOCOL.md). Read the cohort design, detector training and confirmation criteria.
- [Pipeline reference](../studies/jpeg/server/DESIGN.md). Find entry points, inputs, outputs and operational limits.
- [Input manifests and rights](../studies/jpeg/data/README.md). Check source identity and conditions of use.
- [Run plan](../studies/jpeg/RUN.md). Review the stages, evidence and resource estimates.
- [RunPod runbook](../studies/jpeg/server/RUNPOD.md) and [Vast.ai runbook](../studies/jpeg/server/VAST.md). Consult the recorded deployment and recovery procedures.
- [Verification record](../studies/jpeg/TESTS.md). Find test commands, outcomes and measured coverage.
- [Consolidated audits](../studies/jpeg/audits/0.1.0.md). Review findings and evidence by source snapshot.
- [Third-party notices](../studies/jpeg/LICENSING.md). Check redistribution conditions.

## JPEG research

- [Whole-photo methodology](../research/jpeg/METHOD.md). Literature review and early evaluation design.
- [External detectors](../research/jpeg/DETECTORS.md). Published models, training conditions and transfer limits.
- [Smartphone sources](../research/jpeg/PHOTOS.md), [dedicated-camera sources](../research/jpeg/CAMERAS.md) and [regional source survey](../research/jpeg/PHOTOS-REGIONAL.md). Candidate collections, capture provenance and access.

## JPEG cost models

- [J-MiPOD specification](../studies/jpeg/tools/stego-next/docs/J-MIPOD-REQUIREMENTS.md). Model, numerical conventions and acceptance criteria.
- [J-MiPOD validation](../studies/jpeg/tools/stego-next/docs/J-MIPOD-REPORT.md). Numerical agreement, performance and evidence limits.
- [J-CRFW validation](../studies/jpeg/tools/stego-next/docs/J-CRFW-REPORT.md). Joint distortion model, solver and numerical comparisons.

## JPEG XL research

- [JPEG XL format and research](../research/jxl/README.md). Coding modes, hypotheses, observations, evaluation plan and references.

The repository includes the frozen source lists, attributed source references and audit records used to interpret the study. Store downloaded photographs, model weights, scoring outputs, deployment archives and provider receipts in ignored locations such as `.local/`.
