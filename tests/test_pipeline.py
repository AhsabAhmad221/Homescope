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


def test_max_loan_matches_standard_mortgage_formula():
    from analysis import max_loan

    assert round(max_loan(2500, 6.75, 30)) == 385447
    assert max_loan(1000, 0, 1) == 12000


def test_buying_budget_adds_deposit_and_caps_repayments_at_30_percent():
    from analysis import buying_budget

    budget = buying_budget(annual_income=120_000, deposit=50_000, annual_rate_percent=6.0, years=30)
    assert budget["monthly_repayment"] == 3000
    assert round(budget["price"] - budget["loan"]) == 50_000


def test_reporting_period_is_read_as_a_quarter():
    from clean_sales import parse_reporting_period

    assert str(parse_reporting_period("Reporting period: January - March 2026")) == "2026Q1"
    assert str(parse_reporting_period("Reporting period: October to December 2025")) == "2025Q4"


def test_suppressed_sales_values_become_missing_with_a_band():
    from clean_sales import sales_band, to_number

    values = pd.Series(["1,234", "s", "-", "45"])
    assert to_number(values).isna().tolist() == [False, True, True, False]
    assert [sales_band(v) for v in values] == ["More than 30", "11–30", "10 or fewer", "More than 30"]


def test_same_quarter_in_two_files_is_rejected():
    from clean_sales import check_one_file_per_quarter

    with pytest.raises(ValueError, match="2025Q1"):
        check_one_file_per_quarter({"a.xlsx": pd.Period("2025Q1"), "b.xlsx": pd.Period("2025Q1")})


def test_price_rankings_need_more_than_30_sales_in_both_quarters():
    from analysis import biggest_price_rises

    sales = pd.DataFrame(
        {
            "quarter": ["2023Q1", "2026Q1", "2023Q1", "2026Q1"],
            "postcode": [2000, 2000, 2001, 2001],
            "area": ["2000 · A", "2000 · A", "2001 · B", "2001 · B"],
            "suburbs": ["A", "A", "B", "B"],
            "region": ["R"] * 4,
            "median_price": [1_000_000, 1_100_000, 500_000, 900_000],
            "sales_band": ["More than 30", "More than 30", "11–30", "More than 30"],
        }
    )
    top, _ = biggest_price_rises(sales, "2023Q1", "2026Q1")
    assert top["area"].tolist() == ["2000 · A"]
    assert top["change_percent"].round(1).tolist() == [10.0]


def test_bulk_sale_distortion_is_flagged():
    from clean_sales import flag_distorted_medians

    quarters = [f"202{y}Q1" for y in range(3, 7)]
    prices = pd.DataFrame(
        {
            "quarter": quarters,
            "postcode": [2034] * 4,
            "dwelling_type": ["Unit/townhouse (strata)"] * 4,
            "median_price": [1_150_000, 1_400_000, 1_370_000, 8_954_000],
            "lower_quartile": [958_000, 1_220_000, 1_025_000, 2_995_000],
            "upper_quartile": [1_490_000, 1_775_000, 1_910_000, 8_954_000],
        }
    )
    assert flag_distorted_medians(prices)["distorted"].tolist() == [False, False, False, True]


def test_parse_money_accepts_commas_and_dollar_signs():
    from analysis import parse_money

    assert parse_money("$120,000") == 120000
    assert parse_money("1 000") == 1000
    assert parse_money("abc") is None
    assert parse_money("-5") is None


def test_income_needed_to_buy_reverses_the_budget_calculation():
    from analysis import buying_budget, income_needed_to_buy

    budget = buying_budget(annual_income=120_000, deposit=100_000, annual_rate_percent=6.75, years=30)
    assert round(income_needed_to_buy(budget["price"], 100_000, 6.75, 30)) == 120_000
    assert income_needed_to_buy(400_000, 500_000, 6.75) == 0


def test_income_needed_to_rent_uses_the_30_percent_rule():
    from analysis import income_needed_to_rent

    assert income_needed_to_rent(600) == 104_000


def test_suburb_picker_maps_each_suburb_to_its_postcode():
    from analysis import describe_selection, suburb_options

    lookup = pd.DataFrame(
        {
            "postcode": [2200, 2037, 2800],
            "all_suburbs": ["Bankstown; Condell Park", "Forest Lodge; Glebe", "Orange"],
            "in_greater_sydney": [True, True, False],
        }
    )
    options = suburb_options(lookup)
    assert options["label"].tolist() == ["Bankstown (2200)", "Condell Park (2200)", "Forest Lodge (2037)", "Glebe (2037)"]
    postcodes, short, covers = describe_selection(options, ["Glebe (2037)", "Bankstown (2200)"])
    assert postcodes == [2037, 2200]
    assert covers[2200] == "Bankstown, Condell Park"


