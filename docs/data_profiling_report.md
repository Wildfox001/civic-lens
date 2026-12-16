# Data Profiling Report — Bengaluru Civic Complaints (Raw)

Source file: `bengaluru_civic_complaints_raw.csv`

- Rows: **16,071**
- Columns: **17**

## 1. Column Data Types (as loaded)

| Column | Dtype |
|---|---|
| created_at | object |
| ward_id | int64 |
| title | object |
| description | object |
| sub_category_id | int64 |
| civic_agency_id | float64 |
| location | object |
| address | object |
| latitude | float64 |
| longitude | float64 |
| ward_title | object |
| category_id | float64 |
| category_title | object |
| sub_category_title | object |
| civic_agency_title | object |
| complaint_status_title | object |
| comment_count | int64 |

## 2. Missing Values

| Column | Missing Count | Missing % |
|---|---|---|
| address | 7,193 | 44.76% |
| civic_agency_title | 655 | 4.08% |
| civic_agency_id | 619 | 3.85% |
| ward_title | 32 | 0.20% |
| category_title | 32 | 0.20% |
| category_id | 32 | 0.20% |
| sub_category_title | 18 | 0.11% |
| created_at | 0 | 0.00% |
| complaint_status_title | 0 | 0.00% |
| latitude | 0 | 0.00% |
| longitude | 0 | 0.00% |
| ward_id | 0 | 0.00% |
| location | 0 | 0.00% |
| sub_category_id | 0 | 0.00% |
| description | 0 | 0.00% |
| title | 0 | 0.00% |
| comment_count | 0 | 0.00% |

## 3. Duplicate Records

- Fully identical rows: **33**
- Rows sharing identical (title, description, created_at) — likely duplicate submissions: **117**

## 4. Timestamp Issues (`created_at`)

- Distinct literal date-string formats found: **8** (mixed `-` and `/` separators, mixed 1/2-digit day-month-hour tokens)
- Rows not matching the general `D-M-YYYY H:MM` pattern: **0**
- Token-order ambiguity resolved empirically: the first numeric token never exceeds 12 across the entire dataset, while the second token exceeds 12 in all '/'-separated rows. This confirms format is **month-first (MM-DD-YYYY)**, not day-first — a naive day-first parse would have silently mis-parsed thousands of records.

## 5. Invalid / Out-of-Bounds Coordinates

- Rows with null coordinates or coordinates outside the Bengaluru bounding box (lat 12.7-13.3, lon 77.35-77.85): **0**
- Rows with (0, 0) placeholder coordinates: **0**

## 6. Inconsistent Category / Reference Data

- `sub_category_id` values mapping to more than one `sub_category_title`: **12**
- `category_id` values mapping to more than one `category_title`: **2**
- `ward_id` values mapping to more than one `ward_title`: **0**
- `civic_agency_title` has **15** distinct text variants for only **10** distinct `civic_agency_id` values (e.g. 'BBMP' vs 'Bruhat Bengaluru Mahanagara Palike', 'BWSSB' vs 'Bangalore Water Supply And Sewerage Board') — abbreviations and full names are used interchangeably for the same agency.

## 7. Datatype Issues

- `civic_agency_id` and `category_id` are loaded as `float64` because of NULLs mixed with integer IDs (pandas upcasts int+NaN to float). These are cast to nullable `Int64` during cleaning.
- `created_at` is a free-text string in 8 different literal formats and must be parsed into a proper `DATETIME` before loading to MySQL.
- `comment_count` is loaded as int64 with no nulls — clean.

## 8. Free-text Field Stats

- `title` length: min 3, mean 44.2, max 190
- `description` length: min 10, mean 224.4, max 3740
- `address` missing in **7,193** rows (44.8%) — acceptable, `location` (reverse-geocoded) is populated for all rows and used as the canonical location text instead.

## 9. `complaint_status_title` Category Values

| Status | Count |
|---|---|
| Open | 8,817 |
| Resolved | 4,937 |
| On-the-Job | 1,653 |
| Re-opened | 332 |
| Rejected | 220 |
| Closed | 112 |

## 10. Cleaning Actions Taken (see `02_data_cleaning.py`)

1. Reload file with `encoding='cp1252'` to fix the UnicodeDecodeError.
2. Parse `created_at` with an explicit month-first regex extraction (not pandas auto-infer, which mis-parses mixed-format strings).
3. Drop the 33 fully-duplicate rows; flag (do not drop) the 117 rows in near-duplicate groups by adding an `is_possible_duplicate` audit column.
4. Cast `civic_agency_id`, `category_id`, `sub_category_id`, `ward_id` to nullable integer types.
5. Canonicalize `civic_agency_title` to a single standard name per `civic_agency_id` using a manual mapping table.
6. Canonicalize `sub_category_title` per `sub_category_id` using the most frequent (mode) title for that id.
7. Rows with null `civic_agency_id`/`civic_agency_title` are kept and labeled `'Unassigned'` (complaint not yet routed to an agency — a real, meaningful state, not a data error).
8. Rows with null `category_id`/`category_title`/`sub_category_title` (32 and 18 rows respectively) are labeled `'Uncategorized'` rather than dropped, to preserve complaint volume.
9. Validate all coordinates fall inside the Bengaluru bounding box (all 16,071 rows passed; 0 rows required correction).
10. Trim/normalize whitespace in all text fields; strip embedded newlines inside `title` and `description`.
