import pandas as pd
import pytest

from analysis import add_rent_measure, biggest_increases, monthly_trend, period_median, prepare_rent_data
from clean_data import (
    add_postcode_details,
    check_no_overlapping_months,
    clean_rows,
    find_header_row,
    standardise_columns,
)


def raw_rows(rents, dwelling="F", bedrooms="2", postcode="2037", date="2024-03-05"):
    return pd.DataFrame(
        {
            "lodgement_date": [date] * len(rents),
            "postcode": [postcode] * len(rents),
            "dwelling_type": [dwelling] * len(rents),
            "bedrooms": [bedrooms] * len(rents),
            "weekly_rent": [str(r) for r in rents],
            "source_file": ["test.xlsx"] * len(rents),
        }
    )


def test_find_header_row_skips_title_rows(tmp_path):
    path = tmp_path / "bond.xlsx"
    sheet = pd.DataFrame(
        [
            ["NSW Fair Trading", None, None, None, None],
            [None, None, None, None, None],
            ["Lodgement Date", "Postcode", "Dwelling Type", "Bedrooms", "Weekly Rent"],
            ["2024-01-01", 2000, "F", "1", "600"],
        ]
    )
    sheet.to_excel(path, header=False, index=False)
    assert find_header_row(path) == 2


def test_standardise_columns_handles_different_spellings():
    df = pd.DataFrame(columns=["Lodgement  Date", " POSTCODE", "Dwelling Type", "Number of Bedrooms", "Weekly Rent"])
    assert list(standardise_columns(df).columns) == ["lodgement_date", "postcode", "dwelling_type", "bedrooms", "weekly_rent"]


def test_standardise_columns_fails_loudly_when_a_column_is_missing():
    df = pd.DataFrame(columns=["Lodgement Date", "Postcode", "Bedrooms", "Weekly Rent"])
    with pytest.raises(ValueError, match="dwelling_type"):
        standardise_columns(df)


def test_rent_bounds_remove_and_report_outliers():
    report = []
    cleaned = clean_rows(raw_rows([50, 99, 100, 650, 5000, 5001, "U"]), report)
    assert cleaned["weekly_rent"].tolist() == [100, 650, 5000]
    removed = {row["step"]: row["rows_removed"] for row in report}
    assert removed["Weekly rent under $100"] == 2
    assert removed["Weekly rent over $5,000"] == 1
    assert removed["Missing date, postcode or rent"] == 1


def test_studios_kept_only_for_units():
    report = []
    rows = pd.concat([raw_rows([500], dwelling="F", bedrooms="0"), raw_rows([500], dwelling="H", bedrooms="0")])
    cleaned = clean_rows(rows, report)
    assert cleaned["dwelling_type"].tolist() == ["Unit/flat"]


def test_overlapping_files_are_rejected():
    annual = raw_rows([600], date="2025-03-10").assign(source_file="year_2025.xlsx")
    monthly = raw_rows([650], date="2025-03-20").assign(source_file="march_2025.xlsx")
    with pytest.raises(ValueError, match="2025-03"):
        check_no_overlapping_months(pd.concat([annual, monthly]))


def test_postcode_join_keeps_row_count_and_filters_to_sydney():
    report = []
    rows = clean_rows(pd.concat([raw_rows([600], postcode="2037"), raw_rows([400], postcode="2800")]), report)
    lookup = pd.DataFrame(
        {
            "postcode": [2037, 2800],
            "suburbs": ["Glebe, Forest Lodge", "Orange"],
            "region": ["Sydney - City and Inner South", "Central West"],
            "in_greater_sydney": [True, False],
        }
    )
    result = add_postcode_details(rows, lookup, report)
    assert result["postcode"].tolist() == [2037]


def test_postcode_join_rejects_duplicate_postcodes_in_lookup():
    rows = clean_rows(raw_rows([600], postcode="2037"), [])
    lookup = pd.DataFrame(
        {
            "postcode": [2037, 2037],
            "suburbs": ["Glebe", "Forest Lodge"],
            "region": ["x", "x"],
            "in_greater_sydney": [True, True],
        }
    )
    with pytest.raises(pd.errors.MergeError):
        add_postcode_details(rows, lookup, [])


def analysis_rows(rents_by_postcode):
    records = []
    for postcode, month, rents in rents_by_postcode:
        for rent in rents:
            records.append(
                {
                    "lodgement_date": f"{month}-15",
                    "postcode": postcode,
                    "suburbs": f"Suburb {postcode}",
                    "region": "Test region",
                    "dwelling_type": "Unit/flat",
                    "bedrooms": 2,
                    "weekly_rent": rent,
                }
            )
    return add_rent_measure(prepare_rent_data(pd.DataFrame(records)), per_bedroom=False)


def test_median_uses_every_lease_not_a_median_of_medians():
    df = analysis_rows([(2000, "2024-01", [100, 100, 100]), (2001, "2024-01", [500])])
    period = (pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-01"))
    median, leases = period_median(df, period)
    assert median == 100
    assert leases == 4
    median_of_medians = pd.Series([100, 500]).median()
    assert median != median_of_medians


def test_rolling_median_pools_raw_leases():
    df = analysis_rows([(2000, "2024-01", [100]), (2000, "2024-02", [200, 200, 200]), (2000, "2024-03", [900])])
    trend = monthly_trend(df)
    assert trend.loc[trend["month"] == "2024-03-01", "rolling_median"].item() == 200


def test_small_postcodes_are_left_out_of_rankings():
    df = analysis_rows(
        [
            (2000, "2023-06", [400] * 30),
            (2000, "2024-06", [440] * 30),
            (2001, "2023-06", [300] * 3),
            (2001, "2024-06", [600] * 3),
        ]
    )
    base = (pd.Timestamp("2023-01-01"), pd.Timestamp("2023-12-01"))
    later = (pd.Timestamp("2024-01-01"), pd.Timestamp("2024-12-01"))
    top, _ = biggest_increases(df, base, later, min_leases=30)
    assert top["area"].tolist() == ["2000 · Suburb 2000"]
    assert top["change_percent"].round(1).tolist() == [10.0]


def test_share_house_mode_divides_by_bedrooms_and_keeps_studios_whole():
    df = pd.DataFrame({"weekly_rent": [900, 500], "bedrooms": [3, 0]})
    assert add_rent_measure(df, per_bedroom=True)["rent"].tolist() == [300, 500]
