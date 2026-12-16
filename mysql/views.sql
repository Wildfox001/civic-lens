-- =====================================================================
-- views.sql
-- Reusable views for reporting, Power BI consumption, and simplified
-- ad-hoc querying. Run after schema.sql and load_data.sql.
-- =====================================================================

USE bengaluru_civic_complaints;

-- ---------------------------------------------------------------------
-- vw_complaints_full
-- Fully denormalized "reporting" view joining every dimension. This is
-- the primary source Power BI connects to for the dashboard, since a
-- BI tool benefits from a single flat query rather than 6 raw tables.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_complaints_full AS
SELECT
    c.complaint_id,
    c.created_at,
    YEAR(c.created_at)                         AS complaint_year,
    MONTH(c.created_at)                        AS complaint_month,
    DATE_FORMAT(c.created_at, '%Y-%m')         AS complaint_year_month,
    DAYNAME(c.created_at)                      AS complaint_weekday,
    w.ward_id,
    w.ward_title,
    cat.category_id,
    cat.category_title,
    sc.sub_category_id,
    sc.sub_category_title,
    a.civic_agency_id,
    a.civic_agency_title,
    a.civic_agency_full_name,
    st.status_id,
    st.status_title,
    c.title,
    c.description,
    c.location,
    c.address,
    c.latitude,
    c.longitude,
    c.comment_count,
    c.is_possible_duplicate,
    CASE WHEN st.status_title = 'Resolved' THEN 1 ELSE 0 END AS is_resolved_flag,
    CASE WHEN st.status_title IN ('Open', 'Re-opened') THEN 1 ELSE 0 END AS is_backlog_flag
FROM Complaints c
JOIN Wards w             ON c.ward_id = w.ward_id
JOIN SubCategories sc     ON c.sub_category_id = sc.sub_category_id
JOIN Categories cat       ON sc.category_id = cat.category_id
JOIN CivicAgencies a      ON c.civic_agency_id = a.civic_agency_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id;


-- ---------------------------------------------------------------------
-- vw_ward_performance
-- One row per ward with volume, resolution rate, and backlog metrics.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_ward_performance AS
SELECT
    w.ward_id,
    w.ward_title,
    COUNT(*) AS total_complaints,
    SUM(CASE WHEN st.status_title = 'Resolved' THEN 1 ELSE 0 END) AS resolved_complaints,
    SUM(CASE WHEN st.status_title IN ('Open','Re-opened') THEN 1 ELSE 0 END) AS open_backlog,
    ROUND(SUM(CASE WHEN st.status_title = 'Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS resolution_rate_pct,
    ROUND(AVG(c.comment_count), 2) AS avg_comment_count
FROM Complaints c
JOIN Wards w ON c.ward_id = w.ward_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY w.ward_id, w.ward_title;


-- ---------------------------------------------------------------------
-- vw_agency_performance
-- One row per civic agency with workload and resolution metrics.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_agency_performance AS
SELECT
    a.civic_agency_id,
    a.civic_agency_title,
    a.civic_agency_full_name,
    COUNT(*) AS total_complaints,
    SUM(CASE WHEN st.status_title = 'Resolved' THEN 1 ELSE 0 END) AS resolved_complaints,
    SUM(CASE WHEN st.status_title = 'Rejected' THEN 1 ELSE 0 END) AS rejected_complaints,
    SUM(CASE WHEN st.status_title IN ('Open','Re-opened') THEN 1 ELSE 0 END) AS open_backlog,
    ROUND(SUM(CASE WHEN st.status_title = 'Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS resolution_rate_pct
FROM Complaints c
JOIN CivicAgencies a ON c.civic_agency_id = a.civic_agency_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY a.civic_agency_id, a.civic_agency_title, a.civic_agency_full_name;


-- ---------------------------------------------------------------------
-- vw_category_performance
-- One row per category with volume and resolution metrics.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_category_performance AS
SELECT
    cat.category_id,
    cat.category_title,
    COUNT(*) AS total_complaints,
    ROUND(SUM(CASE WHEN st.status_title = 'Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS resolution_rate_pct,
    ROUND(AVG(c.comment_count), 2) AS avg_comment_count
FROM Complaints c
JOIN SubCategories sc ON c.sub_category_id = sc.sub_category_id
JOIN Categories cat ON sc.category_id = cat.category_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY cat.category_id, cat.category_title;


-- ---------------------------------------------------------------------
-- vw_monthly_trend
-- Monthly volume, running total, and 3-month moving average — the
-- direct source for the dashboard's time-series line chart.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_monthly_trend AS
SELECT
    complaint_year_month,
    complaint_count,
    SUM(complaint_count) OVER (ORDER BY complaint_year_month
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_total,
    ROUND(AVG(complaint_count) OVER (ORDER BY complaint_year_month
        ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 1) AS moving_avg_3mo
FROM (
    SELECT DATE_FORMAT(created_at, '%Y-%m') AS complaint_year_month, COUNT(*) AS complaint_count
    FROM Complaints
    GROUP BY complaint_year_month
) monthly;


-- ---------------------------------------------------------------------
-- vw_backlog_by_ward
-- Currently open/re-opened complaints only, with age-in-days relative
-- to the last observed date in the dataset.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW vw_backlog_by_ward AS
SELECT
    w.ward_id,
    w.ward_title,
    COUNT(*) AS open_backlog_count,
    ROUND(AVG(DATEDIFF(
        (SELECT MAX(created_at) FROM Complaints), c.created_at
    )), 0) AS avg_backlog_age_days
FROM Complaints c
JOIN Wards w ON c.ward_id = w.ward_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
WHERE st.status_title IN ('Open', 'Re-opened')
GROUP BY w.ward_id, w.ward_title;


-- Verification: row counts for each view
SELECT 'vw_complaints_full' AS view_name, COUNT(*) AS row_count FROM vw_complaints_full
UNION ALL SELECT 'vw_ward_performance', COUNT(*) FROM vw_ward_performance
UNION ALL SELECT 'vw_agency_performance', COUNT(*) FROM vw_agency_performance
UNION ALL SELECT 'vw_category_performance', COUNT(*) FROM vw_category_performance
UNION ALL SELECT 'vw_monthly_trend', COUNT(*) FROM vw_monthly_trend
UNION ALL SELECT 'vw_backlog_by_ward', COUNT(*) FROM vw_backlog_by_ward;
