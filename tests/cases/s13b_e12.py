"""S-13b, example E-12: antibiotic orders up to 24 h apart form one course; a suspicion counts only when its course
lasts more than 24 h. Hour 0 is 2150-01-01 00:00. Three made-up admissions, one suspicion each, on the cefazolin order:
  hadm 1: cefazolin -1 h to +23 h only                                  -> course 24 h, fails;
  hadm 2: cefazolin -1 h to +23 h, piperacillin-tazobactam +23 h to +96 h -> orders touch, course 97 h, passes;
  hadm 3: cefazolin -1 h to +23 h, vancomycin +30 h to +80 h             -> 7 h gap, course 81 h, passes.
"""
TARGET = "sql/cohort/s13b_courses.sql"

_T0 = "DATETIME '2150-01-01 00:00:00'"


def _t(h):
    return f"DATETIME_ADD({_T0}, INTERVAL {h} HOUR)"


FIXTURES = {
    "antibiotic": " UNION ALL\n".join(
        f"SELECT {s} AS subject_id, {s} AS hadm_id, {s} AS stay_id, '{drug}' AS antibiotic, 'IV' AS route, "
        f"{_t(a)} AS starttime, {_t(b)} AS stoptime"
        for s, drug, a, b in [
            (1, "Cefazolin", -1, 23),
            (2, "Cefazolin", -1, 23), (2, "Piperacillin-Tazobactam", 23, 96),
            (3, "Cefazolin", -1, 23), (3, "Vancomycin", 30, 80),
        ]),
    "suspicion_of_infection": " UNION ALL\n".join(
        f"SELECT {s} AS subject_id, {s} AS stay_id, {s} AS hadm_id, 1 AS ab_id, 'Cefazolin' AS antibiotic, "
        f"{_t(-1)} AS antibiotic_time, 1 AS suspected_infection, {_t(-1)} AS suspected_infection_time, "
        f"{_t(2)} AS culture_time, 'BLOOD CULTURE' AS specimen, 0 AS positive_culture"
        for s in (1, 2, 3)),
}

CHECK = f"""
WITH expected AS (
  SELECT 1 AS hadm_id, {_t(-1)} AS course_start, {_t(23)} AS course_end, FALSE AS passes_s13b UNION ALL
  SELECT 2, {_t(-1)}, {_t(96)}, TRUE UNION ALL
  SELECT 3, {_t(-1)}, {_t(80)}, TRUE
)
SELECT
  COUNT(o.hadm_id) = 3 AND COUNT(DISTINCT o.hadm_id) = 3
    AND LOGICAL_AND(o.course_start = e.course_start AND o.course_end = e.course_end
                    AND o.passes_s13b = e.passes_s13b) AS passed,
  STRING_AGG(FORMAT('hadm %d: %t to %t, passes %t', e.hadm_id, o.course_start, o.course_end, o.passes_s13b)
             ORDER BY e.hadm_id) AS detail
FROM expected e LEFT JOIN `@BUILD@.susp_s13b` o USING (hadm_id)
"""
