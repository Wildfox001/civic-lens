"""
02_data_cleaning.py
=====================
Cleans the raw Bengaluru Civic Complaints dataset based on findings from
01_data_profiling.py and writes a clean, analysis-ready CSV to
data/cleaned/complaints_clean.csv.

All transformations are scripted (no manual spreadsheet editing) and
reusable.

Run:
    python3 python/02_data_cleaning.py
"""

import pandas as pd
import numpy as np
from pathlib import Path

RAW_PATH = Path("data/raw/bengaluru_civic_complaints_raw.csv")
CLEAN_PATH = Path("data/cleaned/complaints_clean.csv")

BLR_LAT_MIN, BLR_LAT_MAX = 12.7, 13.3
BLR_LON_MIN, BLR_LON_MAX = 77.35, 77.85

# Canonical short-form agency names, keyed by civic_agency_id.
# The raw data uses both an abbreviation and a full official name
# interchangeably for the same id; we standardize on the abbreviation
# for compact dashboard/report display and keep the full name in a
# separate lookup column.
AGENCY_CANONICAL = {
    1: ("BESCOM", "Bangalore Electricity Supply Company"),
    2: ("BWSSB", "Bangalore Water Supply And Sewerage Board"),
    4: ("BCP", "Bangalore City Police"),
    5: ("BTP", "Bangalore Traffic Police"),
    6: ("BDA", "Bangalore Development Authority"),
    7: ("KSPCB", "Karnataka State Pollution Control Board"),
    8: ("BMTC", "Bangalore Metropolitan Transport Corporation"),
    10: ("BBMP", "Bruhat Bengaluru Mahanagara Palike"),
    11: ("KSFES", "Karnataka State Fire and Emergency Services"),
    15: ("KSRTC", "Karnataka State Road Transport Corporation"),
}


def load_raw() -> pd.DataFrame:
    return pd.read_csv(
        RAW_PATH,
        na_values=["NULL", "null", "NaN", ""],
        encoding="cp1252",
    )


def parse_created_at(series: pd.Series) -> pd.Series:
    """Parse the mixed-format created_at strings using the empirically
    confirmed month-first token order (see profiling report section 4)."""
    parts = series.str.extract(
        r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})\s+(\d{1,2}):(\d{2})$"
    )
    parts.columns = ["month", "day", "year", "hh", "mm"]
    parts = parts.astype(int)
    return pd.to_datetime(
        dict(year=parts.year, month=parts.month, day=parts.day,
             hour=parts.hh, minute=parts.mm),
        errors="coerce",
    )


