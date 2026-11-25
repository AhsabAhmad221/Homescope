import pandas as pd

MIN_LEASES = 30
RENT_STRESS_SHARE = 0.30
BEDROOM_GROUPS = ["Studio", "1", "2", "3", "4", "5+"]


def bedroom_group(bedrooms):
    if bedrooms == 0:
        return "Studio"
    if bedrooms >= 5:
        return "5+"
    return str(bedrooms)


def prepare_rent_data(df):
    df = df.copy()
    df["lodgement_date"] = pd.to_datetime(df["lodgement_date"])
    df["month"] = df["lodgement_date"].dt.to_period("M").dt.to_timestamp()
    df["bedroom_group"] = df["bedrooms"].map(bedroom_group)
    main_suburb = df["suburbs"].str.split(",").str[0].str.replace(r" \+\d+ more$", "", regex=True)
    df["area"] = df["postcode"].astype(str) + " · " + main_suburb
    return df


def prepare_sales_data(sales):
    sales = sales.copy()
    main_suburb = sales["suburbs"].str.split(",").str[0].str.replace(r" \+\d+ more$", "", regex=True)
    sales["area"] = sales["postcode"].astype(str) + " · " + main_suburb
    sales["quarter_label"] = pd.PeriodIndex(sales["quarter"], freq="Q").strftime("%b %Y quarter")
    return sales


def quarter_name(quarter):
    period = pd.Period(quarter, freq="Q")
    return f"{period.start_time:%b}–{period.end_time:%b %Y}"


def add_rent_measure(df, per_bedroom):
    df = df.copy()
    if per_bedroom:
        df["rent"] = df["weekly_rent"] / df["bedrooms"].clip(lower=1)
    else:
        df["rent"] = df["weekly_rent"]
    return df


def filter_rentals(df, dwelling_type, bedrooms, postcodes):
    mask = (df["dwelling_type"] == dwelling_type) & (df["bedroom_group"] == bedrooms)
    if postcodes:
        mask &= df["postcode"].isin(postcodes)
    return df[mask]


def build_periods(df):
    latest_month = df["month"].max()
    latest_start = latest_month - pd.DateOffset(months=11)
    periods = {}
    for year in sorted(df["month"].dt.year.unique()):
        year_start = pd.Timestamp(year=year, month=1, day=1)
        year_end = pd.Timestamp(year=year, month=12, day=1)
        if year_end <= latest_month:
            periods[str(year)] = (year_start, year_end)
    latest_label = f"Latest 12 months ({latest_start:%b %Y} – {latest_month:%b %Y})"
    periods[latest_label] = (latest_start, latest_month)
    return periods


def rows_in_period(df, period):
    start, end = period
    return df[(df["month"] >= start) & (df["month"] <= end)]


def period_median(df, period):
    rows = rows_in_period(df, period)
    return rows["rent"].median(), len(rows)


def percent_change(old, new):
    return (new / old - 1) * 100


def monthly_trend(df, window_months=3):
    months = sorted(df["month"].unique())
    records = []
    for month in months:
        this_month = df[df["month"] == month]
        window_start = month - pd.DateOffset(months=window_months - 1)
        window = df[(df["month"] >= window_start) & (df["month"] <= month)]
        has_full_window = window_start >= months[0]
        records.append(
            {
                "month": month,
                "median_rent": this_month["rent"].median(),
                "leases": len(this_month),
                "rolling_median": window["rent"].median() if has_full_window else None,
                "rolling_leases": len(window),
            }
        )
    return pd.DataFrame(records)


def medians_by_area(df, period):
    rows = rows_in_period(df, period)
    summary = rows.groupby(["area", "suburbs", "region"], as_index=False).agg(
        median_rent=("rent", "median"), leases=("rent", "size")
    )
    return summary


def biggest_increases(df, base_period, compare_period, min_leases=MIN_LEASES, top_n=10):
    before = medians_by_area(df, base_period)
    after = medians_by_area(df, compare_period)
    both = before.merge(after, on=["area", "suburbs", "region"], suffixes=("_before", "_after"))
    both = both[(both["leases_before"] >= min_leases) & (both["leases_after"] >= min_leases)].copy()
    both["change_dollars"] = both["median_rent_after"] - both["median_rent_before"]
    both["change_percent"] = percent_change(both["median_rent_before"], both["median_rent_after"])
    both = both.sort_values("change_percent", ascending=False)
    return both.head(top_n), both


def affordable_areas(df, period, budget, min_leases=MIN_LEASES):
    summary = medians_by_area(df, period)
    reliable = summary[summary["leases"] >= min_leases]
    affordable = reliable[reliable["median_rent"] <= budget].sort_values("median_rent")
    return affordable, len(reliable)


def cpi_for_period(cpi, period):
    start, end = period
    months = pd.period_range(start, end, freq="M")
    quarters = [str(m.asfreq("Q")).replace("Q", "-Q") for m in months]
    index_by_quarter = cpi.set_index("quarter")["cpi_index"]
    latest_quarter = index_by_quarter.index.max()
    values = [index_by_quarter.get(q, index_by_quarter[latest_quarter]) for q in quarters]
    return sum(values) / len(values)


def real_percent_change(nominal_percent, inflation_percent):
    return ((1 + nominal_percent / 100) / (1 + inflation_percent / 100) - 1) * 100


def suburb_options(lookup):
    sydney = lookup[lookup["in_greater_sydney"]].copy()
    sydney["suburb"] = sydney["all_suburbs"].str.split("; ")
    options = sydney.explode("suburb")[["suburb", "postcode", "all_suburbs"]]
    options["label"] = options["suburb"] + " (" + options["postcode"].astype(str) + ")"
    return options.sort_values(["suburb", "postcode"]).reset_index(drop=True)


