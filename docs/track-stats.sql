-- Track statistics, read straight from the database.
--
-- Run one query at a time, for example:
--   docker compose exec database psql -U licode -d licode
-- and paste the block under the name you want. Each block starts with a `-- name:` line and ends with a semicolon.
--
-- Sources. `track_attempts` holds every submitted answer: `number` 1 is the first attempt, and `seen_at` is set once
-- the learner saw the feedback, which is what completes a case. `interaction_records` holds the steps only the page
-- sees, with kinds track_case_opened, track_view_opened, track_hint_opened and track_answer_chosen and the case key
-- as subject. Interaction records stop at 2,000 per person, so figures that rest on them are best effort.
--
-- Opening a caller, requirement or other view is part of investigating. No query here weighs it against correctness.


-- name: case_funnel
-- Per case: people who started it (opened it or answered it), people who submitted, all attempts, and people who
-- completed it by seeing feedback.
WITH started AS (
    SELECT session_id, subject AS case_key FROM interaction_records WHERE kind = 'track_case_opened'
    UNION
    SELECT session_id, case_key FROM track_attempts
)
SELECT
    s.case_key,
    COUNT(DISTINCT s.session_id) AS started,
    (SELECT COUNT(DISTINCT a.session_id) FROM track_attempts a WHERE a.case_key = s.case_key) AS submitted,
    (SELECT COUNT(*) FROM track_attempts a WHERE a.case_key = s.case_key) AS attempts,
    (SELECT COUNT(DISTINCT a.session_id) FROM track_attempts a WHERE a.case_key = s.case_key AND a.seen_at IS NOT NULL)
        AS completed
FROM started s
GROUP BY s.case_key
ORDER BY s.case_key;


-- name: first_try_correct
-- Per case: first attempts, how many were correct, and the share. Retries never count here.
SELECT
    case_key,
    COUNT(*) AS first_attempts,
    COUNT(*) FILTER (WHERE correct) AS correct_first,
    ROUND(AVG(correct::int)::numeric, 2) AS correct_share
FROM track_attempts
WHERE number = 1
GROUP BY case_key
ORDER BY case_key;


-- name: answer_distribution
-- Per case and answer: how often it was chosen on a first attempt and on a retry. A wrong answer that draws many
-- first attempts points at a misleading distractor or an unclear question.
SELECT
    case_key,
    answer_key,
    BOOL_OR(correct) AS is_correct,
    COUNT(*) FILTER (WHERE number = 1) AS first_attempts,
    COUNT(*) FILTER (WHERE number > 1) AS retries
FROM track_attempts
GROUP BY case_key, answer_key
ORDER BY case_key, answer_key;


-- name: retries
-- Per case: people who tried again, retries in all, retries per person who retried, and people who reached the
-- cap of 20 attempts, past which results are shown but not stored.
SELECT
    case_key,
    COUNT(DISTINCT session_id) FILTER (WHERE number > 1) AS people_retried,
    COUNT(*) FILTER (WHERE number > 1) AS retries,
    ROUND(
        (COUNT(*) FILTER (WHERE number > 1))::numeric
        / NULLIF(COUNT(DISTINCT session_id) FILTER (WHERE number > 1), 0),
        2
    ) AS retries_per_retrier,
    COUNT(DISTINCT session_id) FILTER (WHERE number = 20) AS people_at_cap
FROM track_attempts
GROUP BY case_key
ORDER BY case_key;


-- name: hint_usage
-- Per case: people whose first attempt was made with the hint open, attempts of any number made with it open, and
-- people who opened the hint but never submitted (best effort).
SELECT
    c.case_key,
    (SELECT COUNT(*) FROM track_attempts a WHERE a.case_key = c.case_key AND a.number = 1 AND a.hint_open)
        AS hint_before_first_attempt,
    (SELECT COUNT(*) FROM track_attempts a WHERE a.case_key = c.case_key AND a.hint_open) AS attempts_with_hint,
    (
        SELECT COUNT(DISTINCT r.session_id)
        FROM interaction_records r
        WHERE r.kind = 'track_hint_opened'
          AND r.subject = c.case_key
          AND NOT EXISTS (SELECT 1 FROM track_attempts a WHERE a.session_id = r.session_id AND a.case_key = c.case_key)
    ) AS hint_without_submitting
FROM (SELECT DISTINCT case_key FROM track_attempts) c
ORDER BY c.case_key;


-- name: context_opened
-- Per case and view: people who opened it before their first attempt. Reading context is normal investigation.
SELECT
    case_key,
    view_key,
    COUNT(DISTINCT session_id) AS people_before_first_attempt
FROM track_attempts, json_array_elements_text(opened_views) AS view_key
WHERE number = 1
GROUP BY case_key, view_key
ORDER BY case_key, view_key;


-- name: time_to_first_attempt
-- Per case: median and 90th percentile seconds from opening the case to submitting the first attempt, as the page
-- measured it. Time across a sign-in is included.
SELECT
    case_key,
    COUNT(*) AS first_attempts,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY elapsed_ms) / 1000)::numeric, 1) AS median_seconds,
    ROUND((PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY elapsed_ms) / 1000)::numeric, 1) AS p90_seconds
