"""Never-infected control, example E-18 (spec S-50). Each stay is in the ICU from hour 0 to hour 300 unless stated;
stay_id = hadm_id. The infected cohort has three stays, 60 (patient 56, onset hour 100), 61 (onset 120) and 62 (onset
200), so a made-up onset is one of 100, 120 and 200 that the control reaches in the ICU.
  51: no antibiotics, no cultures                                   -> control;
  52: a suspicion under the original rule (fails S-13b)             -> not a control (suspicion);
  53: antibiotics without a culture, so no suspicion                -> control;
  54: transfer on antibiotics at arrival                            -> not a control (S-13a);
  55: left the ICU at hour 60                                       -> not a control (S-11);
  56: patient 56 is in the infected cohort (stay 60)                -> not a control (infected);
  57, 58: same patient, 58 thirty days later                        -> 57 control, 58 not (S-12);
  59: left the ICU at hour 150                                      -> control, onset 100 or 120;
  60, 61, 62: the infected stays themselves                         -> not controls (suspicion);
  63: first heart rate at 0:20, last at 100:10: the hour grid starts at 1:00, so the last whole hour ending by
      ICU discharge is hour 99 (99:00 to 100:00 on the ICU clock) and no onset hour has a score
                                                                    -> not a control (S-11).
"""
TARGET = "sql/cohort/control.sql"

_T0 = "DATETIME '2150-01-01 00:00:00'"


def _t(h, day=0):
    return f"DATETIME_ADD({_T0}, INTERVAL {day * 24 + h} HOUR)"


def _tm(minutes):
    return f"DATETIME_ADD({_T0}, INTERVAL {minutes} MINUTE)"


# (stay_id, subject_id, day of ICU admission, ICU discharge hour, excluded by S-13a, has a suspicion)
_STAYS = [
    (51, 51, 0, 300, False, False), (52, 52, 0, 300, False, True), (53, 53, 0, 300, False, False),
    (54, 54, 0, 300, True, False), (55, 55, 0, 60, False, False), (56, 56, 60, 300, False, False),
    (57, 57, 0, 300, False, False), (58, 57, 30, 300, False, False), (59, 59, 0, 150, False, False),
    (60, 56, 0, 300, False, True), (61, 61, 0, 300, False, True), (62, 62, 0, 300, False, True),
    (63, 63, 0, 100, False, False),
]

# ICU times off the whole hour, in minutes from the start: (first heart rate, last heart rate)
_OFF_HOUR = {63: (20, 100 * 60 + 10)}

# infected cohort: (stay_id, subject_id, onset hour)
_INFECTED = [(60, 56, 100), (61, 61, 120), (62, 62, 200)]

FIXTURES = {
    "cohort_base": " UNION ALL\n".join(
        f"SELECT {subj} AS subject_id, {s} AS hadm_id, {s} AS stay_id, {_t(0, d)} AS icu_intime"
        for s, subj, d, _, _, _ in _STAYS),
    "icustay_times": " UNION ALL\n".join(
        f"SELECT {s} AS stay_id, {_tm(_OFF_HOUR[s][0])} AS intime_hr, {_tm(_OFF_HOUR[s][1])} AS outtime_hr"
        if s in _OFF_HOUR else f"SELECT {s} AS stay_id, {_t(0, d)} AS intime_hr, {_t(out, d)} AS outtime_hr"
        for s, _, d, out, _, _ in _STAYS),
    "stay_s13a": " UNION ALL\n".join(
        f"SELECT {s} AS stay_id, {str(x).upper()} AS excluded_s13a" for s, _, _, _, x, _ in _STAYS),
    "susp_s13b": " UNION ALL\n".join(
        f"SELECT {s} AS hadm_id, {_t(100)} AS suspected_infection_time, FALSE AS passes_s13b"
        for s, _, _, _, _, susp in _STAYS if susp),
    "cohort_onset": " UNION ALL\n".join(
        f"SELECT {s} AS stay_id, {subj} AS subject_id, {h} AS onset_hr, TRUE AS in_cohort" for s, subj, h in _INFECTED),
}

CHECK = """
WITH expected AS (
  SELECT 51 AS stay_id, CAST(NULL AS STRING) AS excluded_by, [100, 120, 200] AS allowed UNION ALL
  SELECT 52, 'suspicion', [] UNION ALL
  SELECT 53, NULL, [100, 120, 200] UNION ALL
  SELECT 54, 'S-13a', [] UNION ALL
  SELECT 55, 'S-11', [] UNION ALL
  SELECT 56, 'infected', [] UNION ALL
  SELECT 57, NULL, [100, 120, 200] UNION ALL
  SELECT 58, 'S-12', [] UNION ALL
  SELECT 59, NULL, [100, 120] UNION ALL
  SELECT 60, 'suspicion', [] UNION ALL
  SELECT 61, 'suspicion', [] UNION ALL
  SELECT 62, 'suspicion', [] UNION ALL
  SELECT 63, 'S-11', []
)
SELECT
  COUNT(o.stay_id) = 13 AND COUNT(DISTINCT o.stay_id) = 13
    AND LOGICAL_AND(o.excluded_by IS NOT DISTINCT FROM e.excluded_by
                    AND o.in_control = (e.excluded_by IS NULL)
                    -- a control's onset is one of the allowed hours; a non-control has none
                    AND IF(e.excluded_by IS NULL, o.onset_hr IN UNNEST(e.allowed), o.onset_hr IS NULL)) AS passed,
  STRING_AGG(FORMAT('stay %d: excluded_by %t, onset %t', e.stay_id, o.excluded_by, o.onset_hr)
             ORDER BY e.stay_id) AS detail
FROM expected e LEFT JOIN `@BUILD@.control_onset` o USING (stay_id)
"""
