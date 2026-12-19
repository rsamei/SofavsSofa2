"""Step 4: hourly SOFA and SOFA-2 in the Sepsis-3 window of each stay of the infected cohort and of the never-infected
control (made-up onset, S-50), for rule E (spec S-15, S-17, S-18, S-23).

Builds onset_scores in BUILD_DATASET from sql/scores/05_hz_scores.sql with only the target table and the scored rows
replaced, so every scoring rule is the one of the main score tables (no cleaning rule changes here; those come one
at a time later). One horizon per stay, hz = 'O':
  - hours are ICU hours; the onset hour is the ICU hour of the onset (onsets.onset_hr), so the hour relative
    to onset is hr - onset_hr, a whole number (spec S-15 reading, 19 Dec);
  - evaluate = relative hours -48 to +24, ICU hours only (ending at or before ICU discharge);
  - look-ahead stops at the window end: t_cut = the last such hour (S-18);
  - is_base = relative hour -49, the 24 h worst before the window (baseline rule A, sensitivity S-47);
  - rows from relative hour -148 (100 h before the window, as the main 'W' horizon) are scored, so that every 24 h
    worst in the window has its full 24 hours and a GCS carried through sedation (72 h cap) is found.
Score columns used by rule E: s1_orig (original SOFA, Vincent 1996, S-23) and s2_std (SOFA-2, S-22).
Checks (only counts leave BigQuery): every stay scored, every window starting at relative hour -48 with no gaps and
with hour 0 scored, no missing totals, component sums equal totals; windows cut by discharge are counted.
Counts below 5 are suppressed.
"""
import json
import sys

from bq_client import PROJECT, SQL_DIR, BQError, dry_run, execute, query, write_result

MIN_CELL = 5

ROWS = """o_w AS (
  SELECT c.stay_id, c.onset_hr, c.outtime_hr
  FROM `@BUILD@.onsets` c
),
o_cut AS (  -- last ICU hour of the window: relative hour +24, or the last hour ending at or before ICU discharge
  SELECT w.stay_id, MAX(s2.hr) AS t_cut
  FROM o_w w JOIN s2 ON s2.stay_id = w.stay_id AND s2.hr <= w.onset_hr + 24 AND s2.endtime <= w.outtime_hr
  GROUP BY 1
),
rows_o AS (
  SELECT w.stay_id, 'O' AS hz, 0 AS hz_key, c.t_cut, s2.hr, CAST(NULL AS BOOL) AS old_rule,
         (s2.hr BETWEEN w.onset_hr - 48 AND c.t_cut) AS evaluate,
         (s2.hr = w.onset_hr - 49) AS is_base
  FROM o_w w JOIN o_cut c USING (stay_id)
  JOIN s2 ON s2.stay_id = w.stay_id AND s2.hr BETWEEN w.onset_hr - 148 AND c.t_cut
),
r AS (SELECT * FROM rows_o),"""

CHECK_SQL = """
WITH c AS (SELECT stay_id, onset_hr FROM `@BUILD@.onsets`),
z AS (SELECT o.*, o.hr - c.onset_hr AS rel FROM `@BUILD@.onset_scores` o JOIN c USING (stay_id) WHERE o.evaluate),
per AS (SELECT stay_id, COUNT(*) AS n, MIN(rel) AS first_rel, MAX(rel) AS last_rel, MAX(t_cut) AS t_cut,
               COUNTIF(rel = 0) AS has_zero
        FROM z GROUP BY 1)
SELECT
  (SELECT COUNT(*) FROM c) AS onset_stays,
  (SELECT COUNT(*) FROM per) AS stays_scored,
  (SELECT COUNTIF(has_zero = 0) FROM per) AS stays_without_hour_0,
  (SELECT COUNTIF(first_rel != -48) FROM per) AS window_not_starting_at_minus_48,
  (SELECT COUNTIF(n != last_rel - first_rel + 1) FROM per) AS window_with_gaps,
  (SELECT COUNTIF(last_rel < 24) FROM per) AS window_cut_by_discharge,
  (SELECT COUNTIF(s1_orig IS NULL OR s2_std IS NULL) FROM z) AS hours_missing_total,
  (SELECT COUNTIF(s2_std != s2_resp24 + s2_hemo24 + s2_liver24 + s2_cv24 + s2_brain24 + s2_kidney24) FROM z)
    AS s2_component_sum_mismatch,
  (SELECT COUNTIF(chk_s2_old IS DISTINCT FROM chk_s2_new) FROM z) AS recompute_mismatch_rows,
  (SELECT COUNTIF(is_base) FROM `@BUILD@.onset_scores`) AS rule_a_base_hours
"""

# Reported, not failed: window_cut_by_discharge (ICU discharge before relative hour +24; S-18 keeps ICU hours only).
# stays_without_hour_0 must be zero: both groups keep an onset only at or before the last scored hour (S-11, 0.21).
MUST_BE_ZERO = ["stays_without_hour_0", "window_not_starting_at_minus_48", "window_with_gaps", "hours_missing_total",
                "s2_component_sum_mismatch", "recompute_mismatch_rows"]


def scores_sql():
    """sql/scores/05_hz_scores.sql with the target table and the scored rows replaced; fails if either anchor moves."""
    sql = (SQL_DIR / "scores" / "05_hz_scores.sql").read_text(encoding="utf-8")
    subs = [("CREATE OR REPLACE TABLE `@BUILD@.hz_scores` AS", "CREATE OR REPLACE TABLE `@BUILD@.onset_scores` AS"),
            ("r AS (SELECT * FROM rows_d1 UNION ALL SELECT * FROM rows_w),", ROWS)]
    for old, new in subs:
        if sql.count(old) != 1:
            raise BQError(f"05_hz_scores.sql anchor not found once: {old!r}")
        sql = sql.replace(old, new)
    return sql


def main():
    try:
        sql = scores_sql()
        dry_run(PROJECT, sql)
        execute(PROJECT, sql)
        print("built onset_scores", flush=True)
        fields, rows, _ = query(PROJECT, CHECK_SQL)
    except BQError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    res = {k: int(v) for k, v in zip(fields, rows[0])}
    passed = res["stays_scored"] == res["onset_stays"] and all(res[k] == 0 for k in MUST_BE_ZERO)
    suppressed = [k for k, v in res.items() if 0 < v < MIN_CELL]
    shown = {k: ("<5" if k in suppressed else v) for k, v in res.items()}
    write_result("onset_scores.json", {"checks": shown, "pass": passed, "suppressed": suppressed})
    print(json.dumps({"pass": passed, **shown}))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
