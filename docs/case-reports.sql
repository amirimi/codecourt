-- Case reports, read straight from the database.
--
-- Run one query at a time, for example:
--   docker compose exec database psql -U licode -d licode
-- and paste the block under the name you want. Each block starts with a `-- name:` line and ends with a semicolon.
--
-- Sources. `case_reports` holds one report per submitted answer. A practice report names its judgment, and a track
-- report names its attempt. A case is a practice item's slug, or a track case written as `track/case`. Reasons are
-- record_wrong, several_answers, too_much_context and other.


-- name: reports_per_case
-- Per case: all reports and how many give each reason, most reported first.
WITH reported AS (
    SELECT COALESCE(i.slug, a.track_key || '/' || a.case_key) AS case_key, r.reason
    FROM case_reports r
    LEFT JOIN judgments j ON j.id = r.judgment_id
    LEFT JOIN items i ON i.id = j.item_id
    LEFT JOIN track_attempts a ON a.id = r.attempt_id
)
SELECT
    case_key,
    COUNT(*) AS reports,
    COUNT(*) FILTER (WHERE reason = 'record_wrong') AS record_wrong,
    COUNT(*) FILTER (WHERE reason = 'several_answers') AS several_answers,
    COUNT(*) FILTER (WHERE reason = 'too_much_context') AS too_much_context,
    COUNT(*) FILTER (WHERE reason = 'other') AS other
FROM reported
GROUP BY case_key
ORDER BY reports DESC, case_key;


-- name: notes
-- Every report that carries a note, newest first.
SELECT
    COALESCE(i.slug, a.track_key || '/' || a.case_key) AS case_key,
    r.reason,
    r.note,
    r.updated_at
FROM case_reports r
LEFT JOIN judgments j ON j.id = r.judgment_id
LEFT JOIN items i ON i.id = j.item_id
LEFT JOIN track_attempts a ON a.id = r.attempt_id
WHERE r.note IS NOT NULL
ORDER BY r.updated_at DESC;
