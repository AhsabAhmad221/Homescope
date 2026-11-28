# Sydney Housing Dashboard

**Where can a student or young worker still afford to rent or buy in Sydney, and where have prices jumped the most since 2023?**

**Live demo:** https://homescopensw.streamlit.app

![Renters view](docs/dashboard_top.png)
![Buyers view: borrowing power](docs/buyers_top.png)

An interactive Streamlit dashboard with two modes:

- **Rent:** built on **829,285 real leases** lodged with NSW Fair Trading between January 2023 and October 2026. These are rents people actually signed up to pay, not asking prices.
- **Buy:** built on the official quarterly **median sale prices for every Sydney postcode** from the NSW Rent and Sales Report, January–March 2023 to January–March 2026.

## What it does

| | Rent | Buy |
|---|---|---|
| Filters | Suburbs, type of place, bedrooms | Suburbs, house (non-strata) or unit/townhouse (strata) |
| Budget | Weekly maximum, or income with the 30% rental-stress rule | Income, deposit and interest rate give two limits: **comfortable** (repayments at 30% of income) and **bank's maximum** (an estimate of what a lender might approve). Or set your own price |
| Headline | Median rent change, before and after inflation | Greater Sydney median price change, before and after inflation |
| Income needed | Yearly income needed for the median rent to be 30% of income | Household income needed to buy the median with your deposit and rate, with repayments at 30% of income |
| Chart 1 | Monthly median rent with a 3-month rolling median | Greater Sydney median price by quarter |
| Chart 2 | Biggest rent rises by postcode (30+ leases in both periods) | Biggest price rises by postcode (more than 30 sales in both quarters) |
| Chart 3 | Cheapest postcodes within budget | Postcodes with a median under your price limit |
| Borrowing power | | Take-home pay (2026–27 tax), living costs and debts tested at your rate + APRA's 3% buffer, capped at 6× income and 95% loan-to-value. Shows which limit applies, monthly repayments and a lenders mortgage insurance warning above 80% |
| Homes for sale | | Live listings from the Domain API for a chosen suburb under your limit (when an API key is set), plus links to the same search on Domain and realestate.com.au |
| Extras | Share-house mode (estimated cost per bedroom) | Option to include postcodes with 11–30 sales, shown as less reliable |

**Search by suburb.** Type any of 826 Greater Sydney suburbs. Because both datasets are published by postcode, each suburb maps to its postcode, and the app says what that postcode covers (e.g. *2200 covers Bankstown, Condell Park*). Pick one suburb in Buy mode to see that postcode's own median price, trend and income needed next to Greater Sydney. Every table can be downloaded as CSV.

## Key findings

**Renting.** Comparing 2023 with the latest 12 months (Nov 2025 – Oct 2026), across Greater Sydney:

| Property | 2023 median | Latest 12 months | Change | After inflation |
|---|---|---|---|---|
| Studio unit | $470 | $550 | +17.0% | +7.0% |
| 1-bed unit | $600 | $700 | +16.7% | +6.6% |
| 2-bed unit | $695 | $800 | +15.1% | +5.2% |
| 3-bed house | $635 | $740 | +16.5% | +6.5% |

**Buying.** Comparing the Jan–Mar 2023 and Jan–Mar 2026 quarters, across Greater Sydney:

| Property | Jan–Mar 2023 | Jan–Mar 2026 | Change | After inflation |
|---|---|---|---|---|
| House (non-strata) | $1.25M | $1.55M | +24.0% | +12.3% |
| Unit/townhouse (strata) | $751k | $855k | +13.8% | +3.1% |

