import re
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw/dcj")
LOOKUP_PATH = Path("data/reference/postcode_lookup.csv")
POSTCODE_OUTPUT = Path("data/processed/sales_postcode_quarterly.csv")
SYDNEY_OUTPUT = Path("data/processed/sales_greater_sydney_quarterly.csv")

HIGH_RATIO = 1.6
LOW_RATIO = 0.6

DWELLING_LABELS = {"Non Strata": "House (non-strata)", "Strata": "Unit/townhouse (strata)"}
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"], start=1
)}


def parse_reporting_period(text):
    words = re.findall(r"[A-Za-z]+|\d{4}", str(text).lower())
    months = [MONTHS[w] for w in words if w in MONTHS]
    years = [int(w) for w in words if w.isdigit()]
    if not months or not years:
        raise ValueError(f"Can't read the reporting period from: {text!r}")
    return pd.Period(year=years[-1], month=months[-1], freq="M").asfreq("Q")


def to_number(values):
    cleaned = values.astype(str).str.replace(",", "", regex=False).str.strip()
    return pd.to_numeric(cleaned, errors="coerce")


def sales_band(raw_count):
    raw = str(raw_count).strip()
    if raw == "-":
        return "10 or fewer"
    if raw == "s":
        return "11–30"
    return "More than 30"


def find_header_row(sheet, first_column_name):
    for row_number, row in sheet.iterrows():
        if str(row.iloc[0]).strip() == first_column_name:
            return row_number
    raise ValueError(f"No header row starting with {first_column_name!r}")


def read_sheet(path, sheet_name, first_column_name):
    raw = pd.read_excel(path, sheet_name=sheet_name, header=None, dtype=str, engine="openpyxl")
    quarter = parse_reporting_period(raw.iloc[1, 0])
    header_row = find_header_row(raw, first_column_name)
    table = raw.iloc[header_row + 1:].copy()
    table.columns = [str(c).split("\n")[0].strip() for c in raw.iloc[header_row]]
    return quarter, table


def tidy_prices(table, quarter, dwelling_column):
    tidy = pd.DataFrame(
        {
            "quarter": str(quarter),
            "quarter_end": quarter.end_time.date(),
            "dwelling_type": table[dwelling_column].map(DWELLING_LABELS),
            "median_price": to_number(table["Median Sales Price"]) * 1000,
            "lower_quartile": to_number(table["First Quartile Sales Price"]) * 1000,
            "upper_quartile": to_number(table["Third Quartile Sales Price"]) * 1000,
            "sales": to_number(table["Sales"]),
            "sales_band": table["Sales"].map(sales_band),
        }
    )
    return tidy


def read_postcode_prices(path):
    quarter, table = read_sheet(path, "Postcode", "Postcode")
    tidy = tidy_prices(table, quarter, "Dwelling Type")
    tidy.insert(2, "postcode", to_number(table["Postcode"]))
    return quarter, tidy


def read_greater_sydney_prices(path):
    quarter, table = read_sheet(path, "LGA", "Greater Metropolitan Region (GMR)")
    is_sydney_total = (
        (table["Greater Metropolitan Region (GMR)"] == "Total")
        & (table["Greater Sydney"] == "Greater Sydney")
        & (table["Rings"] == "Total")
        & (table["Local Government Area (LGA)"] == "Total")
    )
    rows = table[is_sydney_total]
    if rows.empty:
        raise ValueError(f"No Greater Sydney total rows in {path.name}")
    return tidy_prices(rows, quarter, "DwellingType")


def flag_distorted_medians(prices):
    prices = prices.copy()
    typical = prices.groupby(["postcode", "dwelling_type"])["median_price"].transform("median")
    ratio = prices["median_price"] / typical
    equals_quartile = (prices["median_price"] == prices["upper_quartile"]) | (prices["median_price"] == prices["lower_quartile"])
    prices["distorted"] = prices["median_price"].notna() & ((ratio > HIGH_RATIO) | (ratio < LOW_RATIO) | equals_quartile)
    return prices


def check_one_file_per_quarter(quarters_by_file):
    seen = {}
    for file_name, quarter in quarters_by_file.items():
        if quarter in seen:
            raise ValueError(f"{quarter} appears in both {seen[quarter]} and {file_name}")
        seen[quarter] = file_name


def main():
    paths = sorted(RAW_DIR.glob("*.xlsx"))
    if not paths:
        raise FileNotFoundError(f"No .xlsx files found in {RAW_DIR}")

    quarters_by_file, postcode_frames, sydney_frames = {}, [], []
    for path in paths:
        quarter, prices = read_postcode_prices(path)
        quarters_by_file[path.name] = quarter
        postcode_frames.append(prices)
        sydney_frames.append(read_greater_sydney_prices(path))
        print(f"  {path.name}: {quarter}")
    check_one_file_per_quarter(quarters_by_file)

    prices = pd.concat(postcode_frames, ignore_index=True)
    rows_read = len(prices)
    prices = prices.dropna(subset=["dwelling_type", "postcode"])
    prices["postcode"] = prices["postcode"].astype(int)

    lookup = pd.read_csv(LOOKUP_PATH)
    sydney_postcodes = lookup[lookup["in_greater_sydney"]][["postcode", "suburbs", "region"]]
    prices = prices.merge(sydney_postcodes, on="postcode", how="inner", validate="many_to_one")

    duplicates = prices.duplicated(subset=["quarter", "postcode", "dwelling_type"])
    if duplicates.any():
        raise ValueError("A postcode appears twice for the same quarter and dwelling type")

    prices = flag_distorted_medians(prices)
    prices = prices.sort_values(["quarter", "postcode", "dwelling_type"])
    POSTCODE_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    prices.to_csv(POSTCODE_OUTPUT, index=False)

    sydney = pd.concat(sydney_frames, ignore_index=True).dropna(subset=["dwelling_type"]).sort_values(["quarter", "dwelling_type"])
    sydney.to_csv(SYDNEY_OUTPUT, index=False)

    has_median = prices["median_price"].notna()
    reliable = prices["sales_band"] == "More than 30"
    print(f"\nRows read (all NSW, incl. 'Total' dwelling type): {rows_read:,}")
    print(f"Greater Sydney postcode rows kept: {len(prices):,}")
    print(f"  with a published median: {has_median.sum():,}")
    print(f"  with more than 30 sales: {reliable.sum():,}")
    print(f"  flagged as distorted (likely bulk or multi-property sales): {prices['distorted'].sum():,}")
    print(f"Quarters: {prices['quarter'].min()} to {prices['quarter'].max()}")
    print(f"Saved {POSTCODE_OUTPUT} and {SYDNEY_OUTPUT}")


if __name__ == "__main__":
    main()
