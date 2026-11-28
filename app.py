import os

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

from analysis import (
    ASSESSMENT_BUFFER,
    BEDROOM_GROUPS,
    MIN_LEASES,
    RENT_STRESS_SHARE,
    add_rent_measure,
    affordable_areas,
    affordable_sales,
    bank_borrowing_power,
    biggest_increases,
    biggest_price_rises,
    build_periods,
    buying_budget,
    cpi_for_period,
    filter_rentals,
    filter_sales,
    income_needed_to_buy,
    income_needed_to_rent,
    monthly_trend,
    parse_money,
    percent_change,
    period_median,
    prepare_rent_data,
    prepare_sales_data,
    quarter_name,
    real_percent_change,
    describe_selection,
    suburb_options,
    take_home_pay,
)
from listings import domain_search_url, realestate_search_url, search_listings

RENT_PATH = "data/processed/rent_clean.csv.gz"
SALES_PATH = "data/processed/sales_postcode_quarterly.csv"
SYDNEY_SALES_PATH = "data/processed/sales_greater_sydney_quarterly.csv"
CPI_PATH = "data/reference/cpi_sydney_quarterly.csv"
LOOKUP_PATH = "data/reference/postcode_lookup.csv"
DEFAULT_INTEREST_RATE = 6.75
LOAN_YEARS = 30
ACCENT = "#2a78d6"
MUTED = "#a3a19b"
GRID = "rgba(128,128,128,0.18)"
TREND_COLOURS = {
    "dark": {"monthly": "rgba(242,242,242,0.65)", "rolling": "#2ee6d6"},
    "light": {"monthly": "#bdbdbd", "rolling": "#00a89c"},
}

st.set_page_config(page_title="Sydney Housing Dashboard", page_icon="🏠", layout="wide")


@st.cache_data
def load_data():
    rents = prepare_rent_data(pd.read_csv(RENT_PATH))
    sales = prepare_sales_data(pd.read_csv(SALES_PATH))
    sydney_sales = pd.read_csv(SYDNEY_SALES_PATH)
    cpi = pd.read_csv(CPI_PATH)
    suburbs = suburb_options(pd.read_csv(LOOKUP_PATH))
    return rents, sales, sydney_sales, cpi, suburbs


def money(value):
    return f"${value:,.0f}"


def short_money(value):
    if value >= 1_000_000:
        return f"${value / 1_000_000:.2f}M"
    return f"${value / 1000:,.0f}k"


def theme_type():
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except AttributeError:
        return "light"


def reformat_money(key):
    value = parse_money(st.session_state[key])
    if value is not None:
        st.session_state[key] = f"{value:,.0f}"


def money_input(label, default, key):
    if key not in st.session_state:
        st.session_state[key] = f"{default:,.0f}"
    value = parse_money(st.text_input(label, key=key, on_change=reformat_money, args=(key,)))
    if value is None:
        st.error(f"Please enter a number, e.g. {default:,.0f}")
        return default
    return value


def domain_credentials():
    try:
        client_id, client_secret = st.secrets["DOMAIN_CLIENT_ID"], st.secrets["DOMAIN_CLIENT_SECRET"]
    except Exception:
        client_id, client_secret = os.environ.get("DOMAIN_CLIENT_ID"), os.environ.get("DOMAIN_CLIENT_SECRET")
    return (client_id, client_secret) if client_id and client_secret else None


@st.cache_data(ttl=600, show_spinner="Loading listings from Domain...")
def cached_listings(client_id, client_secret, suburb, postcode, dwelling_type, max_price, min_bedrooms):
    return search_listings(client_id, client_secret, suburb, postcode, dwelling_type, max_price, min_bedrooms)


def short_count(n):
    return f"{n / 1000:.0f}k" if n >= 10_000 else f"{n:,}"


def quarter_period(quarter):
    period = pd.Period(quarter, freq="Q")
    return period.start_time.to_period("M").to_timestamp(), period.end_time.to_period("M").to_timestamp()


def style_figure(fig, height, horizontal_bars=False):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=10, b=10), hoverlabel=dict(font_size=13), bargap=0.25)
    fig.update_xaxes(showgrid=False, linecolor=GRID)
    fig.update_yaxes(gridcolor=GRID, gridwidth=1, zeroline=False, showgrid=not horizontal_bars)
    return fig