- **The cheapest areas are rising fastest.** The biggest 1-bed rent rises were in Bankstown (+52%), Fairfield (+38%) and St Marys (+36%). For house prices, Mount Druitt rose 47% ($665k → $980k).
- **What you'd need to earn.** Renting the median 2-bed unit ($800/week) at 30% of income takes about **$139k a year**. Buying the median Sydney unit ($855k) with a $100k deposit at 6.75% takes about **$196k a year**, and the median house ($1.55M) about **$376k**.
- **A typical young buyer is priced out of houses.** On $120k household income with a $100k deposit at 6.75%, keeping repayments at 30% of income allows a price of about $563k. No Sydney postcode has a median house price that low: the cheapest is Tahmoor at $860k. Only 8 of 101 postcodes have a median unit price under the limit, led by Fairfield ($490k), Mount Druitt ($499k) and Guildford ($506k).
- **Location matters more than size for renters.** A 3-bed house ($740) rents for less than a 2-bed unit ($800), because houses are concentrated in cheaper outer suburbs.

## How it works

```
NSW Fair Trading bond XLSX ──► clean_data.py ──► rent_clean.csv.gz ───────────────┐
DCJ Rent and Sales XLSX ─────► clean_sales.py ─► sales_*_quarterly.csv ────────────┼──► app.py
ABS postcode files ──────────► build_postcode_lookup.py ─► postcode_lookup.csv ────┘
```

| File | Job |
|---|---|
| `build_postcode_lookup.py` | Uses ABS mesh-block files to give each postcode its suburb names, main region, and whether it is in Greater Sydney |
| `clean_data.py` | Finds the real header row in each bond file, standardises columns, blocks double-counted months, removes invalid rows with a report, keeps Greater Sydney, saves a compressed CSV |
| `clean_sales.py` | Reads 13 quarterly sales tables, turns suppressed values (`s`, `-`) into sales bands, blocks duplicate quarters, flags bulk-sale distortions, keeps Greater Sydney |
| `analysis.py` | All calculations (medians, trends, rankings, inflation, tax, mortgage and borrowing maths), kept separate from the page so they can be tested |
| `listings.py` | Domain API client: OAuth sign-in, listing search, turning the response into simple records, and search links for Domain and realestate.com.au |
| `app.py` | The Streamlit dashboard |
| `tests/test_pipeline.py` | 30 pytest tests (the Domain API is simulated, so tests run offline) |

### Data quality

**Rent cleaning report**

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

**Sales: bulk-sale distortions.** Some official postcode medians are distorted by bulk sales, where a whole building sells in one deal and every unit is recorded at the full price. Coogee units in the Jan–Mar 2026 quarter show a median of $8.95M, equal to the upper quartile, from 184 sales against a usual 55–85. The pipeline flags a postcode-quarter when its median is more than 60% above or 40% below that postcode's usual level, or exactly equals a quartile. 17 of 4,942 published medians were flagged and left out of rankings.

## Methodology

- **Median, not mean.** Prices have a long tail. The median is the middle value, so a few luxury properties can't drag it up.
- **Never a median of medians.** Rent medians are calculated from individual leases. Sales come as official medians, so quarters are never combined: one quarter is compared with another.
- **Like-for-like.** Rents compare one dwelling type and bedroom count. Sales compare houses with houses and units with units. Default comparisons use the same quarter in different years to avoid seasonal effects.
- **Minimum sample size.** Postcodes need 30+ leases, or more than 30 sales, before they are ranked.
- **No double counting.** Both pipelines stop with an error if a month or quarter appears in two files.
- **Greater Sydney** follows the ABS Greater Capital City Statistical Area (2021), which includes the Central Coast.
- **Inflation** uses the ABS quarterly All Groups CPI for Sydney.
- **Comfortable limit.** Monthly repayments are capped at 30% of gross household income. The loan is the amount those repayments cover over 30 years at the chosen rate (default 6.75%, about the average owner-occupier variable rate in November 2026), plus the deposit.
- **Bank's maximum (estimate).** The lowest of three limits: (1) serviceability, meaning take-home pay after 2026–27 income tax, the low income tax offset and the 2% Medicare levy, minus living costs, loan repayments and 3.8% of credit card limits, tested at the rate plus APRA's 3 percentage-point buffer; (2) 6× gross income, because APRA limits loans at a debt-to-income ratio of 6 or more to 20% of new lending; (3) 95% of the price.

## Limitations

