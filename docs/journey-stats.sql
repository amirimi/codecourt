-- Journey statistics, read straight from the database.
--
-- Run one query at a time, for example:
--   docker compose exec database psql -U codecourt -d codecourt
-- and paste the block under the name you want. Each block starts with a `-- name:` line and ends with a semicolon.
--
-- Sources. `case_attempts` holds one kept call per person and case, naming the direction they took. `seen_at` is set
-- once the learner saw Unwind, which is what completes a case. An attempt names only its case, so a query that needs
-- a case's journey lists each journey's cases in the order of its file in app/fixtures/journeys/. `interaction_records`
-- holds the steps only the page sees, with kinds journey_case_opened, journey_view_opened and journey_answer_chosen and the
-- case key as subject. Interaction records stop at 2,000 per person, so figures that rest on them are best effort.
--
-- Directions are ungraded, so no query here scores a call. Opening a caller, requirement or other view is part of
-- investigating.


-- name: case_funnel
-- Per case: people who started it (opened it or kept a call), people who kept a call, and people who completed it by
-- seeing Unwind.
WITH started AS (
    SELECT session_id, subject AS case_key FROM interaction_records WHERE kind = 'journey_case_opened'
    UNION
    SELECT session_id, case_key FROM case_attempts
)
SELECT
    s.case_key,
    COUNT(DISTINCT s.session_id) AS started,
    (SELECT COUNT(DISTINCT a.session_id) FROM case_attempts a WHERE a.case_key = s.case_key) AS submitted,
    (SELECT COUNT(DISTINCT a.session_id) FROM case_attempts a WHERE a.case_key = s.case_key AND a.seen_at IS NOT NULL)
        AS completed
FROM started s
GROUP BY s.case_key
ORDER BY s.case_key;


-- name: direction_distribution
-- Per case and direction: how many people kept it as their call.
SELECT
    case_key,
    direction_key,
    COUNT(*) AS calls
FROM case_attempts
GROUP BY case_key, direction_key
ORDER BY case_key, direction_key;


-- name: context_opened
-- Per case and view: people who opened it before keeping their call. Reading context is a normal part of a review.
SELECT
    case_key,
    view_key,
    COUNT(DISTINCT session_id) AS people_before_the_call
FROM case_attempts, json_array_elements_text(opened_views) AS view_key
GROUP BY case_key, view_key
ORDER BY case_key, view_key;


-- name: time_to_call
-- Per case: median and 90th percentile seconds from opening the case to keeping the call, as the page measured it.
-- Time across a sign-in is included.
SELECT
    case_key,
    COUNT(*) AS calls,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY elapsed_ms) / 1000)::numeric, 1) AS median_seconds,
    ROUND((PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY elapsed_ms) / 1000)::numeric, 1) AS p90_seconds
FROM case_attempts
GROUP BY case_key
ORDER BY case_key;


-- name: left_at
-- Per case: for people who started it and never completed it, the furthest stage they reached. Stages run opened,
-- read context, chose a direction, kept the call. Kept without completing means Unwind never rendered, such as a
-- closed tab mid-request.
WITH steps AS (
    SELECT
        session_id,
        subject AS case_key,
        CASE kind
            WHEN 'journey_case_opened' THEN 1
            WHEN 'journey_view_opened' THEN 2
            WHEN 'journey_answer_chosen' THEN 3
        END AS stage
    FROM interaction_records
    WHERE kind IN ('journey_case_opened', 'journey_view_opened', 'journey_answer_chosen')
    UNION ALL
    SELECT session_id, case_key, CASE WHEN seen_at IS NULL THEN 4 ELSE 5 END FROM case_attempts
),
furthest AS (
    SELECT session_id, case_key, MAX(stage) AS stage FROM steps GROUP BY session_id, case_key
)
SELECT
    case_key,
    CASE stage
        WHEN 1 THEN 'opened'
        WHEN 2 THEN 'read context'
        WHEN 3 THEN 'chose a direction'
        WHEN 4 THEN 'kept the call'
    END AS left_at,
    COUNT(*) AS people
FROM furthest
WHERE stage < 5
GROUP BY case_key, stage
ORDER BY case_key, stage;


