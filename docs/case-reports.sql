-- Case reports, read straight from the database.
--
-- Run one query at a time, for example:
--   docker compose exec database psql -U codecourt -d codecourt
-- and paste the block under the name you want. Each block starts with a `-- name:` line and ends with a semicolon.
--
-- Sources. `case_reports` holds one report per kept call, and each report names the call's attempt. Reasons are
-- record_wrong, too_much_context and other.


-- name: reports_per_case
-- Per case: all reports and how many give each reason, most reported first.
SELECT
    a.case_key,
    COUNT(*) AS reports,
    COUNT(*) FILTER (WHERE r.reason = 'record_wrong') AS record_wrong,
    COUNT(*) FILTER (WHERE r.reason = 'too_much_context') AS too_much_context,
    COUNT(*) FILTER (WHERE r.reason = 'other') AS other
FROM case_reports r
JOIN case_attempts a ON a.id = r.attempt_id
GROUP BY a.case_key
ORDER BY reports DESC, a.case_key;


-- name: notes
-- Every report that carries a note, newest first.
SELECT
    a.case_key,
    r.reason,
    r.note,
    r.updated_at
FROM case_reports r
JOIN case_attempts a ON a.id = r.attempt_id
WHERE r.note IS NOT NULL
ORDER BY r.updated_at DESC;
