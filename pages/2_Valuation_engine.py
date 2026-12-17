import yfinance as yf
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Stock Valuation Engine", layout="wide")
st.title("Stock Valuation Engine")

ticker_input = st.text_input(
    "Enter a stock ticker (e.g., AAPL, MSFT, TSLA, SHP.JO):",
    value="AAPL",
).strip().upper()

if not ticker_input:
    st.info("Enter a valid ticker symbol above to run the valuation.")
    st.stop()


# --- CACHED DATA LOADERS (Prevents Streamlit Cloud Yahoo Rate-Limits) ---
@st.cache_data(ttl=3600, show_spinner=False)
def fetch_company_data(symbol: str) -> dict:
    t = yf.Ticker(symbol)

    try:
        income_stmt = t.income_stmt
    except Exception:
        income_stmt = pd.DataFrame()

    try:
        balance_sheet = t.balance_sheet
    except Exception:
        balance_sheet = pd.DataFrame()

    try:
        cash_flow = t.cashflow
    except Exception:
        cash_flow = pd.DataFrame()

    try:
        info = t.info or {}
    except Exception:
        info = {}

    # Fallback price & shares if t.info is rate-limited
    price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
    shares = info.get("sharesOutstanding")

    if not price or not shares:
        try:
            fi = t.fast_info
            price = price or fi.get("lastPrice") or fi.get("previousClose")
            shares = shares or fi.get("shares")
        except Exception:
            pass

    if not price:
        try:
            hist = t.history(period="5d")
            if not hist.empty:
                price = float(hist["Close"].dropna().iloc[-1])
        except Exception:
            pass

    return {
        "income_stmt": income_stmt,
        "balance_sheet": balance_sheet,
        "cash_flow": cash_flow,
        "info": info,
        "price": float(price) if price else None,
        "shares": float(shares) if shares else None,
    }


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_risk_free_rate() -> float:
    try:
        tnx = yf.Ticker("^TNX")
        hist = tnx.history(period="5d")
        if not hist.empty:
            return float(hist["Close"].dropna().iloc[-1]) / 100.0
        prev = tnx.info.get("regularMarketPreviousClose")
        if prev:
            return float(prev) / 100.0
    except Exception:
        pass
    return 0.042  # 4.2% fallback


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_peer_multiples(symbols: tuple[str, ...]) -> list[dict]:
    rows = []
    for sym in symbols:
        try:
            info = yf.Ticker(sym).info or {}
            rows.append({
                "Ticker": sym,
                "P/E (Trailing)": info.get("trailingPE"),
                "P/E (Forward)": info.get("forwardPE"),
                "EV / EBITDA": info.get("enterpriseToEbitda"),
                "Price / Book": info.get("priceToBook"),
            })
        except Exception:
            continue
    return rows


def get_row(df: pd.DataFrame, candidates: list[str]) -> pd.Series | None:
    if df is None or df.empty:
        return None
    for label in candidates:
        if label in df.index:
            series = df.loc[label].dropna()
            if not series.empty:
                return series
    return None


def currency_symbol(code: str | None) -> str:
    return {
        "USD": "$",
        "ZAR": "R ",
        "ZAc": "R ",
        "GBP": "£",
        "EUR": "€",
    }.get(code or "USD", f"{code} ")


# --- FETCH & VALIDATE DATA ---
with st.spinner(f"Pulling financial data and calculating DCF for {ticker_input}..."):
    data = fetch_company_data(ticker_input)

income_statement = data["income_stmt"]
balance_sheet = data["balance_sheet"]
cash_flow = data["cash_flow"]
info = data["info"]

if income_statement is None or income_statement.empty:
    st.error(
        f"Could not retrieve financial statements for **{ticker_input}**. "
        "Verify the ticker symbol or retry in a minute if Yahoo Finance is rate-limiting."
    )
    st.stop()

revenue = get_row(income_statement, ["Total Revenue", "Operating Revenue", "Revenue"])
operating_income = get_row(income_statement, ["Operating Income", "EBIT", "Operating Profit"])

if revenue is None:
    st.error(f"Revenue data is unavailable for **{ticker_input}**.")
    st.stop()

curr_code = info.get("financialCurrency") or info.get("currency") or "USD"
sym = currency_symbol(curr_code)

latest_rev = float(revenue.iloc[0])
latest_op_inc = float(operating_income.iloc[0]) if operating_income is not None else None
latest_op_margin = (latest_op_inc / latest_rev) if (latest_op_inc is not None and latest_rev != 0) else None

# --- FINANCIAL OVERVIEW ---
st.subheader(f"Financial Overview (Latest Year) — {info.get('shortName', ticker_input)}")
col1, col2 = st.columns(2)
with col1:
    st.metric(label="Total Revenue", value=f"{sym}{latest_rev:,.0f}")
