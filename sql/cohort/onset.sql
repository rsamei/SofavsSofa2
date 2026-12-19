-- Cohort onset: one row per base stay, saying whether it enters the cohort and, if so, its onset (the first valid
-- suspicion of infection). A stay is removed by the first rule it fails, recorded in excluded_by, so the flow
-- diagram is one count per value. Spec 0.21, examples E-16 and E-18.
--   S-6   adult, first ICU stay of the admission                (already applied in cohort_base);
--   S-13a transfer from another hospital on antibiotics at arrival (stay_s13a);
--   S-13b suspicions failing the 24 h course rule are dropped before every rule below (susp_s13b.passes_s13b);
--   S-9   no valid suspicion in the admission before ICU hour 72 (emergency department, ward or ICU);
--   S-10  the first valid suspicion from ICU hour 72 on falls at or before ICU hour 239;
--   S-11  still in the ICU at that suspicion: its ICU hour is at most the last scored hour (below);
--   S-20  that first suspicion is the onset; later ones are ignored;
--   S-12  first eligible stay of each patient.
-- ICU hour h of a time t is DATETIME_DIFF(t, intime_hr, HOUR), as in the hourly scores, so hour 72 starts 72 h
-- after the hour of ICU admission. Negative hours are before the ICU.
-- Last scored hour: the hourly scores start their hour grid at intime_hr rounded up to the hour, and the window
-- scores keep an hour only if it ends by ICU discharge (outtime_hr). So the last scored hour is the number of whole
-- hours from that rounded-up start to outtime_hr, usually one less than DATETIME_DIFF(outtime_hr, intime_hr, HOUR)
-- (spec 0.21 reading of S-11). Without it an onset could fall on an hour that has no score.
-- Input:  @UPSTREAM@.cohort_base, @UPSTREAM@.icustay_times, @BUILD@.stay_s13a, @BUILD@.susp_s13b.
-- Output: @BUILD@.cohort_onset.
CREATE OR REPLACE TABLE `@BUILD@.cohort_onset` AS
WITH stays AS (
  SELECT b.subject_id, b.hadm_id, b.stay_id, b.icu_intime, t.intime_hr, t.outtime_hr, a.excluded_s13a,
    CAST(FLOOR(DATETIME_DIFF(t.outtime_hr, DATETIME_TRUNC(DATETIME_ADD(t.intime_hr, INTERVAL 59 MINUTE), HOUR), SECOND)
               / 3600) AS INT64) AS last_scored_hr
  FROM `@UPSTREAM@.cohort_base` b
  JOIN `@UPSTREAM@.icustay_times` t USING (stay_id)
  JOIN `@BUILD@.stay_s13a` a USING (stay_id)
),
valid AS (
  -- valid suspicions of each stay's admission, with their ICU hour
  SELECT s.stay_id, v.suspected_infection_time AS susp_time,
    DATETIME_DIFF(v.suspected_infection_time, s.intime_hr, HOUR) AS susp_hr
  FROM stays s
  JOIN `@BUILD@.susp_s13b` v ON v.hadm_id = s.hadm_id AND v.passes_s13b
),
per_stay AS (
  -- S-9: any valid suspicion before hour 72; first valid suspicion from hour 72 on (S-20)
  SELECT stay_id,
    LOGICAL_OR(susp_hr < 72) AS early_susp,
    MIN(IF(susp_hr >= 72, susp_time, NULL)) AS first_time
  FROM valid
  GROUP BY stay_id
),
ruled AS (
  SELECT s.*, p.first_time AS onset_time, DATETIME_DIFF(p.first_time, s.intime_hr, HOUR) AS onset_hr,
    CASE
      WHEN s.excluded_s13a THEN 'S-13a'
      WHEN IFNULL(p.early_susp, FALSE) THEN 'S-9'
      WHEN p.first_time IS NULL OR DATETIME_DIFF(p.first_time, s.intime_hr, HOUR) > 239 THEN 'S-10'
      WHEN DATETIME_DIFF(p.first_time, s.intime_hr, HOUR) > s.last_scored_hr THEN 'S-11'
    END AS excluded_before_s12
  FROM stays s
  LEFT JOIN per_stay p USING (stay_id)
),
ranked AS (
  -- S-12: number each patient's eligible stays in time order; stays already excluded are not numbered
  SELECT r.*,
    IF(r.excluded_before_s12 IS NULL,
       ROW_NUMBER() OVER (PARTITION BY r.subject_id, r.excluded_before_s12 IS NULL ORDER BY r.icu_intime, r.stay_id),
       NULL) AS elig_rank
  FROM ruled r
),
labelled AS (
  SELECT r.*, COALESCE(r.excluded_before_s12, IF(r.elig_rank > 1, 'S-12', NULL)) AS excluded_by
  FROM ranked r
)
SELECT subject_id, hadm_id, stay_id, intime_hr, outtime_hr, excluded_by, excluded_by IS NULL AS in_cohort,
  -- the onset is kept only for stays in the cohort
  IF(excluded_by IS NULL, onset_time, NULL) AS onset_time,
  IF(excluded_by IS NULL, onset_hr, NULL) AS onset_hr
FROM labelled
