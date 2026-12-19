"""Step 5: rule E (spec S-15, S-17, S-19) for the original SOFA and SOFA-2, in the infected cohort and the
never-infected control (S-50).

Builds rule_e in BUILD_DATASET (sql/rule_e/rule_e.sql), one row per stay and score, then writes the share of stays
meeting Sepsis-3 by group and score: in the control every such stay is a false alarm. Also the share septic by hour
0: every window has its 48 hours before onset, while ICU discharge cuts hours after onset far more often in the
control (shorter stays), so this share compares the groups on the same hours. Windows cut by discharge are counted.
Checks (only counts leave BigQuery): two rows per stay, every stay with a baseline, no window longer than 73 hours.
Counts below 5 are suppressed.
"""
import json
import sys

from bq_client import PROJECT, SQL_DIR, BQError, dry_run, execute, query, write_result

MIN_CELL = 5

SHARES_SQL = """
SELECT grp, score, COUNT(*) AS stays, COUNTIF(septic) AS septic, COUNTIF(septic AND sepsis_rel <= 0) AS septic_by_0,
  COUNTIF(window_hours < 73) AS cut_windows
FROM `@BUILD@.rule_e`
GROUP BY grp, score
ORDER BY grp DESC, score
"""

CHECK_SQL = """
SELECT
  (SELECT COUNT(*) FROM `@BUILD@.onsets`) AS onset_stays,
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
    passed = (checks["rule_e_rows"] == 2 * checks["onset_stays"] and checks["duplicate_rows"] == 0
              and checks["rows_without_baseline"] == 0 and checks["windows_over_73_hours"] == 0)
    shares = {}
    for grp, score, stays, septic, by_0, cut in share_rows:
        stays, septic, by_0, cut = int(stays), int(septic), int(by_0), int(cut)
        row = {"stays": stays}
        for name, n in (("septic", septic), ("septic_by_hour_0", by_0)):
            small = 0 < n < MIN_CELL or 0 < stays - n < MIN_CELL
            row[name] = "<5" if small else n
            row[f"{name}_percent"] = None if small else round(100 * n / stays, 1)
        row["windows_cut_by_discharge"] = "<5" if 0 < cut < MIN_CELL else cut
        shares[f"{grp}_{score}"] = row
    write_result("rule_e.json", {"shares": shares, "checks": checks, "pass": passed})
    print(json.dumps({"pass": passed, "shares": shares, **checks}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
