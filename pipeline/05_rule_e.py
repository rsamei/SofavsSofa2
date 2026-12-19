"""Step 5: rule E (spec S-15, S-17, S-19) on the cohort, for the original SOFA and SOFA-2.

Builds rule_e in BUILD_DATASET (sql/rule_e/rule_e.sql), one row per cohort stay and score, then writes the share of
stays meeting Sepsis-3 under each score. Checks (only counts leave BigQuery): two rows per cohort stay, every stay
with a baseline, no window longer than 73 hours. Counts below 5 are suppressed.
"""
import json
import sys

from bq_client import PROJECT, SQL_DIR, BQError, dry_run, execute, query, write_result

MIN_CELL = 5

SHARES_SQL = """
SELECT score, COUNT(*) AS stays, COUNTIF(septic) AS septic
FROM `@BUILD@.rule_e`
GROUP BY score
ORDER BY score
"""

CHECK_SQL = """
SELECT
  (SELECT COUNTIF(in_cohort) FROM `@BUILD@.cohort_onset`) AS cohort_stays,
  (SELECT COUNT(*) FROM `@BUILD@.rule_e`) AS rule_e_rows,
  (SELECT COUNT(*) - COUNT(DISTINCT FORMAT('%d-%s', stay_id, score)) FROM `@BUILD@.rule_e`) AS duplicate_rows,
  (SELECT COUNTIF(baseline_low IS NULL) FROM `@BUILD@.rule_e`) AS rows_without_baseline,
  (SELECT COUNTIF(window_hours > 73) FROM `@BUILD@.rule_e`) AS windows_over_73_hours
"""


def main():
    try:
        sql = (SQL_DIR / "rule_e" / "rule_e.sql").read_text(encoding="utf-8")
        dry_run(PROJECT, sql)
        execute(PROJECT, sql)
        print("built rule_e", flush=True)
        _, share_rows, _ = query(PROJECT, SHARES_SQL)
        fields, rows, _ = query(PROJECT, CHECK_SQL)
    except BQError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    checks = {k: int(v) for k, v in zip(fields, rows[0])}
    passed = (checks["rule_e_rows"] == 2 * checks["cohort_stays"] and checks["duplicate_rows"] == 0
              and checks["rows_without_baseline"] == 0 and checks["windows_over_73_hours"] == 0)
    shares = {}
    for score, stays, septic in share_rows:
        stays, septic = int(stays), int(septic)
        small = 0 < septic < MIN_CELL or 0 < stays - septic < MIN_CELL
        shares[score] = {"stays": stays, "septic": "<5" if small else septic,
                         "percent": None if small else round(100 * septic / stays, 1)}
    write_result("rule_e.json", {"shares": shares, "checks": checks, "pass": passed})
    print(json.dumps({"pass": passed, "shares": shares, **checks}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