def horizontal_bars(labels, values, text, customdata, hovertemplate, colors=ACCENT):
    fig = go.Figure(go.Bar(
        x=values, y=labels, orientation="h", marker=dict(color=colors, cornerradius=4),
        text=text, textposition="outside", cliponaxis=False,
        customdata=customdata, hovertemplate=hovertemplate,
    ))
    low = min(0, values.min() * 1.25)
    fig.update_xaxes(showticklabels=False, range=[low, values.max() * 1.25])
    height = min(420, 60 + 40 * len(values))
    return style_figure(fig, height, horizontal_bars=True)


def show_table(table, file_name):
    st.dataframe(table, hide_index=True, width="stretch")
    st.download_button("Download CSV", table.to_csv(index=False), file_name, "text/csv")


rents, sales, sydney_sales, cpi, suburbs = load_data()

with st.sidebar:
    mode = st.radio("I'm looking to", ["Rent", "Buy"], horizontal=True)
    chosen = st.multiselect(
        "Suburbs (type to search, leave empty for all of Greater Sydney)",
        suburbs["label"].tolist(),
        placeholder="e.g. Bankstown, Parramatta",
    )
    postcodes, area_text, covers = describe_selection(suburbs, chosen)
    if len(postcodes) == 1:
        area_text = f"postcode {postcodes[0]} ({area_text})"
    if covers:
        st.caption("Prices are published by postcode, so each suburb shows its whole postcode: "
                   + "; ".join(f"**{pc}** covers {names}" for pc, names in covers.items()) + ".")
area_text = area_text or "Greater Sydney"