-- name: journey_summary
-- Per journey: people who started it and people who finished every case. Keep one row in `members` for each case its
-- journey file lists.
WITH members (journey_key, case_key) AS (
    VALUES
        ('requests-credentials', 'netrc-hostname-lookup'),
        ('requests-credentials', 'redirect-auth-root-uri'),
        ('requests-credentials', 'redirect-auth-default-ports'),
        ('requests-credentials', 'shared-ssl-context'),
        ('cancel-cleanly', 'shield-keeps-worker'),
        ('cancel-cleanly', 'fire-and-forget-audit'),
        ('cancel-cleanly', 'swallowed-cancellation'),
        ('cancel-cleanly', 'taskgroup-batch'),
        ('cancel-cleanly', 'shutdown-before-cleanup'),
        ('django-message-header-parser', 'django-message-header-parser'),
        ('what-goroutines-share', 'prometheus-fresh-label-map'),
        ('what-goroutines-share', 'grpc-close-outside-pool-lock'),
        ('what-goroutines-share', 'kubernetes-bounded-event-workers'),
        ('what-goroutines-share', 'grpc-go-6884-alts-queue-alts-handshakes-once-limit-is-reached-rather-than-droppi'),
        ('what-goroutines-share', 'grpc-go-6903-revert-alts-queue-alts-handshakes-once-limit-is-reached-rather-than'),
        ('what-a-cache-shares', 'tenant-profile-cache'),
        ('what-a-cache-shares', 'django-cache-sentinel-header'),
        ('what-a-setting-means', 'sphinx-12514-intersphinx-handle-the-case-where-intersphinx-cache-limit-is-negati'),
        ('what-a-setting-means', 'sphinx-13452-warn-on-all-redirects-if-linkcheck-allowed-redirects-is-an-empty-di'),
        ('what-a-setting-means', 'packaging-607-refactor-generic-api-to-use-ext-suffix'),
        ('what-a-request-sends', 'httpx-866-add-content-length-header-for-empty-bytestream'),
        ('what-a-request-sends', 'requests-6644-trim-excess-leading-path-separators'),
        ('what-a-request-sends', 'requests-7315-preserve-leading-slashes-in-request-path-url'),
        ('forms-a-caller-can-pass', 'attrs-759-recursively-evolve-nested-attrs-classes'),
        ('forms-a-caller-can-pass', 'pydantic-9144-fix-model-construct-with-validation-alias'),
        ('forms-a-caller-can-pass', 'pydantic-13518-use-constant-time-comparison-for-secretstr-and-secretbytes-types'),
        ('forms-a-caller-can-pass', 'pydantic-11957-do-not-implicitly-convert-after-model-validators-to-class-methods'),
        ('uvicorn-server', 'uvicorn-646-reload-when-other-files-than-py-are-changes-small-test-maintenance'),
        ('what-a-reader-accepts', 'aiohttp-14007-ignore-rsv1-on-websocket-control-frames'),
        ('what-a-reader-accepts', 'requests-4976-fix-for-response-with-utf-8-bom'),
        ('uvicorn-server-2', 'uvicorn-2829-emit-http-disconnect-asgi-receive-event-on-server-shutting-down-for'),
        ('grpc-go-connections', 'grpc-go-6923-grpc-canonicalize-string-returned-by-clientconn-target-and-resolver'),
        ('grpc-go-connections', 'grpc-go-8278-grpc-fix-cardinality-violations-in-non-server-streaming-rpcs'),
        ('kombu-messages', 'kombu-2134-feature-urllib3-instead-of-curl'),
        ('prometheus-metrics', 'prometheus-12647-scraping-limit-detail-on-dropped-targets-to-save-memory'),
        ('kombu-messages-2', 'kombu-2873-fix-connection-create-default-channel-only-once-under-concurrent-firs')
),
journeys AS (
    SELECT journey_key, COUNT(*) AS cases FROM members GROUP BY journey_key
),
started AS (
    SELECT r.session_id, m.journey_key FROM interaction_records r JOIN members m ON m.case_key = r.subject
    WHERE r.kind = 'journey_case_opened'
    UNION
    SELECT a.session_id, m.journey_key FROM case_attempts a JOIN members m ON m.case_key = a.case_key
),
completed AS (
    SELECT a.session_id, m.journey_key, COUNT(DISTINCT a.case_key) AS cases
    FROM case_attempts a
    JOIN members m ON m.case_key = a.case_key
    WHERE a.seen_at IS NOT NULL
    GROUP BY a.session_id, m.journey_key
),
finishers AS (
    SELECT c.session_id, c.journey_key
    FROM completed c
    JOIN journeys t ON t.journey_key = c.journey_key AND c.cases = t.cases
)
SELECT
    t.journey_key,
    (SELECT COUNT(DISTINCT s.session_id) FROM started s WHERE s.journey_key = t.journey_key) AS started,
    (SELECT COUNT(*) FROM finishers f WHERE f.journey_key = t.journey_key) AS finished
