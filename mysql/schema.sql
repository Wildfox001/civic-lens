-- =====================================================================
-- schema.sql
-- Bengaluru Civic Complaints Analytics — Database Schema (MySQL 8)
-- =====================================================================
-- Design notes:
--   * Normalized to (approximately) Third Normal Form.
--   * Categories -> SubCategories is a proper 1:N parent/child relation
--     (a sub-category functionally depends on exactly one category, so
--     category is NOT duplicated on the Complaints fact table — it is
--     reached transitively via SubCategories.category_id).
--   * CivicAgencies includes a synthetic id 0 = 'Unassigned' to preserve
--     referential integrity for complaints not yet routed to an agency
--     (this is a real operational state, not a data error).
--   * ComplaintStatuses is a small lookup table rather than a free-text
--     column, to keep status values consistent and indexable.
--   * Complaints is the fact/transaction table referencing all four
--     dimension tables (Wards, SubCategories -> Categories,
--     CivicAgencies, ComplaintStatuses).
-- =====================================================================

DROP DATABASE IF EXISTS bengaluru_civic_complaints;
CREATE DATABASE bengaluru_civic_complaints
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE bengaluru_civic_complaints;

-- ---------------------------------------------------------------------
-- Wards
-- ---------------------------------------------------------------------
CREATE TABLE Wards (
    ward_id     INT UNSIGNED NOT NULL,
    ward_title  VARCHAR(150) NOT NULL,
    PRIMARY KEY (ward_id),
    UNIQUE KEY uq_wards_title (ward_title)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Categories
-- ---------------------------------------------------------------------
CREATE TABLE Categories (
    category_id     INT NOT NULL,
    category_title  VARCHAR(150) NOT NULL,
    PRIMARY KEY (category_id),
    UNIQUE KEY uq_categories_title (category_title)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- SubCategories  (child of Categories — 3NF: category reached via FK,
-- never duplicated on the fact table)
-- ---------------------------------------------------------------------
CREATE TABLE SubCategories (
    sub_category_id     INT NOT NULL,
    sub_category_title  VARCHAR(200) NOT NULL,
    category_id         INT NOT NULL,
    PRIMARY KEY (sub_category_id),
    KEY idx_subcategories_category (category_id),
    -- NOTE: sub_category_title is intentionally NOT unique. Generic names
    -- such as 'Others' are legitimately reused as a catch-all sub-category
    -- under many different parent categories in the source taxonomy.
    CONSTRAINT fk_subcategories_category
        FOREIGN KEY (category_id) REFERENCES Categories (category_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- CivicAgencies
-- ---------------------------------------------------------------------
CREATE TABLE CivicAgencies (
    civic_agency_id         INT UNSIGNED NOT NULL,
    civic_agency_title      VARCHAR(100) NOT NULL,
    civic_agency_full_name  VARCHAR(200) NOT NULL,
    PRIMARY KEY (civic_agency_id),
    UNIQUE KEY uq_agencies_title (civic_agency_title)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- ComplaintStatuses  (lookup table — keeps status values consistent)
-- ---------------------------------------------------------------------
CREATE TABLE ComplaintStatuses (
    status_id     TINYINT UNSIGNED NOT NULL,
    status_title  VARCHAR(30) NOT NULL,
    PRIMARY KEY (status_id),
    UNIQUE KEY uq_statuses_title (status_title)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Complaints  (fact / transaction table)
-- ---------------------------------------------------------------------
CREATE TABLE Complaints (
    complaint_id          INT UNSIGNED NOT NULL,
    created_at            DATETIME NOT NULL,
    ward_id               INT UNSIGNED NOT NULL,
    sub_category_id       INT NOT NULL,
    civic_agency_id       INT UNSIGNED NOT NULL,
    status_id             TINYINT UNSIGNED NOT NULL,
    title                 VARCHAR(255) NOT NULL,
    description            TEXT NOT NULL,
    location               VARCHAR(400) NULL,
    address                VARCHAR(400) NULL,
    latitude               DECIMAL(9,7) NOT NULL,
    longitude              DECIMAL(9,7) NOT NULL,
    comment_count          INT UNSIGNED NOT NULL DEFAULT 0,
    is_possible_duplicate  BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (complaint_id),
    CONSTRAINT fk_complaints_ward
        FOREIGN KEY (ward_id) REFERENCES Wards (ward_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_complaints_subcategory
        FOREIGN KEY (sub_category_id) REFERENCES SubCategories (sub_category_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_complaints_agency
        FOREIGN KEY (civic_agency_id) REFERENCES CivicAgencies (civic_agency_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_complaints_status
        FOREIGN KEY (status_id) REFERENCES ComplaintStatuses (status_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT chk_complaints_lat CHECK (latitude BETWEEN 12.7 AND 13.3),
    CONSTRAINT chk_complaints_lon CHECK (longitude BETWEEN 77.35 AND 77.85),
    CONSTRAINT chk_complaints_comment_count CHECK (comment_count >= 0)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Indexes to support the analytical query workload (joins, filters,
-- date-range scans, ranking by ward/category/agency).
-- ---------------------------------------------------------------------
CREATE INDEX idx_complaints_ward           ON Complaints (ward_id);
CREATE INDEX idx_complaints_subcategory    ON Complaints (sub_category_id);
CREATE INDEX idx_complaints_agency         ON Complaints (civic_agency_id);
CREATE INDEX idx_complaints_status         ON Complaints (status_id);
CREATE INDEX idx_complaints_created_at     ON Complaints (created_at);
CREATE INDEX idx_complaints_ward_status    ON Complaints (ward_id, status_id);
CREATE INDEX idx_complaints_status_created ON Complaints (status_id, created_at);
CREATE INDEX idx_complaints_agency_status  ON Complaints (civic_agency_id, status_id);
