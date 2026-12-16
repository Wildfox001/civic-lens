-- =====================================================================
-- load_data.sql
-- Loads the cleaned CSV extracts (produced by python/03_build_dimension_
-- tables.py) into the schema created by schema.sql.
--
-- Usage (run from the mysql/ directory so the relative paths resolve,
-- or edit the paths to absolute paths on your machine):
--
--   mysql --local-infile=1 -u root -p < schema.sql
--   mysql --local-infile=1 -u root -p < load_data.sql
--
-- Requires local_infile to be enabled on both client and server:
--   SET GLOBAL local_infile = 1;
-- =====================================================================

USE bengaluru_civic_complaints;

SET FOREIGN_KEY_CHECKS = 0;
SET SQL_MODE = 'NO_AUTO_VALUE_ON_ZERO';

-- ---------------------------------------------------------------------
-- Wards
-- ---------------------------------------------------------------------
LOAD DATA LOCAL INFILE '../data/cleaned/dim_wards.csv'
INTO TABLE Wards
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 ROWS
(ward_id, ward_title);

-- ---------------------------------------------------------------------
-- Categories
-- ---------------------------------------------------------------------
LOAD DATA LOCAL INFILE '../data/cleaned/dim_categories.csv'
INTO TABLE Categories
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 ROWS
(category_id, category_title);

-- ---------------------------------------------------------------------
-- SubCategories
-- ---------------------------------------------------------------------
LOAD DATA LOCAL INFILE '../data/cleaned/dim_sub_categories.csv'
INTO TABLE SubCategories
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 ROWS
(sub_category_id, sub_category_title, category_id);

-- ---------------------------------------------------------------------
-- CivicAgencies
-- ---------------------------------------------------------------------
LOAD DATA LOCAL INFILE '../data/cleaned/dim_civic_agencies.csv'
INTO TABLE CivicAgencies
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 ROWS
(civic_agency_id, civic_agency_title, civic_agency_full_name);

-- ---------------------------------------------------------------------
-- ComplaintStatuses
-- ---------------------------------------------------------------------
LOAD DATA LOCAL INFILE '../data/cleaned/dim_complaint_statuses.csv'
INTO TABLE ComplaintStatuses
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 ROWS
(status_id, status_title);

-- ---------------------------------------------------------------------
-- Complaints (fact table — load last, after all dimensions exist)
-- ---------------------------------------------------------------------
LOAD DATA LOCAL INFILE '../data/cleaned/fact_complaints.csv'
INTO TABLE Complaints
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 ROWS
(complaint_id, created_at, ward_id, sub_category_id, civic_agency_id,
 status_id, title, description, location, @address, latitude, longitude,
 comment_count, @is_dup)
SET address = NULLIF(@address, ''),
    -- pandas writes Python bools as the literal strings 'True'/'False',
    -- which MySQL's implicit CAST(... AS UNSIGNED) silently reads as 0
    -- for both values. Convert explicitly instead of relying on cast.
    is_possible_duplicate = (@is_dup = 'True');

SET FOREIGN_KEY_CHECKS = 1;

-- ---------------------------------------------------------------------
-- Post-load verification
-- ---------------------------------------------------------------------
SELECT 'Wards' AS table_name, COUNT(*) AS row_count FROM Wards
UNION ALL SELECT 'Categories', COUNT(*) FROM Categories
UNION ALL SELECT 'SubCategories', COUNT(*) FROM SubCategories
UNION ALL SELECT 'CivicAgencies', COUNT(*) FROM CivicAgencies
UNION ALL SELECT 'ComplaintStatuses', COUNT(*) FROM ComplaintStatuses
UNION ALL SELECT 'Complaints', COUNT(*) FROM Complaints;

-- Referential integrity spot-check: orphan rows should always return 0
SELECT COUNT(*) AS orphan_ward_refs
FROM Complaints c LEFT JOIN Wards w ON c.ward_id = w.ward_id
WHERE w.ward_id IS NULL;

SELECT COUNT(*) AS orphan_subcategory_refs
FROM Complaints c LEFT JOIN SubCategories s ON c.sub_category_id = s.sub_category_id
WHERE s.sub_category_id IS NULL;

SELECT COUNT(*) AS orphan_agency_refs
FROM Complaints c LEFT JOIN CivicAgencies a ON c.civic_agency_id = a.civic_agency_id
WHERE a.civic_agency_id IS NULL;

SELECT COUNT(*) AS orphan_status_refs
FROM Complaints c LEFT JOIN ComplaintStatuses st ON c.status_id = st.status_id
WHERE st.status_id IS NULL;
