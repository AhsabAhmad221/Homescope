import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analysis import (
    BEDROOM_GROUPS,
    MIN_LEASES,
    RENT_STRESS_SHARE,
    add_rent_measure,
    affordable_areas,
    biggest_increases,
    build_periods,
    cpi_for_period,
    filter_rentals,
    monthly_trend,
    percent_change,
    period_median,
    prepare_rent_data,
    real_percent_change,
)

DATA_PATH = "data/processed/rent_clean.csv.gz"
CPI_PATH = "data/reference/cpi_sydney_quarterly.csv"
ACCENT = "#2a78d6"
MUTED = "#a3a19b"
GRID = "rgba(128,128,128,0.18)"

st.set_page_config(page_title="Sydney Rent Dashboard", page_icon="🏠", layout="wide")


@st.cache_data
def load_data():
    rents = prepare_rent_data(pd.read_csv(DATA_PATH))
    cpi = pd.read_csv(CPI_PATH)
    return rents, cpi


def money(value):
    return f"${value:,.0f}"


def short_count(n):
    return f"{n / 1000:.0f}k" if n >= 10_000 else f"{n:,}"


def style_figure(fig, height, horizontal_bars=False):
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=10, t=10, b=10),
        hoverlabel=dict(font_size=13),
        bargap=0.25,
    )
    fig.update_xaxes(showgrid=False, linecolor=GRID)
    fig.update_yaxes(gridcolor=GRID, gridwidth=1, zeroline=False, showgrid=not horizontal_bars)
    return fig


rents, cpi = load_data()
periods = build_periods(rents)
period_labels = list(periods)
latest_label = period_labels[-1]

with st.sidebar:
    st.header("What are you looking for?")
    dwelling_type = st.selectbox("Type of place", ["Unit/flat", "House", "Townhouse/terrace"])
    available_bedrooms = [b for b in BEDROOM_GROUPS if b in rents.loc[rents["dwelling_type"] == dwelling_type, "bedroom_group"].unique()]
    bedrooms = st.selectbox("Bedrooms", available_bedrooms, index=available_bedrooms.index("2") if "2" in available_bedrooms else 0)
    all_regions = sorted(rents["region"].unique())
    regions = st.multiselect("Regions (leave empty for all of Greater Sydney)", all_regions)

    per_bedroom = st.toggle("Estimated equal-share cost per bedroom", value=False)
    if per_bedroom:
        st.caption(
            "Assumes rent is split equally across bedrooms. Actual room rents vary with room size, "
            "ensuites and shared spaces. Studios show their full rent."
        )

    st.header("Your budget")
    budget_mode = st.radio("Set my budget by", ["Weekly amount", "My income (30% rule)"], horizontal=True)
    budget_unit = "per person" if per_bedroom else "per week"
    if budget_mode == "My income (30% rule)":
        income = st.number_input("Weekly income before tax ($)", min_value=0, max_value=10_000, value=1_000, step=50)
        budget = income * RENT_STRESS_SHARE
        st.caption(
            f"Spending more than 30% of income on rent is a common benchmark for rental stress. "
            f"Your budget: **{money(budget)} {budget_unit}**. Indicative only, not financial advice."
        )
    else:
        budget = st.slider(f"Max rent {budget_unit} ($)", min_value=100, max_value=2_500, value=600, step=10)

    st.header("Compare")
    base_label = st.selectbox("From", period_labels[:-1], index=0)
    later_options = [p for p in period_labels if period_labels.index(p) > period_labels.index(base_label)]
    compare_label = st.selectbox("To", later_options, index=len(later_options) - 1)

selection = add_rent_measure(filter_rentals(rents, dwelling_type, bedrooms, regions), per_bedroom)
bedroom_text = {"Studio": "studio", "5+": "5+ bedroom"}.get(bedrooms, f"{bedrooms}-bed")
place = f"{bedroom_text} {dwelling_type.lower()}"
area_text = ", ".join(regions) if regions else "Greater Sydney"
rent_word = "cost per bedroom" if per_bedroom else "rent"

st.title("Where can you still afford to rent in Sydney?")
st.caption(
    "Median weekly rent on new leases, from NSW Fair Trading rental bond lodgements "
    f"(Jan 2023 – {rents['month'].max():%b %Y}). Figures are estimates based on bonds lodged at the start of a tenancy."
)

if selection.empty:
    st.warning("No leases match these filters. Try another type of place, bedroom count or region.")
    st.stop()

