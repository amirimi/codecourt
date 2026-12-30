-- What the dashboards in deploy/grafana/dashboards may read. Every deploy rebuilds these views after the migrations,
-- so a change here needs no migration.
--
-- Views hold one row per thing that happened and the panels count them. No view returns an email, a name, a photo, a
-- login or a note, and `learner` is a hash of the owner's id. Activity before 6 November 2026 is left out, because
-- it was almost all the owner's own, and so is every account in `excluded_accounts`.

-- Who counts. Only the other views read this one, because it holds the owner's id, so the dashboards get no grant on it.
CREATE VIEW reporting.scope AS
SELECT
    s.id AS owner_id,
    md5(s.id) AS learner,
    CASE WHEN s.account_id IS NULL THEN 'guest' ELSE 'account' END AS kind
FROM public.sessions s
WHERE s.account_id IS NULL OR s.account_id NOT IN (SELECT account_id FROM reporting.excluded_accounts);

CREATE VIEW reporting.accounts AS
SELECT md5(s.id) AS learner, a.created_at AS joined_at
FROM public.accounts a
JOIN public.sessions s ON s.account_id = a.id
WHERE a.created_at >= '2026-11-06T00:00:00Z' AND a.id NOT IN (SELECT account_id FROM reporting.excluded_accounts);

CREATE VIEW reporting.sign_in_methods AS
SELECT md5(s.id) AS learner, i.provider, i.created_at AS linked_at
FROM public.account_identities i
JOIN public.sessions s ON s.account_id = i.account_id
WHERE i.created_at >= '2026-11-06T00:00:00Z' AND i.account_id NOT IN (SELECT account_id FROM reporting.excluded_accounts);

CREATE VIEW reporting.calls AS
SELECT
    l.learner,
    a.case_key,
    a.direction_key,
    a.elapsed_ms / 1000.0 AS seconds_to_call,
    a.created_at AS kept_at,
    a.seen_at AS completed_at
FROM public.case_attempts a
JOIN reporting.scope l ON l.owner_id = a.session_id
WHERE a.created_at >= '2026-11-06T00:00:00Z';

CREATE VIEW reporting.context_views AS
SELECT l.learner, a.case_key, opened.view_key, a.created_at AS kept_at
FROM public.case_attempts a
JOIN reporting.scope l ON l.owner_id = a.session_id
CROSS JOIN LATERAL json_array_elements_text(a.opened_views) AS opened (view_key)
WHERE a.created_at >= '2026-11-06T00:00:00Z';

CREATE VIEW reporting.reports AS
SELECT l.learner, a.case_key, r.reason, r.created_at AS reported_at
FROM public.case_reports r
JOIN public.case_attempts a ON a.id = r.attempt_id
JOIN reporting.scope l ON l.owner_id = r.session_id
WHERE r.created_at >= '2026-11-06T00:00:00Z';

-- Interaction records stop at 2,000 a person, so a figure that rests on them is best effort.
CREATE VIEW reporting.steps AS
SELECT
    l.learner,
    l.kind,
    r.subject AS case_key,
    CASE r.kind
        WHEN 'journey_case_opened' THEN 1
        WHEN 'journey_view_opened' THEN 2
        WHEN 'journey_answer_chosen' THEN 3
    END AS stage,
    r.created_at AS at
FROM public.interaction_records r
JOIN reporting.scope l ON l.owner_id = r.session_id
WHERE r.kind IN ('journey_case_opened', 'journey_view_opened', 'journey_answer_chosen')
    AND r.created_at >= '2026-11-06T00:00:00Z'
UNION ALL
SELECT l.learner, l.kind, a.case_key, CASE WHEN a.seen_at IS NULL THEN 4 ELSE 5 END, a.created_at
FROM public.case_attempts a
JOIN reporting.scope l ON l.owner_id = a.session_id
WHERE a.created_at >= '2026-11-06T00:00:00Z';

-- The furthest stage each person reached on each case. A call kept without completing the case means Unwind never
-- rendered, such as a tab closed mid-request.
CREATE VIEW reporting.case_progress AS
SELECT
    learner,
    kind,
    case_key,
    MAX(stage) AS stage,
    (ARRAY['Opened', 'Read context', 'Chose a direction', 'Kept the call', 'Completed'])[MAX(stage)] AS reached,
    MIN(at) AS started_at
FROM reporting.steps
GROUP BY learner, kind, case_key;

-- One row per person and journey, once they have completed every case the journey holds now.
CREATE VIEW reporting.finished_journeys AS
SELECT k.learner, c.journey_key, MAX(k.completed_at) AS finished_at
FROM reporting.calls k
JOIN reporting.catalogue_cases c ON c.case_key = k.case_key
WHERE k.completed_at IS NOT NULL
GROUP BY k.learner, c.journey_key
HAVING COUNT(DISTINCT k.case_key) = (SELECT COUNT(*) FROM reporting.catalogue_cases all_cases WHERE all_cases.journey_key = c.journey_key);

-- What people did about signing in. `method` and `claim` are set only on a completed sign-in, where `claim` says what
-- happened to the work the person did as a guest.
CREATE VIEW reporting.sign_in_steps AS
SELECT l.learner, r.kind AS step, r.detail ->> 'method' AS method, r.detail ->> 'claim' AS claim, r.created_at AS at
FROM public.interaction_records r
JOIN reporting.scope l ON l.owner_id = r.session_id
WHERE r.kind IN ('one_tap_shown', 'one_tap_dismissed', 'sign_in_prompted', 'sign_in_completed')
    AND r.created_at >= '2026-11-06T00:00:00Z';

-- How many public repositories on GitHub carry each topic. Only topics found on a connected GitHub account are counted.
CREATE VIEW reporting.topic_popularity AS
SELECT tag AS topic, repositories, counted_at
FROM public.topic_counts;
