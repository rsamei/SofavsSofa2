"""S-13b, edge cases: antibiotic orders up to 24 h apart form one course; a suspicion counts only when its course
lasts more than 24 h. Hour 0 is 2150-01-01 00:00. Five made-up admissions, six suspicions (one on each first order,
plus one on order B of hadm 5):
  hadm 4: A 0 to 100 h, B 10 to 12 h, C 110 to 118 h -> C starts within 24 h of A's stop, course 118 h, passes;
  hadm 5: A 0 to 10 h, B start 40 h, stop 30 h       -> B's stop is before its start, so B lasts zero hours;
          B starts 30 h after A's stop, so two courses: A 10 h, fails; B 0 h, fails;
  hadm 6: A 0 to 10 h, B 20 to 50 h                  -> 10 h gap, course 50 h, passes;
  hadm 7: one order, start missing, stop 48 h         -> order left out, no course, suspicion fails;
  hadm 8: A 0 to 20 h, B 44 to 70 h                   -> gap exactly 24 h is not more than 24 h, course 70 h, passes.
"""
TARGET = "sql/cohort/s13b_courses.sql"

_T0 = "DATETIME '2150-01-01 00:00:00'"


def _t(h):
    # None stands for a missing time; the cast keeps the column type DATETIME in every UNION ALL branch.
    if h is None:
        return "CAST(NULL AS DATETIME)"
    return f"DATETIME_ADD({_T0}, INTERVAL {h} HOUR)"


# (hadm_id, antibiotic, start hour, stop hour)
_ORDERS = [
    (4, "Cefazolin", 0, 100), (4, "Vancomycin", 10, 12), (4, "Meropenem", 110, 118),
    (5, "Cefazolin", 0, 10), (5, "Vancomycin", 40, 30),
    (6, "Cefazolin", 0, 10), (6, "Vancomycin", 20, 50),
    (7, "Cefazolin", None, 48),
    (8, "Cefazolin", 0, 20), (8, "Vancomycin", 44, 70),
]

# (hadm_id, ab_id, antibiotic, antibiotic_time hour). antibiotic_time is the order's start time, as in
# mimic-code; hadm 5 has a second suspicion (ab_id 2) on its zero-hour order.
_SUSPICIONS = [
    (4, 1, "Cefazolin", 0),
    (5, 1, "Cefazolin", 0), (5, 2, "Vancomycin", 40),
    (6, 1, "Cefazolin", 0),
    (7, 1, "Cefazolin", None),
    (8, 1, "Cefazolin", 0),
]

FIXTURES = {
    "antibiotic": " UNION ALL\n".join(
        f"SELECT {h} AS subject_id, {h} AS hadm_id, {h} AS stay_id, '{drug}' AS antibiotic, 'IV' AS route, "
        f"{_t(a)} AS starttime, {_t(b)} AS stoptime"
        for h, drug, a, b in _ORDERS),
    "suspicion_of_infection": " UNION ALL\n".join(
        f"SELECT {h} AS subject_id, {h} AS stay_id, {h} AS hadm_id, {ab} AS ab_id, '{drug}' AS antibiotic, "
        f"{_t(t)} AS antibiotic_time, 1 AS suspected_infection, {_t(t)} AS suspected_infection_time, "
        f"{_t(2)} AS culture_time, 'BLOOD CULTURE' AS specimen, 0 AS positive_culture"
        for h, ab, drug, t in _SUSPICIONS),
}

# One expected row per suspicion, matched on (hadm_id, ab_id) because hadm 5 has two. IS NOT DISTINCT FROM treats
# two missing values as equal: with plain = the hadm 7 comparison would be NULL and LOGICAL_AND would skip it.
CHECK = f"""
WITH expected AS (
  SELECT 4 AS hadm_id, 1 AS ab_id, {_t(0)} AS course_start, {_t(118)} AS course_end, TRUE AS passes_s13b UNION ALL
  SELECT 5, 1, {_t(0)}, {_t(10)}, FALSE UNION ALL
  SELECT 5, 2, {_t(40)}, {_t(40)}, FALSE UNION ALL
  SELECT 6, 1, {_t(0)}, {_t(50)}, TRUE UNION ALL
  SELECT 7, 1, {_t(None)}, {_t(None)}, FALSE UNION ALL
  SELECT 8, 1, {_t(0)}, {_t(70)}, TRUE
)
SELECT
  COUNT(o.hadm_id) = 6 AND COUNT(DISTINCT FORMAT('%d-%d', o.hadm_id, o.ab_id)) = 6
    AND LOGICAL_AND(o.course_start IS NOT DISTINCT FROM e.course_start
                    AND o.course_end IS NOT DISTINCT FROM e.course_end
                    AND o.passes_s13b = e.passes_s13b) AS passed,
  STRING_AGG(FORMAT('hadm %d ab %d: %t to %t, passes %t', e.hadm_id, e.ab_id, o.course_start, o.course_end,
                    o.passes_s13b) ORDER BY e.hadm_id, e.ab_id) AS detail
FROM expected e LEFT JOIN `@BUILD@.susp_s13b` o USING (hadm_id, ab_id)
"""