def describe_selection(options, labels):
    chosen = options[options["label"].isin(labels)]
    names = chosen["suburb"].tolist()
    short = ", ".join(names[:3]) + (f" +{len(names) - 3} more" if len(names) > 3 else "")
    postcodes = sorted(chosen["postcode"].unique())
    covers = {pc: group["all_suburbs"].iloc[0].replace("; ", ", ") for pc, group in chosen.groupby("postcode")}
    return postcodes, short, covers


def max_loan(monthly_repayment, annual_rate_percent, years=30):
    months = years * 12
    monthly_rate = annual_rate_percent / 100 / 12
    if monthly_rate == 0:
        return monthly_repayment * months
    return monthly_repayment * (1 - (1 + monthly_rate) ** -months) / monthly_rate


def buying_budget(annual_income, deposit, annual_rate_percent, years=30, share=RENT_STRESS_SHARE):
    monthly_repayment = annual_income / 12 * share
    loan = max_loan(monthly_repayment, annual_rate_percent, years)
    return {"monthly_repayment": monthly_repayment, "loan": loan, "price": loan + deposit}


def filter_sales(sales, dwelling_type, postcodes, include_low_sales):
    mask = (sales["dwelling_type"] == dwelling_type) & sales["median_price"].notna() & ~sales["distorted"]
    if postcodes:
        mask &= sales["postcode"].isin(postcodes)
    if not include_low_sales:
        mask &= sales["sales_band"] == "More than 30"
    return sales[mask]


def biggest_price_rises(sales, base_quarter, compare_quarter, top_n=10):
    columns = ["postcode", "area", "suburbs", "region", "median_price", "sales_band"]
    before = sales[sales["quarter"] == base_quarter][columns]
    after = sales[sales["quarter"] == compare_quarter][columns]
    both = before.merge(after, on=["postcode", "area", "suburbs", "region"], suffixes=("_before", "_after"))
    both = both[(both["sales_band_before"] == "More than 30") & (both["sales_band_after"] == "More than 30")].copy()
    both["change_dollars"] = both["median_price_after"] - both["median_price_before"]
    both["change_percent"] = percent_change(both["median_price_before"], both["median_price_after"])
    both = both.sort_values("change_percent", ascending=False)
    return both.head(top_n), both


def affordable_sales(sales, quarter, max_price):
    in_quarter = sales[sales["quarter"] == quarter]
    affordable = in_quarter[in_quarter["median_price"] <= max_price].sort_values("median_price")
    return affordable, len(in_quarter)


def parse_money(text):
    cleaned = str(text).replace("$", "").replace(",", "").replace(" ", "").strip()
    if not cleaned:
        return None
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if value >= 0 else None


def monthly_repayment(loan, annual_rate_percent, years=30):
    months = years * 12
    monthly_rate = annual_rate_percent / 100 / 12
    if loan <= 0:
        return 0.0
    if monthly_rate == 0:
        return loan / months
    return loan * monthly_rate / (1 - (1 + monthly_rate) ** -months)


def income_needed_to_buy(price, deposit, annual_rate_percent, years=30, share=RENT_STRESS_SHARE):
    repayment = monthly_repayment(price - deposit, annual_rate_percent, years)
    return repayment * 12 / share


def income_needed_to_rent(weekly_rent, share=RENT_STRESS_SHARE):
    return weekly_rent / share * 52


TAX_BRACKETS_2026_27 = [(18_200, 0.0), (45_000, 0.15), (135_000, 0.30), (190_000, 0.37), (float("inf"), 0.45)]
MEDICARE_LEVY = 0.02
ASSESSMENT_BUFFER = 3.0
DTI_CAP = 6.0
MAX_LVR = 0.95
CARD_LIMIT_MONTHLY_SHARE = 0.038


def income_tax(gross_income, brackets=TAX_BRACKETS_2026_27):
    tax, lower = 0.0, 0.0
    for upper, rate in brackets:
        if gross_income > lower:
            tax += (min(gross_income, upper) - lower) * rate
        lower = upper
    return tax


def low_income_tax_offset(gross_income):
    if gross_income <= 37_500:
        return 700.0
    if gross_income <= 45_000:
        return 700 - (gross_income - 37_500) * 0.05
    if gross_income <= 66_667:
        return max(0.0, 325 - (gross_income - 45_000) * 0.015)
    return 0.0


def take_home_pay(gross_income):
    tax = max(0.0, income_tax(gross_income) - low_income_tax_offset(gross_income))
    return gross_income - tax - gross_income * MEDICARE_LEVY


def bank_borrowing_power(gross_income, deposit, annual_rate_percent, living_expenses_monthly,
                         debt_repayments_monthly=0, credit_card_limits=0, years=30):
    card_repayments = credit_card_limits * CARD_LIMIT_MONTHLY_SHARE
    surplus = take_home_pay(gross_income) / 12 - living_expenses_monthly - debt_repayments_monthly - card_repayments
    limits = {
        "serviceability": max_loan(surplus, annual_rate_percent + ASSESSMENT_BUFFER, years) if surplus > 0 else 0.0,
        "debt-to-income cap": max(0.0, DTI_CAP * gross_income - credit_card_limits),
        "deposit (95% LVR)": deposit * MAX_LVR / (1 - MAX_LVR),
    }
    binding = min(limits, key=limits.get)
    loan = limits[binding]
    price = loan + deposit
    repayment = monthly_repayment(loan, annual_rate_percent, years)
    return {
        "loan": loan,
        "price": price,
        "binding": binding,
        "limits": limits,
        "monthly_surplus": surplus,
        "monthly_repayment": repayment,
        "repayment_share": repayment * 12 / gross_income if gross_income else 0.0,
        "lvr": loan / price if price else 0.0,
    }
