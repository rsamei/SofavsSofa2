"""Step 3: build the cohort in BUILD_DATASET, in order, then write the flow counts.

  1. susp_s13b    (sql/cohort/s13b_courses.sql): each suspicion with its antibiotic course, passes_s13b (S-13b);
  2. stay_s13a    (sql/cohort/s13a_transfers.sql): transfers from another hospital on antibiotics at arrival (S-13a);
  3. cohort_onset (sql/cohort/onset.sql): one row per base stay, the first rule it fails (excluded_by) or its onset;
  4. control_onset (sql/cohort/control.sql): the never-infected control (S-50), the first rule each stay fails or its
     made-up onset;
  5. onsets (sql/cohort/onsets.sql): the onsets of both groups, input of steps 4 and 5.
Flow counts (only counts leave BigQuery): base stays, stays removed by each rule in order, stays in each group; for
the control also the stays with any antibiotic order, and with one longer than 24 h (possibly treated empirically,
E-18). Counts below 5 are suppressed.
"""
import json
import sys

from bq_client import PROJECT, SQL_DIR, BQError, dry_run, execute, query, write_result

MIN_CELL = 5
STEPS = ["s13b_courses.sql", "s13a_transfers.sql", "onset.sql", "control.sql", "onsets.sql"]
RULE_ORDER = ["S-13a", "S-9", "S-10", "S-11", "S-12"]
CONTROL_ORDER = ["S-13a", "suspicion", "infected", "S-11", "S-12"]

FLOW_SQL = """
SELECT IFNULL(excluded_by, 'in_cohort') AS step, COUNT(*) AS stays
FROM `@BUILD@.cohort_onset`
GROUP BY 1
"""

CONTROL_FLOW_SQL = """
SELECT IFNULL(excluded_by, 'in_control') AS step, COUNT(*) AS stays
FROM `@BUILD@.control_onset`
GROUP BY 1
"""

CHECK_SQL = """
SELECT
  (SELECT COUNT(*) FROM `@UPSTREAM@.cohort_base`) AS base_stays,
  (SELECT COUNT(*) FROM `@BUILD@.cohort_onset`) AS onset_rows,
  (SELECT COUNT(*) - COUNT(DISTINCT stay_id) FROM `@BUILD@.cohort_onset`) AS duplicate_stays,
  (SELECT COUNTIF(in_cohort AND onset_hr NOT BETWEEN 72 AND 239) FROM `@BUILD@.cohort_onset`) AS onset_out_of_range,
  (SELECT COUNTIF(in_cohort) - COUNT(DISTINCT IF(in_cohort, subject_id, NULL)) FROM `@BUILD@.cohort_onset`)
    AS patients_twice,
  (SELECT COUNT(*) FROM `@BUILD@.control_onset`) AS control_rows,
  (SELECT COUNTIF(in_control) - COUNT(DISTINCT IF(in_control, subject_id, NULL)) FROM `@BUILD@.control_onset`)
    AS control_patients_twice,
  (SELECT COUNT(*) FROM `@BUILD@.control_onset` k JOIN `@BUILD@.cohort_onset` c USING (subject_id)
   WHERE k.in_control AND c.in_cohort) AS patients_in_both_groups,
  (SELECT COUNTIF(in_control AND (onset_hr IS NULL OR onset_hr NOT BETWEEN 72 AND 239
                  OR onset_hr > DATETIME_DIFF(outtime_hr, intime_hr, HOUR))) FROM `@BUILD@.control_onset`)
    AS control_onset_out_of_range,
  (SELECT COUNT(DISTINCT k.stay_id) FROM `@BUILD@.control_onset` k JOIN `@UPSTREAM@.antibiotic` x USING (hadm_id)
   WHERE k.in_control) AS controls_with_antibiotic,
  (SELECT COUNT(DISTINCT k.stay_id) FROM `@BUILD@.control_onset` k JOIN `@UPSTREAM@.antibiotic` x USING (hadm_id)
   WHERE k.in_control AND x.stoptime > DATETIME_ADD(x.starttime, INTERVAL 24 HOUR)) AS controls_with_antibiotic_over_24h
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
        _, rows, _ = query(PROJECT, CONTROL_FLOW_SQL)
        cflow = {r[0]: int(r[1]) for r in rows}
        fields, rows, _ = query(PROJECT, CHECK_SQL)
    except BQError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    checks = {k: int(v) for k, v in zip(fields, rows[0])}
    # every base stay has exactly one row; cohort onsets inside hours 72-239; one stay per patient
    passed = (checks["onset_rows"] == checks["base_stays"] and checks["duplicate_stays"] == 0
              and checks["onset_out_of_range"] == 0 and checks["patients_twice"] == 0
              and checks["control_rows"] == checks["base_stays"] and checks["control_patients_twice"] == 0
              and checks["patients_in_both_groups"] == 0 and checks["control_onset_out_of_range"] == 0)
    ordered = {"base_stays": checks["base_stays"]}
    for rule in RULE_ORDER:
        ordered[f"removed_{rule}"] = flow.get(rule, 0)
    ordered["in_cohort"] = flow.get("in_cohort", 0)
    control = {f"removed_{rule}": cflow.get(rule, 0) for rule in CONTROL_ORDER}
    control["in_control"] = cflow.get("in_control", 0)
    control["with_antibiotic"] = checks["controls_with_antibiotic"]
    control["with_antibiotic_over_24h"] = checks["controls_with_antibiotic_over_24h"]
    suppressed = []
    for table in (ordered, control):
        for k, v in table.items():
            if 0 < v < MIN_CELL:
                table[k] = "<5"
                suppressed.append(k)
    out = {"flow": ordered, "control_flow": control, "checks": checks, "pass": passed, "suppressed": suppressed}
    write_result("cohort.json", out)
    print(json.dumps({"pass": passed, "infected": ordered, "control": control}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