def render_rent():
    periods = build_periods(rents)
    period_labels = list(periods)
    latest_label = period_labels[-1]

    with st.sidebar:
        st.header("What are you looking for?")
        dwelling_type = st.selectbox("Type of place", ["Unit/flat", "House", "Townhouse/terrace"])
        available = [b for b in BEDROOM_GROUPS if b in rents.loc[rents["dwelling_type"] == dwelling_type, "bedroom_group"].unique()]
        bedrooms = st.selectbox("Bedrooms", available, index=available.index("2") if "2" in available else 0)
        per_bedroom = st.toggle("Estimated equal-share cost per bedroom", value=False)
        if per_bedroom:
            st.caption("Assumes rent is split equally across bedrooms. Actual room rents vary with room size, "
                       "ensuites and shared spaces. Studios show their full rent.")

        st.header("Your budget")
        budget_mode = st.radio("Set my budget by", ["Weekly amount", "My income (30% rule)"], horizontal=True)
        budget_unit = "per person" if per_bedroom else "per week"
        if budget_mode == "My income (30% rule)":
            income = money_input("Weekly income before tax ($)", 1_000, "rent_income")
            budget = income * RENT_STRESS_SHARE
            st.caption(f"Spending more than 30% of income on rent is a common benchmark for rental stress. "
                       f"Your budget: **{money(budget)} {budget_unit}**. Indicative only, not financial advice.")
        else:
            budget = st.slider(f"Max rent {budget_unit} ($)", min_value=100, max_value=2_500, value=600, step=10)

        st.header("Compare")
        base_label = st.selectbox("From", period_labels[:-1], index=0)
        later = [p for p in period_labels if period_labels.index(p) > period_labels.index(base_label)]
        compare_label = st.selectbox("To", later, index=len(later) - 1)

    selection = add_rent_measure(filter_rentals(rents, dwelling_type, bedrooms, postcodes), per_bedroom)
    bedroom_text = {"Studio": "studio", "5+": "5+ bedroom"}.get(bedrooms, f"{bedrooms}-bed")
    place = f"{bedroom_text} {dwelling_type.lower()}"
    rent_word = "cost per bedroom" if per_bedroom else "rent"

    st.title("Where can you still afford to rent in Sydney?")
    st.caption("Median weekly rent on new leases, from NSW Fair Trading rental bond lodgements "
               f"(Jan 2023 – {rents['month'].max():%b %Y}). Figures are estimates based on bonds lodged at the start of a tenancy.")
    if selection.empty:
        st.warning("No leases match these filters. Try another type of place, bedroom count or suburb.")
        return

    base_median, base_leases = period_median(selection, periods[base_label])
    compare_median, compare_leases = period_median(selection, periods[compare_label])
    st.subheader(f"{place[0].upper() + place[1:]} · {area_text[0].upper() + area_text[1:]}")
    if base_leases < MIN_LEASES or compare_leases < MIN_LEASES:
        st.warning(f"Too few leases to compare reliably ({base_leases} in {base_label}, {compare_leases} in {compare_label}).")
    else:
        nominal = percent_change(base_median, compare_median)
        inflation = percent_change(cpi_for_period(cpi, periods[base_label]), cpi_for_period(cpi, periods[compare_label]))
        real = real_percent_change(nominal, inflation)
        st.info(
            f"Median {rent_word} for a {place} in {area_text} {'rose' if nominal >= 0 else 'fell'} **{abs(nominal):.1f}%**, "
            f"from **{money(base_median)}** to **{money(compare_median)}** a week ({base_label} → {compare_label}). "
            f"Prices overall in Sydney (CPI) rose {inflation:.1f}% over the same time, "
            f"so after inflation rents {'rose' if real >= 0 else 'fell'} {abs(real):.1f}%.\n\n"
            f"To keep {money(compare_median)} a week at 30% of income, {'each person' if per_bedroom else 'you'} would need to earn about "
            f"**{money(income_needed_to_rent(compare_median))} a year** ({money(compare_median / RENT_STRESS_SHARE)} a week) before tax."
        )
        col1, col2, col3 = st.columns(3)
        col5, col4, _ = st.columns(3)
        col1.metric(f"Median {rent_word}", money(compare_median), f"{money(compare_median - base_median)} vs {base_label.split(' (')[0]}",
                    delta_color="inverse", help=compare_label)
        col2.metric("Change", f"{nominal:+.1f}%")
        col3.metric("After inflation", f"{real:+.1f}%")
        col5.metric("Income needed", f"{short_money(income_needed_to_rent(compare_median))}/yr",
                    help="Yearly income before tax so the median rent is 30% of income, a common benchmark for rental stress.")
        col4.metric("Leases", short_count(compare_leases), f"{short_count(base_leases)} in {base_label.split(' (')[0]}",
                    delta_color="off", delta_arrow="off",
                    help=f"{base_leases:,} leases in {base_label}, {compare_leases:,} in {compare_label}")

    st.divider()
    st.subheader(f"1. How the median {rent_word} has moved")
    trend = monthly_trend(selection)
    colours = TREND_COLOURS[theme_type()]
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=trend["month"], y=trend["median_rent"], name="Monthly median", mode="lines+markers",
        line=dict(color=colours["monthly"], width=1.5), marker=dict(size=8, color=colours["monthly"]), customdata=trend[["leases"]],
        hovertemplate="%{x|%b %Y}<br>Monthly median: $%{y:,.0f}<br>%{customdata[0]:,} leases<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=trend["month"], y=trend["rolling_median"], name="3-month rolling median", mode="lines",
        line=dict(color=colours["rolling"], width=3), customdata=trend[["rolling_leases"]],
        hovertemplate="%{x|%b %Y}<br>3-month median: $%{y:,.0f}<br>%{customdata[0]:,} leases<extra></extra>",
    ))
    fig.update_layout(hovermode="x unified", legend=dict(orientation="h", y=1.08, x=0), yaxis_tickprefix="$")
    st.plotly_chart(style_figure(fig, 380), width="stretch")
    st.caption("The 3-month line is the median of every lease in that 3-month window, which smooths out month-to-month noise.")

    st.divider()
    left, right = st.columns(2)
    with left:
        st.subheader("2. Biggest rises by postcode")
        top, compared = biggest_increases(selection, periods[base_label], periods[compare_label])
        st.caption(f"{base_label} → {compare_label}. Only postcodes with at least {MIN_LEASES} leases in both periods ({len(compared)} {'qualifies' if len(compared) == 1 else 'qualify'}).")
        if top.empty:
            st.warning("No postcode has enough leases in both periods. Try a broader selection.")
        else:
            chart = top.sort_values("change_percent")
            st.plotly_chart(horizontal_bars(
                chart["area"], chart["change_percent"], chart["change_percent"].map(lambda v: f"{v:+.0f}%"),
                chart[["median_rent_before", "median_rent_after", "leases_before", "leases_after", "change_dollars", "suburbs"]],
                "<b>%{y}</b><br>%{customdata[5]}<br>$%{customdata[0]:,.0f} → $%{customdata[1]:,.0f} (%{customdata[4]:+,.0f})"
                "<br>%{customdata[2]:,} → %{customdata[3]:,} leases<extra></extra>",
            ), width="stretch")
            with st.expander("All compared postcodes"):
                show_table(compared.rename(columns={
                    "area": "Postcode", "suburbs": "Suburbs", "region": "Region",
                    "median_rent_before": f"Median {base_label}", "leases_before": f"Leases {base_label}",
                    "median_rent_after": f"Median {compare_label}", "leases_after": f"Leases {compare_label}",
                    "change_dollars": "Change ($)", "change_percent": "Change (%)",
                }).round(1), "rent_changes_by_postcode.csv")

    with right:
        st.subheader(f"3. Cheapest postcodes under {money(budget)}")
        affordable, eligible = affordable_areas(selection, periods[latest_label], budget)
        st.caption(f"Median {rent_word} over the {latest_label[0].lower() + latest_label[1:]}. "
                   f"{len(affordable)} of {eligible} postcodes with at least {MIN_LEASES} leases are within budget.")
        if affordable.empty:
            cheapest_overall = affordable_areas(selection, periods[latest_label], float("inf"))[0]
            if cheapest_overall.empty:
                st.warning("Not enough leases to rank postcodes for this selection.")
            else:
                cheapest = cheapest_overall.iloc[0]
                tip = "" if per_bedroom else " Try the share-house option in the sidebar, or fewer bedrooms."
                st.warning(f"Nothing within {money(budget)}. The cheapest postcode is {cheapest['area']} at {money(cheapest['median_rent'])} a week, "
                           f"which needs an income of about {money(income_needed_to_rent(cheapest['median_rent']))} a year.{tip}")
        else:
            affordable = affordable.assign(income_needed=income_needed_to_rent(affordable["median_rent"]).round(-2))
            chart = affordable.head(15).sort_values("median_rent", ascending=False)
            st.plotly_chart(horizontal_bars(
                chart["area"], chart["median_rent"], chart["median_rent"].map(money),
                chart[["leases", "region", "suburbs", "income_needed"]],
                "<b>%{y}</b><br>%{customdata[2]}<br>%{customdata[1]}<br>Median: $%{x:,.0f} a week<br>"
                "Income needed: $%{customdata[3]:,.0f} a year<br>%{customdata[0]:,} leases<extra></extra>",
            ), width="stretch")
            with st.expander("All postcodes within budget"):
                show_table(affordable.rename(columns={"area": "Postcode", "suburbs": "Suburbs", "region": "Region",
                                                      "median_rent": "Median ($/week)", "leases": "Leases",
                                                      "income_needed": "Income needed ($/year)"}), "affordable_rent_postcodes.csv")

    st.divider()
    with st.expander("Methodology and limitations"):
        st.markdown(f"""
**What the data is.** Every residential bond lodged with NSW Fair Trading records the postcode, dwelling type,
bedrooms and weekly rent. This uses lodgements from January 2023 to {rents['month'].max():%B %Y} for postcodes in
Greater Sydney (ABS definition, which includes the Central Coast).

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
- Excluded: missing or unknown values, dwelling type "Other" or "Unknown", rents under $100 or over $5,000.
- Inflation uses ABS quarterly CPI for Sydney; the latest month uses the latest published quarter.
- Share-house mode divides rent equally by bedrooms. Real room rents vary.

**Sources.** NSW Fair Trading rental bond data (© State of New South Wales, CC BY 4.0). Australian Bureau of
Statistics ASGS 2021 allocation files and Consumer Price Index (CC BY 4.0).
""")