def clean_text(series: pd.Series) -> pd.Series:
    """Strip embedded newlines/tabs and collapse repeated whitespace."""
    return (
        series.astype("string")
        .str.replace(r"[\r\n\t]+", " ", regex=True)
        .str.replace(r"\s{2,}", " ", regex=True)
        .str.strip()
    )


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    # 1. Drop fully identical duplicate rows
    before = len(df)
    df = df.drop_duplicates()
    dropped_exact = before - len(df)

    # 2. Parse timestamps
    df["created_at"] = parse_created_at(df["created_at"])
    invalid_dates = df["created_at"].isnull().sum()
    df = df[df["created_at"].notnull()].copy()

    # 3. Flag (not drop) near-duplicate submissions: same title+description+timestamp
    df["is_possible_duplicate"] = df.duplicated(
        subset=["title", "description", "created_at"], keep=False
    )

    # 4. Clean free-text fields
    for col in ["title", "description", "location", "address"]:
        df[col] = clean_text(df[col])

    # 5. Nullable integer casts for ID columns
    for col in ["ward_id", "sub_category_id"]:
        df[col] = df[col].astype("Int64")
    for col in ["civic_agency_id", "category_id"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("Int64")

    # 6. Canonicalize civic_agency_title using the mapping table;
    #    missing agency assignment -> explicit 'Unassigned' state (not an error,
    #    it means the complaint has not yet been routed to a responsible agency)
    def resolve_agency(aid):
        if pd.isna(aid):
            return "Unassigned"
        return AGENCY_CANONICAL.get(int(aid), (f"Agency-{int(aid)}", None))[0]

    def resolve_agency_full(aid):
        if pd.isna(aid):
            return "Unassigned"
        return AGENCY_CANONICAL.get(int(aid), (None, f"Agency-{int(aid)}"))[1]

    df["civic_agency_title"] = df["civic_agency_id"].apply(resolve_agency)
    df["civic_agency_full_name"] = df["civic_agency_id"].apply(resolve_agency_full)

    # 6b. ward_title has some nulls (32 in raw data) even though ward_id is
    #    otherwise a clean 1:1 key to ward_title. Backfill using the known
    #    title for that ward_id elsewhere in the dataset so the Wards
    #    dimension has exactly one title per ward_id.
    ward_title_lookup = (
        df.dropna(subset=["ward_title"])
        .drop_duplicates(subset=["ward_id"])
        .set_index("ward_id")["ward_title"]
    )
    df["ward_title"] = df["ward_id"].map(ward_title_lookup)

    # 7. Canonicalize sub_category_title per sub_category_id: use the
    #    most frequent (mode) title observed for that id, so a given
    #    sub_category_id always maps to exactly one title downstream.
    mode_titles = (
        df.dropna(subset=["sub_category_title"])
        .groupby("sub_category_id")["sub_category_title"]
        .agg(lambda s: s.value_counts().idxmax())
    )
    df["sub_category_title"] = df["sub_category_id"].map(mode_titles).fillna(
        df["sub_category_title"]
    )

    # 8. category_id / category_title / sub_category_title nulls -> explicit
    #    'Uncategorized' rather than dropping the complaint (preserves volume
    #    for KPIs like total complaint count)
    df["category_title"] = df["category_title"].fillna("Uncategorized")
    df["sub_category_title"] = df["sub_category_title"].fillna("Uncategorized")
    df["category_id"] = df["category_id"].fillna(-1).astype("Int64")

    # 8b. 3NF fix: profiling found 10 sub_category_id values that map to more
    #    than one category_id in the raw data (mostly rows where category was
    #    NULL/-1 alongside rows where it had a real value; one genuine case:
    #    sub_category 511 'Dog' appears under both 'Animal Husbandry' and
    #    'Animal Catcher'). A sub_category must functionally depend on exactly
    #    one category to satisfy 3NF (no multi-valued FK). Resolve by
    #    assigning each sub_category_id its single most frequent (mode)
    #    category_id, preferring a real category over -1 Uncategorized when
    #    both are observed for that sub_category.
    def resolve_canonical_category(g):
        real = g[g["category_id"] != -1]
        source = real if len(real) > 0 else g
        return source["category_id"].value_counts().idxmax()

    canonical_cat = df.groupby("sub_category_id").apply(
        resolve_canonical_category, include_groups=False
    )
    df["category_id"] = df["sub_category_id"].map(canonical_cat)
    cat_title_lookup = (
        df.dropna(subset=["category_title"])
        .drop_duplicates(subset=["category_id"])
        .set_index("category_id")["category_title"]
    )
    df["category_title"] = df["category_id"].map(cat_title_lookup)

    # 8c. Merge true accidental duplicate dimension entries: distinct IDs
    #    that share an identical title AND identical parent context (this
    #    is different from 'Others', which legitimately repeats as a
    #    generic sub-category name under many different categories, and is
    #    therefore NOT merged). Two cases found in profiling:
    #      - category_title 'Water Supply' exists under category_id 203
    #        and 268 with no complaints in common -> merge to the lower id.
    #      - sub_category_title 'Controlling Of Stray Pigs' exists under
    #        sub_category_id 436 and 526, both under category 'Animal
    #        Husbandry' -> merge to the lower id.
    def merge_duplicate_ids(id_col, title_col, parent_col=None):
        group_cols = [title_col] + ([parent_col] if parent_col else [])
        mapping = (
            df[[id_col] + group_cols]
            .drop_duplicates()
            .groupby(group_cols)[id_col]
            .agg(lambda s: sorted(s.unique()))
        )
        remap = {}
        for ids in mapping:
            if len(ids) > 1:
                canonical = min(ids)
                for old_id in ids:
                    remap[old_id] = canonical
        return df[id_col].map(remap).fillna(df[id_col])

    df["category_id"] = merge_duplicate_ids("category_id", "category_title").astype(int)
    df["sub_category_id"] = merge_duplicate_ids(
        "sub_category_id", "sub_category_title", "category_id"
    ).astype("Int64")

    # 9. Validate coordinates against the Bengaluru bounding box.
    #    (Profiling found 0 rows outside the box; this guard makes the
    #    pipeline robust to future/different data extracts.)
    out_of_bounds = ~df["latitude"].between(BLR_LAT_MIN, BLR_LAT_MAX) | \
                     ~df["longitude"].between(BLR_LON_MIN, BLR_LON_MAX)
    df = df[~out_of_bounds].copy()

    # 10. comment_count sanity: must be >= 0 integer
    df["comment_count"] = df["comment_count"].clip(lower=0).astype(int)

    # 11. Standardize complaint_status_title casing/whitespace
    df["complaint_status_title"] = clean_text(df["complaint_status_title"])

    # 12. Derived columns useful for analysis
    df["complaint_year"] = df["created_at"].dt.year
    df["complaint_month"] = df["created_at"].dt.month
    df["complaint_year_month"] = df["created_at"].dt.to_period("M").astype(str)
    df["complaint_weekday"] = df["created_at"].dt.day_name()

    # 13. Final column order
    cols = [
        "created_at", "complaint_year", "complaint_month", "complaint_year_month",
        "complaint_weekday",
        "ward_id", "ward_title",
        "category_id", "category_title",
        "sub_category_id", "sub_category_title",
        "civic_agency_id", "civic_agency_title", "civic_agency_full_name",
        "title", "description",
        "location", "address", "latitude", "longitude",
        "complaint_status_title", "comment_count", "is_possible_duplicate",
    ]
    df = df[cols].reset_index(drop=True)
    df.insert(0, "complaint_id", range(1, len(df) + 1))

    stats = {
        "rows_dropped_exact_duplicates": dropped_exact,
        "rows_dropped_invalid_dates": int(invalid_dates),
        "rows_flagged_possible_duplicates": int(df["is_possible_duplicate"].sum()),
        "rows_dropped_bad_coordinates": int(out_of_bounds.sum()),
        "final_row_count": len(df),
    }
    return df, stats


def main():
    df_raw = load_raw()
    df_clean, stats = clean(df_raw)

    CLEAN_PATH.parent.mkdir(parents=True, exist_ok=True)
    df_clean.to_csv(CLEAN_PATH, index=False, encoding="utf-8")

    print("=== Cleaning Summary ===")
    for k, v in stats.items():
        print(f"{k}: {v:,}")
    print(f"\nCleaned dataset written to {CLEAN_PATH}")
    print(f"Shape: {df_clean.shape}")
    print("\nDtypes:")
    print(df_clean.dtypes)
    assert df_clean["complaint_id"].is_unique
    assert df_clean["latitude"].between(BLR_LAT_MIN, BLR_LAT_MAX).all()
    assert df_clean["longitude"].between(BLR_LON_MIN, BLR_LON_MAX).all()
    assert df_clean["created_at"].notnull().all()
    assert df_clean["comment_count"].ge(0).all()
    print("\nAll validation assertions passed.")


if __name__ == "__main__":
    main()
