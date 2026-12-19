-- S-13b: a suspicion of infection counts only when its antibiotic belongs to a course lasting more than 24 h.
-- A course is a run of antibiotic orders (any drug) in one admission where each order starts at most 24 h after the
-- latest stop time of the orders before it. An order with a missing stop time, or one earlier than its start, counts
-- as lasting zero hours: in eMAR, only 13% of orders whose stop is before their start had any dose given.
-- Orders without a start time are left out.
-- Input:  @UPSTREAM@.antibiotic (one row per order), @UPSTREAM@.suspicion_of_infection (one row per order).
-- Output: one row per suspicion (suspected_infection = 1) with the course its antibiotic belongs to.
CREATE OR REPLACE TABLE `@BUILD@.susp_s13b` AS
-- Required columns: subject_id, hadm_id, stay_id, ab_id, antibiotic, antibiotic_time, suspected_infection_time,
-- course_start, course_end, passes_s13b
WITH orders AS(
SELECT hadm_id, antibiotic, starttime, stoptime,
CASE 
  WHEN stoptime is NULL OR stoptime < starttime then starttime  ELSE stoptime
END AS stopclean
FROM `@UPSTREAM@.antibiotic`
WHERE starttime IS NOT NULL
-- ORDER BY hadm_id, starttime
)
,flagged AS (SELECT *,
MAX(stopclean) OVER (
  PARTITION BY hadm_id
  ORDER BY starttime, stopclean, antibiotic
  ROWS BETWEEN UNBOUNDED PRECEDING ANd 1 PRECEDING
) AS prev_max_stop
FROM orders
-- ORDER BY hadm_id, starttime
)
, numbered AS (SELECT *,
CASE
  WHEN prev_max_stop is NULL OR starttime > prev_max_stop + INTERVAL 24 HOUR THEN 1
  ELSE 0
END AS new_course
FROM flagged
)
,coursed AS (SELECT *,
SUM(new_course) OVER (
  PARTITION BY hadm_id
  ORDER BY starttime,stopclean,antibiotic
  ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
) AS course_num
FROM numbered
-- ORDER BY hadm_id, starttime
)
, courses AS (SELECT hadm_id,course_num,
MIN(starttime) AS course_start,
MAX(stopclean) AS course_end
from coursed
group BY hadm_id, course_num
-- ORDER BY hadm_id, course_num
)
SELECT s.subject_id, s.hadm_id, s.stay_id, s.ab_id, s.antibiotic, s.antibiotic_time, s.suspected_infection_time,
  c.course_start, c.course_end
,COALESCE(c.course_end > c.course_start + INTERVAL 24 HOUR, FALSE) AS passes_s13b
FROM `@UPSTREAM@.suspicion_of_infection` s
left join courses c ON s.hadm_id = c.hadm_id AND s.antibiotic_time BETWEEN c.course_start AND c.course_end
WHERE s.suspected_infection =1
-- ORDER BY s.hadm_id