def render_buy():
    quarters = sorted(sales["quarter"].unique())
    latest_quarter = quarters[-1]

    with st.sidebar:
        st.header("What are you looking for?")
        dwelling_type = st.selectbox("Type of property", ["Unit/townhouse (strata)", "House (non-strata)"])
        include_low_sales = st.toggle("Include postcodes with 11–30 sales (less reliable)", value=False)

        st.header("Your budget")
        income = money_input("Household income before tax ($ a year)", 120_000, "buy_income")
        deposit = money_input("Deposit ($)", 100_000, "buy_deposit")
        rate = st.number_input("Interest rate (% a year)", min_value=0.0, max_value=15.0, value=DEFAULT_INTEREST_RATE, step=0.05)
        with st.expander("Living costs and debts (for the bank estimate)"):
            living = money_input("Living expenses ($ a month)", 2_500, "buy_living")
            debts = money_input("Other loan repayments ($ a month)", 0, "buy_debts")
            st.caption("Car loans, personal loans, HECS/HELP, buy now pay later.")
            cards = money_input("Total credit card limits ($)", 0, "buy_cards")
        comfortable = buying_budget(income, deposit, rate, LOAN_YEARS)
        bank = bank_borrowing_power(income, deposit, rate, living, debts, cards, LOAN_YEARS)
        limit_mode = st.radio("Use as my price limit", ["Comfortable (30% of income)", "Bank's maximum (estimate)", "A price I choose"])
        if limit_mode.startswith("Comfortable"):
            max_price = comfortable["price"]
        elif limit_mode.startswith("Bank"):
            max_price = bank["price"]
        else:
            max_price = st.select_slider("Maximum price", options=list(range(300_000, 4_000_001, 25_000)), value=900_000,
                                         format_func=lambda v: f"${v:,}")
        st.caption(f"Comfortable: **{short_money(comfortable['price'])}** · Bank's maximum: **{short_money(bank['price'])}**. "
                   "Indicative only, not financial advice.")

        st.header("Compare")
        same_quarter_earlier = [q for q in quarters[:-1] if q.endswith(latest_quarter[-2:])]
        base_quarter = st.selectbox("From", quarters[:-1], index=quarters.index(same_quarter_earlier[0]) if same_quarter_earlier else 0,
                                    format_func=quarter_name)
        later = [q for q in quarters if q > base_quarter]
        compare_quarter = st.selectbox("To", later, index=len(later) - 1, format_func=quarter_name)

    selection = filter_sales(sales, dwelling_type, postcodes, include_low_sales)
    reliable = filter_sales(sales, dwelling_type, postcodes, include_low_sales=False)
    kind = "house" if dwelling_type.startswith("House") else "unit/townhouse"

    st.title("Where can you still afford to buy in Sydney?")
    st.caption(f"Median sale prices from the NSW Rent and Sales Report (Department of Communities and Justice), "
               f"{quarter_name(quarters[0])} to {quarter_name(latest_quarter)} quarters. Sales data is published about six months after the quarter ends.")

    sydney = sydney_sales[sydney_sales["dwelling_type"] == dwelling_type].set_index("quarter")
    headline, place_name, note = sydney, "Greater Sydney", None
    own = None
    if len(postcodes) == 1:
        postcode = postcodes[0]
        own = filter_sales(sales, dwelling_type, [postcode], include_low_sales=True).set_index("quarter")
        if base_quarter in own.index and compare_quarter in own.index:
            headline, place_name = own, area_text
            bands = own.loc[[base_quarter, compare_quarter], "sales_band"]
            if (bands != "More than 30").any():
                note = f"Postcode {postcode} had only 11–30 sales in at least one of these quarters, so treat its figures as less reliable."
        else:
            note = f"Postcode {postcode} doesn't have a published {kind} median for both quarters, so these headline figures are for all of Greater Sydney."
    elif len(postcodes) > 1:
        note = "Pick a single suburb to see its own prices. With several suburbs, the headline figures are for all of Greater Sydney, and the postcode charts below follow your selection."

    base, latest = headline.loc[base_quarter], headline.loc[compare_quarter]
    nominal = percent_change(base["median_price"], latest["median_price"])
    inflation = percent_change(cpi_for_period(cpi, quarter_period(base_quarter)), cpi_for_period(cpi, quarter_period(compare_quarter)))
    real = real_percent_change(nominal, inflation)

    st.subheader(f"{kind[0].upper() + kind[1:]} prices · {place_name[0].upper() + place_name[1:]}")
    st.info(
        f"The median {kind} in {place_name} sold for **{short_money(latest['median_price'])}** in the {quarter_name(compare_quarter)} quarter, "
        f"{'up' if nominal >= 0 else 'down'} **{abs(nominal):.1f}%** from {short_money(base['median_price'])} in {quarter_name(base_quarter)}. "
        f"Prices overall in Sydney (CPI) rose {inflation:.1f}% over the same time, so after inflation {kind} prices "
        f"{'rose' if real >= 0 else 'fell'} {abs(real):.1f}%.\n\n"
        f"To buy at that price with your {money(deposit)} deposit at {rate:.2f}%, keeping repayments at 30% of income, "
        f"you'd need a household income of about **{money(income_needed_to_buy(latest['median_price'], deposit, rate, LOAN_YEARS))} a year** before tax."
    )
    col1, col2, col3 = st.columns(3)
    col5, col4, _ = st.columns(3)
    col1.metric("Median price", short_money(latest["median_price"]), f"{short_money(latest['median_price'] - base['median_price'])} vs {quarter_name(base_quarter)}",
                delta_color="inverse", help=quarter_name(compare_quarter))
    col2.metric("Change", f"{nominal:+.1f}%")
    col3.metric("After inflation", f"{real:+.1f}%")
    col5.metric("Income needed", f"{short_money(income_needed_to_buy(latest['median_price'], deposit, rate, LOAN_YEARS))}/yr",
                help=f"Household income before tax to buy the median {kind} with your deposit and rate, with repayments at 30% of income over {LOAN_YEARS} years.")
    col4.metric("Your price limit", short_money(max_price),
                help="From your income, deposit and interest rate, or the maximum price you set.")
    if note:
        st.caption(note)

    st.divider()
    render_borrowing_power(income, deposit, rate, living, debts, cards, comfortable, bank)

    st.divider()
    st.subheader(f"1. Median {kind} price by quarter")
    trend = sydney.reset_index()
    trend["quarter_end"] = pd.to_datetime(trend["quarter_end"])
    has_own_line = own is not None and not own.empty
    fig = go.Figure(go.Scatter(
        x=trend["quarter_end"], y=trend["median_price"], mode="lines+markers", name="Greater Sydney",
        line=dict(color=MUTED if has_own_line else ACCENT, width=2 if has_own_line else 3),
        marker=dict(size=8, color=MUTED if has_own_line else ACCENT),
        customdata=trend[["quarter", "sales"]],
        hovertemplate="Greater Sydney, %{customdata[0]}<br>Median: $%{y:,.0f}<br>%{customdata[1]:,.0f} sales<extra></extra>",
    ))
    if has_own_line:
        local = own.reset_index()
        local["quarter_end"] = pd.to_datetime(local["quarter_end"])
        fig.add_trace(go.Scatter(
            x=local["quarter_end"], y=local["median_price"], mode="lines+markers", name=f"Postcode {postcodes[0]}",
            line=dict(color=ACCENT, width=3), marker=dict(size=8, color=ACCENT),
            customdata=local[["quarter", "sales_band"]],
            hovertemplate=f"Postcode {postcodes[0]}, %{{customdata[0]}}<br>Median: $%{{y:,.0f}}<br>Sales: %{{customdata[1]}}<extra></extra>",
        ))
        fig.update_layout(legend=dict(orientation="h", y=1.08, x=0), hovermode="x unified")
    fig.update_layout(yaxis_tickprefix="$", yaxis_tickformat=",.0f")
    st.plotly_chart(style_figure(fig, 360), width="stretch")
    st.caption("Each point is the official median for all sales settled in that quarter."
               + (" Gaps mean too few sales that quarter for a median to be published." if has_own_line else ""))

    st.divider()
    left, right = st.columns(2)
    with left:
        st.subheader("2. Biggest price rises by postcode")
        top, compared = biggest_price_rises(reliable, base_quarter, compare_quarter)
        st.caption(f"{quarter_name(base_quarter)} → {quarter_name(compare_quarter)}. Only postcodes with more than 30 sales in both quarters "
                   f"({len(compared)} {'qualifies' if len(compared) == 1 else 'qualify'}). Single-quarter postcode medians move around a lot, so treat these as indicative.")
        if top.empty:
            st.warning("No postcode has more than 30 sales in both quarters for this selection.")
        else:
            chart = top.sort_values("change_percent")
            st.plotly_chart(horizontal_bars(
                chart["area"], chart["change_percent"], chart["change_percent"].map(lambda v: f"{v:+.0f}%"),
                chart[["median_price_before", "median_price_after", "change_dollars", "suburbs"]],
                "<b>%{y}</b><br>%{customdata[3]}<br>$%{customdata[0]:,.0f} → $%{customdata[1]:,.0f} (%{customdata[2]:+,.0f})<extra></extra>",
            ), width="stretch")
            with st.expander("All compared postcodes"):
                show_table(compared.drop(columns=["postcode", "sales_band_before", "sales_band_after"]).rename(columns={
                    "area": "Postcode", "suburbs": "Suburbs", "region": "Region",
                    "median_price_before": f"Median {quarter_name(base_quarter)}", "median_price_after": f"Median {quarter_name(compare_quarter)}",
                    "change_dollars": "Change ($)", "change_percent": "Change (%)",
                }).round(1), "price_changes_by_postcode.csv")

    with right:
        st.subheader(f"3. Postcodes with a median under {short_money(max_price)}")
        affordable, eligible = affordable_sales(selection, latest_quarter, max_price)
        st.caption(f"Median {kind} price, {quarter_name(latest_quarter)}. {len(affordable)} of {eligible} postcodes are within your limit."
                   + (" Grey bars had only 11–30 sales." if include_low_sales else ""))
        if affordable.empty:
            cheapest_overall = affordable_sales(selection, latest_quarter, float("inf"))[0]
            if cheapest_overall.empty:
                st.warning("Not enough sales to show postcodes for this selection.")
            else:
                cheapest = cheapest_overall.iloc[0]
                tip = " Try units/townhouses, a bigger deposit, or switching on postcodes with fewer sales." if kind == "house" else " Try a bigger deposit, or switching on postcodes with fewer sales."
                needed = income_needed_to_buy(cheapest["median_price"], deposit, rate, LOAN_YEARS)
                st.warning(f"No postcode has a median under {short_money(max_price)}. The cheapest is {cheapest['area']} at {short_money(cheapest['median_price'])}, "
                           f"which needs a household income of about {money(needed)} a year with your deposit.{tip}")
        else:
            affordable = affordable.assign(
                income_needed=[round(income_needed_to_buy(p, deposit, rate, LOAN_YEARS), -2) for p in affordable["median_price"]]
            )
            chart = affordable.head(15).sort_values("median_price", ascending=False)
            colors = [ACCENT if band == "More than 30" else MUTED for band in chart["sales_band"]]
            st.plotly_chart(horizontal_bars(
                chart["area"], chart["median_price"], chart["median_price"].map(short_money),
                chart[["region", "suburbs", "sales_band", "income_needed"]],
                "<b>%{y}</b><br>%{customdata[1]}<br>%{customdata[0]}<br>Median: $%{x:,.0f}<br>"
                "Income needed: $%{customdata[3]:,.0f} a year<br>Sales: %{customdata[2]}<extra></extra>",
                colors=colors,
            ), width="stretch")
            with st.expander("All postcodes within your limit"):
                show_table(affordable[["area", "suburbs", "region", "median_price", "income_needed", "lower_quartile", "upper_quartile", "sales_band"]].rename(columns={
                    "area": "Postcode", "suburbs": "Suburbs", "region": "Region", "median_price": "Median ($)",
                    "income_needed": "Income needed ($/year)",
                    "lower_quartile": "Lower quartile ($)", "upper_quartile": "Upper quartile ($)", "sales_band": "Sales",
                }), "affordable_buy_postcodes.csv")

    st.divider()
    cheapest_overall = affordable_sales(selection, latest_quarter, float("inf"))[0]
    render_listings(dwelling_type, max_price, affordable if not affordable.empty else cheapest_overall)

    st.divider()
    with st.expander("Methodology and limitations"):
        st.markdown(f"""
**What the data is.** The NSW Rent and Sales Report publishes the median sale price for every postcode each quarter,
split into **strata** (mostly units and townhouses) and **non-strata** (mostly houses). It is compiled from NSW Valuer
General sales records. Medians are only published where more than 10 properties sold.

**Why we don't combine quarters.** The report gives medians, not individual sales, and the median of several medians
is not a true median. So every figure here is one official quarterly median, compared with another.

**Reliability.** Rankings only use postcodes with more than 30 sales in both quarters. Postcodes with 11–30 sales
are hidden unless you switch them on, and shown in grey.

**Comfortable limit** caps repayments at 30% of gross household income, over {LOAN_YEARS} years at the interest
rate you enter (default {DEFAULT_INTEREST_RATE}%, about the average owner-occupier variable rate in November 2026).

**Bank's maximum (estimate)** mimics how lenders assess a loan, and takes the lowest of three limits:
- *Serviceability:* take-home pay (2026–27 tax rates, low income tax offset and 2% Medicare levy) minus your living
  costs, loan repayments and 3.8% of credit card limits each month, tested at your rate plus APRA's {ASSESSMENT_BUFFER:.0f}% buffer.
- *Debt-to-income:* APRA limits banks' loans at 6× income or more to 20% of new lending, so 6× gross income
  (less card limits) is used as a ceiling.
- *Deposit:* most lenders cap loans at 95% of the price.

Real lenders use their own living-cost benchmarks, treat HECS and other income differently, and may lend less. Neither
figure includes stamp duty, legal fees or lenders mortgage insurance. Indicative only, not financial advice.

**Limitations.**
- No bedroom counts: a 1-bed unit and a 3-bed townhouse are both "strata".
- Some townhouses and duplexes on Torrens title count as non-strata.
- Prices reflect the mix of properties sold that quarter, which can swing a postcode's median.
- About six months' lag: the latest quarter is {quarter_name(latest_quarter)}.
- Greater Sydney headline figures use the report's own Greater Sydney total.

**Sources.** NSW Rent and Sales Report, © State of New South Wales (Department of Communities and Justice), CC BY 4.0.
Australian Bureau of Statistics ASGS 2021 and Consumer Price Index (CC BY 4.0). Not endorsed by the NSW Government.
""")


