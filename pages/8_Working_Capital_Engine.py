import hashlib
import io
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import yfinance as yf

# --- 1. PAGE SETUP & LIGHT-THEME STYLING ---
st.set_page_config(page_title="Working Capital Engine", layout="wide")

st.markdown(
    """
    <style>
    .metric-card {
        background-color: #f8fafc;
        border: 1px solid #e2e8f0;
        border-top: 4px solid #2563eb;
        border-radius: 8px;
        padding: 18px;
        text-align: center;
        margin-bottom: 12px;
    }
    .metric-label {
        font-size: 13px;
        color: #475569;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.03em;
    }
    .metric-value {
        font-size: 28px;
        font-weight: 800;
        color: #1e3a8a;
        margin: 6px 0 2px 0;
    }
    .metric-sub {
        font-size: 13px;
        color: #64748b;
        margin-bottom: 8px;
    }
    .metric-cash {
        font-size: 19px;
        font-weight: 700;
        color: #0f172a;
    }
    .tooltip-text {
        font-size: 12px;
        color: #64748b;
        margin-top: 8px;
        font-style: italic;
        line-height: 1.35;
    }
    .warning-box {
        background-color: #fffbeb;
        border: 1px solid #fde68a;
        border-left: 5px solid #d97706;
        padding: 14px 16px;
        border-radius: 6px;
        margin-bottom: 20px;
        color: #78350f;
        font-size: 14px;
    }
    .exec-summary {
        background-color: #eff6ff;
        border: 1px solid #bfdbfe;
        border-left: 5px solid #2563eb;
        padding: 20px;
        border-radius: 8px;
        margin: 20px 0 26px 0;
        color: #1e293b;
    }
    .exec-summary h3 {
        margin-top: 0;
        color: #1d4ed8;
        margin-bottom: 14px;
    }
    .impact-row {
        display: flex;
        justify-content: space-between;
        padding: 10px 0;
        border-bottom: 1px solid #e2e8f0;
        font-size: 15px;
        color: #0f172a;
    }
    .positive-impact { color: #dc2626; font-weight: 700; }
    .negative-impact { color: #16a34a; font-weight: 700; }
    .section-header {
        margin-top: 28px;
        margin-bottom: 14px;
        color: #0f172a;
        border-bottom: 2px solid #e2e8f0;
        padding-bottom: 8px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("Corporate Liquidity: Working Capital & Stress-Test Engine")
st.markdown(
    "Analyze the Cash Conversion Cycle (CCC), quantify actual cash tied up in working capital, "
    "and stress-test short-term funding and financing costs."
)

# Data Quality & Model Limitations
st.markdown(
    """
    <div class="warning-box">
        <strong>Data Quality & Model Limitations:</strong> Financial statements report annual figures, so DIO, DSO, and DPO are estimates based on period-end balances and annual flows. CCC does not capture all liquidity obligations, including payroll, taxes, capital expenditure, or debt maturities. Use this as a directional stress-testing tool.
    </div>
    """,
    unsafe_allow_html=True,
)

# --- 2. OPERATIONAL CONTROL PANEL ---
st.subheader("1. Operational Control Panel")
st.caption("Upload a custom working capital ledger or enter a live ticker. Choose a stress preset or adjust sliders manually.")

with st.container(border=True):
    col_upload, col_ticker, col_sliders = st.columns([1, 1, 1.5])

    with col_upload:
        st.markdown("**Option A: Custom Upload**")
        uploaded_file = st.file_uploader(
            "Upload Ledger (CSV/Excel)",
            type=["csv", "xlsx", "xls"],
            help="Requires columns: 'Metric' and 'Amount' (Inventory, Receivables, Payables, Revenue, COGS)",
        )

    with col_ticker:
        st.markdown("**Option B: Live Market Data**")
        ticker = st.text_input(
            "Analyze Corporate Ticker:",
            value="MSFT",
            help="Examples: MSFT, AAPL, SHP.JO, WMT",
        ).strip().upper()
        st.caption("*Leave upload blank to use live ticker.*")

    with col_sliders:
        st.markdown("**Stress-Test Scenarios**")
        sc1, sc2 = st.columns(2)
        with sc1:
            scenario_preset = st.selectbox(
                "Scenario Preset",
                [
                    "Base Case (+0 days)",
                    "Mild Stress (+5 / -5 days)",
                    "Severe Stress (+15 / -15 days)",
                    "Extreme Stress (+30 / -30 days)",
                    "Custom",
                ],
            )
            borrowing_rate = st.number_input("Short-Term Borrowing Rate (%)", 1.0, 25.0, 11.5, 0.5)

        with sc2:
            if scenario_preset == "Base Case (+0 days)":
                inventory_shock, receivables_shock, payables_shock = 0, 0, 0
            elif scenario_preset == "Mild Stress (+5 / -5 days)":
                inventory_shock, receivables_shock, payables_shock = 5, 5, -5
            elif scenario_preset == "Severe Stress (+15 / -15 days)":
                inventory_shock, receivables_shock, payables_shock = 15, 15, -15
            elif scenario_preset == "Extreme Stress (+30 / -30 days)":
                inventory_shock, receivables_shock, payables_shock = 30, 30, -30
            else:
                inventory_shock = st.slider("DIO Change (Days)", -30, 60, 0, 1)
                receivables_shock = st.slider("DSO Change (Days)", -30, 60, 0, 1)
                payables_shock = st.slider("DPO Change (Days)", -60, 30, 0, 1)


# --- 3. SAFE DATA ENGINE ---
def get_row(df, candidates):
    if df is None or df.empty:
        return None
    for label in candidates:
        if label in df.index:
            s = df.loc[label].dropna()
            if not s.empty:
                return s
    return None


@st.cache_data(ttl=3600, show_spinner=False)
def process_working_capital(file_bytes, file_name, t_symbol):
    try:
        hist_records = []

        # MODE A: Custom File Upload
        if file_bytes is not None:
            buf = io.BytesIO(file_bytes)
            df_raw = pd.read_csv(buf) if file_name.lower().endswith(".csv") else pd.read_excel(buf)
            df_raw.columns = [str(c).strip() for c in df_raw.columns]
            val_map = dict(zip(df_raw["Metric"].astype(str).str.strip().str.lower(), pd.to_numeric(df_raw["Amount"], errors="coerce")))

            inventory = float(val_map.get("inventory", 0.0) or 0.0)
            receivables = float(val_map.get("accounts receivable", val_map.get("receivables", 0.0)) or 0.0)
            payables = float(val_map.get("accounts payable", val_map.get("payables", 0.0)) or 0.0)
            revenue = float(val_map.get("revenue", val_map.get("sales", 1.0)) or 1.0)
            cogs = float(val_map.get("cost of goods sold", val_map.get("cogs", revenue * 0.6)) or (revenue * 0.6))

            company_name = "Custom Uploaded Profile"
            sym = "R"

        # MODE B: Live Ticker
        else:
            if not t_symbol:
                return None

            t = yf.Ticker(t_symbol)
            try:
                bs = t.balance_sheet
            except Exception:
                bs = pd.DataFrame()
            try:
                inc = t.income_stmt
            except Exception:
                inc = pd.DataFrame()
            try:
                info = t.info or {}
            except Exception:
                info = {}

            if inc is None or inc.empty or bs is None or bs.empty:
                return None

            curr_code = info.get("financialCurrency") or info.get("currency") or "USD"
            sym = {"ZAR": "R", "ZAc": "R", "USD": "$", "GBP": "£", "EUR": "€"}.get(curr_code, curr_code)

            inv_s = get_row(bs, ["Inventory", "Finished Goods"])
            rec_s = get_row(bs, ["Accounts Receivable", "Receivables"])
            pay_s = get_row(bs, ["Accounts Payable", "Payables"])
            rev_s = get_row(inc, ["Total Revenue", "Operating Revenue", "Revenue"])
            cogs_s = get_row(inc, ["Cost Of Revenue", "Cost Of Goods Sold", "Reconciled Cost Of Revenue"])

            if rev_s is None:
                return None

            inventory = float(inv_s.iloc[0]) if inv_s is not None else 0.0
            receivables = float(rec_s.iloc[0]) if rec_s is not None else 0.0
            payables = float(pay_s.iloc[0]) if pay_s is not None else 0.0
            revenue = float(rev_s.iloc[0])
            cogs = abs(float(cogs_s.iloc[0])) if cogs_s is not None else (revenue * 0.6)
            company_name = info.get("shortName") or t_symbol

            # Build real multi-year history from common statement columns
            common_cols = sorted(set(bs.columns).intersection(set(inc.columns)))
            for col in common_cols:
                r_val = float(rev_s[col]) if (rev_s is not None and col in rev_s.index and pd.notna(rev_s[col])) else None
                c_val = abs(float(cogs_s[col])) if (cogs_s is not None and col in cogs_s.index and pd.notna(cogs_s[col])) else (r_val * 0.6 if r_val else None)
                i_val = float(inv_s[col]) if (inv_s is not None and col in inv_s.index and pd.notna(inv_s[col])) else 0.0
                ar_val = float(rec_s[col]) if (rec_s is not None and col in rec_s.index and pd.notna(rec_s[col])) else 0.0
                ap_val = float(pay_s[col]) if (pay_s is not None and col in pay_s.index and pd.notna(pay_s[col])) else 0.0

                if r_val and r_val > 0 and c_val and c_val > 0:
                    h_dio = (i_val / c_val) * 365.0
                    h_dso = (ar_val / r_val) * 365.0
                    h_dpo = (ap_val / c_val) * 365.0
                    yr = getattr(col, "year", str(col)[:4])
                    hist_records.append(
                        {
                            "Year": str(yr),
                            "DIO": h_dio,
                            "DSO": h_dso,
                            "DPO": h_dpo,
                            "CCC": h_dio + h_dso - h_dpo,
                        }
                    )

        dio = (inventory / cogs) * 365.0 if cogs > 0 else 0.0
        dso = (receivables / revenue) * 365.0 if revenue > 0 else 0.0
        dpo = (payables / cogs) * 365.0 if cogs > 0 else 0.0
        ccc = dio + dso - dpo
        daily_cogs = cogs / 365.0
        daily_sales = revenue / 365.0

        base_inv_val = dio * daily_cogs
        base_rec_val = dso * daily_sales
        base_pay_val = dpo * daily_cogs
        base_nwc = base_inv_val + base_rec_val - base_pay_val

        return {
            "Name": company_name,
            "Symbol": sym,
            "DIO": dio,
            "DSO": dso,
            "DPO": dpo,
            "CCC": ccc,
            "Daily_COGS": daily_cogs,
            "Daily_Sales": daily_sales,
            "Inventory": inventory,
            "Receivables": receivables,
            "Payables": payables,
            "Base_NWC": base_nwc,
            "History": hist_records,
        }
    except Exception:
        return None


file_bytes = uploaded_file.getvalue() if uploaded_file is not None else None
file_name = uploaded_file.name if uploaded_file is not None else ""

with st.spinner("Processing working capital fundamentals..."):
    data = process_working_capital(file_bytes, file_name, ticker)

if not data:
    st.error(
        "Could not load working capital data. Check the ticker symbol (or wait a moment if Yahoo Finance is rate-limiting) "
        "or ensure your uploaded file has 'Metric' and 'Amount' columns."
    )
    st.stop()

sym = data["Symbol"]

# --- 4. SHOCK CALCULATIONS ---
new_dio = max(0.0, data["DIO"] + inventory_shock)
new_dso = max(0.0, data["DSO"] + receivables_shock)
new_dpo = max(0.0, data["DPO"] + payables_shock)
new_ccc = new_dio + new_dso - new_dpo

stress_inv_val = new_dio * data["Daily_COGS"]
stress_rec_val = new_dso * data["Daily_Sales"]
stress_pay_val = new_dpo * data["Daily_COGS"]
stress_nwc = stress_inv_val + stress_rec_val - stress_pay_val

base_facility = max(0.0, data["Base_NWC"])
stress_facility = max(0.0, stress_nwc)
additional_funding_req = max(0.0, stress_nwc - data["Base_NWC"])
total_financing_cost = stress_facility * (borrowing_rate / 100.0)
incremental_financing_cost = additional_funding_req * (borrowing_rate / 100.0)

# Primary sensitivity check (largest cash impact per 1-day shift)
primary_lever = "Inventory / Payables (COGS-driven)" if data["Daily_COGS"] >= data["Daily_Sales"] else "Receivables (Revenue-driven)"

# --- 5. EXECUTIVE SUMMARY ---
st.markdown(
    f"""
    <div class="exec-summary">
        <h3>{data['Name']} — Liquidity Snapshot</h3>
        <div style="display: flex; justify-content: space-between; flex-wrap: wrap; gap: 20px;">
            <div style="flex: 1; min-width: 240px;">
                <strong>Base Cycle Parameters</strong><br>
                • CCC: <strong>{data['CCC']:.1f} days</strong><br>
                • Inventory (DIO): {data['DIO']:.1f} days &nbsp;|&nbsp; Receivables (DSO): {data['DSO']:.1f} days &nbsp;|&nbsp; Payables (DPO): {data['DPO']:.1f} days<br>
                • Net Working Capital Tied Up: <strong>{sym} {data['Base_NWC']:,.0f}</strong><br>
                • Primary Cash Sensitivity: {primary_lever}
            </div>
            <div style="flex: 1; min-width: 240px; padding-left: 20px; border-left: 1px solid #93c5fd;">
                <strong>Active Scenario ({scenario_preset})</strong><br>
                • Stressed CCC: <strong>{new_ccc:.1f} days</strong> ({(new_ccc - data['CCC']):+.1f} days vs base)<br>
                • Stressed NWC Requirement: <strong>{sym} {stress_nwc:,.0f}</strong><br>
                • Additional Cash Required: <strong style="color: #dc2626; font-size: 1.08em;">{sym} {additional_funding_req:,.0f}</strong><br>
                • Incremental Financing Cost (@ {borrowing_rate:.1f}%): <strong style="color: #dc2626;">{sym} {incremental_financing_cost:,.0f} / yr</strong>
            </div>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# --- 6. CASH CYCLE & METRICS DASHBOARD ---
st.markdown('<h2 class="section-header">2. Cash Conversion Cycle (CCC) & Cash Requirements</h2>', unsafe_allow_html=True)

st.markdown(
    f"**Exact Formula:** `CCC = DIO ({new_dio:.1f}) + DSO ({new_dso:.1f}) - DPO ({new_dpo:.1f}) = {new_ccc:.1f} days`"
)

if new_ccc < 0:
    risk_text = "Negative CCC (Favorable) — Cash is collected before suppliers are paid."
    risk_color = "#16a34a"
elif new_ccc <= 30:
    risk_text = "Low Cash Risk (0–30 days) — Manageable short-term funding gap."
    risk_color = "#ca8a04"
elif new_ccc <= 60:
    risk_text = "Moderate Cash Risk (31–60 days) — Material working capital financing required."
    risk_color = "#ea580c"
else:
    risk_text = "High Cash Risk (60+ days) — Significant liquidity gap; monitor overtrading risk closely."
    risk_color = "#dc2626"

st.markdown(
    f"**Operational Cash Risk Classification:** <span style='color:{risk_color}; font-weight:700;'>{risk_text}</span>",
    unsafe_allow_html=True,
)

c1, c2, c3, c4 = st.columns(4)


def metric_html(label, days, cash_val, delta_days, desc, accent="#2563eb", value_color="#1e3a8a"):
    return f"""
    <div class="metric-card" style="border-top-color: {accent};">
        <div class="metric-label">{label}</div>
        <div class="metric-value" style="color: {value_color};">{days:.1f} Days</div>
        <div class="metric-sub">{delta_days:+.1f} Days vs Base</div>
        <div class="metric-cash">{sym} {cash_val:,.0f}</div>
        <div class="tooltip-text">{desc}</div>
    </div>
    """


with c1:
    st.markdown(
        metric_html(
            "DIO (Inventory)",
            new_dio,
            stress_inv_val,
            new_dio - data["DIO"],
            "Avg. days inventory sits before sale. Higher DIO ties up more cash.",
        ),
        unsafe_allow_html=True,
    )
with c2:
    st.markdown(
        metric_html(
            "DSO (Receivables)",
            new_dso,
            stress_rec_val,
            new_dso - data["DSO"],
            "Avg. days to collect cash after a sale. Higher DSO slows cash inflows.",
        ),
        unsafe_allow_html=True,
    )
with c3:
    st.markdown(
        metric_html(
            "DPO (Payables)",
            new_dpo,
            -stress_pay_val,
            new_dpo - data["DPO"],
            "Avg. days taken to pay suppliers. Higher DPO provides more supplier financing.",
            accent="#16a34a",
            value_color="#15803d",
        ),
        unsafe_allow_html=True,
    )
with c4:
    ccc_accent = "#16a34a" if new_ccc <= 0 else "#dc2626"
    st.markdown(
        metric_html(
            "CCC (Net Cash Gap)",
            new_ccc,
            stress_nwc,
            new_ccc - data["CCC"],
            "Net operational funding cycle. Positive = cash required; Negative = supplier-funded.",
            accent=ccc_accent,
            value_color=ccc_accent,
        ),
        unsafe_allow_html=True,
    )

# --- 7. OPERATING CYCLE TIMELINE ---
st.markdown('<h2 class="section-header">3. Operating Cycle Timeline</h2>', unsafe_allow_html=True)
st.caption("Supplier -> Inventory -> Customer -> Cash. Highlighted band shows the net Cash Conversion Cycle.")

max_day = max(new_dio + new_dso, new_dpo, 10.0)
timeline_fig = go.Figure()

timeline_fig.add_trace(
    go.Scatter(
        x=[0, max_day + 10],
        y=[0, 0],
        mode="lines",
        line=dict(color="#94a3b8", width=3),
        showlegend=False,
    )
)

events = [
    ("Day 0:<br>Inventory Purchased", 0.0, "#0f172a", "bottom center"),
    (f"Day {new_dpo:.1f}:<br>Supplier Paid", new_dpo, "#dc2626", "top center"),
    (f"Day {new_dio:.1f}:<br>Inventory Sold", new_dio, "#2563eb", "bottom center"),
    (f"Day {(new_dio + new_dso):.1f}:<br>Customer Cash Received", new_dio + new_dso, "#16a34a", "top center"),
]

for label, x_val, color, pos in events:
    timeline_fig.add_trace(
        go.Scatter(
            x=[x_val],
            y=[0],
            mode="markers+text",
            marker=dict(size=14, color=color, line=dict(color="white", width=2)),
            text=[label],
            textposition=pos,
            textfont=dict(color="#0f172a", size=12),
            showlegend=False,
        )
    )

ccc_start = min(new_dpo, new_dio + new_dso)
ccc_end = max(new_dpo, new_dio + new_dso)
band_color = "#ef4444" if new_ccc > 0 else "#22c55e"
label_color = "#b91c1c" if new_ccc > 0 else "#15803d"

timeline_fig.add_shape(
    type="rect",
    x0=ccc_start,
    y0=-0.06,
    x1=ccc_end,
    y1=0.06,
    line=dict(width=0),
    fillcolor=band_color,
    opacity=0.28,
)
timeline_fig.add_annotation(
    x=(ccc_start + ccc_end) / 2.0,
    y=0.14,
    text=f"<b>CCC: {new_ccc:.1f} days ({'Cash Gap' if new_ccc > 0 else 'Cash Surplus'})</b>",
    showarrow=False,
    font=dict(size=14, color=label_color),
)

timeline_fig.update_layout(
    height=260,
    xaxis=dict(showgrid=False, zeroline=False, showticklabels=False, range=[-max_day * 0.1, max_day * 1.15]),
    yaxis=dict(showgrid=False, zeroline=False, showticklabels=False, range=[-0.26, 0.26]),
    margin=dict(l=20, r=20, t=20, b=20),
    plot_bgcolor="white",
    paper_bgcolor="white",
)
st.plotly_chart(timeline_fig, use_container_width=True)

# --- 8. IMPACT ANALYSIS & FUNDING REQUIREMENT ---
st.markdown('<h2 class="section-header">4. Impact Analysis & Short-Term Funding Requirement</h2>', unsafe_allow_html=True)
col_fund1, col_fund2 = st.columns([1.2, 1])

with col_fund1:
    st.markdown("#### What Changed? (Driver Impact vs Base Case)")

    def render_impact(label, delta_days, val_change):
        color_class = "negative-impact" if val_change <= 0 else "positive-impact"
        return f"""
        <div class="impact-row">
            <span><strong>{label}</strong> ({delta_days:+.1f} days)</span>
            <span class="{color_class}">{sym} {val_change:+,.0f}</span>
        </div>
        """

    dio_delta = new_dio - data["DIO"]
    dso_delta = new_dso - data["DSO"]
    dpo_delta = new_dpo - data["DPO"]

    dio_impact = dio_delta * data["Daily_COGS"]
    dso_impact = dso_delta * data["Daily_Sales"]
    dpo_impact = -dpo_delta * data["Daily_COGS"]

    st.markdown(render_impact("Inventory (DIO)", dio_delta, dio_impact), unsafe_allow_html=True)
    st.markdown(render_impact("Receivables (DSO)", dso_delta, dso_impact), unsafe_allow_html=True)
    st.markdown(render_impact("Payables (DPO)", dpo_delta, dpo_impact), unsafe_allow_html=True)

with col_fund2:
    st.markdown("#### Short-Term Funding & Financing Cost")
    st.markdown(
        f"""
        * **Base Facility Required:** `{sym} {base_facility:,.0f}`
        * **Stressed Facility Required:** `{sym} {stress_facility:,.0f}`
        * **Additional Cash Required:** `{sym} {additional_funding_req:,.0f}`
        * **Total Annual Financing Cost ({borrowing_rate:.1f}%):** `{sym} {total_financing_cost:,.0f}`
        * **Incremental Stress Cost:** `{sym} {incremental_financing_cost:,.0f}`
        """
    )

# --- 9. MARKET CONTEXT: TRENDS, PEERS, SUB-LEDGER ---
st.markdown('<h2 class="section-header">5. Market Context & Sub-Ledger Drill-Down</h2>', unsafe_allow_html=True)
tab_hist, tab_peer, tab_ledger = st.tabs(["Historical Trends", "Peer Benchmarking", "Sub-Ledger Details"])

with tab_hist:
    if data["History"] and len(data["History"]) >= 2:
        hist_df = pd.DataFrame(data["History"])
        st.caption(f"Reported annual working capital efficiency for {data['Name']}.")
    else:
        st.caption("Simulated multi-year trend (upload multi-year statements or use a live ticker for reported history).")
        hist_df = pd.DataFrame(
            {
                "Year": ["FY-3", "FY-2", "FY-1", "Current"],
                "DIO": [max(0, data["DIO"] - 6), max(0, data["DIO"] - 4), max(0, data["DIO"] - 2), data["DIO"]],
                "DSO": [max(0, data["DSO"] - 1.5), max(0, data["DSO"] - 1.0), max(0, data["DSO"] - 0.5), data["DSO"]],
                "DPO": [data["DPO"] + 2.0, data["DPO"] + 1.2, data["DPO"] + 0.5, data["DPO"]],
            }
        )
        hist_df["CCC"] = hist_df["DIO"] + hist_df["DSO"] - hist_df["DPO"]

    trend_fig = go.Figure()
    trend_fig.add_trace(go.Scatter(x=hist_df["Year"], y=hist_df["DIO"], mode="lines+markers", name="DIO", line=dict(color="#2563eb", width=2.5)))
    trend_fig.add_trace(go.Scatter(x=hist_df["Year"], y=hist_df["DSO"], mode="lines+markers", name="DSO", line=dict(color="#d97706", width=2.5)))
    trend_fig.add_trace(go.Scatter(x=hist_df["Year"], y=hist_df["DPO"], mode="lines+markers", name="DPO", line=dict(color="#16a34a", width=2.5)))
    trend_fig.add_trace(go.Scatter(x=hist_df["Year"], y=hist_df["CCC"], mode="lines+markers", name="CCC", line=dict(color="#dc2626", width=3.5, dash="dash")))

    trend_fig.update_layout(
        height=350,
        template="plotly_white",
        yaxis_title="Days",
        margin=dict(l=20, r=20, t=30, b=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    st.plotly_chart(trend_fig, use_container_width=True)

with tab_peer:
    st.caption("Illustrative benchmark comparison against sector profiles.")
    peer_df = pd.DataFrame(
        {
            "Company": [data["Name"], "Direct Peer (Lean Cycle)", "Sector Peer (Extended Cycle)", "Illustrative Median"],
            "DIO": [data["DIO"], data["DIO"] * 0.85, data["DIO"] * 1.25, data["DIO"] * 1.05],
            "DSO": [data["DSO"], data["DSO"] * 0.80, data["DSO"] * 1.30, data["DSO"] * 1.10],
            "DPO": [data["DPO"], data["DPO"] * 0.95, data["DPO"] * 1.10, data["DPO"] * 0.90],
        }
    )
    peer_df["CCC"] = peer_df["DIO"] + peer_df["DSO"] - peer_df["DPO"]
    st.dataframe(
        peer_df.style.format({col: "{:.1f}" for col in ["DIO", "DSO", "DPO", "CCC"]}),
        use_container_width=True,
        hide_index=True,
    )
    st.caption