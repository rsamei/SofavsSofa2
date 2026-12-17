# Design decisions

Decisions about the code that are hard to reverse. Study rules (cohort, baseline, scoring, analyses) are in the study
specification, not here.

## 2026-12-17: this repository holds this study only

- **Context.** The repository started as a copy of the code of an earlier study (day-1 mortality and discrimination with
  SOFA-2), which is outside this study's scope.
- **Decision.** Keep only what this study uses: the upstream concepts, the hourly scoring, the scores around each
  suspicion of infection and the ICU-onset cohort code. The day-1 analysis steps, their figures and reference data are
  removed. Recoding happens on a branch and reaches `main` at checkpoints.
- **Alternative.** Keep the earlier code next to the new steps. Less work, but readers would face a repository that is
  mostly another paper.
- **Consequences.** The removed code stays in the history of the first commit. The branch is public too: it keeps
  `main` readable, it does not hide work in progress.

## 2026-12-17: the ICU-onset code is the starting point

- **Context.** Two cohort builds existed: the day-1 cohort and an ICU-onset cohort (`sql/supplement_s1/`).
- **Decision.** Start from the ICU-onset build. It already excludes any earlier suspicion of infection in the admission,
  requires the suspicion before ICU discharge, keeps the first suspicion and first eligible stay, and scores hours cut
  at the end of the Sepsis-3 window.
- **Alternative.** Adapt the day-1 cohort, which lacks the admission-wide exclusion and the discharge check.
- **Consequences.** Its landmark (ICU hour 47), fixed baseline and SOFA total (mimic-code SOFA) change in later commits.

## 2026-12-17: rule tests run on made-up tables in a scratch dataset

- **Context.** The rules live in BigQuery SQL that reads `@UPSTREAM@` and `@BUILD@` tables.
- **Decision.** A test creates its made-up input tables in `TEST_DATASET`, runs the unchanged pipeline query with both
  placeholders pointing there, and checks the output with one query.
- **Alternative.** Rewrite each query so its table references become inline CTEs. No scratch dataset, but the tested
  text would differ from the pipeline text, and the rewriting is fragile.
- **Consequences.** Rule logic under test must read only `@UPSTREAM@` and `@BUILD@` tables, not `physionet-data`
  directly. Tests need a BigQuery project, and cost almost nothing.

## 2026-12-17: every result records its provenance

- **Decision.** Results are written through `write_result`, which adds the specification version (`SPEC_VERSION`), the
  code commit and an uncommitted-changes flag.
- **Consequences.** `SPEC_VERSION` changes in the same commit as the code that implements a new specification version.