BINDING_EXPLANATIONS = {
    "serviceability": "what's left of your take-home pay after living costs and debts, tested at {test_rate:.2f}% (your rate plus APRA's 3% buffer)",
    "debt-to-income cap": "the 6× income cap: APRA limits banks' loans above 6 times income to 20% of new lending",
    "deposit (95% LVR)": "your deposit: most lenders won't lend more than 95% of the price",
}


def render_borrowing_power(income, deposit, rate, living, debts, cards, comfortable, bank):
    st.subheader("Your borrowing power")
    c1, c2, c3 = st.columns(3)
    c1.metric("Comfortable price", short_money(comfortable["price"]),
              help="Repayments kept at 30% of gross income.")
    c2.metric("Bank's maximum (estimate)", short_money(bank["price"]) if bank["loan"] > 0 else "–",
              help="The most a lender might approve, using APRA's buffer and limits. See methodology.")
    c3.metric("Loan-to-value at bank's maximum", f"{bank['lvr']:.0%}" if bank["loan"] > 0 else "–",
              help="Loan as a share of the price. Above 80% usually means lenders mortgage insurance.")

    if bank["loan"] <= 0:
        st.warning("After tax, living costs and debts there's nothing left for loan repayments, so a bank is unlikely to lend. "
                   "Check the figures under 'Living costs and debts' in the sidebar.")
        return
    reason = BINDING_EXPLANATIONS[bank["binding"]].format(test_rate=rate + ASSESSMENT_BUFFER)
    share = bank["repayment_share"]
    feel = "above the 30% comfort line, so it would be tight" if share > RENT_STRESS_SHARE else "within the 30% comfort line"
    st.markdown(
        f"A bank might lend about **{short_money(bank['loan'])}**, limited by {reason}. "
        f"With your deposit that's a price up to **{short_money(bank['price'])}**. Repayments would be about "
        f"**{money(bank['monthly_repayment'])} a month** at {rate:.2f}%, which is **{share:.0%} of your gross income**, {feel}."
    )
    if bank["lvr"] > 0.8:
        st.caption("You'd be borrowing more than 80% of the price, which usually means paying lenders mortgage insurance (LMI) "
                   "unless you qualify for a government deposit guarantee.")
    st.caption(f"Take-home pay about {money(take_home_pay(income) / 12)} a month (2026–27 tax rates). After living costs and debts, "
               f"about {money(max(bank['monthly_surplus'], 0))} a month is left for repayments. Estimate only: lenders use their own "
               "expense benchmarks, and stamp duty and fees are extra.")


