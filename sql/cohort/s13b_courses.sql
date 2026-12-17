-- S-13b: a suspicion of infection counts only when its antibiotic belongs to a course lasting more than 24 h.
-- A course is a run of antibiotic orders (any drug) in one admission where each order starts at most 24 h after the
-- latest stop time of the orders before it. An order with a missing stop time, or one earlier than its start, counts
-- as lasting zero hours: most such orders were replaced or cancelled before a dose was given. Orders without a start
-- time are left out.
-- Input:  @UPSTREAM@.antibiotic (one row per order), @UPSTREAM@.suspicion_of_infection (one row per order).
-- Output: one row per suspicion (suspected_infection = 1) with the course its antibiotic belongs to.
CREATE OR REPLACE TABLE `@BUILD@.susp_s13b` AS
-- Required columns: subject_id, hadm_id, stay_id, ab_id, antibiotic, antibiotic_time, suspected_infection_time,
-- course_start, course_end, passes_s13b
SELECT 1 AS not_written_yet
