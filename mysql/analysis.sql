-- =====================================================================
-- analysis.sql
-- Bengaluru Civic Complaints Analytics — SQL Analysis Layer
-- =====================================================================
-- IMPORTANT DATA LIMITATION:
-- The source dataset provides only `created_at` (complaint submission
-- timestamp). There is NO `resolved_at` / status-change timestamp, so a
-- true "time-to-resolution" duration cannot be computed without
-- fabricating data. Instead:
--   * "Backlog Analysis" queries measure how long OPEN/RE-OPENED
--     complaints have been sitting unresolved, relative to the last
--     observed date in the dataset (2022-07-31), used as the analysis
--     reference date.
--   * We do NOT report a resolution-time-in-days metric for Resolved
--     complaints, since no resolution timestamp exists to compute it
--     from. This is called out explicitly rather than invented.
-- =====================================================================

USE bengaluru_civic_complaints;

-- Fixed reference date = last date observed in the dataset, used
-- throughout for "as of" backlog-age calculations.
SET @ref_date = (SELECT MAX(created_at) FROM Complaints);


-- =====================================================================
-- Q1. Total complaint volume and high-level KPIs
-- =====================================================================
SELECT
    COUNT(*)                                              AS total_complaints,
    SUM(CASE WHEN st.status_title = 'Resolved' THEN 1 ELSE 0 END)   AS resolved_count,
    SUM(CASE WHEN st.status_title = 'Open' THEN 1 ELSE 0 END)       AS open_count,
    ROUND(SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 2) AS resolution_rate_pct,
    ROUND(AVG(c.comment_count), 2)                        AS avg_comments_per_complaint
FROM Complaints c
JOIN ComplaintStatuses st ON c.status_id = st.status_id;


-- =====================================================================
-- Q2. Complaint status breakdown (GROUP BY + percentage via window function)
-- =====================================================================
SELECT
    st.status_title,
    COUNT(*) AS complaint_count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS pct_of_total
FROM Complaints c
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY st.status_title
ORDER BY complaint_count DESC;


-- =====================================================================
-- Q3. Monthly complaint trend (time series, GROUP BY on formatted date)
-- =====================================================================
SELECT
    DATE_FORMAT(created_at, '%Y-%m') AS complaint_month,
    COUNT(*) AS complaint_count
FROM Complaints
GROUP BY complaint_month
ORDER BY complaint_month;