with col2:
    margin_display = f"{latest_op_margin * 100:.2f}%" if latest_op_margin is not None else "N/A"
    st.metric(label="Operating Margin", value=margin_display)

# --- HISTORICAL FREE CASH FLOW ---
fcf = get_row(cash_flow, ["Free Cash Flow"])
if fcf is None:
    ocf = get_row(cash_flow, ["Operating Cash Flow", "Total Cash From Operating Activities"])
    capex = get_row(cash_flow, ["Capital Expenditure", "Capital Expenditures"])
    if ocf is not None and capex is not None:
        fcf = (ocf - capex.abs()).dropna()
    elif ocf is not None:
        fcf = ocf

if fcf is None or fcf.empty:
    st.error(f"Free Cash Flow data is unavailable for **{ticker_input}**, so a DCF cannot be computed.")
    st.stop()

latest_fcf = float(fcf.iloc[0])

st.divider()
st.subheader("Historical Free Cash Flow")

fcf_clean = fcf.dropna().iloc[::-1]  # Chronological: oldest to newest
fcf_cols = st.columns(len(fcf_clean))

for i, (date, value) in enumerate(fcf_clean.items()):
    if i == 0:
        yoy_delta = None
    else:
        prev_val = float(fcf_clean.iloc[i - 1])
        if abs(prev_val) > 0:
            yoy = ((float(value) - prev_val) / abs(prev_val)) * 100
            yoy_delta = f"{yoy:.2f}% YoY"
        else:
            yoy_delta = None

    year_label = getattr(date, "year", str(date)[:4])
    with fcf_cols[i]:
        st.metric(
            label=f"FY {year_label}",
            value=f"{sym}{float(value) / 1e9:.2f}B",
            delta=yoy_delta,
        )

if latest_fcf <= 0:
    st.warning(
        f"Latest Free Cash Flow is negative ({sym}{latest_fcf / 1e9:.2f}B). "
        "Standard positive-growth DCF outputs will not be meaningful until cash flow turns positive."
    )

# --- INTERACTIVE DCF ASSUMPTIONS ---
st.divider()
st.subheader("DCF Model Assumptions")
st.caption("Adjust the parameters below to stress-test the valuation.")

colA, colB, colC = st.columns(3)
with colA:
    growth_rate = st.number_input("5-Year FCF Growth Rate (%)", value=5.0, step=0.5) / 100.0

with colB:
    auto_wacc = st.checkbox("Auto-Calculate WACC (CAPM)")
    if auto_wacc:
        risk_free_rate = fetch_risk_free_rate()
        beta = info.get("beta")
        beta = float(beta) if beta is not None else 1.0
        market_risk_premium = 0.055  # Standard 5.5% ERP
        discount_rate = risk_free_rate + (beta * market_risk_premium)

        st.metric(
            "Calculated WACC (Cost of Equity)",
            f"{discount_rate * 100:.2f}%",
            help=f"Risk-Free Rate (^TNX): {risk_free_rate * 100:.2f}% | Beta: {beta:.2f} | ERP: 5.50%",
        )
    else:
        discount_rate = st.number_input("Discount Rate / WACC (%)", value=9.0, step=0.5) / 100.0

with colC:
    perpetual_growth_rate = st.number_input("Perpetual Growth (%)", value=2.5, step=0.1) / 100.0

if discount_rate <= perpetual_growth_rate:
    st.error("Discount Rate (WACC) must be strictly greater than Perpetual Growth Rate for the Gordon Growth formula.")
    st.stop()

# --- DCF MATH (Undiscounted Year-5 FCF for Terminal Value) ---
undiscounted_fcfs = [latest_fcf * ((1 + growth_rate) ** yr) for yr in range(1, 6)]
pv_fcfs = [cf / ((1 + discount_rate) ** yr) for yr, cf in enumerate(undiscounted_fcfs, start=1)]

terminal_value = (undiscounted_fcfs[-1] * (1 + perpetual_growth_rate)) / (discount_rate - perpetual_growth_rate)
discounted_terminal_value = terminal_value / ((1 + discount_rate) ** 5)

enterprise_value = sum(pv_fcfs) + discounted_terminal_value

# EV -> Equity Value Bridge (Cash & Debt)
cash_row = get_row(balance_sheet, ["Cash And Cash Equivalents", "Cash Cash Equivalents And Short Term Investments"])
debt_row = get_row(balance_sheet, ["Total Debt"])

