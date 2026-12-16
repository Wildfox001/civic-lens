"""
03_build_dimension_tables.py
==============================
Splits the cleaned, denormalized complaints_clean.csv into a proper
3NF-normalized set of tables ready to load into MySQL:

    Wards, Categories, SubCategories, CivicAgencies,
    ComplaintStatuses, Complaints

Writes each as a CSV into data/cleaned/ for load_data.sql to consume via
LOAD DATA INFILE.

Run:
    python3 python/03_build_dimension_tables.py
"""

import pandas as pd
from pathlib import Path

CLEAN_PATH = Path("data/cleaned/complaints_clean.csv")
OUT_DIR = Path("data/cleaned")


def main():
    df = pd.read_csv(CLEAN_PATH, parse_dates=["created_at"])

    # ---- Wards ----
    wards = (
        df[["ward_id", "ward_title"]]
        .drop_duplicates()
        .sort_values("ward_id")
        .reset_index(drop=True)
    )
    wards.to_csv(OUT_DIR / "dim_wards.csv", index=False)

    # ---- Categories ----
    categories = (
        df[["category_id", "category_title"]]
        .drop_duplicates()
        .sort_values("category_id")
        .reset_index(drop=True)
    )
    categories.to_csv(OUT_DIR / "dim_categories.csv", index=False)

    # ---- SubCategories (FK -> Categories) ----
    sub_categories = (
        df[["sub_category_id", "sub_category_title", "category_id"]]
        .drop_duplicates()
        .sort_values("sub_category_id")
        .reset_index(drop=True)
    )
    assert sub_categories["sub_category_id"].is_unique, "sub_category_id must be unique after 3NF fix"
    sub_categories.to_csv(OUT_DIR / "dim_sub_categories.csv", index=False)

    # ---- CivicAgencies ----
    agencies = (
        df[["civic_agency_id", "civic_agency_title", "civic_agency_full_name"]]
        .drop_duplicates(subset=["civic_agency_title"])
        .reset_index(drop=True)
    )
    # Assign a synthetic id (0) to the 'Unassigned' pseudo-agency for FK integrity
    agencies["civic_agency_id"] = agencies["civic_agency_id"].fillna(0).astype(int)
    agencies = agencies.sort_values("civic_agency_id").reset_index(drop=True)
    agencies.to_csv(OUT_DIR / "dim_civic_agencies.csv", index=False)

    # ---- ComplaintStatuses ----
    statuses = pd.DataFrame({
        "status_title": sorted(df["complaint_status_title"].unique())
    })
    statuses.insert(0, "status_id", range(1, len(statuses) + 1))
    statuses.to_csv(OUT_DIR / "dim_complaint_statuses.csv", index=False)
    status_map = dict(zip(statuses["status_title"], statuses["status_id"]))

    # ---- Complaints fact table ----
    fact = df.copy()
    fact["civic_agency_id"] = fact["civic_agency_id"].fillna(0).astype(int)
    fact["status_id"] = fact["complaint_status_title"].map(status_map)
    fact = fact[[
        "complaint_id", "created_at", "ward_id", "sub_category_id",
        "civic_agency_id", "status_id", "title", "description",
        "location", "address", "latitude", "longitude",
        "comment_count", "is_possible_duplicate",
    ]]
    fact.to_csv(OUT_DIR / "fact_complaints.csv", index=False)

    print("Dimension/fact tables written:")
    for name, tbl in [
        ("dim_wards", wards), ("dim_categories", categories),
        ("dim_sub_categories", sub_categories), ("dim_civic_agencies", agencies),
        ("dim_complaint_statuses", statuses), ("fact_complaints", fact),
    ]:
        print(f"  {name}: {tbl.shape}")

    # Referential integrity checks
    assert fact["ward_id"].isin(wards["ward_id"]).all()
    assert fact["sub_category_id"].isin(sub_categories["sub_category_id"]).all()
    assert fact["civic_agency_id"].isin(agencies["civic_agency_id"]).all()
    assert fact["status_id"].isin(statuses["status_id"]).all()
    assert sub_categories["category_id"].isin(categories["category_id"]).all()
    print("\nAll referential integrity checks passed.")


if __name__ == "__main__":
    main()
