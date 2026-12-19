-- Run against the application's database after schema.sql/seed.sql and migrations.
-- Example from psql: \i sql/analyze_queries.sql
-- Plans depend on data volume; small seed datasets may correctly use sequential scans.

ANALYZE exams;
ANALYZE registrations;
ANALYZE certifications;
ANALYZE exam_venues;
ANALYZE exam_results;

-- Same predicates and sort as the certificate/date filtered exam search.
-- Expected index candidate: idx_exams_cert_date.
EXPLAIN (ANALYZE, BUFFERS, VERBOSE)
SELECT e.exam_id, c.title, e.exam_date, e.start_time, e.end_time,
       e.current_seats, e.max_capacity, e.status, v.name AS venue_name
FROM exams e
JOIN certifications c ON e.cert_id = c.cert_id
JOIN exam_venues v ON e.venue_id = v.venue_id
WHERE e.status = 'OPEN'
  AND e.cert_id = 2
  AND e.exam_date >= DATE '2026-12-01'
ORDER BY e.exam_date, e.start_time;

-- Same joins, user filter, and sort as the My page registration history.
-- Expected index candidate: idx_registrations_user_time (backward scan supports DESC order).
EXPLAIN (ANALYZE, BUFFERS, VERBOSE)
SELECT r.reg_id, r.status, r.start_time::date AS exam_date, r.start_time, r.end_time,
       c.title, v.name AS venue_name, er.score, er.pass_status
FROM registrations r
JOIN exams e ON e.exam_id = r.exam_id
JOIN certifications c ON c.cert_id = e.cert_id
JOIN exam_venues v ON v.venue_id = e.venue_id
LEFT JOIN exam_results er ON er.reg_id = r.reg_id
WHERE r.user_id = 1
ORDER BY r.start_time DESC;

-- Same aggregation used for attempts, pass rate, and average score on My page.
-- Expected index candidate: idx_registrations_user.
EXPLAIN (ANALYZE, BUFFERS, VERBOSE)
SELECT COUNT(*) AS total_apps,
       COALESCE(SUM(CASE WHEN er.pass_status = 'PASS' THEN 1 ELSE 0 END), 0) AS pass_count,
       COALESCE(ROUND(AVG(er.score), 2), 0) AS avg_score
FROM registrations r
JOIN exam_results er ON r.reg_id = er.reg_id
WHERE r.user_id = 1;
