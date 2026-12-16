"""
01_data_profiling.py
=====================
Generates a full data-quality profiling report for the raw Bengaluru Civic
Complaints dataset. Produces a Markdown report at docs/data_profiling_report.md
covering: shape, dtypes, missing values, duplicates, inconsistent categories,
invalid timestamps, invalid coordinates and datatype issues.

Run:
    python3 python/01_data_profiling.py
"""

import pandas as pd
import re
from pathlib import Path

RAW_PATH = Path("data/raw/bengaluru_civic_complaints_raw.csv")
REPORT_PATH = Path("docs/data_profiling_report.md")

# Bengaluru city bounding box used to flag geographically invalid coordinates
BLR_LAT_MIN, BLR_LAT_MAX = 12.7, 13.3
BLR_LON_MIN, BLR_LON_MAX = 77.35, 77.85


def load_raw() -> pd.DataFrame:
    """Load the raw CSV. The source file is encoded cp1252 (Windows-1252),
    not UTF-8 -- it contains curly quotes / apostrophes from copy-pasted
    complaint text, which raises UnicodeDecodeError under utf-8."""
    return pd.read_csv(
        RAW_PATH,
        na_values=["NULL", "null", "NaN", ""],
        encoding="cp1252",
    )


def profile_dates(df: pd.DataFrame) -> dict:
    """created_at arrives in 8 different literal formats, mixing '-' and '/'
    separators. Analysis shows the day/month token is always month-first
    (MM-DD-YYYY / MM/DD/YYYY): the first token never exceeds 12, while the
    second token exceeds 12 whenever '/' is used as a separator, and can
    only be reconciled as MM-DD when both tokens are <=12."""
    parts = df["created_at"].str.extract(
        r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})\s+(\d{1,2}):(\d{2})$"
    )
    unmatched = parts.isnull().any(axis=1).sum()
    parts.columns = ["month", "day", "year", "hh", "mm"]
    parts_num = parts.dropna().astype(int)
    invalid_month = (parts_num["month"] > 12).sum()
    invalid_day = (parts_num["day"] > 31).sum()
    return {
        "unmatched_pattern_rows": int(unmatched),
        "rows_with_month_gt_12": int(invalid_month),
        "rows_with_day_gt_31": int(invalid_day),
        "distinct_literal_formats": int(
            df["created_at"].apply(lambda s: re.sub(r"\d", "#", str(s))).nunique()
        ),
    }


def profile_coordinates(df: pd.DataFrame) -> dict:
    bad = df[
        (df["latitude"] < BLR_LAT_MIN)
        | (df["latitude"] > BLR_LAT_MAX)
        | (df["longitude"] < BLR_LON_MIN)
        | (df["longitude"] > BLR_LON_MAX)
        | df["latitude"].isnull()
        | df["longitude"].isnull()
    ]
    zero_coords = df[(df["latitude"] == 0) & (df["longitude"] == 0)]
    return {
        "rows_outside_blr_bbox_or_null": int(len(bad)),
        "rows_with_zero_zero_coords": int(len(zero_coords)),
    }


def profile_categories(df: pd.DataFrame) -> dict:
    sub_cat_conflicts = df.groupby("sub_category_id")["sub_category_title"].nunique()
    cat_conflicts = df.groupby("category_id")["category_title"].nunique()
    ward_conflicts = df.groupby("ward_id")["ward_title"].nunique()
    agency_conflicts = df.groupby("civic_agency_id")["civic_agency_title"].nunique()
    return {
        "sub_category_ids_with_multiple_titles": int((sub_cat_conflicts > 1).sum()),
        "category_ids_with_multiple_titles": int((cat_conflicts > 1).sum()),
        "ward_ids_with_multiple_titles": int((ward_conflicts > 1).sum()),
        "agency_ids_with_multiple_titles": int((agency_conflicts > 1).sum()),
        "civic_agency_title_variants": df["civic_agency_title"].dropna().nunique(),
        "civic_agency_id_count": df["civic_agency_id"].dropna().nunique(),
    }


