from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw")
LOOKUP_PATH = Path("data/reference/postcode_lookup.csv")
OUTPUT_PATH = Path("data/processed/rent_clean.csv.gz")
REPORT_PATH = Path("data/processed/cleaning_report.csv")

MIN_WEEKLY_RENT = 100
MAX_WEEKLY_RENT = 5000

COLUMN_ALIASES = {
    "lodgement date": "lodgement_date",
    "date lodged": "lodgement_date",
    "postcode": "postcode",
    "post code": "postcode",
    "dwelling type": "dwelling_type",
    "dwelling": "dwelling_type",
    "bedrooms": "bedrooms",
    "number of bedrooms": "bedrooms",
    "no of bedrooms": "bedrooms",
    "weekly rent": "weekly_rent",
    "rent": "weekly_rent",
    "weekly rent ($)": "weekly_rent",
}
REQUIRED_COLUMNS = ["lodgement_date", "postcode", "dwelling_type", "bedrooms", "weekly_rent"]

DWELLING_LABELS = {"F": "Unit/flat", "H": "House", "T": "Townhouse/terrace"}


def find_header_row(path, max_rows_to_search=20):
    preview = pd.read_excel(path, header=None, nrows=max_rows_to_search, engine="openpyxl")
    for row_number, row in preview.iterrows():
        cells = row.astype(str).str.strip().str.lower()
        if cells.isin(["postcode", "post code"]).any():
            return row_number
    raise ValueError(f"No header row containing 'Postcode' found in {path}")


def standardise_columns(df):
    cleaned_names = df.columns.astype(str).str.strip().str.lower().str.replace(r"\s+", " ", regex=True)
    df = df.copy()
    df.columns = [COLUMN_ALIASES.get(name, name) for name in cleaned_names]
    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"Missing columns after renaming: {missing}. Found: {list(df.columns)}")
    return df[REQUIRED_COLUMNS]


def read_bond_file(path):
    header_row = find_header_row(path)
    df = pd.read_excel(path, header=header_row, dtype=str, engine="openpyxl")
    df = standardise_columns(df)
    df["source_file"] = path.name
    return df


def load_all_files(raw_dir=RAW_DIR):
    paths = sorted(raw_dir.glob("*.xlsx"))
    if not paths:
        raise FileNotFoundError(f"No .xlsx files found in {raw_dir}")
    frames = []
    for path in paths:
        df = read_bond_file(path)
        print(f"  {path.name}: {len(df):,} rows")
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def check_no_overlapping_months(df):
    months = pd.to_datetime(df["lodgement_date"], errors="coerce").dt.to_period("M")
    files_per_month = df.assign(month=months).dropna(subset=["month"]).groupby("month")["source_file"].nunique()
    overlapping = files_per_month[files_per_month > 1]
    if not overlapping.empty:
        months_list = ", ".join(str(m) for m in overlapping.index)
        raise ValueError(f"These months appear in more than one file (would double count): {months_list}")


def record_step(report, step, before, after):
    report.append({"step": step, "rows_removed": before - after, "rows_left": after})


def clean_rows(df, report):
    df = df.copy()
    df["lodgement_date"] = pd.to_datetime(df["lodgement_date"], errors="coerce")
    df["postcode"] = pd.to_numeric(df["postcode"], errors="coerce")
    df["bedrooms"] = pd.to_numeric(df["bedrooms"], errors="coerce")
    df["weekly_rent"] = pd.to_numeric(df["weekly_rent"], errors="coerce")
    df["dwelling_type"] = df["dwelling_type"].astype(str).str.strip().str.upper()

    before = len(df)
    df = df.dropna(subset=["lodgement_date", "postcode", "weekly_rent"])
    record_step(report, "Missing date, postcode or rent", before, len(df))

    before = len(df)
    df = df.dropna(subset=["bedrooms"])
    record_step(report, "Bedrooms unknown", before, len(df))

    before = len(df)
    df = df[df["dwelling_type"].isin(DWELLING_LABELS)]
    record_step(report, "Dwelling type other/unknown/invalid", before, len(df))

    before = len(df)
    df = df[(df["bedrooms"] > 0) | (df["dwelling_type"] == "F")]
    record_step(report, "0 bedrooms but not a unit (likely garage or space)", before, len(df))

    before = len(df)
    df = df[df["weekly_rent"] >= MIN_WEEKLY_RENT]
    record_step(report, f"Weekly rent under ${MIN_WEEKLY_RENT}", before, len(df))

    before = len(df)
    df = df[df["weekly_rent"] <= MAX_WEEKLY_RENT]
    record_step(report, f"Weekly rent over ${MAX_WEEKLY_RENT:,}", before, len(df))

    df["postcode"] = df["postcode"].astype(int)
    df["bedrooms"] = df["bedrooms"].astype(int)
    df["dwelling_type"] = df["dwelling_type"].map(DWELLING_LABELS)
    return df


def add_postcode_details(df, lookup, report):
    rows_before_join = len(df)
    joined = df.merge(
        lookup[["postcode", "suburbs", "region", "in_greater_sydney"]],
        on="postcode",
        how="left",
        validate="many_to_one",
    )
    if len(joined) != rows_before_join:
        raise ValueError("Joining the postcode lookup changed the number of rows")

    before = len(joined)
    joined = joined.dropna(subset=["suburbs"])
    record_step(report, "Postcode not in ABS residential postcode list", before, len(joined))

    before = len(joined)
    joined = joined[joined["in_greater_sydney"].astype(bool)]
    record_step(report, "Outside Greater Sydney", before, len(joined))

    return joined.drop(columns=["in_greater_sydney"])


def main():
    print("Reading raw files...")
    raw = load_all_files()
    check_no_overlapping_months(raw)

    report = [{"step": "Raw rows (all NSW)", "rows_removed": 0, "rows_left": len(raw)}]
    cleaned = clean_rows(raw, report)
    lookup = pd.read_csv(LOOKUP_PATH)
    final = add_postcode_details(cleaned, lookup, report)

    final = final.sort_values(["lodgement_date", "postcode"])
    final["lodgement_date"] = final["lodgement_date"].dt.strftime("%Y-%m-%d")
    columns = ["lodgement_date", "postcode", "suburbs", "region", "dwelling_type", "bedrooms", "weekly_rent", "source_file"]
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    final[columns].to_csv(OUTPUT_PATH, index=False, compression="gzip")

    report_df = pd.DataFrame(report)
    report_df.to_csv(REPORT_PATH, index=False)

    print("\nCleaning report:")
    print(report_df.to_string(index=False))
    print(f"\nDate range: {final['lodgement_date'].min()} to {final['lodgement_date'].max()}")
    print(f"Saved {len(final):,} rows to {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size / 1_000_000:.1f} MB)")


if __name__ == "__main__":
    main()
