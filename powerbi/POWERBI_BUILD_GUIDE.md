# Power BI Dashboard — Build Guide

> **You build this part yourself in Power BI Desktop.** Everything below —
> the data, the DAX, the layout — is fully specified so it's a direct
> follow-along. Screenshots of the intended design are in `/screenshots`
> (generated from the real query results, not fabricated Power BI output).

---

## 1. Connect to Data

**Option A — Direct MySQL connection (recommended):**
1. Power BI Desktop → **Get Data** → **MySQL database**.
2. Server: `localhost` (or your MySQL host), Database: `bengaluru_civic_complaints`.
3. Select **DirectQuery** or **Import** (Import recommended for this data size — 16K rows).
4. Select these views (not raw tables): `vw_complaints_full`, `vw_ward_performance`,
   `vw_agency_performance`, `vw_category_performance`, `vw_monthly_trend`, `vw_backlog_by_ward`.

**Option B — CSV import (no MySQL required):**
Use the pre-exported files in `powerbi/data_export/*.tsv` (tab-delimited, `latin1`
encoding) — Get Data → Text/CSV → set delimiter to Tab and encoding to `Windows-1252 / Latin-1`.

## 2. Build the Data Model

- `vw_complaints_full` is your central fact table — one row per complaint, already joined to every dimension.
- Create a **Date table** (Modeling → New Table):
  ```
  DateTable = CALENDAR(DATE(2019,1,1), DATE(2022,7,31))
  ```
  Mark it as a Date Table (Modeling → Mark as Date Table), then relate
  `DateTable[Date]` (1) → `vw_complaints_full[created_at]` (many).
- Relate `vw_ward_performance[ward_id]` → `vw_complaints_full[ward_id]` if you
  load both tables (optional — only needed if you use `vw_ward_performance`
  fields directly instead of computing them with DAX on the fact table).

## 3. DAX Measures (create in a new "Measures" table for organization)

```DAX
Total Complaints = COUNTROWS(vw_complaints_full)

Resolved Complaints = CALCULATE([Total Complaints], vw_complaints_full[status_title] = "Resolved")

Open Backlog = CALCULATE([Total Complaints], vw_complaints_full[is_backlog_flag] = 1)

Resolution Rate % = DIVIDE([Resolved Complaints], [Total Complaints], 0)

Rejected Complaints = CALCULATE([Total Complaints], vw_complaints_full[status_title] = "Rejected")

Rejection Rate % = DIVIDE([Rejected Complaints], [Total Complaints], 0)

Avg Comments Per Complaint = AVERAGE(vw_complaints_full[comment_count])

Complaints MTD = TOTALMTD([Total Complaints], DateTable[Date])

Complaints Prior Month = CALCULATE([Total Complaints], DATEADD(DateTable[Date], -1, MONTH))

MoM Growth % =
DIVIDE([Total Complaints] - [Complaints Prior Month], [Complaints Prior Month], 0)

Complaints Same Month Last Year = CALCULATE([Total Complaints], SAMEPERIODLASTYEAR(DateTable[Date]))

YoY Growth % =
DIVIDE([Total Complaints] - [Complaints Same Month Last Year], [Complaints Same Month Last Year], 0)

Running Total Complaints =
CALCULATE(
    [Total Complaints],
    FILTER(ALLSELECTED(DateTable[Date]), DateTable[Date] <= MAX(DateTable[Date]))
)

Backlog Avg Age (Days) =
VAR RefDate = CALCULATE(MAX(vw_complaints_full[created_at]), ALL(vw_complaints_full))
RETURN
CALCULATE(
    AVERAGEX(vw_complaints_full, DATEDIFF(vw_complaints_full[created_at], RefDate, DAY)),
    vw_complaints_full[is_backlog_flag] = 1
)

Ward Rank by Volume =
RANKX(ALL(vw_complaints_full[ward_title]), [Total Complaints], , DESC)
```
That's 13 measures — comfortably over the required minimum of 10.

## 4. Page 1 — Executive Overview
Layout reference: `screenshots/dashboard_page1_executive_overview.png`

| Visual | Fields |
|---|---|
| 5 Cards | `[Total Complaints]`, `[Resolved Complaints]`, `[Open Backlog]`, `[Resolution Rate %]`, `[Avg Comments Per Complaint]` |
| Line chart | Axis: `DateTable[Date]` (by month) · Values: `[Total Complaints]`, add a second measure with a 3-month `AVERAGEX` moving average for the dashed line |
| Donut chart | Legend: `status_title` · Values: `[Total Complaints]` |
| Bar chart | Axis: `category_title` · Values: `[Total Complaints]`, sorted descending, top 10 |
| Column chart | Axis: `ward_title` (top 10 via a Top N filter) · Values: `[Total Complaints]` |
| Stacked column | Axis: `civic_agency_title` · Values: `[Resolved Complaints]`, `[Total Complaints]-[Resolved Complaints]` |
| Slicers | `complaint_year`, `status_title`, `civic_agency_title` |

## 5. Page 2 — Ward & Backlog Analysis
Layout reference: `screenshots/dashboard_page2_ward_backlog_analysis.png`

| Visual | Fields |
|---|---|
| **Map** (ArcGIS Map or built-in Map visual) | Location fields: `latitude`, `longitude` · Legend: `status_title` · Size: count of complaints. Enable **Tooltips** showing `title`, `ward_title`, `created_at`, `comment_count`. |
| Column chart | Backlog age bucket (add a calculated column bucketing `DATEDIFF` into 0-30/31-90/91-180/181-365/365+) vs `[Total Complaints]` |
| Matrix | Rows: `ward_title` (top 12) · Columns: `status_title` · Values: `[Total Complaints]`, conditional-formatted background color (heatmap) |
| Slicer | `ward_title` search slicer |
| Drill-through | Right-click a ward bar → drill-through to a "Ward Detail" page filtered to that ward, showing its complaint list table |

## 6. Page 3 — Category & Engagement Analysis
Layout reference: `screenshots/dashboard_page3_category_engagement.png`

| Visual | Fields |
|---|---|
| **Treemap** | Group: `category_title` · Values: `[Total Complaints]` |
| Combo chart (column + line) | Axis: comment-count bucket (calculated column) · Column: `[Total Complaints]` · Line: `[Resolution Rate %]` |
| Bar chart | Axis: `category_title` (top 10) · Values: `[Resolution Rate %]` |
| Tooltip page | Build a small tooltip page showing category-level KPIs, set as the "Report tooltip" for the treemap |
| Bookmark | Save two bookmarks — "All Categories" and "Top 10 Only" — toggled by a button, for a cleaner default view |

## 7. Cross-page Interactions
- Enable **Sync Slicers** (View → Sync Slicers) for `complaint_year` and `status_title` across all 3 pages.
- Set the Map visual's tooltip to a custom Report Page tooltip showing complaint title + description snippet.

## 8. Publish / Screenshot
- File → Export → Export to PDF, or File → Save As `.pbix`.
- Take your own screenshots once built (View → Actual size) and drop them into `/screenshots` to replace the mockups if you want final real Power BI captures for your GitHub README.
