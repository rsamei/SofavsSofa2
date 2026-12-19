-- Onsets of both groups in one table, the input of the window scores and rule E: the infected cohort (onset = first
-- valid suspicion, onset.sql) and the never-infected control (made-up onset, control.sql, spec S-50). The groups
-- share no stay, since a control has no suspicion in its admission.
-- Input:  @BUILD@.cohort_onset, @BUILD@.control_onset.
-- Output: @BUILD@.onsets, one row per stay of either group.
CREATE OR REPLACE TABLE `@BUILD@.onsets` AS
SELECT stay_id, 'infected' AS grp, onset_hr, outtime_hr FROM `@BUILD@.cohort_onset` WHERE in_cohort
UNION ALL
SELECT stay_id, 'control' AS grp, onset_hr, outtime_hr FROM `@BUILD@.control_onset` WHERE in_control
