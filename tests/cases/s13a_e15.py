"""S-13a, example E-15: exclude admissions transferred from another hospital that were already on antibiotics at
arrival, i.e. with an antibiotic order starting at or after admission minus 12 h and before admission plus 24 h.
Every admission starts at hour 0 = 2150-01-01 00:00; one ICU stay per admission (stay_id = hadm_id).
  hadm 11: transfer from hospital, order at +2 h                  -> excluded;
  hadm 12: transfer from hospital, order at +30 h                 -> kept (after the window);
  hadm 13: emergency room, order at +2 h                          -> kept (not a transfer);
  hadm 14: transfer from hospital, order at -12 h exactly         -> excluded (window starts at -12 h, inclusive);
  hadm 15: transfer from hospital, order at +24 h exactly         -> kept (window ends before +24 h);
  hadm 16: transfer from skilled nursing facility, order at +2 h  -> kept (not a hospital);
  hadm 17: transfer from hospital, one order without a start time -> kept (order ignored);
  hadm 18: transfer from hospital, orders at -20 h and +40 h      -> kept (no order starts in the window).
"""
TARGET = "sql/cohort/s13a_transfers.sql"

_T0 = "DATETIME '2150-01-01 00:00:00'"


def _t(h):
    # None stands for a missing time; the cast keeps the column type DATETIME in every UNION ALL branch.
    if h is None:
        return "CAST(NULL AS DATETIME)"
    return f"DATETIME_ADD({_T0}, INTERVAL {h} HOUR)"


_HOSP = "TRANSFER FROM HOSPITAL"

# (hadm_id, admission_location)
_ADMISSIONS = [
    (11, _HOSP), (12, _HOSP), (13, "EMERGENCY ROOM"), (14, _HOSP),
    (15, _HOSP), (16, "TRANSFER FROM SKILLED NURSING FACILITY"), (17, _HOSP), (18, _HOSP),
]

# (hadm_id, start hour, stop hour); each order lasts 24 h unless its start is missing
_ORDERS = [
    (11, 2, 26), (12, 30, 54), (13, 2, 26), (14, -12, 12),
    (15, 24, 48), (16, 2, 26), (17, None, 24), (18, -20, 4), (18, 40, 64),
]

FIXTURES = {
    "cohort_base": " UNION ALL\n".join(
        f"SELECT {h} AS subject_id, {h} AS hadm_id, {h} AS stay_id, {_t(0)} AS admittime, '{loc}' AS admission_location"
        for h, loc in _ADMISSIONS),
    "antibiotic": " UNION ALL\n".join(
        f"SELECT {h} AS subject_id, {h} AS hadm_id, {h} AS stay_id, 'Cefazolin' AS antibiotic, 'IV' AS route, "
        f"{_t(a)} AS starttime, {_t(b)} AS stoptime"
        for h, a, b in _ORDERS),
}

CHECK = """
WITH expected AS (
  SELECT 11 AS stay_id, TRUE AS excluded_s13a UNION ALL
  SELECT 12, FALSE UNION ALL
  SELECT 13, FALSE UNION ALL
  SELECT 14, TRUE UNION ALL
  SELECT 15, FALSE UNION ALL
  SELECT 16, FALSE UNION ALL
  SELECT 17, FALSE UNION ALL
  SELECT 18, FALSE
)
SELECT
  COUNT(o.stay_id) = 8 AND COUNT(DISTINCT o.stay_id) = 8
    AND LOGICAL_AND(o.excluded_s13a IS NOT DISTINCT FROM e.excluded_s13a) AS passed,
  STRING_AGG(FORMAT('stay %d: excluded %t', e.stay_id, o.excluded_s13a) ORDER BY e.stay_id) AS detail
FROM expected e LEFT JOIN `@BUILD@.stay_s13a` o USING (stay_id)
"""