base_median, base_leases = period_median(selection, periods[base_label])
compare_median, compare_leases = period_median(selection, periods[compare_label])

st.subheader(f"{place[0].upper() + place[1:]} · {area_text}")
if base_leases < MIN_LEASES or compare_leases < MIN_LEASES:
    st.warning(f"Too few leases to compare reliably ({base_leases} in {base_label}, {compare_leases} in {compare_label}).")
else:
    nominal = percent_change(base_median, compare_median)
    inflation = percent_change(cpi_for_period(cpi, periods[base_label]), cpi_for_period(cpi, periods[compare_label]))
    real = real_percent_change(nominal, inflation)
    direction = "rose" if nominal >= 0 else "fell"
    st.info(
        f"Median {rent_word} for a {place} in {area_text} {direction} **{abs(nominal):.1f}%**, "
        f"from **{money(base_median)}** to **{money(compare_median)}** a week ({base_label} → {compare_label}). "
        f"Prices overall in Sydney (CPI) rose {inflation:.1f}% over the same time, "
        f"so after inflation rents {'rose' if real >= 0 else 'fell'} {abs(real):.1f}%."
    )
    col1, col2, col3, col4 = st.columns(4)
    col1.metric(f"Median {rent_word}, {compare_label.split(' (')[0].lower()}", money(compare_median),
                f"{money(compare_median - base_median)} vs {base_label.split(' (')[0]}", delta_color="inverse")
    col2.metric("Change", f"{nominal:+.1f}%")
    col3.metric("Change after inflation", f"{real:+.1f}%")
    col4.metric("Leases behind these medians", f"{short_count(base_leases)} → {short_count(compare_leases)}",
                help=f"{base_leases:,} leases in {base_label}, {compare_leases:,} in {compare_label}")

st.divider()
st.subheader(f"1. How the median {rent_word} has moved")
trend = monthly_trend(selection)
fig = go.Figure()
fig.add_trace(go.Scatter(
    x=trend["month"], y=trend["median_rent"], name="Monthly median",
    mode="lines+markers", line=dict(color=MUTED, width=1.5), marker=dict(size=8, color=MUTED),
    customdata=trend[["leases"]],
    hovertemplate="%{x|%b %Y}<br>Monthly median: $%{y:,.0f}<br>%{customdata[0]:,} leases<extra></extra>",
))
fig.add_trace(go.Scatter(
    x=trend["month"], y=trend["rolling_median"], name="3-month rolling median",
    mode="lines", line=dict(color=ACCENT, width=3),
    customdata=trend[["rolling_leases"]],
    hovertemplate="%{x|%b %Y}<br>3-month median: $%{y:,.0f}<br>%{customdata[0]:,} leases<extra></extra>",
))
fig.update_layout(hovermode="x unified", legend=dict(orientation="h", y=1.08, x=0), yaxis_tickprefix="$")
st.plotly_chart(style_figure(fig, 380), width="stretch")
st.caption(
    "The 3-month line is the median of every lease in that 3-month window, which smooths out month-to-month noise. "
    "Months with few leases bounce around more."
)

st.divider()
left, right = st.columns(2)

with left:
    st.subheader("2. Biggest rises by postcode")
    top, all_compared = biggest_increases(selection, periods[base_label], periods[compare_label])
    st.caption(f"{base_label} → {compare_label}. Only postcodes with at least {MIN_LEASES} leases in both periods ({len(all_compared)} qualify).")
    if top.empty:
        st.warning("No postcode has enough leases in both periods. Try a broader selection.")
    else:
        chart = top.sort_values("change_percent")
        fig = go.Figure(go.Bar(
            x=chart["change_percent"], y=chart["area"], orientation="h",
            marker=dict(color=ACCENT, cornerradius=4),
            text=chart["change_percent"].map(lambda v: f"{v:+.0f}%"), textposition="outside",
            customdata=chart[["median_rent_before", "median_rent_after", "leases_before", "leases_after", "change_dollars", "suburbs"]],
            cliponaxis=False,
            hovertemplate=(
                "<b>%{y}</b><br>%{customdata[5]}<br>$%{customdata[0]:,.0f} → $%{customdata[1]:,.0f} (%{customdata[4]:+,.0f})"
                "<br>%{customdata[2]:,} → %{customdata[3]:,} leases<extra></extra>"
            ),
        ))
        fig.update_xaxes(showticklabels=False, range=[min(0, chart["change_percent"].min() * 1.25), chart["change_percent"].max() * 1.25])
        st.plotly_chart(style_figure(fig, 420, horizontal_bars=True), width="stretch")
        with st.expander("All compared postcodes"):
            table = all_compared.rename(columns={
                "area": "Postcode", "suburbs": "Suburbs", "region": "Region",
                "median_rent_before": f"Median {base_label}", "leases_before": f"Leases {base_label}",
                "median_rent_after": f"Median {compare_label}", "leases_after": f"Leases {compare_label}",
                "change_dollars": "Change ($)", "change_percent": "Change (%)",
            }).round(1)
            st.dataframe(table, hide_index=True, width="stretch")
            st.download_button("Download CSV", table.to_csv(index=False), "rent_changes_by_postcode.csv", "text/csv")