def test_income_tax_uses_2026_27_brackets():
    from analysis import income_tax

    assert income_tax(18_200) == 0
    assert round(income_tax(50_000)) == 5_520
    assert round(income_tax(135_000)) == 31_020
    assert round(income_tax(200_000)) == 51_370 + 4_500


def test_low_income_tax_offset_phases_out():
    from analysis import low_income_tax_offset

    assert low_income_tax_offset(30_000) == 700
    assert low_income_tax_offset(45_000) == 325
    assert low_income_tax_offset(50_000) == 250
    assert low_income_tax_offset(80_000) == 0


def test_bank_borrowing_power_takes_the_tightest_limit():
    from analysis import bank_borrowing_power

    small_deposit = bank_borrowing_power(120_000, 20_000, 6.75, 2_500)
    assert small_deposit["binding"] == "deposit (95% LVR)"
    assert round(small_deposit["loan"]) == 380_000
    assert round(small_deposit["lvr"], 2) == 0.95

    big_deposit = bank_borrowing_power(120_000, 1_000_000, 6.75, 2_500)
    assert big_deposit["binding"] == "serviceability"
    assert big_deposit["loan"] < 6 * 120_000

    no_surplus = bank_borrowing_power(60_000, 100_000, 6.75, 10_000)
    assert no_surplus["loan"] == 0


SAMPLE_DOMAIN_RESPONSE = [
    {
        "type": "PropertyListing",
        "listing": {
            "id": 2013958589,
            "priceDetails": {"displayPrice": "$550,000"},
            "media": [{"category": "Image", "url": "https://bucket-api.domain.com.au/v1/bucket/image/1"}],
            "propertyDetails": {"propertyType": "ApartmentUnitFlat", "bathrooms": 1, "bedrooms": 2, "carspaces": 1,
                                "displayableAddress": "5/12 Example Street, Bankstown"},
            "headline": "Bright two-bedroom unit",
            "listingSlug": "5-12-example-street-bankstown-nsw-2200-2013958589",
        },
    },
    {
        "type": "Project",
        "listings": [
            {"id": 1, "priceDetails": {"displayPrice": "From $520,000"}, "media": [],
             "propertyDetails": {"displayableAddress": "Lot 1, New Tower, Bankstown", "bedrooms": 1}, "listingSlug": "lot-1"},
        ],
    },
]


def test_parse_listings_handles_single_listings_and_projects():
    from listings import parse_listings

    homes = parse_listings(SAMPLE_DOMAIN_RESPONSE)
    assert [h["address"] for h in homes] == ["5/12 Example Street, Bankstown", "Lot 1, New Tower, Bankstown"]
    assert homes[0]["url"] == "https://www.domain.com.au/5-12-example-street-bankstown-nsw-2200-2013958589"
    assert homes[0]["image"].endswith("/image/1")
    assert homes[1]["image"] is None


def test_search_body_targets_one_suburb_under_the_price_limit():
    from listings import build_search_body

    body = build_search_body("Bankstown", 2200, "Unit/townhouse (strata)", 563_000.4, min_bedrooms=2)
    assert body["maxPrice"] == 563_000
    assert body["minBedrooms"] == 2
    assert body["locations"][0] == {"state": "NSW", "suburb": "Bankstown", "postCode": "2200", "includeSurroundingSuburbs": False}
    assert "ApartmentUnitFlat" in body["propertyTypes"]


def test_search_listings_gets_a_token_then_searches(monkeypatch):
    import listings

    calls = []

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            pass

        def json(self):
            return self.payload

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if url == listings.TOKEN_URL:
            return FakeResponse({"access_token": "abc"})
        return FakeResponse(SAMPLE_DOMAIN_RESPONSE)

    monkeypatch.setattr(listings.requests, "post", fake_post)
    homes = listings.search_listings("id", "secret", "Bankstown", 2200, "Unit/townhouse (strata)", 600_000)
    assert len(homes) == 2
    assert calls[0][1]["auth"] == ("id", "secret")
    assert calls[1][1]["headers"]["Authorization"] == "Bearer abc"


def test_listing_site_links_are_built_from_suburb_and_limit():
    from listings import domain_search_url, realestate_search_url

    assert domain_search_url("Bankstown", 2200, "Unit/townhouse (strata)", 565_000) == \
        "https://www.domain.com.au/sale/bankstown-nsw-2200/apartment/?price=0-565000"
    assert domain_search_url("Bass Hill", 2197, "House (non-strata)", 1_000_000) == \
        "https://www.domain.com.au/sale/bass-hill-nsw-2197/house/?price=0-1000000"
    assert realestate_search_url("Bass Hill", 2197, "House (non-strata)", 1_000_000) == \
        "https://www.realestate.com.au/buy/property-house-between-0-1000000-in-bass+hill,+nsw+2197/list-1"
