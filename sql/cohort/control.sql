-- Never-infected control (spec S-50, example E-18): one row per base stay, saying whether it is a control and, if so,
-- its made-up onset hour. A stay is removed by the first rule it fails, recorded in excluded_by:
--   S-13a      transfer from another hospital on antibiotics at arrival (stay_s13a), as in the infected cohort;
--   suspicion  any suspicion of infection in the admission under the original rule S-8 (susp_s13b holds every one,
--              passing S-13b or not), so stays with only surgical prophylaxis are in neither group;
--   infected   the patient is in the infected cohort, even in another admission: the groups share no patient;
--   S-11       no infected onset hour at or before the stay's last scored hour (the earliest onset is hour 72), or
--              no ICU hours at all (no intime_hr/outtime_hr; such stays leave the infected cohort at S-10);
--   S-12       first eligible stay of each patient.
-- The made-up onset is drawn from the onset hours of the infected cohort (one ticket per infected stay) among the
-- hours at or before the control's last scored hour, so every made-up onset hour has a score. The draw is
-- pseudo-random and repeatable: each candidate gets a fingerprint of a fixed seed, the control and the infected stay,
-- and the smallest wins.
-- ICU hours and the last scored hour as in onset.sql (spec 0.21 reading of S-11).
-- Input:  @UPSTREAM@.cohort_base, @UPSTREAM@.icustay_times, @BUILD@.stay_s13a, @BUILD@.susp_s13b, @BUILD@.cohort_onset.
-- Output: @BUILD@.control_onset.
CREATE OR REPLACE TABLE `@BUILD@.control_onset` AS
WITH stays AS (
  SELECT b.subject_id, b.hadm_id, b.stay_id, b.icu_intime, t.intime_hr, t.outtime_hr,
    CAST(FLOOR(DATETIME_DIFF(t.outtime_hr, DATETIME_TRUNC(DATETIME_ADD(t.intime_hr, INTERVAL 59 MINUTE), HOUR), SECOND)
               / 3600) AS INT64) AS last_hr,  -- last scored hour
    a.excluded_s13a
  FROM `@UPSTREAM@.cohort_base` b
  JOIN `@UPSTREAM@.icustay_times` t USING (stay_id)
  JOIN `@BUILD@.stay_s13a` a USING (stay_id)
),
suspected AS (SELECT DISTINCT hadm_id FROM `@BUILD@.susp_s13b`),
infected AS (
  SELECT stay_id AS inf_stay_id, subject_id, onset_hr FROM `@BUILD@.cohort_onset` WHERE in_cohort
),
ruled AS (
  SELECT s.*,
    CASE
      WHEN s.excluded_s13a THEN 'S-13a'
      WHEN s.hadm_id IN (SELECT hadm_id FROM suspected) THEN 'suspicion'
      WHEN s.subject_id IN (SELECT subject_id FROM infected) THEN 'infected'
      WHEN s.last_hr IS NULL OR s.last_hr < (SELECT MIN(onset_hr) FROM infected) THEN 'S-11'
    END AS excluded_before_s12
  FROM stays s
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
),
draw AS (
  -- one candidate per infected stay whose onset hour the control reaches in the ICU; the smallest fingerprint wins
  SELECT l.stay_id,
    ARRAY_AGG(i.onset_hr ORDER BY FARM_FINGERPRINT(FORMAT('s50-v1-%d-%d', l.stay_id, i.inf_stay_id)) LIMIT 1)[OFFSET(0)]
      AS onset_hr
  FROM labelled l
  JOIN infected i ON i.onset_hr <= l.last_hr
  WHERE l.excluded_by IS NULL
  GROUP BY l.stay_id
)
SELECT l.subject_id, l.hadm_id, l.stay_id, l.intime_hr, l.outtime_hr, l.excluded_by,
  l.excluded_by IS NULL AS in_control, d.onset_hr
FROM labelled l
LEFT JOIN draw d USING (stay_id)
