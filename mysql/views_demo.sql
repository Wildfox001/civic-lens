
USE bengaluru_civic_complaints_demo;

CREATE OR REPLACE VIEW vw_complaints_full AS
SELECT
    c.complaint_id,
    c.created_at,
    YEAR(c.created_at) AS complaint_year,
    MONTH(c.created_at) AS complaint_month,
    DATE_FORMAT(c.created_at, '%Y-%m') AS complaint_year_month,
    w.ward_title,
    cat.category_title,
    sc.sub_category_title,
    a.civic_agency_title,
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
    CASE WHEN st.status_title IN ('Submitted', 'In Progress', 'Pending') THEN 1 ELSE 0 END AS is_backlog_flag
FROM Complaints c
JOIN Wards w ON c.ward_id = w.ward_id
JOIN SubCategories sc ON c.sub_category_id = sc.sub_category_id
JOIN Categories cat ON sc.category_id = cat.category_id
JOIN CivicAgencies a ON c.civic_agency_id = a.civic_agency_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id;

CREATE OR REPLACE VIEW vw_ward_performance AS
SELECT
    w.ward_id,
    w.ward_title,
    COUNT(*) AS total_complaints,
    SUM(st.status_title = 'Resolved') AS resolved_complaints,
    SUM(st.status_title IN ('Submitted', 'In Progress', 'Pending')) AS open_backlog,
    ROUND(100.0 * SUM(st.status_title = 'Resolved') / COUNT(*), 2) AS resolution_rate_pct,
    ROUND(AVG(c.comment_count), 2) AS avg_comment_count
FROM Complaints c
JOIN Wards w ON c.ward_id = w.ward_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY w.ward_id, w.ward_title;

CREATE OR REPLACE VIEW vw_agency_performance AS
SELECT
    a.civic_agency_id,
    a.civic_agency_title,
    a.civic_agency_full_name,
    COUNT(*) AS total_complaints,
    SUM(st.status_title = 'Resolved') AS resolved_complaints,
    SUM(st.status_title = 'Rejected') AS rejected_complaints,
    SUM(st.status_title IN ('Submitted', 'In Progress', 'Pending')) AS open_backlog,
    ROUND(100.0 * SUM(st.status_title = 'Resolved') / COUNT(*), 2) AS resolution_rate_pct
FROM Complaints c
JOIN CivicAgencies a ON c.civic_agency_id = a.civic_agency_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY a.civic_agency_id, a.civic_agency_title, a.civic_agency_full_name;

CREATE OR REPLACE VIEW vw_category_performance AS
SELECT
    cat.category_id,
    cat.category_title,
    COUNT(*) AS total_complaints,
    ROUND(100.0 * SUM(st.status_title = 'Resolved') / COUNT(*), 2) AS resolution_rate_pct,
    ROUND(AVG(c.comment_count), 2) AS avg_comment_count
FROM Complaints c
JOIN SubCategories sc ON c.sub_category_id = sc.sub_category_id
JOIN Categories cat ON sc.category_id = cat.category_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY cat.category_id, cat.category_title;

CREATE OR REPLACE VIEW vw_monthly_trend AS
SELECT
    complaint_year_month,
    complaint_count,
    SUM(complaint_count) OVER (ORDER BY complaint_year_month) AS running_total,
    ROUND(AVG(complaint_count) OVER (
        ORDER BY complaint_year_month
        ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
    ), 1) AS moving_avg_3mo
FROM (
    SELECT
        DATE_FORMAT(created_at, '%Y-%m') AS complaint_year_month,
        COUNT(*) AS complaint_count
    FROM Complaints
    GROUP BY DATE_FORMAT(created_at, '%Y-%m')
) monthly;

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
WHERE st.status_title IN ('Submitted', 'In Progress', 'Pending')
GROUP BY w.ward_id, w.ward_title;
