# Nagaralytix

**Bengaluru Civic Complaints Analytics & Intelligence**

An end-to-end data analytics project on 16,038 real civic complaints filed
in Bengaluru (Jan 2019 – Jul 2022): raw-data profiling → Python cleaning →
a normalized MySQL database → 25 SQL analytical queries → a Power BI
dashboard build spec.

## Business Problem

Bengaluru's civic agencies (BBMP, BWSSB, BESCOM, BTP, and others) receive
tens of thousands of citizen complaints about garbage, roads, streetlights,
water, and more. This project answers:
- Which wards generate the most complaints, and which resolve them best?
- How is workload distributed across civic agencies, and how well does each perform?
- Which complaint categories dominate, and where is the resolution backlog concentrated?
- Does citizen engagement (comment activity) correlate with resolution?
- Where are the geographic hotspots?

## Objectives

1. Profile and clean a messy, real-world civic dataset (mixed encodings, mixed date formats, inconsistent category naming).
2. Design a normalized (3NF) relational schema and load it into MySQL 8.
3. Write production-quality SQL analysis (joins, CTEs, window functions, ranking).
4. Build a 3-page Power BI dashboard with 13 DAX measures.
5. Report insights derived only from actual query output — no invented numbers.

## Architecture

```
Raw CSV (cp1252, 8 mixed date formats)
        │
        ▼
01_data_profiling.py   →  docs/data_profiling_report.md
        │
        ▼
02_data_cleaning.py    →  data/cleaned/complaints_clean.csv
        │
        ▼
03_build_dimension_tables.py → data/cleaned/dim_*.csv, fact_complaints.csv
        │
        ▼
mysql/schema.sql  →  mysql/load_data.sql  →  mysql/views.sql
        │
        ▼
MySQL 8 (bengaluru_civic_complaints)
        │
        ├──► mysql/analysis.sql (25 queries)  →  docs/analysis_query_output.txt
        │
        └──► Power BI (via views, or powerbi/data_export/*.tsv)
```

## Database Design

Normalized to (approximately) Third Normal Form:

