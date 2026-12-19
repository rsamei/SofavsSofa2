"""Rule E, examples E-1 and E-17: at each hour t from -24 to +24 the rise is the score at t minus the lowest score from
-48 up to t - 1, never past hour 0; septic when any rise is 2 or more. Hours are relative to onset; every onset is
at ICU hour 100 and every window runs from -48 to +24. A score holds its value until the next listed hour. SOFA-2 is
set to SOFA + 1 at every hour, which changes no rise, so both scores must give the same answer from their own values.
  stay 41, A (E-1): -48: 5, -30: 3, -10: 4, -5: 2, +2: 4 -> septic at +2;
  stay 42, B:       -48: 5, -20: 6, -19: 5, -5: 3, +1: 4 -> not septic (the peak comes before the low);
  stay 43, C:       -48: 4, 0: 2, +1: 4                  -> septic at +1 (a low at hour 0 counts);
  stay 44, D:       -48: 4, +5: 2, +10: 4                -> not septic (a low after hour 0 is never a baseline);
  stay 45, E:       -48: 2, -39: 4                       -> septic at -24 (the rise at -39 is still there).
"""
TARGET = "sql/rule_e/rule_e.sql"

ONSET_HR = 100

# stay_id: {relative hour where the score changes: new score}
_CASES = {
    41: {-48: 5, -30: 3, -10: 4, -5: 2, 2: 4},
    42: {-48: 5, -20: 6, -19: 5, -5: 3, 1: 4},
    43: {-48: 4, 0: 2, 1: 4},
    44: {-48: 4, 5: 2, 10: 4},
    45: {-48: 2, -39: 4},
}


def _series(steps):
    """Score at every relative hour -48 to +24, holding each value until the next change."""
    out, val = [], None
    for rel in range(-48, 25):
        val = steps.get(rel, val)
        out.append((rel, val))
    return out


FIXTURES = {
    "cohort_onset": " UNION ALL\n".join(
        f"SELECT {s} AS stay_id, {ONSET_HR} AS onset_hr, TRUE AS in_cohort" for s in _CASES),
    "onset_scores": " UNION ALL\n".join(
        f"SELECT {s} AS stay_id, {ONSET_HR + rel} AS hr, TRUE AS evaluate, {v} AS s1_orig, {v + 1} AS s2_std"
        for s, steps in _CASES.items() for rel, v in _series(steps)),
}

CHECK = """
WITH expected AS (
  SELECT 41 AS stay_id, TRUE AS septic, 2 AS sepsis_rel UNION ALL
  SELECT 42, FALSE, NULL UNION ALL
  SELECT 43, TRUE, 1 UNION ALL
  SELECT 44, FALSE, NULL UNION ALL
  SELECT 45, TRUE, -24
),
exp2 AS (SELECT e.*, sc AS score FROM expected e CROSS JOIN UNNEST(['sofa', 'sofa2']) sc)
SELECT
  COUNT(o.stay_id) = 10 AND COUNT(DISTINCT FORMAT('%d-%s', o.stay_id, o.score)) = 10
    AND LOGICAL_AND(o.septic = e.septic AND o.sepsis_rel IS NOT DISTINCT FROM e.sepsis_rel
                    AND o.window_hours = 73) AS passed,
  STRING_AGG(FORMAT('stay %d %s: septic %t at %t', e.stay_id, e.score, o.septic, o.sepsis_rel)
             ORDER BY e.stay_id, e.score) AS detail
FROM exp2 e LEFT JOIN `@BUILD@.rule_e` o USING (stay_id, score)
"""
