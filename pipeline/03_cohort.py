"""Step 3: build the cohort in BUILD_DATASET, in order, then write the flow counts.

  1. susp_s13b    (sql/cohort/s13b_courses.sql): each suspicion with its antibiotic course, passes_s13b (S-13b);
  2. stay_s13a    (sql/cohort/s13a_transfers.sql): transfers from another hospital on antibiotics at arrival (S-13a);
  3. cohort_onset (sql/cohort/onset.sql): one row per base stay, the first rule it fails (excluded_by) or its onset.
Flow counts (only counts leave BigQuery): base stays, stays removed by each rule in order, stays in the cohort.
Counts below 5 are suppressed.
"""
import json
import sys

from bq_client import PROJECT, SQL_DIR, BQError, dry_run, execute, query, write_result

MIN_CELL = 5
STEPS = ["s13b_courses.sql", "s13a_transfers.sql", "onset.sql"]
RULE_ORDER = ["S-13a", "S-9", "S-10", "S-11", "S-12"]

FLOW_SQL = """
SELECT IFNULL(excluded_by, 'in_cohort') AS step, COUNT(*) AS stays
FROM `@BUILD@.cohort_onset`
GROUP BY 1
"""

CHECK_SQL = """
SELECT
  (SELECT COUNT(*) FROM `@UPSTREAM@.cohort_base`) AS base_stays,
  (SELECT COUNT(*) FROM `@BUILD@.cohort_onset`) AS onset_rows,
  (SELECT COUNT(*) - COUNT(DISTINCT stay_id) FROM `@BUILD@.cohort_onset`) AS duplicate_stays,
  (SELECT COUNTIF(in_cohort AND onset_hr NOT BETWEEN 72 AND 239) FROM `@BUILD@.cohort_onset`) AS onset_out_of_range,
  (SELECT COUNTIF(in_cohort) - COUNT(DISTINCT IF(in_cohort, subject_id, NULL)) FROM `@BUILD@.cohort_onset`)
    AS patients_twice
"""


def main():
    try:
        for name in STEPS:
            sql = (SQL_DIR / "cohort" / name).read_text(encoding="utf-8")
            dry_run(PROJECT, sql)
            execute(PROJECT, sql)
            print(f"built {name}", flush=True)
        fields, rows, _ = query(PROJECT, FLOW_SQL)
        flow = {r[0]: int(r[1]) for r in rows}
        fields, rows, _ = query(PROJECT, CHECK_SQL)
    except BQError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    checks = {k: int(v) for k, v in zip(fields, rows[0])}
    # every base stay has exactly one row; cohort onsets inside hours 72-239; one stay per patient
    passed = (checks["onset_rows"] == checks["base_stays"] and checks["duplicate_stays"] == 0
              and checks["onset_out_of_range"] == 0 and checks["patients_twice"] == 0)
    ordered = {"base_stays": checks["base_stays"]}
    for rule in RULE_ORDER:
        ordered[f"removed_{rule}"] = flow.get(rule, 0)
    ordered["in_cohort"] = flow.get("in_cohort", 0)
    suppressed = [k for k, v in ordered.items() if 0 < v < MIN_CELL]
    for k in suppressed:
        ordered[k] = "<5"
    out = {"flow": ordered, "checks": checks, "pass": passed, "suppressed": suppressed}
    write_result("cohort.json", out)
    print(json.dumps({"pass": passed, **ordered}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
