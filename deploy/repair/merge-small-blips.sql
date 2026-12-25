-- Undo many small false close/reopen events ("blips") of one term at once (#187).
--
-- A blip is a check that closed at least :floor sections, followed within 15
-- minutes by the next check of that size, which opened at least :floor. For every
-- section that closed at the first and reopened at the second, the two openings
-- are really one: the first row is kept and takes over the end of the last one.
-- Sections that closed in a blip and stayed closed, or opened without having
-- closed in it, are left alone. polls and poll_hours are not touched: they
-- record what the poller did. Needs the poll log, so run it within 14 days.
--
-- Deploy the fix first, or new blips keep coming. Run on the server from
-- /opt/rusnipez, dry run first (apply=0 rolls back):
--   docker compose -f compose.yaml -f compose.prod.yaml exec -T db \
--     psql -U rusnipez -d rusnipez -v term=02027 -v since='2026-12-16 05:00+00' \
--     -v floor=20 -v apply=0 < deploy/repair/merge-small-blips.sql

\set ON_ERROR_STOP on
\pset footer off

BEGIN;
-- The poller waits a few seconds instead of writing mid-repair.
LOCK TABLE openings IN SHARE ROW EXCLUSIVE MODE;

CREATE TEMP TABLE blips ON COMMIT DROP AS
SELECT c, r
  FROM (SELECT finished_at AS c, closed,
               lead(finished_at) OVER w AS r, lead(opened) OVER w AS reopened
          FROM polls
         WHERE term = :'term' AND status = 'ok' AND finished_at >= :'since'
           AND opened + closed >= :floor
        WINDOW w AS (ORDER BY finished_at)) big
 WHERE closed >= :floor AND reopened >= :floor AND r - c <= interval '15 minutes';

-- Number each section's rows so that a row falsely reopened by a blip shares the
-- group of the row before it. A section can go through hundreds of blips.
CREATE TEMP TABLE grouped ON COMMIT DROP AS
SELECT id, index, opened_at, closed_at, close_detected_after,
       count(*) FILTER (WHERE NOT continues) OVER (PARTITION BY index ORDER BY opened_at) AS grp
  FROM (SELECT o.*, b.c IS NOT NULL AS continues
          FROM (SELECT *, lag(closed_at) OVER (PARTITION BY index ORDER BY opened_at) AS before
                  FROM openings WHERE term = :'term') o
          LEFT JOIN blips b ON b.c = o.before AND b.r = o.opened_at) x;

CREATE TEMP TABLE merged ON COMMIT DROP AS
SELECT (array_agg(id ORDER BY opened_at))[1] AS keep_id,
       (array_agg(id ORDER BY opened_at))[2:] AS drop_ids,
       (array_agg(closed_at ORDER BY opened_at DESC))[1] AS closed_at,
       (array_agg(close_detected_after ORDER BY opened_at DESC))[1] AS close_detected_after
  FROM grouped GROUP BY index, grp HAVING count(*) > 1;

CREATE TEMP TABLE doomed ON COMMIT DROP AS SELECT unnest(drop_ids) AS id FROM merged;

SELECT count(*) AS open_before FROM openings
 WHERE term = :'term' AND closed_at IS NULL \gset

\echo '== What will change'
SELECT (SELECT count(*) FROM blips) AS blips,
       (SELECT count(*) FROM openings WHERE term = :'term' AND opened_at >= :'since') AS openings_now,
       (SELECT count(*) FROM doomed) AS false_openings_to_delete,
       (SELECT count(*) FROM merged) AS rows_to_extend;

SELECT count(*) > 0 AS has_alerts
  FROM alerts WHERE opening_id IN (SELECT id FROM doomed) \gset
\if :has_alerts
  \echo 'STOPPED: an alert points at a false opening. Nothing was changed.'
  ROLLBACK;
  \quit
\endif

-- Delete first: the unique index allows one open row per section.
DELETE FROM openings WHERE id IN (SELECT id FROM doomed);
UPDATE openings o
   SET closed_at = m.closed_at, close_detected_after = m.close_detected_after
  FROM merged m
 WHERE o.id = m.keep_id;

SELECT count(*) AS open_after FROM openings
 WHERE term = :'term' AND closed_at IS NULL \gset
SELECT :open_before = :open_after AS same_open_set \gset
\echo 'Open sections before:' :open_before ' after:' :open_after
\if :same_open_set
\else
  \echo 'STOPPED: the open set would change. Nothing was changed.'
  ROLLBACK;
  \quit
\endif

\echo '== Openings per day afterwards (Eastern)'
SELECT date(opened_at AT TIME ZONE 'America/New_York') AS day, count(*) AS openings
  FROM openings
 WHERE term = :'term' AND opened_at >= :'since' AND open_detected_after IS NOT NULL
 GROUP BY 1 ORDER BY 1;

\if :apply
  COMMIT;
  \echo 'COMMITTED.'
\else
  ROLLBACK;
  \echo 'DRY RUN: rolled back. Re-run with -v apply=1 to commit.'
\endif
