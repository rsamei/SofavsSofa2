# SOFA versus SOFA-2 in ICU-acquired infection (MIMIC-IV)

Analysis code for a study of adults whose first suspected infection starts during the ICU stay. It asks how often the
original SOFA (Vincent 1996) and SOFA-2 (Ranzani, JAMA 2025) identify Sepsis-3 against each patient's own
pre-infection baseline, and which components and scoring rules explain the difference.

**Status: being recoded.** The code is moving from an earlier study (day-1 mortality with SOFA-2) to this one, one
rule at a time. Until the first tagged release, results from this repository are not final.

## Study rules

Every choice (cohort, baseline, scoring rules, analyses) is a numbered rule (S-1, S-2...) in a versioned study
specification, to be published with the paper. `SPEC_VERSION` holds the version this code implements. A commit that
implements a rule names its ID. The scoring definitions themselves are in `docs/sofa2_specification.md`.

## Requirements

- Credentialed PhysioNet access to MIMIC-IV v3.1 on BigQuery (`physionet-data.mimiciv_3_1_hosp`, `mimiciv_3_1_icu`).
- A Google Cloud project with billing, where the pipeline creates its datasets.
- Python 3.9 or later. Only the standard library is used.

## Configuration

| Variable | Meaning | Default |
|---|---|---|
| `BQ_PROJECT` | project that runs the queries and holds the datasets | required |
| `UPSTREAM_DATASET` | mimic-code concepts, `cohort_base`, `sofa_withintime` | `sofa2_upstream` |
| `BUILD_DATASET` | hourly scores and the cohort | `sofa2_build` |
| `TEST_DATASET` | scratch dataset for the rule tests | `sofa2_test` |
| `OUTPUT_DIR` | JSON results | `output` |

Credentials: set `GCP_ACCESS_TOKEN` (for example `gcloud auth print-access-token`), or run
`gcloud auth application-default login` so the pipeline can refresh its own token.

## Running

```
export BQ_PROJECT=my-project
python run_all.py
```

Resume after a failure with `python run_all.py --from N`. For step 1, `--skip-existing` keeps upstream tables already
built.

| Step | Script | Builds |
|---|---|---|
| 1 | `01_build_upstream.py` | mimic-code concepts, `cohort_base`, `sofa_withintime` (mimic-code SOFA) |
| 2 | `02_build_hourly.py` | hourly SOFA-2 and SOFA tables (`sql/scores/01-04`) |
| 3 | `03_cohort.py` | cohort: S-13b courses, S-13a transfers, onset and the rule each excluded stay failed (`sql/cohort/`); flow counts |
| 4 | `04_onset_scores.py` | hourly SOFA and SOFA-2 from 48 h before to 24 h after each onset, look-ahead cut at the window end (`sql/scores/05_hz_scores.sql`) |
| 5 | `05_rule_e.py` | rule E for the original SOFA and SOFA-2, one row per stay and score (`sql/rule_e/`); share meeting Sepsis-3 |
| 16 | `16_icu_onset_build.py` | eligible stays, scores around the suspicion of infection, per-stay table (`sql/supplement_s1/`, `sql/scores/05_hz_scores.sql`) |

Steps 3 and 4 replace the cohort and window of step 16, which still uses the earlier hour-48 landmark and will be
removed once rule E runs on steps 3 and 4.

## Tests

`python tests/run_tests.py` runs one test per example case of the specification. Each test builds a few made-up rows
in `TEST_DATASET`, runs one pipeline query on them and checks the answer. No patient data is involved. See the
docstring of `tests/run_tests.py` for the format.

## Provenance and output control

Every result file records the specification version, the code commit and whether the working tree had uncommitted
changes. Only aggregates leave BigQuery. Counts of 1 to 4, and any cell from which such a count could be recovered,
are suppressed before results are written. Check outputs against the PhysioNet data use agreement before sharing them.

## Layout

- `sql/mimic_code/`: mimic-code concept queries at commit
  [4582f39](https://github.com/MIT-LCP/mimic-code/tree/4582f39/mimic-iv/concepts), unchanged; table paths are mapped
  at run time.
- `sql/upstream/`: `cohort_base` and the mimic-code hourly SOFA.
- `sql/scores/`: the hourly SOFA-2 and SOFA implementation and the scores around each suspicion of infection.
- `sql/supplement_s1/`: eligibility and per-stay tables.
- `pipeline/`: step scripts, a minimal BigQuery client (`bq_client.py`) and DeLong code (`delong.py`).
- `tests/`: rule tests.
- `docs/`: SOFA-2 definitions against the published sources, and the design decisions of this code.

## Licence

MIT (see `LICENSE`). The files in `sql/mimic_code/` and `sql/upstream/sofa_withintime.sql` come from
[mimic-code](https://github.com/MIT-LCP/mimic-code) and keep its MIT licence (`sql/mimic_code/LICENSE`).