-- =====================================================================
-- Q4. Monthly trend with running total (window function: cumulative SUM)
-- =====================================================================
SELECT
    complaint_month,
    complaint_count,
    SUM(complaint_count) OVER (ORDER BY complaint_month
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS running_total
FROM (
    SELECT DATE_FORMAT(created_at, '%Y-%m') AS complaint_month, COUNT(*) AS complaint_count
    FROM Complaints
    GROUP BY complaint_month
) monthly
ORDER BY complaint_month;


-- =====================================================================
-- Q5. 3-month moving average of complaint volume (window function: AVG frame)
-- =====================================================================
SELECT
    complaint_month,
    complaint_count,
    ROUND(AVG(complaint_count) OVER (
        ORDER BY complaint_month
        ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
    ), 1) AS moving_avg_3mo
FROM (
    SELECT DATE_FORMAT(created_at, '%Y-%m') AS complaint_month, COUNT(*) AS complaint_count
    FROM Complaints
    GROUP BY complaint_month
) monthly
ORDER BY complaint_month;


-- =====================================================================
-- Q6. Year-over-year comparison by month (CTE + self-referencing join via LAG)
-- =====================================================================
WITH monthly_counts AS (
    SELECT YEAR(created_at) AS yr, MONTH(created_at) AS mo, COUNT(*) AS complaint_count
    FROM Complaints
    GROUP BY yr, mo
)
SELECT
    yr, mo, complaint_count,
    LAG(complaint_count) OVER (PARTITION BY mo ORDER BY yr) AS prev_year_same_month,
    ROUND(
        (complaint_count - LAG(complaint_count) OVER (PARTITION BY mo ORDER BY yr))
        * 100.0 / NULLIF(LAG(complaint_count) OVER (PARTITION BY mo ORDER BY yr), 0), 1
    ) AS yoy_growth_pct
FROM monthly_counts
ORDER BY mo, yr;


-- =====================================================================
-- Q7. Year-over-year total complaint volume
-- =====================================================================
SELECT
    YEAR(created_at) AS complaint_year,
    COUNT(*) AS total_complaints,
    LAG(COUNT(*)) OVER (ORDER BY YEAR(created_at)) AS prev_year_total,
    ROUND((COUNT(*) - LAG(COUNT(*)) OVER (ORDER BY YEAR(created_at))) * 100.0
        / NULLIF(LAG(COUNT(*)) OVER (ORDER BY YEAR(created_at)), 0), 1) AS yoy_growth_pct
FROM Complaints
GROUP BY complaint_year
ORDER BY complaint_year;


-- =====================================================================
-- Q8. Worst-performing wards by complaint volume (JOIN + GROUP BY + HAVING)
-- =====================================================================
SELECT
    w.ward_id, w.ward_title,
    COUNT(*) AS total_complaints,
    SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) AS resolved,
    ROUND(SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS resolution_rate_pct
FROM Complaints c
JOIN Wards w ON c.ward_id = w.ward_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY w.ward_id, w.ward_title
HAVING COUNT(*) >= 20
ORDER BY total_complaints DESC
LIMIT 10;


-- =====================================================================
-- Q9. Best-performing wards by resolution rate (min volume threshold via HAVING)
-- =====================================================================
SELECT
    w.ward_id, w.ward_title,
    COUNT(*) AS total_complaints,
    SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) AS resolved,
    ROUND(SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS resolution_rate_pct
FROM Complaints c
JOIN Wards w ON c.ward_id = w.ward_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY w.ward_id, w.ward_title
HAVING COUNT(*) >= 20
ORDER BY resolution_rate_pct DESC, total_complaints DESC
LIMIT 10;


-- =====================================================================
-- Q10. Ward ranking with dense rank (window function: DENSE_RANK)
-- =====================================================================
SELECT ward_id, ward_title, total_complaints, dense_rank_position
FROM (
    SELECT
        w.ward_id, w.ward_title,
        COUNT(*) AS total_complaints,
        DENSE_RANK() OVER (ORDER BY COUNT(*) DESC) AS dense_rank_position
    FROM Complaints c
    JOIN Wards w ON c.ward_id = w.ward_id
    GROUP BY w.ward_id, w.ward_title
) ranked
WHERE dense_rank_position <= 15
ORDER BY dense_rank_position;


-- =====================================================================
-- Q11. Agency performance summary (JOIN + GROUP BY + CASE)
-- =====================================================================
SELECT
    a.civic_agency_title,
    COUNT(*) AS total_complaints,
    SUM(CASE WHEN st.status_title = 'Resolved' THEN 1 ELSE 0 END) AS resolved,
    SUM(CASE WHEN st.status_title = 'Open' THEN 1 ELSE 0 END) AS open_complaints,
    SUM(CASE WHEN st.status_title = 'Rejected' THEN 1 ELSE 0 END) AS rejected,
    ROUND(SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS resolution_rate_pct,
    ROUND(AVG(c.comment_count), 2) AS avg_comments
FROM Complaints c
JOIN CivicAgencies a ON c.civic_agency_id = a.civic_agency_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY a.civic_agency_title
ORDER BY total_complaints DESC;


-- =====================================================================
-- Q12. Agency performance tiering (CASE-based classification)
-- =====================================================================
SELECT
    civic_agency_title,
    total_complaints,
    resolution_rate_pct,
    CASE
        WHEN resolution_rate_pct >= 50 THEN 'High Performing'
        WHEN resolution_rate_pct >= 25 THEN 'Moderate Performing'
        ELSE 'Needs Improvement'
    END AS performance_tier
FROM (
    SELECT
        a.civic_agency_title,
        COUNT(*) AS total_complaints,
        ROUND(SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS resolution_rate_pct
    FROM Complaints c
    JOIN CivicAgencies a ON c.civic_agency_id = a.civic_agency_id
    JOIN ComplaintStatuses st ON c.status_id = st.status_id
    GROUP BY a.civic_agency_title
    HAVING COUNT(*) >= 10
) agency_stats
ORDER BY resolution_rate_pct DESC;


-- =====================================================================
-- Q13. Category performance (JOIN + GROUP BY)
-- =====================================================================
SELECT
    cat.category_title,
    COUNT(*) AS total_complaints,
    ROUND(SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS resolution_rate_pct,
    ROUND(AVG(c.comment_count), 2) AS avg_comments
FROM Complaints c
JOIN SubCategories sc ON c.sub_category_id = sc.sub_category_id
JOIN Categories cat ON sc.category_id = cat.category_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY cat.category_title
ORDER BY total_complaints DESC
LIMIT 15;


-- =====================================================================
-- Q14. Top sub-categories driving complaint volume (ranking within category, window fn)
-- =====================================================================
SELECT category_title, sub_category_title, complaint_count, rnk
FROM (
    SELECT
        cat.category_title,
        sc.sub_category_title,
        COUNT(*) AS complaint_count,
        RANK() OVER (PARTITION BY cat.category_title ORDER BY COUNT(*) DESC) AS rnk
    FROM Complaints c
    JOIN SubCategories sc ON c.sub_category_id = sc.sub_category_id
    JOIN Categories cat ON sc.category_id = cat.category_id
    GROUP BY cat.category_title, sc.sub_category_title
) t
WHERE rnk = 1
ORDER BY complaint_count DESC
LIMIT 15;


-- =====================================================================
-- Q15. Backlog analysis: currently open/re-opened complaints by age bucket
-- (CASE-based bucketing, relative to dataset reference date)
-- =====================================================================
SELECT
    CASE
        WHEN DATEDIFF(@ref_date, c.created_at) <= 30 THEN '0-30 days'
        WHEN DATEDIFF(@ref_date, c.created_at) <= 90 THEN '31-90 days'
        WHEN DATEDIFF(@ref_date, c.created_at) <= 180 THEN '91-180 days'
        WHEN DATEDIFF(@ref_date, c.created_at) <= 365 THEN '181-365 days'
        ELSE '365+ days'
    END AS backlog_age_bucket,
    COUNT(*) AS complaint_count
FROM Complaints c
JOIN ComplaintStatuses st ON c.status_id = st.status_id
WHERE st.status_title IN ('Open', 'Re-opened')
GROUP BY backlog_age_bucket
ORDER BY MIN(DATEDIFF(@ref_date, c.created_at));


-- =====================================================================
-- Q16. Wards with the largest unresolved backlog (JOIN + GROUP BY + HAVING)
-- =====================================================================
SELECT
    w.ward_title,
    COUNT(*) AS open_backlog_count,
    ROUND(AVG(DATEDIFF(@ref_date, c.created_at)), 0) AS avg_backlog_age_days
FROM Complaints c
JOIN Wards w ON c.ward_id = w.ward_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
WHERE st.status_title IN ('Open', 'Re-opened')
GROUP BY w.ward_title
HAVING COUNT(*) >= 10
ORDER BY open_backlog_count DESC
LIMIT 10;


-- =====================================================================
-- Q17. Comment-count engagement analysis: does more citizen engagement
-- correlate with resolution? (CASE bucketing + GROUP BY)
-- =====================================================================
SELECT
    CASE
        WHEN c.comment_count = 0 THEN '0 comments'
        WHEN c.comment_count BETWEEN 1 AND 2 THEN '1-2 comments'
        WHEN c.comment_count BETWEEN 3 AND 5 THEN '3-5 comments'
        ELSE '6+ comments'
    END AS engagement_bucket,
    COUNT(*) AS complaint_count,
    ROUND(SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS resolution_rate_pct
FROM Complaints c
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY engagement_bucket
ORDER BY MIN(c.comment_count);


-- =====================================================================
-- Q18. Top 15 most-commented (highest engagement) complaints
-- =====================================================================
SELECT
    c.complaint_id, c.title, w.ward_title, cat.category_title,
    st.status_title, c.comment_count, c.created_at
FROM Complaints c
JOIN Wards w ON c.ward_id = w.ward_id
JOIN SubCategories sc ON c.sub_category_id = sc.sub_category_id
JOIN Categories cat ON sc.category_id = cat.category_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
ORDER BY c.comment_count DESC
LIMIT 15;


-- =====================================================================
-- Q19. Complaint hotspots: geographic clustering by rounded lat/long grid cell
-- (spatial binning + GROUP BY + HAVING)
-- =====================================================================
SELECT
    ROUND(latitude, 2) AS lat_bin,
    ROUND(longitude, 2) AS lon_bin,
    COUNT(*) AS complaint_count,
    GROUP_CONCAT(DISTINCT ward_title ORDER BY ward_title SEPARATOR ', ') AS wards_in_cell
FROM Complaints c
JOIN Wards w ON c.ward_id = w.ward_id
GROUP BY lat_bin, lon_bin
HAVING COUNT(*) >= 15
ORDER BY complaint_count DESC
LIMIT 15;


-- =====================================================================
-- Q20. Hotspot categories per ward: dominant complaint type per ward
-- (CTE + window function ROW_NUMBER for "top 1 per group")
-- =====================================================================
WITH ward_category_counts AS (
    SELECT
        w.ward_title,
        cat.category_title,
        COUNT(*) AS complaint_count,
        ROW_NUMBER() OVER (PARTITION BY w.ward_title ORDER BY COUNT(*) DESC) AS rn
    FROM Complaints c
    JOIN Wards w ON c.ward_id = w.ward_id
    JOIN SubCategories sc ON c.sub_category_id = sc.sub_category_id
    JOIN Categories cat ON sc.category_id = cat.category_id
    GROUP BY w.ward_title, cat.category_title
)
SELECT ward_title, category_title AS dominant_category, complaint_count
FROM ward_category_counts
WHERE rn = 1
ORDER BY complaint_count DESC
LIMIT 15;


-- =====================================================================
-- Q21. Day-of-week complaint submission pattern (GROUP BY on derived field)
-- =====================================================================
SELECT
    DAYNAME(created_at) AS day_of_week,
    COUNT(*) AS complaint_count
FROM Complaints
GROUP BY day_of_week, DAYOFWEEK(created_at)
ORDER BY DAYOFWEEK(created_at);


-- =====================================================================
-- Q22. Possible duplicate submissions impact (data-quality-aware analysis)
-- =====================================================================
SELECT
    is_possible_duplicate,
    COUNT(*) AS complaint_count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS pct_of_total
FROM Complaints
GROUP BY is_possible_duplicate;


-- =====================================================================
-- Q23. Agency workload share vs resolution share (CTE, two-metric comparison)
-- =====================================================================
WITH agency_stats AS (
    SELECT
        a.civic_agency_title,
        COUNT(*) AS total_complaints,
        SUM(CASE WHEN st.status_title='Resolved' THEN 1 ELSE 0 END) AS resolved_complaints
    FROM Complaints c
    JOIN CivicAgencies a ON c.civic_agency_id = a.civic_agency_id
    JOIN ComplaintStatuses st ON c.status_id = st.status_id
    GROUP BY a.civic_agency_title
)
SELECT
    civic_agency_title,
    total_complaints,
    ROUND(total_complaints * 100.0 / SUM(total_complaints) OVER (), 2) AS pct_of_total_workload,
    resolved_complaints,
    ROUND(resolved_complaints * 100.0 / SUM(resolved_complaints) OVER (), 2) AS pct_of_total_resolutions
FROM agency_stats
ORDER BY total_complaints DESC;


-- =====================================================================
-- Q24. Rejected-complaint concentration by category (quality-control lens)
-- =====================================================================
SELECT
    cat.category_title,
    COUNT(*) AS total_complaints,
    SUM(CASE WHEN st.status_title='Rejected' THEN 1 ELSE 0 END) AS rejected_count,
    ROUND(SUM(CASE WHEN st.status_title='Rejected' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS rejection_rate_pct
FROM Complaints c
JOIN SubCategories sc ON c.sub_category_id = sc.sub_category_id
JOIN Categories cat ON sc.category_id = cat.category_id
JOIN ComplaintStatuses st ON c.status_id = st.status_id
GROUP BY cat.category_title
HAVING COUNT(*) >= 30
ORDER BY rejection_rate_pct DESC
LIMIT 10;


-- =====================================================================
-- Q25. Percentile ranking of wards by complaint volume (NTILE window function)
-- =====================================================================
SELECT
    ward_title,
    total_complaints,
    NTILE(4) OVER (ORDER BY total_complaints DESC) AS volume_quartile
FROM (
    SELECT w.ward_title, COUNT(*) AS total_complaints
    FROM Complaints c
    JOIN Wards w ON c.ward_id = w.ward_id
    GROUP BY w.ward_title
) t
ORDER BY total_complaints DESC;
