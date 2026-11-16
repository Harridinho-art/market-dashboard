import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import hashlib
from datetime import datetime, timedelta

streamlit_code = """import streamlit as st
import yfinance as yf
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import hashlib
from datetime import datetime, timedelta

# --- 1. PAGE SETUP & CUSTOM STYLING (NO SIDEBAR) ---
st.set_page_config(page_title="Working Capital Engine", layout="wide", initial_sidebar_state="collapsed")
st.markdown(\"\"\"
    <style>
    .metric-card {
        background-color: #1e1e1e;
        border-radius: 8px;
        padding: 20px;
        border-top: 4px solid #3b82f6;
        text-align: center;
    }
    .metric-value { font-size: 28px; font-weight: bold; color: #60a5fa; }
    .metric-label { font-size: 14px; color: #9ca3af; font-weight: 600; text-transform: uppercase; }
    .warning-box {
        background-color: #2a2212; border-left: 5px solid #eab308; padding: 15px; border-radius: 4px; margin-bottom: 20px; color: #d1d5db;
    }
    .exec-summary {
        background-color: #1a2233; padding: 20px; border-radius: 8px; margin-bottom: 30px; border-left: 5px solid #3b82f6; color: #d1d5db;
    }
    .exec-summary h3 { margin-top: 0; color: #60a5fa; margin-bottom: 15px; }
    .impact-row { display: flex; justify-content: space-between; padding: 10px 0; border-bottom: 1px solid #374151; font-size: 15px;}
    .positive-impact { color: #ef4444; font-weight: bold; } /* Red for bad cash impact */
    .negative-impact { color: #22c55e; font-weight: bold; } /* Green for good cash impact */
    .section-header { margin-top: 30px; margin-bottom: 15px; color: #e5e7eb; border-bottom: 1px solid #374151; padding-bottom: 10px; }
    .tooltip-text { font-size: 12px; color: #9ca3af; margin-top: 8px; font-style: italic; line-height: 1.3;}
    </style>
\"\"\", unsafe_allow_html=True)

st.title("Corporate Liquidity: Working Capital & Stress-Test Engine")
st.markdown("Analyze the Cash Conversion Cycle (CCC), detect overtrading risks, and quantify short-term funding requirements.")

# 13. Data Quality Warnings
st.markdown(\"\"\"
<div class="warning-box">
    <strong>⚠️ Data Quality & Model Limitations:</strong> Financial statements contain annual figures. DIO, DSO and DPO are estimates based on reported balances and flows. CCC does not capture all liquidity requirements, including payroll, tax, capital expenditure, debt maturities and other operating cash flows. Use this as a directional stress-testing tool.
</div>
\"\"\", unsafe_allow_html=True)

# --- 2. MAIN WINDOW CONTROL PANEL ---
st.subheader("1. Operational Control Panel")
st.caption("Upload your own working capital ledger, or search a live corporate ticker. Select a scenario to stress-test policies.")

with st.container(border=True):
    col_upload, col_ticker, col_sliders = st.columns([1, 1, 1.5])
    
    with col_upload:
        st.markdown("**Option A: Custom Upload**")
        uploaded_file = st.file_uploader("Upload Ledger (CSV/Excel)", type=["csv", "xlsx", "xls"], help="Requires columns: 'Metric' and 'Amount' (Inventory, Receivables, Payables, Revenue, COGS)")
        
    with col_ticker:
        st.markdown("**Option B: Live Market Data**")
        ticker = st.text_input("Analyze Corporate Ticker:", value="MSFT").upper()
        st.caption("*Leave upload blank to use live ticker.*")
        
    with col_sliders:
        st.markdown("**Stress-Test Scenarios**")
        c1, c2 = st.columns(2)
        with c1:
            scenario_preset = st.selectbox("Scenario Preset", 
                ["Custom", "Base Case (+0 days)", "Mild Stress (+5/-5 days)", "Severe Stress (+15/-15 days)", "Extreme Stress (+30/-30 days)"]
            )
            borrowing_rate = st.number_input("Short-Term Borrowing Rate (%)", 1.0, 25.0, 11.5, 0.5)
        
        with c2:
            if scenario_preset == "Base Case (+0 days)":
                inventory_shock, receivables_shock, payables_shock = 0, 0, 0
            elif scenario_preset == "Mild Stress (+5/-5 days)":
                inventory_shock, receivables_shock, payables_shock = 5, 5, -5
            elif scenario_preset == "Severe Stress (+15/-15 days)":
                inventory_shock, receivables_shock, payables_shock = 15, 15, -15
            elif scenario_preset == "Extreme Stress (+30/-30 days)":
                inventory_shock, receivables_shock, payables_shock = 30, 30, -30
            else:
                inventory_shock = st.slider("DIO Change", -30, 60, 0, 1)
                receivables_shock = st.slider("DSO Change", -30, 60, 0, 1)
                payables_shock = st.slider("DPO Change", -60, 30, 0, 1)

# --- 3. DATA ENGINE (DUAL MODE) ---
@st.cache_data(ttl=3600)
def process_working_capital(file, t_symbol):
    try:
        if file is not None:
            if file.name.endswith('.csv'):
                df_raw = pd.read_csv(file)
            else:
                df_raw = pd.read_excel(file)
            val_map = dict(zip(df_raw['Metric'].str.lower(), df_raw['Amount']))
            
            inventory = val_map.get('inventory', 0)
            receivables = val_map.get('accounts receivable', val_map.get('receivables', 0))
            payables = val_map.get('accounts payable', val_map.get('payables', 0))
            revenue = val_map.get('revenue', val_map.get('sales', 1))
            cogs = val_map.get('cost of goods sold', val_map.get('cogs', revenue * 0.6))
            company_name = "Custom Uploaded Profile"
            sym = "R"
            
        else:
            t = yf.Ticker(t_symbol)
            bs = t.balance_sheet
            inc = t.income_stmt
            info = t.info
            
            curr_code = info.get('financialCurrency', 'USD')
            sym = {'ZAR': 'R', 'USD': '$', 'GBP': '£', 'EUR': '€'}.get(curr_code, curr_code)
            
            inventory = bs.loc['Inventory'].iloc[0] if 'Inventory' in bs.index else 0
            receivables = bs.loc['Accounts Receivable'].iloc[0] if 'Accounts Receivable' in bs.index else 0
            payables = bs.loc['Accounts Payable'].iloc[0] if 'Accounts Payable' in bs.index else 0
            revenue = inc.loc['Total Revenue'].iloc[0] if 'Total Revenue' in inc.index else 1
            cogs = abs(inc.loc['Cost Of Revenue'].iloc[0]) if 'Cost Of Revenue' in inc.index else (revenue * 0.6)
            company_name = info.get('shortName', t_symbol)

        dio = (inventory / cogs) * 365 if cogs > 0 else 0
        dso = (receivables / revenue) * 365 if revenue > 0 else 0
        dpo = (payables / cogs) * 365 if cogs > 0 else 0
        ccc = dio + dso - dpo
        daily_cogs = cogs / 365
        daily_sales = revenue / 365
        
        base_inv_val = dio * daily_cogs
        base_rec_val = dso * daily_sales
        base_pay_val = dpo * daily_cogs
        base_nwc = base_inv_val + base_rec_val - base_pay_val

        return {
            "Name": company_name, "Symbol": sym, 
            "DIO": dio, "DSO": dso, "DPO": dpo, "CCC": ccc,
            "Daily_COGS": daily_cogs, "Daily_Sales": daily_sales,
            "Inventory": float(inventory) if pd.notna(inventory) else 0.0,
            "Receivables": float(receivables) if pd.notna(receivables) else 0.0,
            "Payables": float(payables) if pd.notna(payables) else 0.0,
            "Base_NWC": base_nwc
        }
    except Exception as e:
        return None

with st.spinner("Processing Working Capital fundamentals..."):
    data = process_working_capital(uploaded_file, ticker)

if not data:
    st.error("Could not load working capital data. Check the ticker or ensure your uploaded file has 'Metric' and 'Amount' columns.")
    st.stop()

sym = data["Symbol"]

# --- 4. SHOCK CALCULATIONS ---
new_dio = max(0, data["DIO"] + inventory_shock)
new_dso = max(0, data["DSO"] + receivables_shock)
new_dpo = max(0, data["DPO"] + payables_shock)
new_ccc = new_dio + new_dso - new_dpo

stress_inv_val = new_dio * data["Daily_COGS"]
stress_rec_val = new_dso * data["Daily_Sales"]
stress_pay_val = new_dpo * data["Daily_COGS"]
stress_nwc = stress_inv_val + stress_rec_val - stress_pay_val

additional_funding_req = max(0, stress_nwc - data["Base_NWC"])
annual_financing_cost = additional_funding_req * (borrowing_rate / 100)

# 12. Executive Summary Block
st.markdown(f\"\"\"
<div class="exec-summary">
    <h3>{data['Name']} — Liquidity Snapshot</h3>
    <div style="display: flex; justify-content: space-between; flex-wrap: wrap;">
        <div style="flex: 1; min-width: 200px;">
            <strong>Base Cycle Parameters:</strong><br>
            • CCC: <strong>{data['CCC']:.0f} days</strong><br>
            • Inventory: {data['DIO']:.0f} days<br>
            • Receivables: {data['DSO']:.0f} days<br>
            • Payables: {data['DPO']:.0f} days<br>
            • Est. Working Capital Req.: {sym} {data['Base_NWC']:,.0f}
        </div>
        <div style="flex: 1; min-width: 200px; padding-left: 20px; border-left: 1px solid #4b5563;">
            <strong>Stress Scenario ({scenario_preset}):</strong><br>
            • Stressed CCC: <strong>{new_ccc:.0f} days</strong><br>
            • Additional Funding Required: <strong style="color: #ef4444; font-size: 1.1em;">{sym} {additional_funding_req:,.0f}</strong><br>
            • Annual Financing Cost: <strong style="color: #ef4444;">{sym} {annual_financing_cost:,.0f}</strong><br>
        </div>
    </div>
</div>
\"\"\", unsafe_allow_html=True)


# --- 5. CASH CYCLE & METRICS DASHBOARD ---
st.markdown('<h2 class="section-header">2. Cash Conversion Cycle (CCC) & Cash Requirements</h2>', unsafe_allow_html=True)

# 1. CCC Calculation Discrepancy & 5. Cash Risk
st.markdown(f"**Exact Calculation:** `CCC = DIO ({new_dio:.0f}) + DSO ({new_dso:.0f}) - DPO ({new_dpo:.0f}) = {new_ccc:.0f} days`")

risk_text, risk_color = "", ""
if new_ccc < 0:
    risk_text, risk_color = "Negative (Favorable) - Cash is collected before suppliers are paid.", "#22c55e"
elif new_ccc <= 30:
    risk_text, risk_color = "Low Risk - Manageable cash gap (0-30 days).", "#eab308"
elif new_ccc <= 60:
    risk_text, risk_color = "Moderate Risk - Cash gap requiring financing (31-60 days).", "#f97316"
else:
    risk_text, risk_color = "High Risk - Significant cash gap requiring substantial financing (60+ days).", "#ef4444"

st.markdown(f"**Cash Risk Indicator:** <span style='color:{risk_color}; font-weight:bold;'>{risk_text}</span>", unsafe_allow_html=True)

c1, c2, c3, c4 = st.columns(4)

def metric_html(label, days, val, delta_days, desc):
    sign = "+" if delta_days > 0 else ""
    return f\"\"\"
    <div class="metric-card" style="margin-bottom:10px;">
        <div class="metric-label">{label}</div>
        <div class="metric-value">{days:.0f} Days</div>
        <div style="font-size: 13px; color: #9ca3af; margin-bottom: 8px;">{sign}{delta_days:.0f} Days vs Base</div>
        <div style="font-size: 20px; font-weight: bold; color: #e5e7eb;">{sym} {abs(val):,.0f}</div>
        <div class="tooltip-text">{desc}</div>
    </div>
    \"\"\"

with c1:
    st.markdown(metric_html("DIO (Inventory)", new_dio, stress_inv_val, inventory_shock, 
                "Avg. days inventory remains invested before being sold. Higher = more cash tied up."), unsafe_allow_html=True)
with c2:
    st.markdown(metric_html("DSO (Receivables)", new_dso, stress_rec_val, receivables_shock, 
                "Avg. days between making a sale and receiving cash. Higher = slower cash collection."), unsafe_allow_html=True)
with c3:
    st.markdown(metric_html("DPO (Payables)", new_dpo, -stress_pay_val, payables_shock, 
                "Avg. days company takes to pay suppliers. Higher = more supplier financing."), unsafe_allow_html=True)
with c4:
    color = "#22c55e" if new_ccc <= 0 else "#ef4444"
    st.markdown(f\"\"\"
    <div class="metric-card" style="margin-bottom:10px; border-top-color: {color};">
        <div class="metric-label">CCC (Net Cash Gap)</div>
        <div class="metric-value" style="color: {color};">{new_ccc:.0f} Days</div>
        <div style="font-size: 13px; color: #9ca3af; margin-bottom: 8px;">{(new_ccc - data['CCC']):.0f} Days vs Base</div>
        <div style="font-size: 20px; font-weight: bold; color: #e5e7eb;">{sym} {abs(stress_nwc):,.0f}</div>
        <div class="tooltip-text">Net operational cash requirement. Positive = cash deficit.</div>
    </div>
    \"\"\", unsafe_allow_html=True)


# --- 6. THE NEW VISUALIZATION: CCC GANTT TIMELINE ---
st.markdown('<h2 class="section-header">3. Operating Cycle Timeline</h2>', unsafe_allow_html=True)
st.caption("A calendar view of cash flow. The red bar represents the physical days the business must survive without cash.")

timeline_fig = go.Figure()

# Base line
timeline_fig.add_trace(go.Scatter(x=[0, max(new_dio+new_dso, new_dpo) + 10], y=[0, 0], mode='lines', line=dict(color='#4b5563', width=2), showlegend=False))

# Markers
events = [
    ("Day 0: Inventory Purchased", 0, '#e5e7eb', 'bottom center'),
    (f"Day {new_dpo:.0f}: Supplier Paid", new_dpo, '#ef4444', 'top center'),
    (f"Day {new_dio:.0f}: Inventory Sold", new_dio, '#3b82f6', 'bottom center'),
    (f"Day {(new_dio+new_dso):.0f}: Cash Received", new_dio+new_dso, '#22c55e', 'top center')
]

for label, x_val, color, pos in events:
    timeline_fig.add_trace(go.Scatter(
        x=[x_val], y=[0], mode='markers+text',
        marker=dict(size=14, color=color, line=dict(color='white', width=1)),
        text=[label], textposition=pos,
        textfont=dict(color='#d1d5db'),
        name=label
    ))

# Highlight CCC
ccc_start = min(new_dpo, new_dio+new_dso)
ccc_end = max(new_dpo, new_dio+new_dso)
timeline_fig.add_shape(type="rect",
    x0=ccc_start, y0=-0.08, x1=ccc_end, y1=0.08,
    line=dict(width=0), fillcolor="#ef4444" if new_ccc > 0 else "#22c55e", opacity=0.35
)
timeline_fig.add_annotation(
    x=(ccc_start+ccc_end)/2, y=0.12,
    text=f"CCC: {new_ccc:.0f} days {'Gap' if new_ccc > 0 else 'Surplus'}",
    showarrow=False, font=dict(size=16, color="#fca5a5" if new_ccc > 0 else "#86efac", weight="bold")
)

timeline_fig.update_layout(
    height=280, 
    xaxis=dict(showgrid=False, zeroline=False, showticklabels=False, range=[-5, max(new_dio+new_dso, new_dpo) + 20]), 
    yaxis=dict(showgrid=False, zeroline=False, showticklabels=False, range=[-0.25, 0.25]), 
    margin=dict(l=20, r=20, t=20, b=20), 
    plot_bgcolor='rgba(0,0,0,0)',
    paper_bgcolor='rgba(0,0,0,0)'
)
st.plotly_chart(timeline_fig, use_container_width=True)


# --- 7. IMPACT ANALYSIS & OVERTRADING ---
st.markdown('<h2 class="section-header">4. Impact Analysis & Overtrading Risk</h2>', unsafe_allow_html=True)
col_fund1, col_fund2 = st.columns([1.2, 1])

with col_fund1:
    st.markdown("#### Driver Changes (What Changed vs Base)")
    def render_impact(label, delta_days, val_change, is_good):
        color_class = "negative-impact" if is_good else "positive-impact"
        sign = "+" if delta_days > 0 else ""
        return f\"\"\"
        <div class="impact-row">
            <span style="color:#e5e7eb;">{label} ({sign}{delta_days:.0f} days):</span>
            <span class="{color_class}">Requirement: {sym} {val_change:,.0f}</span>
        </div>
        \"\"\"
    
    dio_impact = inventory_shock * data["Daily_COGS"]
    st.markdown(render_impact("DIO Impact", inventory_shock, dio_impact, dio_impact <= 0), unsafe_allow_html=True)
    
    dso_impact = receivables_shock * data["Daily_Sales"]
    st.markdown(render_impact("DSO Impact", receivables_shock, dso_impact, dso_impact <= 0), unsafe_allow_html=True)
    
    dpo_impact = -payables_shock * data["Daily_COGS"] # Negative DPO means WE need more cash
    st.markdown(render_impact("DPO Impact", payables_shock, dpo_impact, dpo_impact <= 0), unsafe_allow_html=True)

with col_fund2:
    st.markdown("#### Capital Funding Requirement")
    st.markdown(f"To sustain operations with a Cash Conversion Cycle of **{new_ccc:.0f} days**, the company requires a short-term liquidity bridge (overdraft):")
    st.markdown(f"* **Required Facility:** `{sym} {stress_nwc:,.0f}`")
    st.markdown(f"* **Additional Funding Needed vs Base:** <span style='color:#ef4444;font-weight:bold;'>`{sym} {additional_funding_req:,.0f}`</span>", unsafe_allow_html=True)
    st.markdown(f"* **New Annual Interest Cost:** `{sym} {annual_financing_cost:,.0f}`")


# --- 8 & 9. MARKET CONTEXT: TRENDS & PEERS ---
st.markdown('<h2 class="section-header">5. Market Context</h2>', unsafe_allow_html=True)
tab_hist, tab_peer, tab_ledger = st.tabs(["Historical Trends", "Peer Benchmarking", "Sub-Ledger Details"])

with tab_hist:
    st.markdown("*(Simulated historical data for demonstration)*")
    hist_years = ["2023", "2024", "2025", "2026 (Base)"]
    hist_dio = [45.2, 48.1, 52.5, data["DIO"]]
    hist_dso = [7.1, 7.5, 7.8, data["DSO"]]
    hist_dpo = [68.5, 67.2, 66.5, data["DPO"]]
    hist_ccc = [a+b-c for a,b,c in zip(hist_dio, hist_dso, hist_dpo)]
    
    trend_fig = go.Figure()
    trend_fig.add_trace(go.Scatter(x=hist_years, y=hist_dio, mode='lines+markers', name='DIO', line=dict(color='#3b82f6')))
    trend_fig.add_trace(go.Scatter(x=hist_years, y=hist_dso, mode='lines+markers', name='DSO', line=dict(color='#f59e0b')))
    trend_fig.add_trace(go.Scatter(x=hist_years, y=hist_dpo, mode='lines+markers', name='DPO', line=dict(color='#22c55e')))
    trend_fig.add_trace(go.Scatter(x=hist_years, y=hist_ccc, mode='lines+markers', name='CCC', line=dict(color='#ef4444', width=4, dash='dash')))
    trend_fig.update_layout(
        height=350, margin=dict(l=20, r=20, t=30, b=20), 
        plot_bgcolor='rgba(0,0,0,0)', paper_bgcolor='rgba(0,0,0,0)',
        font=dict(color='#d1d5db'), legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
    )
    st.plotly_chart(trend_fig, use_container_width=True)

with tab_peer:
    st.markdown("*(Simulated peer data for demonstration)*")
    peer_data = {
        "Company": [data['Name'], "Peer A (Direct Comp)", "Peer B (Broader Sector)", "Industry Median"],
        "DIO": [data['DIO'], data['DIO']*0.8, data['DIO']*1.3, data['DIO']*1.1],
        "DSO": [data['DSO'], data['DSO']*0.6, data['DSO']*1.5, data['DSO']*1.2],
        "DPO": [data['DPO'], data['DPO']*0.8, data['DPO']*1.1, data['DPO']*0.9],
    }
    peer_df = pd.DataFrame(peer_data)
    peer_df["CCC"] = peer_df["DIO"] + peer_df["DSO"] - peer_df["DPO"]
    st.dataframe(peer_df.style.format({col: "{:.1f}" for col in ["DIO", "DSO", "DPO", "CCC"]}), use_container_width=True)
    st.caption("Note: Working capital structures differ substantially between industries. Ensure comparisons account for sub-sector differences.")

with tab_ledger:
    if uploaded_file is not None:
        st.success("Internal ERP Data Loaded. (File uploaded successfully).")
    else:
        st.info(f"💡 **Public Reporting Notice:** Public companies keep individual customer and supplier invoices confidential. The ledgers below are generated to accurately scale against {data['Name']}'s reported balance sheet.")
        
        seed = int(hashlib.md5(ticker.encode()).hexdigest(), 16) % (2**32)
        rng = np.random.default_rng(seed)
        today = datetime.today()
        
        # 1. A/R
        ar_balance = data["Receivables"] if data["Receivables"] > 0 else 5_000_000
        ar_size = int(rng.integers(4, 9))
        ar_weights = rng.random(ar_size)
        ar_amounts = (ar_weights / ar_weights.sum()) * ar_balance
        industries = ["Mining & Resources", "Technology & IT", "Logistics & Freight", "Retail & Wholesale", "Manufacturing", "Energy & Utilities", "Healthcare"]
        ar_data = pd.DataFrame({
            "Customer ID": [f"CUST-{ticker[:3]}-{rng.integers(1000, 9999)}" for _ in range(ar_size)],
            "Industry": rng.choice(industries, ar_size),
            "Invoice Date": [(today - timedelta(days=int(d))).strftime('%Y-%m-%d') for d in rng.integers(5, 120, ar_size)],
            "Amount": ar_amounts
        })
        
        # 2. A/P
        ap_balance = data["Payables"] if data["Payables"] > 0 else 4_000_000
        ap_size = int(rng.integers(3, 7))
        ap_weights = rng.random(ap_size)
        ap_amounts = (ap_weights / ap_weights.sum()) * ap_balance
        vendor_cats = ["Raw Materials", "Logistics & Shipping", "Cloud Infrastructure", "Consulting & Advisory", "Heavy Machinery", "Legal & Compliance"]
        ap_data = pd.DataFrame({
            "Vendor ID": [f"VEND-{ticker[:3]}-{rng.integers(1000, 9999)}" for _ in range(ap_size)],
            "Category": rng.choice(vendor_cats, ap_size),
            "Due Date": [(today + timedelta(days=int(d))).strftime('%Y-%m-%d') for d in rng.integers(-10, 45, ap_size)],
            "Amount": ap_amounts
        })

        # 3. Inventory
        inv_balance = data["Inventory"] if data["Inventory"] > 0 else 6_000_000
        inv_size = int(rng.integers(3, 6))
        inv_weights = rng.random(inv_size)
        inv_amounts = (inv_weights / inv_weights.sum()) * inv_balance
        locations = ["eMalahleni Central Depot", "Richards Bay Terminal", "Johannesburg Logistics Hub", "Durban Port Siding", "Cape Town DC", "Kusile Storage Facility"]
        inv_data = pd.DataFrame({
            "SKU": [f"SKU-{ticker}-{rng.integers(1000, 9999)}" for _ in range(inv_size)],
            "Warehouse Location": rng.choice(locations, inv_size, replace=False),
            "Total Value": inv_amounts,
            "Units on Hand": rng.integers(100, 25000, inv_size)
        })
        inv_data["Unit Cost"] = inv_data["Total Value"] / inv_data["Units on Hand"]

        # Display tabs inside ledger
        tab_l_ar, tab_l_ap, tab_l_inv = st.tabs(["Accounts Receivable (A/R)", "Accounts Payable (A/P)", "Inventory Valuation"])
        with tab_l_ar:
            st.dataframe(ar_data.style.format({"Amount": f"{sym} {{:,.0f}}"}), use_container_width=True, hide_index=True)
        with tab_l_ap:
            st.dataframe(ap_data.style.format({"Amount": f"{sym} {{:,.0f}}"}), use_container_width=True, hide_index=True)
        with tab_l_inv:
            st.dataframe(inv_data.style.format({"Total Value": f"{sym} {{:,.0f}}", "Unit Cost": f"{sym} {{:,.2f}}", "Units on Hand": "{:,.0f}"}), use_container_width=True, hide_index=True)
"""

with open('8_Working_Capital_Engine.py', 'w') as f:
    f.write(streamlit_code)

print("Updated 8_Working_Capital_Engine.py")