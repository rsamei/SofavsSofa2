"""Cohort onset, example E-16: a stay is removed by the first rule it fails (S-13a, S-9, S-10, S-11, S-12); the onset
of a stay in the cohort is its first valid suspicion (passes S-13b) from ICU hour 72 on. Hours are ICU hours; each
stay is in the ICU from hour 0 to hour 300 unless stated; stay_id = hadm_id. Stay 32 belongs to the same patient as
stay 31 and starts 30 days later.
  21: failed suspicion at 2, valid at 110 (E-13)        -> in, onset 110;
  22: valid at 100 and 200 (E-7)                         -> in, onset 100;
  23: valid at 71 and 100                                -> excluded S-9;
  24: first valid at 72 exactly                          -> in, onset 72;
  25: first valid at 239                                 -> in, onset 239;
  26: first valid at 240                                 -> excluded S-10;
  27: no suspicion                                       -> excluded S-10;
  28: valid at 150, left the ICU at 120                  -> excluded S-11;
  29: transfer on antibiotics at arrival, valid at 100   -> excluded S-13a;
  30: valid at -30 (ward) and 100                        -> excluded S-9;
  31: valid at 100                                       -> in, onset 100;
  32: same patient as 31, later admission, valid at 90   -> excluded S-12.
"""
TARGET = "sql/cohort/onset.sql"

_T0 = "DATETIME '2150-01-01 00:00:00'"


def _t(h, day=0):
    return f"DATETIME_ADD({_T0}, INTERVAL {day * 24 + h} HOUR)"


# (stay_id, subject_id, day of ICU admission, ICU discharge hour, excluded by S-13a)
_STAYS = [
    (21, 21, 0, 300, False), (22, 22, 0, 300, False), (23, 23, 0, 300, False), (24, 24, 0, 300, False),
    (25, 25, 0, 300, False), (26, 26, 0, 300, False), (27, 27, 0, 300, False), (28, 28, 0, 120, False),
    (29, 29, 0, 300, True), (30, 30, 0, 300, False), (31, 31, 0, 300, False), (32, 31, 30, 300, False),
]

# (stay_id, ICU hour of the suspicion, passes S-13b)
_SUSP = [
    (21, 2, False), (21, 110, True), (22, 100, True), (22, 200, True), (23, 71, True), (23, 100, True),
    (24, 72, True), (25, 239, True), (26, 240, True), (28, 150, True), (29, 100, True),
    (30, -30, True), (30, 100, True), (31, 100, True), (32, 90, True),
]

_DAY = {s: d for s, _, d, _, _ in _STAYS}

FIXTURES = {
    "cohort_base": " UNION ALL\n".join(
        f"SELECT {subj} AS subject_id, {s} AS hadm_id, {s} AS stay_id, {_t(0, d)} AS icu_intime"
        for s, subj, d, _, _ in _STAYS),
    "icustay_times": " UNION ALL\n".join(
        f"SELECT {s} AS stay_id, {_t(0, d)} AS intime_hr, {_t(out, d)} AS outtime_hr"
        for s, _, d, out, _ in _STAYS),
    "stay_s13a": " UNION ALL\n".join(
        f"SELECT {s} AS stay_id, {s} AS hadm_id, {str(x).upper()} AS excluded_s13a"
        for s, _, _, _, x in _STAYS),
    "susp_s13b": " UNION ALL\n".join(
        f"SELECT {s} AS hadm_id, {_t(h, _DAY[s])} AS suspected_infection_time, {str(ok).upper()} AS passes_s13b"
        for s, h, ok in _SUSP),
}

# One expected row per stay: in the cohort or not, the rule that removed it, and the onset hour.
CHECK = """
WITH expected AS (
  SELECT 21 AS stay_id, TRUE AS in_cohort, CAST(NULL AS STRING) AS excluded_by, 110 AS onset_hr UNION ALL
  SELECT 22, TRUE, NULL, 100 UNION ALL
  SELECT 23, FALSE, 'S-9', NULL UNION ALL
  SELECT 24, TRUE, NULL, 72 UNION ALL
  SELECT 25, TRUE, NULL, 239 UNION ALL
  SELECT 26, FALSE, 'S-10', NULL UNION ALL
  SELECT 27, FALSE, 'S-10', NULL UNION ALL
  SELECT 28, FALSE, 'S-11', NULL UNION ALL
  SELECT 29, FALSE, 'S-13a', NULL UNION ALL
  SELECT 30, FALSE, 'S-9', NULL UNION ALL
  SELECT 31, TRUE, NULL, 100 UNION ALL
  SELECT 32, FALSE, 'S-12', NULL
)
SELECT
  COUNT(o.stay_id) = 12 AND COUNT(DISTINCT o.stay_id) = 12
    AND LOGICAL_AND(o.in_cohort = e.in_cohort
                    AND o.excluded_by IS NOT DISTINCT FROM e.excluded_by
                    AND o.onset_hr IS NOT DISTINCT FROM e.onset_hr) AS passed,
  STRING_AGG(FORMAT('stay %d: in %t, excluded_by %t, onset %t', e.stay_id, o.in_cohort, o.excluded_by, o.onset_hr)
             ORDER BY e.stay_id) AS detail
FROM expected e LEFT JOIN `@BUILD@.cohort_onset` o USING (stay_id)
"""
