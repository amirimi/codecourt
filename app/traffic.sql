-- Umami's visits, for the dashboards. `python -m app.grafana_setup` rebuilds these views on every deploy with the
-- `dashboards` profile, after Umami has made its own tables.
--
-- `visitor` and `visit` are hashes of Umami's session and visit ids. Umami renews both every month, so a person who
-- comes back in another month counts again. Umami and CodeCourt share no identifier, so no visit here can be tied to
-- a learner. Activity before 6 November 2026 is left out, and so is every pair in `excluded_devices`.
--
-- Sessions with an automated browser's screen are left out too. 800x600 is the usual size of a browser without a
-- display, and no iPhone or iPad is 1,100 pixels wide. A session with no recorded screen stays.

CREATE VIEW reporting.traffic AS
SELECT
    md5(e.session_id::text) AS visitor,
    md5(e.visit_id::text) AS visit,
    e.created_at AS at,
    CASE e.event_type WHEN 1 THEN 'page' ELSE 'event' END AS kind,
    e.url_path AS path,
    e.event_name AS event,
    CASE
        WHEN COALESCE(e.referrer_domain, '') = '' THEN 'Direct'
        WHEN e.referrer_domain = 'accounts.google.com' THEN 'Back from Google sign-in'
        ELSE e.referrer_domain
    END AS referrer,
    e.utm_source,
    e.utm_medium,
    e.utm_campaign,
    COALESCE(s.country, 'Unknown') AS country,
    COALESCE(s.device, 'Unknown') AS device,
    COALESCE(s.browser, 'Unknown') AS browser
FROM reporting.umami_website_event e
JOIN reporting.umami_session s ON s.session_id = e.session_id
WHERE e.created_at >= '2026-11-06T00:00:00Z'
    AND e.event_type IN (1, 2)
    AND NOT EXISTS (SELECT FROM reporting.excluded_devices x WHERE x.os = s.os AND x.screen = s.screen)
    AND (s.screen = '800x600' OR (s.os = 'iOS' AND s.screen ~ '^(1[1-9][0-9]{2}|[2-9][0-9]{3}|[0-9]{5,})x')) IS NOT TRUE;

-- One row per visit. A visitor is engaged after seeing more than one page or sending a product event, in any visit.
CREATE VIEW reporting.visits AS
SELECT
    visitor,
    visit,
    MIN(at) AS started_at,
    COUNT(*) FILTER (WHERE kind = 'page') AS pages,
    EXTRACT(EPOCH FROM MAX(at) - MIN(at)) AS seconds,
    SUM(COUNT(*)) OVER (PARTITION BY visitor) > 1 AS engaged,
    (ARRAY_AGG(path ORDER BY at))[1] AS first_page,
    (ARRAY_AGG(referrer ORDER BY at))[1] AS referrer,
    (ARRAY_AGG(utm_source ORDER BY at))[1] AS utm_source,
    (ARRAY_AGG(utm_medium ORDER BY at))[1] AS utm_medium,
    (ARRAY_AGG(utm_campaign ORDER BY at))[1] AS utm_campaign,
    MIN(country) AS country,
    MIN(device) AS device,
    MIN(browser) AS browser
FROM reporting.traffic
GROUP BY visitor, visit;
