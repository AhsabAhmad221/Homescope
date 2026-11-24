# Sydney Rent Dashboard

**Where can a student or young worker still afford to rent in Sydney, and where have rents jumped the most since 2023?**

**Live demo:** _coming soon_

![Dashboard overview](docs/dashboard_top.png)
![Biggest rises and cheapest postcodes](docs/dashboard_charts.png)

An interactive Streamlit dashboard built on **829,285 real leases** lodged with NSW Fair Trading between January 2023 and October 2026. Unlike listing sites, these are rents people actually signed up to pay, not asking prices.

## What it does

- **Filters:** type of place, bedrooms, region and comparison period
- **Budget:** set a weekly maximum, or enter your income and use the 30% rental-stress benchmark
- **Share-house mode:** estimated equal-share cost per bedroom, for people renting a room
- **Headline insight:** median rent change between two periods, before and after inflation (ABS CPI for Sydney)
- **Chart 1:** monthly median rent with a 3-month rolling median
- **Chart 2:** the 10 postcodes with the biggest % rise, only counting postcodes with at least 30 leases in both periods
- **Chart 3:** the cheapest postcodes within your budget
- **Downloads:** every table can be exported as CSV

## Key findings

Comparing 2023 with the latest 12 months (Nov 2025 – Oct 2026), Greater Sydney:

| Property | 2023 median | Latest 12 months | Change | After inflation |
|---|---|---|---|---|
| Studio unit | $470 | $550 | +17.0% | +7.0% |
| 1-bed unit | $600 | $700 | +16.7% | +6.6% |
| 2-bed unit | $695 | $800 | +15.1% | +5.2% |
| 3-bed house | $635 | $740 | +16.5% | +6.5% |

Prices overall in Sydney (CPI) rose 9.4% over the same period, so rents have grown faster than inflation for every type above.

- **The cheapest areas are rising fastest.** The biggest 1-bed unit increases were in Bankstown (+52%), Fairfield (+38%) and St Marys (+36%). The places that used to be affordable are catching up.
- **Location matters more than size.** A 3-bed house ($740) costs less than a 2-bed unit ($800), because houses are concentrated in cheaper outer suburbs.
- **On a $600/week budget,** a 2-bed unit is within reach in 41 of 185 qualifying postcodes, almost all in the west, south-west and Central Coast. The cheapest are Tahmoor ($440), Cabramatta ($450) and Gorokan ($470).
- **Sharing helps a lot.** The equal-share cost per bedroom of a 3-bed house is about $247/week.

## How it works

```
NSW Fair Trading XLSX files ──► clean_data.py ──► data/processed/rent_clean.csv.gz ──► app.py
ABS postcode files ──► build_postcode_lookup.py ──► data/reference/postcode_lookup.csv ──┘
```

| File | Job |
|---|---|
| `build_postcode_lookup.py` | Uses ABS mesh-block files to give each postcode its suburb names, main region, and whether it is in Greater Sydney |
| `clean_data.py` | Finds the real header row in each Excel file, standardises column names, checks no month is counted twice, removes invalid rows with a report, keeps Greater Sydney and saves a compressed CSV |
| `analysis.py` | All the calculations (medians, trends, rankings, inflation), kept separate from the page so they can be tested |
| `app.py` | The Streamlit dashboard |
| `tests/test_pipeline.py` | 12 pytest tests covering cleaning rules, the postcode join, double counting and median calculations |

### Cleaning report

| Step | Rows removed | Rows left |
|---|---|---|
| Raw rows (all NSW) | | 1,241,897 |
| Missing date, postcode or rent | 15,541 | 1,226,356 |
| Bedrooms unknown | 13,319 | 1,213,037 |
| Dwelling type other/unknown/invalid | 68,950 | 1,144,087 |
| 0 bedrooms but not a unit | 857 | 1,143,230 |
| Weekly rent under $100 | 556 | 1,142,674 |
| Weekly rent over $5,000 | 517 | 1,142,157 |
| Postcode not in ABS residential list | 58 | 1,142,099 |
| Outside Greater Sydney | 312,814 | 829,285 |

The $100 and $5,000 limits catch data-entry errors (a rent typed as $5, or a monthly figure entered as weekly). They barely move the medians, because medians aren't pulled around by extreme values.

## Methodology

- **Median, not mean.** Rents have a long tail of expensive properties. The median is the middle lease, so a few luxury homes can't drag it up.
- **Every median is calculated from individual leases.** Medians are never averaged or combined, because the median of several medians is not the overall median.
- **Like-for-like.** Every figure is for one dwelling type and one bedroom count, so a change in the mix of properties can't look like a change in rent.
- **Minimum sample size.** Postcodes need at least 30 leases in a period before they are ranked, so a postcode with 3 leases can't top the chart.
- **No double counting.** The pipeline stops with an error if two files contain the same month.
- **Greater Sydney** follows the ABS Greater Capital City Statistical Area (2021), which includes the Central Coast. A postcode counts as Greater Sydney if most of its residential mesh blocks are inside it. The full list is in `data/reference/postcode_lookup.csv`.
- **Inflation** uses the ABS quarterly All Groups CPI for Sydney, averaged over each period. October 2026 uses the latest published quarter.

## Limitations

- **New leases only.** Bonds are lodged when a tenancy starts, so this shows what new tenants pay, not existing tenants' rents.
- **Not every lease is included.** Some tenancies have no bond lodged, and details are entered by agents and landlords without verification.
- **Postcode, not suburb.** Rents are recorded by postcode. Suburb names are labels for the postcode area, not separate suburb-level prices.
- **No quality information.** There's nothing on size, condition, furnishing or exact location.
- **Share-house mode is an estimate.** It splits rent equally across bedrooms. Real room rents vary with room size, ensuites and shared spaces.
- **The 30% rule is indicative.** It's a common benchmark for rental stress, not a full assessment of anyone's finances.

## Run it locally

Requires Python 3.11 or newer.

```bash
git clone https://github.com/<your-username>/nsw-rent-dashboard.git
cd nsw-rent-dashboard
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
streamlit run app.py
```

The cleaned data is included, so the app runs straight away.

### Rebuild the data from scratch (optional)

1. Download from the [NSW rental bond data page](https://www.nsw.gov.au/housing-and-construction/rental-forms-surveys-and-data/rental-bond-data) the lodgement files for **year 2023, year 2024, year 2025** and the **monthly files for January–October 2026** into `data/raw/`. Don't mix a year's annual file with that year's monthly files (the pipeline will refuse).
2. Download `MB_2021_AUST.xlsx`, `POA_2021_AUST.xlsx` and `SAL_2021_AUST.xlsx` from the [ABS ASGS allocation files page](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/access-and-downloads/allocation-files) into `data/raw/abs/`.
3. Run:

```bash
python build_postcode_lookup.py
python clean_data.py
python -m pytest
```

## Data sources and licence

- **Rental bond lodgements:** NSW Fair Trading. © State of New South Wales. For current information go to www.nsw.gov.au. Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **Postcode, suburb and Greater Sydney boundaries:** Australian Bureau of Statistics, ASGS Edition 3 (2021) allocation files, CC BY 4.0.
- **Consumer Price Index:** Australian Bureau of Statistics, Consumer Price Index Australia, quarterly All Groups CPI for Sydney, CC BY 4.0.

## Built with

Python · pandas · Plotly · Streamlit · pytest

Built by **Ahsab Ahmad** · [LinkedIn](https://www.linkedin.com/in/ahsabahmad)