**Rent**
- Covers new leases only, so it shows what new tenants pay, not existing tenants' rents.
- Not every tenancy has a bond lodged, and details are entered by agents and landlords without verification.
- Share-house mode is an estimate: it splits rent equally across bedrooms.

**Buy**
- No bedroom counts. "Strata" mixes 1-bed units and 3-bed townhouses, and some Torrens-title townhouses count as non-strata.
- Sales data is published about six months after the quarter ends.
- Single-quarter postcode medians are volatile, because they depend on which properties happened to sell.
- Both budget figures are indicative, not financial advice. The bank estimate uses your own living-cost figure (lenders use their own benchmarks), treats all income as salary, ignores the Medicare levy low-income reduction, and leaves out stamp duty, fees and lenders mortgage insurance.

**Both**
- Data is by postcode, not suburb. Suburb names are labels for the postcode area.
- No information on size, condition or exact location.

## Live listings from Domain (optional)

Without a key, the app shows buttons that open Domain and realestate.com.au already filtered to the suburb, property type and price limit. To show live listings inside the app:

1. Register at [developer.domain.com.au](https://developer.domain.com.au), create a project, and add the **Agents & Listings** API package.
2. Create an **OAuth client** (client credentials) and copy the client ID and secret.
3. Locally: copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and paste them in. That file is gitignored, so never commit it.
4. On Streamlit Community Cloud: paste the same two lines into the app's **Settings → Secrets**.

Before making live listings public, check Domain's API terms. They ask for a "powered by Domain" logo, usage stats reported back to Domain, and no paywall or login in front of agent contact details. They also advise against storing listing data, so the app only caches results in memory for 10 minutes.

## Run it locally

Requires Python 3.11 or newer.

```bash
git clone https://github.com/AhsabAhmad221/Homescope.git
cd Homescope
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
streamlit run app.py
```

The processed data is included, so the app runs straight away.

### Rebuild the data from scratch (optional)

1. **Rent:** from the [NSW rental bond data page](https://www.nsw.gov.au/housing-and-construction/rental-forms-surveys-and-data/rental-bond-data), download the lodgement files for **year 2023, 2024, 2025** and the **monthly files for January–October 2026** into `data/raw/`.
2. **Sales:** from the [Rent and Sales Report page](https://dcj.nsw.gov.au/about-us/families-and-communities-statistics/housing-rent-and-sales/rent-and-sales-report.html) and [previous reports](https://dcj.nsw.gov.au/about-us/families-and-communities-statistics/housing-rent-and-sales/previous-rent-and-sales-reports.html), download the **sales tables** for every quarter from March 2023 to March 2026 into `data/raw/dcj/`.
3. **Postcodes:** from the [ABS allocation files page](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/access-and-downloads/allocation-files), download `MB_2021_AUST.xlsx`, `POA_2021_AUST.xlsx` and `SAL_2021_AUST.xlsx` into `data/raw/abs/`.
4. Run:

```bash
python build_postcode_lookup.py
python clean_data.py
python clean_sales.py
python -m pytest
```

## Data sources and licences

- **Rental bond lodgements:** NSW Fair Trading. © State of New South Wales. For current information go to www.nsw.gov.au. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- **Sale prices:** NSW Rent and Sales Report, © State of New South Wales (Department of Communities and Justice), [copyright notice](https://dcj.nsw.gov.au/statements/copyright-and-disclaimer.html), CC BY 4.0. Tables for March 2023 – March 2026 quarters, accessed November 2026. Modified: suppressed values recoded as sales bands, and bulk-sale distortions flagged.
- **Postcodes, suburbs and Greater Sydney boundaries:** Australian Bureau of Statistics, ASGS Edition 3 (2021) allocation files, CC BY 4.0.
- **Consumer Price Index:** Australian Bureau of Statistics, Consumer Price Index Australia, quarterly All Groups CPI for Sydney, CC BY 4.0.

This project is not affiliated with or endorsed by the NSW Government.

## Built with

Python · pandas · Plotly · Streamlit · pytest

Built by **Ahsab Ahmad** · [LinkedIn](https://www.linkedin.com/in/ahsabahmad)
