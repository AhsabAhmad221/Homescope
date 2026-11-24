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


def add_rent_measure(df, per_bedroom):
    df = df.copy()
    if per_bedroom:
        df["rent"] = df["weekly_rent"] / df["bedrooms"].clip(lower=1)
    else:
        df["rent"] = df["weekly_rent"]
    return df


def filter_rentals(df, dwelling_type, bedrooms, regions):
    mask = (df["dwelling_type"] == dwelling_type) & (df["bedroom_group"] == bedrooms)
    if regions:
        mask &= df["region"].isin(regions)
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