def listing_suburbs(affordable):
    if chosen:
        picked = suburbs[suburbs["label"].isin(chosen)]
        return list(zip(picked["suburb"], picked["postcode"]))
    areas = affordable["area"].head(10) if not affordable.empty else pd.Series(dtype=str)
    return [(area.split(" · ")[1], int(area.split(" · ")[0])) for area in areas]


def render_listings(dwelling_type, max_price, affordable):
    st.subheader(f"4. Homes for sale under {short_money(max_price)}")
    options = listing_suburbs(affordable)
    if not options:
        st.caption("Pick a suburb in the sidebar, or raise your price limit, to see homes for sale.")
        return
    col1, col2 = st.columns([2, 1])
    suburb, postcode = col1.selectbox("Suburb", options, format_func=lambda o: f"{o[0]} ({o[1]})")
    min_bedrooms = col2.selectbox("Bedrooms", [0, 1, 2, 3, 4], format_func=lambda b: "Any" if b == 0 else f"{b}+")

    credentials = domain_credentials()
    if credentials:
        try:
            homes = cached_listings(*credentials, suburb, postcode, dwelling_type, max_price, min_bedrooms)
        except requests.RequestException:
            homes = None
            st.warning("Couldn't load listings from Domain right now. Try again shortly, or use the links below.")
        if homes == []:
            st.info(f"No {dwelling_type.split(' (')[0].lower()} listings on Domain in {suburb} under {short_money(max_price)} right now.")
        elif homes:
            for row_start in range(0, len(homes), 3):
                for column, home in zip(st.columns(3), homes[row_start:row_start + 3]):
                    with column.container(border=True):
                        if home["image"]:
                            st.image(home["image"], width="stretch")
                        st.markdown(f"**{home['price']}**  \n{home['address']}")
                        specs = [f"{home[k]} {label}" for k, label in [("bedrooms", "bed"), ("bathrooms", "bath"), ("carspaces", "car")]
                                 if home.get(k) is not None]
                        st.caption(" · ".join(specs))
                        if home["url"]:
                            st.link_button("View on Domain", home["url"], width="stretch")
            st.caption("Listings powered by Domain. Prices and availability change daily.")
    links = st.columns(2)
    links[0].link_button(f"See all on Domain", domain_search_url(suburb, postcode, dwelling_type, max_price), width="stretch")
    links[1].link_button(f"See all on realestate.com.au", realestate_search_url(suburb, postcode, dwelling_type, max_price), width="stretch")
    if not credentials:
        st.caption("These links open each site's search already filtered to this suburb, property type and price limit. "
                   "Live listings appear here once a Domain API key is added (see the README).")


if mode == "Rent":
    render_rent()
else:
    render_buy()