FROM track_attempts
WHERE number = 1
GROUP BY case_key
ORDER BY case_key;


-- name: left_at
-- Per case: for people who started it and never completed it, the furthest stage they reached. Stages run opened,
-- read context, revealed hint, chose an answer, submitted. Submitted without completing means the feedback never
-- rendered, such as a closed tab mid-request.
WITH steps AS (
    SELECT
        session_id,
        subject AS case_key,
        CASE kind
            WHEN 'track_case_opened' THEN 1
            WHEN 'track_view_opened' THEN 2
            WHEN 'track_hint_opened' THEN 3
            WHEN 'track_answer_chosen' THEN 4
        END AS stage
    FROM interaction_records
    WHERE kind IN ('track_case_opened', 'track_view_opened', 'track_hint_opened', 'track_answer_chosen')
    UNION ALL
    SELECT session_id, case_key, CASE WHEN seen_at IS NULL THEN 5 ELSE 6 END FROM track_attempts
),
furthest AS (
    SELECT session_id, case_key, MAX(stage) AS stage FROM steps GROUP BY session_id, case_key
)
SELECT
    case_key,
    CASE stage
        WHEN 1 THEN 'opened'
        WHEN 2 THEN 'read context'
        WHEN 3 THEN 'revealed hint'
        WHEN 4 THEN 'chose an answer'
        WHEN 5 THEN 'submitted'
    END AS left_at,
    COUNT(*) AS people
FROM furthest
WHERE stage < 6
GROUP BY case_key, stage
ORDER BY case_key, stage;


-- name: track_summary
-- Per track: people who started it, people who finished every case, and the distribution of first-attempt results
-- among finishers. Keep one row per track, with `cases` equal to the number of cases in its track.yaml.
WITH tracks (track_key, cases) AS (
    VALUES ('requests-credentials', 5), ('cancel-cleanly', 5)
),
started AS (
    SELECT session_id, detail ->> 'track' AS track_key FROM interaction_records WHERE kind = 'track_case_opened'
    UNION
    SELECT session_id, track_key FROM track_attempts
),
completed AS (
    SELECT session_id, track_key, COUNT(DISTINCT case_key) AS cases
    FROM track_attempts
    WHERE seen_at IS NOT NULL
    GROUP BY session_id, track_key
),
finishers AS (
    SELECT c.session_id, c.track_key
    FROM completed c
    JOIN tracks t ON t.track_key = c.track_key AND c.cases = t.cases
),
results AS (
    SELECT f.track_key, f.session_id, COUNT(*) FILTER (WHERE a.correct) AS correct_first
    FROM finishers f
    JOIN track_attempts a ON a.session_id = f.session_id AND a.track_key = f.track_key AND a.number = 1
    GROUP BY f.track_key, f.session_id
)
SELECT
    t.track_key,
    (SELECT COUNT(DISTINCT s.session_id) FROM started s WHERE s.track_key = t.track_key) AS started,
    (SELECT COUNT(*) FROM finishers f WHERE f.track_key = t.track_key) AS finished,
    (
        SELECT JSON_OBJECT_AGG(correct_first, people ORDER BY correct_first)
        FROM (
            SELECT correct_first, COUNT(*) AS people FROM results r WHERE r.track_key = t.track_key GROUP BY correct_first
        ) histogram
    ) AS first_attempt_results
FROM tracks t
ORDER BY t.track_key;


-- name: dropoff_by_position
-- Per case position: people who completed the case, so the drop between rows shows where a track loses people.
-- Keep the positions equal to the order in track.yaml.
WITH positions (track_key, position, case_key) AS (
    VALUES
        ('requests-credentials', 1, 'netrc-hostname-lookup'),
        ('requests-credentials', 2, 'explicit-authorization-netrc'),
        ('requests-credentials', 3, 'redirect-auth-root-uri'),
        ('requests-credentials', 4, 'redirect-auth-default-ports'),
        ('requests-credentials', 5, 'shared-ssl-context'),
        ('cancel-cleanly', 1, 'shield-keeps-worker'),
        ('cancel-cleanly', 2, 'fire-and-forget-audit'),
        ('cancel-cleanly', 3, 'swallowed-cancellation'),
        ('cancel-cleanly', 4, 'taskgroup-batch'),
        ('cancel-cleanly', 5, 'shutdown-before-cleanup')
)
SELECT
    p.track_key,
    p.position,
    p.case_key,
    COUNT(DISTINCT a.session_id) AS completed
FROM positions p
LEFT JOIN track_attempts a ON a.case_key = p.case_key AND a.seen_at IS NOT NULL
GROUP BY p.track_key, p.position, p.case_key
ORDER BY p.track_key, p.position;


-- name: investigation_activity
-- Per authored investigation case: investigations with at least one step, checks run, and review calls, from the
-- investigation event log.
SELECT
    i.case_key,
    COUNT(DISTINCT e.investigation_id) AS investigations_started,
    COUNT(*) FILTER (WHERE e.kind = 'ran') AS checks_run,
    COUNT(*) FILTER (WHERE e.kind = 'decided') AS calls
FROM investigations i
JOIN investigation_events e ON e.investigation_id = i.id
GROUP BY i.case_key
ORDER BY i.case_key;
