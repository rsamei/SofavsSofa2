-- S-13a: exclude admissions transferred from another hospital that were already on antibiotics at arrival.
-- MIMIC holds only Beth Israel orders, so "on antibiotics at arrival" is read from orders written soon after arrival:
-- any antibiotic order starting at or after admission minus 12 h (time in the emergency department) and before
-- admission plus 24 h. A transfer is admission_location = 'TRANSFER FROM HOSPITAL' only; nursing-home transfers are
-- not included. Orders without a start time are ignored. Spec 0.15, example E-15.
-- Input:  @UPSTREAM@.cohort_base (one row per stay), @UPSTREAM@.antibiotic (one row per order).
-- Output: one row per stay in cohort_base with the two conditions and the exclusion flag.
CREATE OR REPLACE TABLE `@BUILD@.stay_s13a` AS
WITH early_abx AS (
  -- one row per stay that has at least one order starting in the arrival window
  SELECT DISTINCT b.stay_id
  FROM `@UPSTREAM@.cohort_base` b
  JOIN `@UPSTREAM@.antibiotic` x
    ON x.hadm_id = b.hadm_id
   AND x.starttime >= DATETIME_SUB(b.admittime, INTERVAL 12 HOUR)
   AND x.starttime <  DATETIME_ADD(b.admittime, INTERVAL 24 HOUR)
)
SELECT b.stay_id, b.hadm_id,
  -- IFNULL: a missing admission_location is treated as not a transfer, so the flags are never NULL
  IFNULL(b.admission_location = 'TRANSFER FROM HOSPITAL', FALSE) AS is_transfer,
  e.stay_id IS NOT NULL AS abx_at_arrival,
  IFNULL(b.admission_location = 'TRANSFER FROM HOSPITAL', FALSE) AND e.stay_id IS NOT NULL AS excluded_s13a
FROM `@UPSTREAM@.cohort_base` b
LEFT JOIN early_abx e USING (stay_id)