with right:
    st.subheader(f"3. Cheapest postcodes under {money(budget)}")
    affordable, eligible = affordable_areas(selection, periods[latest_label], budget)
    st.caption(f"Median {rent_word} over the {latest_label[0].lower() + latest_label[1:]}. {len(affordable)} of {eligible} postcodes with at least {MIN_LEASES} leases are within budget.")
    if affordable.empty:
        cheapest_overall = affordable_areas(selection, periods[latest_label], float("inf"))[0]
        if cheapest_overall.empty:
            st.warning("Not enough leases to rank postcodes for this selection.")
        else:
            cheapest = cheapest_overall.iloc[0]
            tip = "" if per_bedroom else " Try the share-house option in the sidebar, or fewer bedrooms."
            st.warning(f"Nothing within {money(budget)}. The cheapest postcode is {cheapest['area']} at {money(cheapest['median_rent'])}.{tip}")
    else:
        chart = affordable.head(15).sort_values("median_rent", ascending=False)
        fig = go.Figure(go.Bar(
            x=chart["median_rent"], y=chart["area"], orientation="h",
            marker=dict(color=ACCENT, cornerradius=4),
            text=chart["median_rent"].map(money), textposition="outside",
            customdata=chart[["leases", "region", "suburbs"]],
            cliponaxis=False,
            hovertemplate="<b>%{y}</b><br>%{customdata[2]}<br>%{customdata[1]}<br>Median: $%{x:,.0f}<br>%{customdata[0]:,} leases<extra></extra>",
        ))
        fig.update_xaxes(showticklabels=False, range=[0, chart["median_rent"].max() * 1.2])
        st.plotly_chart(style_figure(fig, 420, horizontal_bars=True), width="stretch")
        with st.expander("All postcodes within budget"):
            table = affordable.rename(columns={"area": "Postcode", "suburbs": "Suburbs", "region": "Region", "median_rent": "Median ($)", "leases": "Leases"})
            st.dataframe(table, hide_index=True, width="stretch")
            st.download_button("Download CSV", table.to_csv(index=False), "affordable_postcodes.csv", "text/csv")

st.divider()
with st.expander("Methodology and limitations"):
    st.markdown(f"""
**What the data is.** Every residential bond lodged with NSW Fair Trading records the postcode, dwelling type,
bedrooms and weekly rent. This dashboard uses lodgements from January 2023 to {rents['month'].max():%B %Y}
for postcodes in Greater Sydney (ABS definition, which includes the Central Coast).

**Why the median.** Rents have a long tail of very expensive properties. The median is the middle lease, so a
handful of mansions can't drag it up the way they would drag up an average.

**Like-for-like.** Every figure is for one dwelling type and one bedroom count, so a change in the *mix* of
properties leased can't pass itself off as a change in rent.

**Reliability.** Postcodes need at least {MIN_LEASES} leases in a period before they are ranked.

**Limitations.**
- Bonds are lodged for **new leases only**. Existing tenants' rents are not included.
- Not every lease has a bond lodged, and details are entered by agents and landlords without checking.
- The data is by **postcode**, not suburb. Suburb names are labels for the postcode area, not separate prices.
- No information on condition, size, furnishing or exact location.
- Excluded: rows with missing or unknown values, dwelling type "Other" or "Unknown", rents under $100 or over $5,000.
- Inflation uses ABS quarterly CPI for Sydney; the latest month uses the latest published quarter.
- Share-house mode divides rent equally by bedrooms. Real room rents vary.

**Sources.** NSW Fair Trading rental bond data (© State of New South Wales, CC BY 4.0).
Australian Bureau of Statistics ASGS 2021 allocation files and Consumer Price Index (CC BY 4.0).
""")
