# Audit index

The JPEG study keeps its version record and [JSON register](../../studies/jpeg/audits/json/0.1.0.json) together. Rounds 1–16 identify source snapshots rather than reviewed Git commits. Their original verdicts do not describe the status of every later revision.

[AUD-017](../../studies/jpeg/audits/0.1.0.md#aud-017) records 12 findings: 1 high, 7 medium and 4 low. [AUD-018](../../studies/jpeg/audits/0.1.0.md#aud-018) records 18 new findings and leaves the experiment on hold. [AUD-019](../../studies/jpeg/audits/0.1.0.md#aud-019) stopped before its report. [AUD-020](../../studies/jpeg/audits/0.1.0.md#aud-020), the full audit of `aa81b0c`, records 58 findings (1 high, 7 medium, 50 low) and verifies fourteen AUD-018 fixes; its [checks](harnesses/0.1.0/AUD-020/README.md) reproduce the findings it can on synthetic data. [AUD-021](../../studies/jpeg/audits/0.1.0.md#aud-021), the full audit of `4c1d0aa` with the applicable deep checks, records 39 findings (2 medium, 37 low); its [checks](harnesses/0.1.0/AUD-021/README.md) include independent references, bounded proofs and mutation tests. [AUD-022](../../studies/jpeg/audits/0.1.0.md#aud-022), the full audit of `fc245a3`, verifies 77 of the 96 AUD-020 and AUD-021 fixes, reopens 18 and records 14 new findings (2 medium, 12 low); its [checks](harnesses/0.1.0/AUD-022/README.md) rerun the fixes' tests on the code before them, the adapted checks on their audited commits and the reproductions of what remains. [AUD-023](../../studies/jpeg/audits/0.1.0.md#aud-023), a functional review of `8a65590`, records 40 findings (14 medium, 26 low); the regression tests of its fixes reproduce them. The [CPU checks](harnesses/0.1.0/AUD-017/README.md) reproduce failures in assignment, training and evaluation without opening the held-out test.

| Audit | Version | Completed (UTC) | Reviewed commit | Verdict |
| --- | --- | --- | --- | --- |
| [AUD-001](../../studies/jpeg/audits/0.1.0.md#aud-001) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-12 | not recorded | FAIL |
| [AUD-002](../../studies/jpeg/audits/0.1.0.md#aud-002) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-13 | not recorded | FAIL |
| [AUD-003](../../studies/jpeg/audits/0.1.0.md#aud-003) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-14 | not recorded | FAIL |
| [AUD-004](../../studies/jpeg/audits/0.1.0.md#aud-004) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-15 | not recorded | FAIL |
| [AUD-005](../../studies/jpeg/audits/0.1.0.md#aud-005) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-15 | not recorded | FAIL |
| [AUD-006](../../studies/jpeg/audits/0.1.0.md#aud-006) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-15 | not recorded | FAIL |
| [AUD-007](../../studies/jpeg/audits/0.1.0.md#aud-007) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-15 | not recorded | FAIL |
| [AUD-008](../../studies/jpeg/audits/0.1.0.md#aud-008) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-16 | not recorded | FAIL |
| [AUD-009](../../studies/jpeg/audits/0.1.0.md#aud-009) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-24 | not recorded | FAIL |
| [AUD-010](../../studies/jpeg/audits/0.1.0.md#aud-010) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-11-24 | not recorded | FAIL |
| [AUD-011](../../studies/jpeg/audits/0.1.0.md#aud-011) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-08 | not recorded | FAIL |
| [AUD-012](../../studies/jpeg/audits/0.1.0.md#aud-012) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-10 | not recorded | FAIL |
| [AUD-013](../../studies/jpeg/audits/0.1.0.md#aud-013) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-10 | not recorded | FAIL |
| [AUD-014](../../studies/jpeg/audits/0.1.0.md#aud-014) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-11 | not recorded | FAIL |
| [AUD-015](../../studies/jpeg/audits/0.1.0.md#aud-015) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-11 | not recorded | FAIL |
| [AUD-016](../../studies/jpeg/audits/0.1.0.md#aud-016) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-11 | not recorded | FAIL |
| [AUD-017](../../studies/jpeg/audits/0.1.0.md#aud-017) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-16 | `dcb6437` | FAIL |
| [AUD-018](../../studies/jpeg/audits/0.1.0.md#aud-018) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-17 | `9e01047` | FAIL |
| [AUD-019](../../studies/jpeg/audits/0.1.0.md#aud-019) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-17 | `3c00ea4` | STOPPED |
| [AUD-020](../../studies/jpeg/audits/0.1.0.md#aud-020) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-17 | `aa81b0c` | FAIL |
| [AUD-021](../../studies/jpeg/audits/0.1.0.md#aud-021) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-18 | `4c1d0aa` | FAIL |
| [AUD-022](../../studies/jpeg/audits/0.1.0.md#aud-022) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-20 | `fc245a3` | FAIL |
| [AUD-023](../../studies/jpeg/audits/0.1.0.md#aud-023) | [0.1.0](../../studies/jpeg/audits/0.1.0.md) | 2026-12-25 | `8a65590` | FAIL |