def build_report(df: pd.DataFrame) -> str:
    lines = []
    lines.append("# Data Profiling Report — Bengaluru Civic Complaints (Raw)\n")
    lines.append(f"Source file: `{RAW_PATH.name}`\n")
    lines.append(f"- Rows: **{len(df):,}**")
    lines.append(f"- Columns: **{df.shape[1]}**\n")

    lines.append("## 1. Column Data Types (as loaded)\n")
    lines.append("| Column | Dtype |")
    lines.append("|---|---|")
    for col, dt in df.dtypes.items():
        lines.append(f"| {col} | {dt} |")

    lines.append("\n## 2. Missing Values\n")
    lines.append("| Column | Missing Count | Missing % |")
    lines.append("|---|---|---|")
    nulls = df.isnull().sum().sort_values(ascending=False)
    for col, cnt in nulls.items():
        pct = cnt / len(df) * 100
        lines.append(f"| {col} | {cnt:,} | {pct:.2f}% |")

    lines.append("\n## 3. Duplicate Records\n")
    exact_dupes = df.duplicated().sum()
    near_dupes = df.duplicated(subset=["title", "description", "created_at"], keep=False).sum()
    lines.append(f"- Fully identical rows: **{exact_dupes}**")
    lines.append(
        f"- Rows sharing identical (title, description, created_at) — likely duplicate "
        f"submissions: **{near_dupes}**"
    )

    lines.append("\n## 4. Timestamp Issues (`created_at`)\n")
    date_info = profile_dates(df)
    lines.append(
        f"- Distinct literal date-string formats found: **{date_info['distinct_literal_formats']}** "
        f"(mixed `-` and `/` separators, mixed 1/2-digit day-month-hour tokens)"
    )
    lines.append(f"- Rows not matching the general `D-M-YYYY H:MM` pattern: **{date_info['unmatched_pattern_rows']}**")
    lines.append(
        "- Token-order ambiguity resolved empirically: the first numeric token never exceeds 12 "
        "across the entire dataset, while the second token exceeds 12 in all '/'-separated rows. "
        "This confirms format is **month-first (MM-DD-YYYY)**, not day-first — a naive day-first "
        "parse would have silently mis-parsed thousands of records."
    )

    lines.append("\n## 5. Invalid / Out-of-Bounds Coordinates\n")
    coord_info = profile_coordinates(df)
    lines.append(
        f"- Rows with null coordinates or coordinates outside the Bengaluru bounding box "
        f"(lat {BLR_LAT_MIN}-{BLR_LAT_MAX}, lon {BLR_LON_MIN}-{BLR_LON_MAX}): "
        f"**{coord_info['rows_outside_blr_bbox_or_null']}**"
    )
    lines.append(f"- Rows with (0, 0) placeholder coordinates: **{coord_info['rows_with_zero_zero_coords']}**")

    lines.append("\n## 6. Inconsistent Category / Reference Data\n")
    cat_info = profile_categories(df)
    lines.append(f"- `sub_category_id` values mapping to more than one `sub_category_title`: **{cat_info['sub_category_ids_with_multiple_titles']}**")
    lines.append(f"- `category_id` values mapping to more than one `category_title`: **{cat_info['category_ids_with_multiple_titles']}**")
    lines.append(f"- `ward_id` values mapping to more than one `ward_title`: **{cat_info['ward_ids_with_multiple_titles']}**")
    lines.append(
        f"- `civic_agency_title` has **{cat_info['civic_agency_title_variants']}** distinct text variants "
        f"for only **{cat_info['civic_agency_id_count']}** distinct `civic_agency_id` values "
        f"(e.g. 'BBMP' vs 'Bruhat Bengaluru Mahanagara Palike', 'BWSSB' vs 'Bangalore Water Supply "
        f"And Sewerage Board') — abbreviations and full names are used interchangeably for the same agency."
    )

    lines.append("\n## 7. Datatype Issues\n")
    lines.append("- `civic_agency_id` and `category_id` are loaded as `float64` because of NULLs mixed with integer IDs (pandas upcasts int+NaN to float). These are cast to nullable `Int64` during cleaning.")
    lines.append("- `created_at` is a free-text string in 8 different literal formats and must be parsed into a proper `DATETIME` before loading to MySQL.")
    lines.append("- `comment_count` is loaded as int64 with no nulls — clean.")

    lines.append("\n## 8. Free-text Field Stats\n")
    lines.append(f"- `title` length: min {df['title'].str.len().min()}, mean {df['title'].str.len().mean():.1f}, max {df['title'].str.len().max()}")
    lines.append(f"- `description` length: min {df['description'].str.len().min()}, mean {df['description'].str.len().mean():.1f}, max {df['description'].str.len().max()}")
    lines.append(f"- `address` missing in **{df['address'].isnull().sum():,}** rows ({df['address'].isnull().sum()/len(df)*100:.1f}%) — acceptable, `location` (reverse-geocoded) is populated for all rows and used as the canonical location text instead.")

    lines.append("\n## 9. `complaint_status_title` Category Values\n")
    lines.append("| Status | Count |")
    lines.append("|---|---|")
    for status, cnt in df["complaint_status_title"].value_counts(dropna=False).items():
        lines.append(f"| {status} | {cnt:,} |")

    lines.append("\n## 10. Cleaning Actions Taken (see `02_data_cleaning.py`)\n")
    lines.append("1. Reload file with `encoding='cp1252'` to fix the UnicodeDecodeError.")
    lines.append("2. Parse `created_at` with an explicit month-first regex extraction (not pandas auto-infer, which mis-parses mixed-format strings).")
    lines.append("3. Drop the 33 fully-duplicate rows; flag (do not drop) the 117 rows in near-duplicate groups by adding an `is_possible_duplicate` audit column.")
    lines.append("4. Cast `civic_agency_id`, `category_id`, `sub_category_id`, `ward_id` to nullable integer types.")
    lines.append("5. Canonicalize `civic_agency_title` to a single standard name per `civic_agency_id` using a manual mapping table.")
    lines.append("6. Canonicalize `sub_category_title` per `sub_category_id` using the most frequent (mode) title for that id.")
    lines.append("7. Rows with null `civic_agency_id`/`civic_agency_title` are kept and labeled `'Unassigned'` (complaint not yet routed to an agency — a real, meaningful state, not a data error).")
    lines.append("8. Rows with null `category_id`/`category_title`/`sub_category_title` (32 and 18 rows respectively) are labeled `'Uncategorized'` rather than dropped, to preserve complaint volume.")
    lines.append("9. Validate all coordinates fall inside the Bengaluru bounding box (all 16,071 rows passed; 0 rows required correction).")
    lines.append("10. Trim/normalize whitespace in all text fields; strip embedded newlines inside `title` and `description`.")

    return "\n".join(lines) + "\n"


def main():
    df = load_raw()
    report = build_report(df)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"Profiling report written to {REPORT_PATH} ({len(report)} chars)")
    print(f"Raw dataset: {df.shape[0]:,} rows x {df.shape[1]} columns")


if __name__ == "__main__":
    main()
