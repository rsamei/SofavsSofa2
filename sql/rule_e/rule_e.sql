-- Rule E (spec S-15, S-19): Sepsis-3 for each stay of the infected cohort and of the never-infected control (S-50),
-- separately for the original SOFA (s1_orig, S-23) and SOFA-2 (s2_std, S-22), each against its own baseline (S-17).
-- Spec 0.20, examples E-1 and E-17.
-- Hours are whole ICU hours relative to onset (rel = hr - onset_hr), over the window rel -48 to +24, ICU hours only
-- (onset_scores.evaluate). At each hour t from -24 to +24 the rise is the score at t minus the lowest score from -48
-- up to t - 1, never past hour 0; the stay is septic when any rise is 2 or more, first at sepsis_rel.
-- Input:  @BUILD@.onset_scores (one row per stay and hour), @BUILD@.onsets (both groups).
-- Output: @BUILD@.rule_e, one row per stay and score, with the group.
CREATE OR REPLACE TABLE `@BUILD@.rule_e` AS
WITH hours AS (
  -- one row per stay, score and window hour
  SELECT o.stay_id, c.grp, o.hr - c.onset_hr AS rel, sc.score, sc.val
  FROM `@BUILD@.onset_scores` o
  JOIN `@BUILD@.onsets` c USING (stay_id)
  CROSS JOIN UNNEST([STRUCT('sofa' AS score, o.s1_orig AS val), STRUCT('sofa2' AS score, o.s2_std AS val)]) sc
  WHERE o.evaluate
),
rises AS (
  SELECT h.*,
    -- lowest score of the earlier hours, counting only hours up to 0: the baseline never comes after the suspicion
    MIN(IF(h.rel <= 0, h.val, NULL)) OVER (
      PARTITION BY h.stay_id, h.score ORDER BY h.rel ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
    ) AS low_before
  FROM hours h
)
SELECT stay_id, grp, score,
  COUNT(*) AS window_hours,
  MIN(IF(rel <= 0, val, NULL)) AS baseline_low,                        -- lowest from -48 to 0
  MAX(IF(rel BETWEEN -24 AND 24, val - low_before, NULL)) AS max_rise,
  IFNULL(LOGICAL_OR(rel BETWEEN -24 AND 24 AND val - low_before >= 2), FALSE) AS septic,
  MIN(IF(rel BETWEEN -24 AND 24 AND val - low_before >= 2, rel, NULL)) AS sepsis_rel
FROM rises
GROUP BY stay_id, grp, score