- **Wards** (198 rows) — ward_id PK
- **Categories** (41 rows) — category_id PK
- **SubCategories** (210 rows) — sub_category_id PK, FK → Categories (category is *not* duplicated on the fact table — it's reached transitively through SubCategories, which is what 3NF requires)
- **CivicAgencies** (11 rows, including a synthetic `Unassigned` row for complaints not yet routed) — civic_agency_id PK
- **ComplaintStatuses** (6 rows: Open, Resolved, On-the-Job, Re-opened, Rejected, Closed) — status_id PK
- **Complaints** (16,038 rows, the fact table) — complaint_id PK, FKs to all four dimensions above, plus 8 indexes supporting the analytical query workload

See `docs/er_diagram.png` for the full ER diagram and `mysql/schema.sql` for the DDL (PKs, FKs, CHECK constraints, indexes).

**Real, non-obvious 3NF issue found and fixed:** 10 `sub_category_id` values
in the raw data mapped to more than one `category_id` (mostly null-category
rows, plus one genuine case — sub-category "Dog" appeared under both "Animal
Husbandry" and "Animal Catcher"). This violates the requirement that a
sub-category functionally depend on exactly one category, so each conflicting
sub-category was resolved to its single most-frequent parent category before
loading. Two true duplicate dimension entries (`category_title` "Water
Supply" under two different IDs; `sub_category_title` "Controlling Of Stray
Pigs" under two different IDs) were also merged to a canonical ID — see the
`merge_duplicate_ids()` step in `python/02_data_cleaning.py`.

## Python Pipeline

| Script | Purpose |
|---|---|
| `python/01_data_profiling.py` | Loads raw CSV (cp1252 encoding), profiles nulls, duplicates, 8 mixed date-string formats, coordinate validity, category-naming inconsistencies. Writes `docs/data_profiling_report.md`. |
| `python/02_data_cleaning.py` | Parses dates with an explicit month-first regex (not pandas auto-infer — the raw data mixes `-` and `/` separators and would silently mis-parse otherwise), drops 33 exact duplicates, flags 62 near-duplicate submissions, canonicalizes agency/category/ward names, fixes the 3NF sub-category issue above, validates every coordinate against Bengaluru's bounding box. Writes `data/cleaned/complaints_clean.csv`. |
| `python/03_build_dimension_tables.py` | Splits the cleaned flat file into the 6 normalized tables described above, with referential-integrity assertions before writing. |

Run in order:
```bash
pip install -r requirements.txt
cd Bengaluru-Civic-Complaints-Analytics
python3 python/01_data_profiling.py
python3 python/02_data_cleaning.py
python3 python/03_build_dimension_tables.py
```

## Data Quality Notes (see `docs/data_profiling_report.md` for full detail)

- Raw file is `cp1252`-encoded, not UTF-8 (curly quotes from pasted complaint text) — reading it as UTF-8 raises `UnicodeDecodeError`.
- `created_at` appears in **8 different literal string formats**, mixing `-`/`/` separators; token order was confirmed empirically to be month-first (the first token never exceeds 12 anywhere in 16,071 rows; a naive day-first parse would have been silently wrong).
- 33 fully duplicate rows dropped; 62 rows flagged (not dropped) as likely duplicate submissions.
- All coordinates fall inside Bengaluru's bounding box — 0 rows required correction, but the pipeline validates this rather than assuming it.
- The dataset has **no resolution timestamp** — only `created_at`. "Resolution time in days" is therefore not reported anywhere in this project, since that would require inventing a number the source data doesn't support. Backlog analysis instead measures how long *currently open* complaints have been waiting, relative to the last date observed in the data (2022-07-31).

## SQL Analysis

`mysql/analysis.sql` — 25 documented queries, every one executed against a
real MySQL 8 instance during development (results in
`docs/analysis_query_output.txt`). Covers: multi-table joins, GROUP BY/HAVING,
CASE-based bucketing and tiering, CTEs, window functions (RANK, DENSE_RANK,
ROW_NUMBER, NTILE, LAG), running totals, 3-month moving averages, YoY
comparisons, ward/agency/category performance, backlog aging, comment-count
engagement, and geographic hotspot binning.

`mysql/views.sql` — 6 views (`vw_complaints_full`, `vw_ward_performance`,
`vw_agency_performance`, `vw_category_performance`, `vw_monthly_trend`,
`vw_backlog_by_ward`) that power BI tools connect to directly.

### Running it yourself
```bash
cd mysql
mysql -u root -p --local-infile=1 < schema.sql
mysql -u root -p --local-infile=1 bengaluru_civic_complaints < load_data.sql
mysql -u root -p bengaluru_civic_complaints < views.sql
mysql -u root -p bengaluru_civic_complaints < analysis.sql
```
(`local_infile` must also be enabled server-side: `SET GLOBAL local_infile = 1;`)

Verified row counts after load: Wards 198, Categories 41, SubCategories 210,
CivicAgencies 11, ComplaintStatuses 6, Complaints 16,038 — **0 orphan foreign
keys** across all four relationships.

## Dashboard (Power BI)

Full step-by-step build instructions, all 13 DAX measures, and a page-by-page
visual spec are in **`powerbi/POWERBI_BUILD_GUIDE.md`**. Data sources for the
dashboard: MySQL views directly, or the pre-exported `powerbi/data_export/*.tsv`
files if you don't have MySQL running locally.

Design mockups (built from the actual query results, not invented data) are in `/screenshots`:
- `dashboard_page1_executive_overview.png` — KPIs, monthly trend, status donut, top categories/wards, agency workload
- `dashboard_page2_ward_backlog_analysis.png` — geographic map, backlog age buckets, ward × status matrix
- `dashboard_page3_category_engagement.png` — category treemap, comment-engagement vs resolution rate

## Key Insights (from actual query results — see `docs/analysis_query_output.txt`)

1. **Overall resolution rate is 30.7%** (4,928 of 16,038 complaints resolved); 54.8% remain Open.
2. **Complaint volume dropped sharply in April 2020** (160 complaints vs. 571 in March 2020) — consistent with the COVID-19 lockdown period — and never fully recovered to 2019 levels (7,371 complaints in 2019 vs. 1,550 in 2022, the partial year through July).
3. **BBMP handles 80.5% of all complaint volume** (12,914 of 16,038) but only achieves a 35.9% resolution rate; several smaller agencies (BWSSB, KSPCB, BESCOM) resolve under 7% of what they receive.
4. **Bellanduru, "Other", and Begur wards** have both the highest complaint volumes (727, 637, 534) and are among the larger unresolved backlogs — Bellanduru alone carries 332 open complaints averaging 679 days old.
5. **"Mobility - Roads, Footpaths and Infrastructure"** is the single largest category (5,070 complaints, 31.6% of all complaints), followed by "Garbage and Unsanitary Practices" (3,933, with the best resolution rate among high-volume categories at 49.8%).
6. **Citizen engagement correlates with resolution**: complaints with 0 comments resolve at just 0.2%, vs. 56.8%–67.2% for complaints with 1 or more comments — though this is a correlation in the data, not a proven causal effect.
7. **75.5% of the unresolved backlog (6,891 of 9,127 open/re-opened complaints) is over a year old**, relative to the dataset's last observed date, indicating a large stock of aging, effectively stalled complaints rather than a fast-moving queue.

## Future Scope

- Add a `resolved_at` timestamp at the source to enable true resolution-time-in-days analysis (not possible with this extract).
- Incorporate ward population/area to normalize complaint counts into a true per-capita rate.
- Add sentiment analysis on complaint `description` text.
- Automate the pipeline with Airflow/cron for a live-refreshing dashboard.

## Installation

```bash
git clone <this-repo>
cd Bengaluru-Civic-Complaints-Analytics
pip install -r requirements.txt
python3 python/01_data_profiling.py
python3 python/02_data_cleaning.py
python3 python/03_build_dimension_tables.py
# then run the mysql/*.sql files as shown above
```

## Project Structure

```
Bengaluru-Civic-Complaints-Analytics/
├── data/
│   ├── raw/                          # original CSV
│   └── cleaned/                      # cleaned + dimension/fact CSVs
├── python/
│   ├── 01_data_profiling.py
│   ├── 02_data_cleaning.py
│   └── 03_build_dimension_tables.py
├── mysql/
│   ├── schema.sql
│   ├── load_data.sql
│   ├── analysis.sql
│   └── views.sql
├── powerbi/
│   ├── POWERBI_BUILD_GUIDE.md        # DAX measures + step-by-step build
│   └── data_export/                  # CSV/TSV exports for Power BI import
├── screenshots/                      # dashboard design mockups (real data)
├── docs/
│   ├── data_profiling_report.md
│   ├── analysis_query_output.txt     # real output of all 25 queries
│   └── er_diagram.png
├── README.md
├── requirements.txt
├── LICENSE
└── .gitignore
```