total_cash = float(info.get("totalCash") or (cash_row.iloc[0] if cash_row is not None else 0.0))
total_debt = float(info.get("totalDebt") or (debt_row.iloc[0] if debt_row is not None else 0.0))
equity_value = enterprise_value + total_cash - total_debt

shares_outstanding = data["shares"]
current_stock_price = data["price"]

if not shares_outstanding or shares_outstanding <= 0:
    st.error(f"Could not retrieve shares outstanding for **{ticker_input}**.")
    st.stop()

# Note: JSE tickers report price in cents (ZAc) while statements are in ZAR
price_curr = info.get("currency")
if price_curr == "ZAc" and curr_code == "ZAR" and current_stock_price:
    current_stock_price = current_stock_price / 100.0

estimated_share_price = equity_value / shares_outstanding

# --- VALUATION SUMMARY METRICS ---
st.divider()
st.subheader("Valuation Output")

val_col1, val_col2, val_col3, val_col4 = st.columns(4)
with val_col1:
    price_str = f"{sym}{current_stock_price:,.2f}" if current_stock_price else "N/A"
    st.metric("Current Market Price", price_str)
with val_col2:
    if current_stock_price and current_stock_price > 0:
        upside_pct = ((estimated_share_price - current_stock_price) / current_stock_price) * 100
        delta_str = f"{upside_pct:.2f}% Implied Upside"
    else:
        delta_str = None
    st.metric("Estimated Intrinsic Value", f"{sym}{estimated_share_price:,.2f}", delta=delta_str, delta_color="normal")
with val_col3:
    st.metric("Implied Enterprise Value", f"{sym}{enterprise_value / 1e9:,.2f}B")
with val_col4:
    st.metric(
        "Implied Equity Value",
        f"{sym}{equity_value / 1e9:,.2f}B",
        help=f"EV ({sym}{enterprise_value / 1e9:.2f}B) + Cash ({sym}{total_cash / 1e9:.2f}B) - Debt ({sym}{total_debt / 1e9:.2f}B)",
    )

# --- SENSITIVITY ANALYSIS MATRIX ---
st.divider()
st.subheader("Sensitivity Analysis (Intrinsic Share Price)")
st.caption("Estimated share price across WACC (rows) and Terminal Growth (columns).")

wacc_range = [discount_rate + step for step in (-0.01, -0.005, 0.0, 0.005, 0.01)]
tg_range = [perpetual_growth_rate + step for step in (-0.005, -0.0025, 0.0, 0.0025, 0.005)]

sensitivity_table = []
for w in wacc_range:
    row = []
    for g in tg_range:
        if w <= g or w <= 0:
            row.append(None)
            continue
        temp_pv = [cf / ((1 + w) ** yr) for yr, cf in enumerate(undiscounted_fcfs, start=1)]
        temp_tv = (undiscounted_fcfs[-1] * (1 + g)) / (w - g)
        temp_dtv = temp_tv / ((1 + w) ** 5)
        temp_eq = sum(temp_pv) + temp_dtv + total_cash - total_debt
        row.append(temp_eq / shares_outstanding)
    sensitivity_table.append(row)

df_sens = pd.DataFrame(
    sensitivity_table,
    index=[f"{w * 100:.2f}%" for w in wacc_range],
    columns=[f"{g * 100:.2f}%" for g in tg_range],
)

try:
    st.dataframe(
        df_sens.style.background_gradient(cmap="RdYlGn", axis=None).format(f"{sym}{{:.2f}}", na_rep="N/A"),
        use_container_width=True,
    )
except Exception:
    st.dataframe(df_sens.style.format(f"{sym}{{:.2f}}", na_rep="N/A"), use_container_width=True)

# --- RELATIVE VALUATION (COMPS) ---
st.divider()
st.subheader("Relative Valuation (Comps Analysis)")
st.caption("Compare valuation multiples against peers. Lower multiples (green) typically indicate cheaper valuations.")

peer_input = st.text_input(
    "Enter peer tickers separated by commas (e.g., MSFT, GOOG, META):",
    value="MSFT, GOOG",
)

if peer_input.strip():
    peers = [p.strip().upper() for p in peer_input.split(",") if p.strip()]
    tickers_to_compare = tuple(dict.fromkeys([ticker_input] + peers))

    with st.spinner("Fetching peer multiples..."):
        comps_data = fetch_peer_multiples(tickers_to_compare)

    if comps_data:
        df_comps = pd.DataFrame(comps_data).set_index("Ticker")
        st.dataframe(
            df_comps.style.format("{:.2f}", na_rep="N/A")
            .highlight_min(color="#a8d08d")
            .highlight_max(color="#ff9999"),
            use_container_width=True,
        )
    else:
        st.info("No peer multiples could be retrieved right now.")