FROM journeys t
ORDER BY t.journey_key;


-- name: dropoff_by_position
-- Per case position: people who completed the case, so the drop between rows shows where a journey loses people.
-- Keep the positions equal to the order in each journey's file.
WITH positions (journey_key, position, case_key) AS (
    VALUES
        ('requests-credentials', 1, 'netrc-hostname-lookup'),
        ('requests-credentials', 2, 'redirect-auth-root-uri'),
        ('requests-credentials', 3, 'redirect-auth-default-ports'),
        ('requests-credentials', 4, 'shared-ssl-context'),
        ('cancel-cleanly', 1, 'shield-keeps-worker'),
        ('cancel-cleanly', 2, 'fire-and-forget-audit'),
        ('cancel-cleanly', 3, 'swallowed-cancellation'),
        ('cancel-cleanly', 4, 'taskgroup-batch'),
        ('cancel-cleanly', 5, 'shutdown-before-cleanup'),
        ('django-message-header-parser', 1, 'django-message-header-parser'),
        ('what-goroutines-share', 1, 'prometheus-fresh-label-map'),
        ('what-goroutines-share', 2, 'grpc-close-outside-pool-lock'),
        ('what-goroutines-share', 3, 'kubernetes-bounded-event-workers'),
        ('what-goroutines-share', 4, 'grpc-go-6884-alts-queue-alts-handshakes-once-limit-is-reached-rather-than-droppi'),
        ('what-goroutines-share', 5, 'grpc-go-6903-revert-alts-queue-alts-handshakes-once-limit-is-reached-rather-than'),
        ('what-a-cache-shares', 1, 'tenant-profile-cache'),
        ('what-a-cache-shares', 2, 'django-cache-sentinel-header'),
        ('what-a-setting-means', 1, 'sphinx-12514-intersphinx-handle-the-case-where-intersphinx-cache-limit-is-negati'),
        ('what-a-setting-means', 2, 'sphinx-13452-warn-on-all-redirects-if-linkcheck-allowed-redirects-is-an-empty-di'),
        ('what-a-setting-means', 3, 'packaging-607-refactor-generic-api-to-use-ext-suffix'),
        ('what-a-request-sends', 1, 'httpx-866-add-content-length-header-for-empty-bytestream'),
        ('what-a-request-sends', 2, 'requests-6644-trim-excess-leading-path-separators'),
        ('what-a-request-sends', 3, 'requests-7315-preserve-leading-slashes-in-request-path-url'),
        ('forms-a-caller-can-pass', 1, 'attrs-759-recursively-evolve-nested-attrs-classes'),
        ('forms-a-caller-can-pass', 2, 'pydantic-9144-fix-model-construct-with-validation-alias'),
        ('forms-a-caller-can-pass', 3, 'pydantic-13518-use-constant-time-comparison-for-secretstr-and-secretbytes-types'),
        ('forms-a-caller-can-pass', 4, 'pydantic-11957-do-not-implicitly-convert-after-model-validators-to-class-methods'),
        ('uvicorn-server', 1, 'uvicorn-646-reload-when-other-files-than-py-are-changes-small-test-maintenance'),
        ('what-a-reader-accepts', 1, 'aiohttp-14007-ignore-rsv1-on-websocket-control-frames'),
        ('what-a-reader-accepts', 2, 'requests-4976-fix-for-response-with-utf-8-bom'),
        ('uvicorn-server-2', 1, 'uvicorn-2829-emit-http-disconnect-asgi-receive-event-on-server-shutting-down-for'),
        ('grpc-go-connections', 1, 'grpc-go-6923-grpc-canonicalize-string-returned-by-clientconn-target-and-resolver'),
        ('grpc-go-connections', 2, 'grpc-go-8278-grpc-fix-cardinality-violations-in-non-server-streaming-rpcs'),
        ('kombu-messages', 1, 'kombu-2134-feature-urllib3-instead-of-curl'),
        ('prometheus-metrics', 1, 'prometheus-12647-scraping-limit-detail-on-dropped-targets-to-save-memory'),
        ('kombu-messages-2', 1, 'kombu-2873-fix-connection-create-default-channel-only-once-under-concurrent-firs')
)
SELECT
    p.journey_key,
    p.position,
    p.case_key,
    COUNT(DISTINCT a.session_id) AS completed
FROM positions p
LEFT JOIN case_attempts a ON a.case_key = p.case_key AND a.seen_at IS NOT NULL
GROUP BY p.journey_key, p.position, p.case_key
ORDER BY p.journey_key, p.position;
