
import io
import os
import zipfile
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import streamlit as st


# -----------------------------
# Helpers
# -----------------------------

def fmt_currency(x: float) -> str:
    try:
        return f"${x:,.2f}"
    except Exception:
        return str(x)


def volume_breakdown_from_60d(total_60d: float) -> dict:
    daily = total_60d / 60.0
    weekly = daily * 7.0
    monthly = daily * 30.0
    return {
        "60d_total": float(round(total_60d, 2)),
        "daily_avg": float(round(daily, 2)),
        "weekly_avg": float(round(weekly, 2)),
        "monthly_avg": float(round(monthly, 2)),
    }


def naive_forecast_60d(total_60d: float) -> dict:
    # Per instruction: next 2 months and same period next year = last 60d total, 0% growth baseline
    return {
        "next_2_months": float(round(total_60d, 2)),
        "same_period_next_year": float(round(total_60d, 2)),
        "projected_growth_rate": 0.0,
    }


def custom_window_projection(total_60d: float, days: int) -> float:
    return float(round((total_60d / 60.0) * days, 2))


# -----------------------------
# Data Loading
# -----------------------------

def extract_zip_to_temp(uploaded_file) -> str:
    """Extract uploaded ZIP to a temporary directory and return the directory path."""
    tmp_dir = st.session_state.get("tmp_extract_dir")
    if tmp_dir and os.path.isdir(tmp_dir):
        # Clean existing dir to avoid mixing runs
        try:
            for root, dirs, files in os.walk(tmp_dir, topdown=False):
                for name in files:
                    os.remove(os.path.join(root, name))
                for name in dirs:
                    os.rmdir(os.path.join(root, name))
        except Exception:
            pass
    else:
        tmp_dir = os.path.join(st.session_state.get("app_workdir", "/tmp"), f"extract_{{datetime.now().strftime('%Y%m%d_%H%M%S')}}")
        os.makedirs(tmp_dir, exist_ok=True)
        st.session_state["tmp_extract_dir"] = tmp_dir

    # Extract
    with zipfile.ZipFile(uploaded_file, 'r') as z:
        z.extractall(tmp_dir)
    return tmp_dir


def find_merchant_workbook(root_dir: str) -> str:
    # Look for a likely merchant workbook, e.g., "customer_list-*.xlsx"
    candidates = []
    for f in os.listdir(root_dir):
        if f.lower().endswith(".xlsx") and ("customer_list" in f.lower() or "merchant" in f.lower()):
            candidates.append(os.path.join(root_dir, f))
    # Prefer the one with "customer_list" in its name
    if candidates:
        candidates = sorted(candidates, key=lambda p: ("customer_list" not in os.path.basename(p).lower(), os.path.basename(p).lower()))
        return candidates[0]
    raise FileNotFoundError("Could not locate the merchant workbook (e.g., customer_list-*.xlsx).")


def find_customer_csvs(root_dir: str) -> list:
    csvs = []
    for f in os.listdir(root_dir):
        if f.startswith("Customers-") and f.endswith(".csv"):
            csvs.append(os.path.join(root_dir, f))
    if not csvs:
        raise FileNotFoundError("No Customers-*.csv files found in the ZIP.")
    return sorted(csvs)


def load_merchants(merchant_xlsx_path: str) -> pd.DataFrame:
    df = pd.read_excel(merchant_xlsx_path, sheet_name=0)
    # Normalize expected numeric columns
    for col in ["MTD Volume", "Last Month Volume"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)
        else:
            df[col] = 0.0
    # 60-day proxy per instruction
    df["sixty_day_proxy"] = df["MTD Volume"] + df["Last Month Volume"]
    # Active definition (MTD>0 or LastMonth>0)
    df["is_active"] = (df["MTD Volume"] > 0) | (df["Last Month Volume"] > 0)
    # Momentum (simple potential signal)
    df["momentum"] = df["MTD Volume"] - df["Last Month Volume"]
    return df


def load_customers(customer_csv_paths: list, active_anchor: str = "today") -> pd.DataFrame:
    frames = [pd.read_csv(p) for p in customer_csv_paths]
    raw = pd.concat(frames, ignore_index=True)

    raw["Customer ID"] = raw["Customer ID"].astype(str).str.strip()
    raw["Marketing Allowed"] = raw["Marketing Allowed"].astype(str).str.strip().str.lower().isin(["true","yes","1","y"])
    
    # Handle datetime conversion with timezone information
    # First, try to clean up the datetime string by removing timezone info if present
    if "Customer Since" in raw.columns:
        # More robust datetime parsing
        def parse_datetime_safe(date_str):
            if pd.isna(date_str) or date_str == '' or str(date_str).strip() == '':
                return pd.NaT
            try:
                # Remove timezone abbreviations
                clean_str = str(date_str).strip()
                clean_str = clean_str.replace(' EDT', '').replace(' EST', '').replace(' PST', '').replace(' PDT', '')
                clean_str = clean_str.replace(' CST', '').replace(' CDT', '').replace(' MST', '').replace(' MDT', '')
                return pd.to_datetime(clean_str, errors='coerce')
            except:
                return pd.NaT
        
        raw["Customer Since"] = raw["Customer Since"].apply(parse_datetime_safe)
    else:
        # Create a default datetime column if it doesn't exist
        raw["Customer Since"] = pd.NaT

    # Deduplicate by Customer ID (keep earliest join date for onboarded semantics)
    sorted_c = raw.sort_values(by=["Customer ID", "Customer Since"], ascending=[True, True])
    customers = sorted_c.drop_duplicates(subset=["Customer ID"], keep="first").copy()

    # Active definition (last 30 days)
    if active_anchor == "today":
        end_date = datetime.now()
    else:
        # use max( Customer Since ) if asked
        end_date = customers["Customer Since"].max()
        if pd.isna(end_date):
            end_date = datetime.now()
    
    # Handle the case where end_date might be NaT
    if pd.isna(end_date):
        end_date = datetime.now()
        
    cutoff = end_date - timedelta(days=30)
    
    # Safely calculate active customers, handling NaT values
    customers["is_active_30d"] = customers["Customer Since"].notna() & (customers["Customer Since"] >= cutoff)
    return customers


# -----------------------------
# Metrics Computation
# -----------------------------

def compute_metrics(merchants_df: pd.DataFrame, customers_df: pd.DataFrame, custom_window_days: int = 14) -> dict:
    # Merchants
    total_merchants = len(merchants_df)
    active_merchants = int(merchants_df["is_active"].sum())
    inactive_merchants = total_merchants - active_merchants

    # Customers
    total_customers = len(customers_df)
    active_customers = int(customers_df["is_active_30d"].sum())
    inactive_customers = total_customers - active_customers
    marketing_opt_in = int(customers_df["Marketing Allowed"].sum())
    opt_in_pct = round(100.0 * marketing_opt_in / total_customers, 2) if total_customers else 0.0

    # Platform volumes (60-day proxy)
    platform_60d = float(merchants_df["sixty_day_proxy"].sum())
    platform_volume = volume_breakdown_from_60d(platform_60d)
    active_60d = float(merchants_df.loc[merchants_df["is_active"], "sixty_day_proxy"].sum())
    active_volume = volume_breakdown_from_60d(active_60d)

    # Forecasts
    platform_forecast = naive_forecast_60d(platform_60d)

    # Top lists
    top_value = merchants_df.sort_values("sixty_day_proxy", ascending=False).head(3).copy()
    top_potential = merchants_df.sort_values("momentum", ascending=False).head(3).copy()

    # Custom window
    custom_projection = custom_window_projection(platform_60d, custom_window_days)

    return {
        "merchant_summary": {
            "Total Merchants": total_merchants,
            "Active Merchants": active_merchants,
            "Inactive Merchants": inactive_merchants,
        },
        "customer_summary": {
            "Total Customers": total_customers,
            "Active Customers (30d)": active_customers,
            "Inactive Customers": inactive_customers,
            "Marketing Opt-in": marketing_opt_in,
            "Opt-in %": opt_in_pct,
        },
        "platform_volume": platform_volume,
        "active_volume": active_volume,
        "platform_forecast": platform_forecast,
        "top_value": top_value,
        "top_potential": top_potential,
        "custom_projection_days": custom_window_days,
        "custom_projection_value": custom_projection,
    }


def format_table_currency(df: pd.DataFrame, currency_cols: list) -> pd.DataFrame:
    out = df.copy()
    for c in currency_cols:
        if c in out.columns:
            out[c] = out[c].astype(float)
    return out


# -----------------------------
# UI
# -----------------------------

st.set_page_config(page_title="Payment Platform Analytics", page_icon="💳", layout="wide")
st.title("💳 Payment Platform Analytics Dashboard")
st.caption("Definitions: Active Merchant = MTD > 0 or LastMonth > 0 · Active Customer = Customer Since within last 30 days · 60-day totals = MTD + LastMonth")

with st.sidebar:
    st.header("1) Upload Data")
    zip_file = st.file_uploader("Upload DashboardData ZIP", type=["zip"])

    st.header("2) Settings")
    active_anchor = st.radio("Active customers window anchor:", ["today", "max dataset date"], index=0, help="Anchor end-date for the 30-day active window.")
    custom_days = st.slider("Custom window (days)", min_value=7, max_value=90, value=14, step=1)

if not zip_file:
    st.info("⬅️ Please upload the ZIP file exported from your data source to begin.")
    st.stop()

# Extract and load
with st.spinner("Extracting ZIP..."):
    tmp_dir = extract_zip_to_temp(zip_file)

with st.spinner("Loading merchants and customers..."):
    merchant_book = find_merchant_workbook(tmp_dir)
    customer_csvs = find_customer_csvs(tmp_dir)
    merchants = load_merchants(merchant_book)
    customers = load_customers(customer_csvs, active_anchor="today" if active_anchor == "today" else "max")

metrics = compute_metrics(merchants, customers, custom_window_days=custom_days)

# -----------------------------
# KPIs
# -----------------------------

st.subheader("Key Metrics")
kpi1, kpi2, kpi3, kpi4 = st.columns(4)
kpi1.metric("60-day Total (Platform)", fmt_currency(metrics["platform_volume"]["60d_total"]))
kpi2.metric("Daily Avg", fmt_currency(metrics["platform_volume"]["daily_avg"]))
kpi3.metric("Weekly Avg", fmt_currency(metrics["platform_volume"]["weekly_avg"]))
kpi4.metric("Monthly Avg (30d)", fmt_currency(metrics["platform_volume"]["monthly_avg"]))

kpi5, kpi6, kpi7, kpi8 = st.columns(4)
kpi5.metric("Merchants (Total)", metrics["merchant_summary"]["Total Merchants"])
kpi6.metric("Merchants (Active)", metrics["merchant_summary"]["Active Merchants"])
kpi7.metric("Merchants (Inactive)", metrics["merchant_summary"]["Inactive Merchants"])
kpi8.metric("Customers (Total)", metrics["customer_summary"]["Total Customers"])

kpi9, kpi10, kpi11 = st.columns(3)
kpi9.metric("Active Customers (30d)", metrics["customer_summary"]["Active Customers (30d)"])
kpi10.metric("Marketing Opt-in", metrics["customer_summary"]["Marketing Opt-in"])
kpi11.metric("Opt-in %", f"{metrics['customer_summary']['Opt-in %']}%")

# -----------------------------
# Volume detail
# -----------------------------

st.markdown("---")
st.subheader("Processing Volume (from 60-day proxy)")
vcol1, vcol2, vcol3, vcol4 = st.columns(4)
vcol1.metric("60-day Total", fmt_currency(metrics["platform_volume"]["60d_total"]))
vcol2.metric("Daily Avg", fmt_currency(metrics["platform_volume"]["daily_avg"]))
vcol3.metric("Weekly Avg", fmt_currency(metrics["platform_volume"]["weekly_avg"]))
vcol4.metric("Monthly Avg (30d)", fmt_currency(metrics["platform_volume"]["monthly_avg"]))

st.caption("Active-Only View")
av1, av2, av3, av4 = st.columns(4)
av1.metric("60-day Total (Active Merchants)", fmt_currency(metrics["active_volume"]["60d_total"]))
av2.metric("Daily Avg (Active)", fmt_currency(metrics["active_volume"]["daily_avg"]))
av3.metric("Weekly Avg (Active)", fmt_currency(metrics["active_volume"]["weekly_avg"]))
av4.metric("Monthly Avg (Active)", fmt_currency(metrics["active_volume"]["monthly_avg"]))

# Custom window projection
st.markdown("**Custom Window Projection**")
st.write(f"{metrics['custom_projection_days']}-day projected volume (from 60d daily average): **{fmt_currency(metrics['custom_projection_value'])}**")

# -----------------------------
# Forecasts
# -----------------------------

st.markdown("---")
st.subheader("Forecasts (Naive)")
f1, f2, f3 = st.columns(3)
f1.metric("Next 2 months", fmt_currency(metrics["platform_forecast"]["next_2_months"]))
f2.metric("Same period next year", fmt_currency(metrics["platform_forecast"]["same_period_next_year"]))
f3.metric("Projected Growth", f"{metrics['platform_forecast']['projected_growth_rate']}%")

# -----------------------------
# Top Merchants
# -----------------------------

def render_top_table(df, title):
    show_cols = ["Legal Business Name","DBA Name","Account Status","MTD Volume","Last Month Volume","sixty_day_proxy","momentum"]
    present = [c for c in show_cols if c in df.columns]
    df_show = df[present].copy()
    # Format currency
    for c in ["MTD Volume","Last Month Volume","sixty_day_proxy","momentum"]:
        if c in df_show.columns:
            df_show[c] = df_show[c].astype(float).round(2)
    st.markdown(f"**{title}**")
    st.dataframe(df_show, use_container_width=True, height=220)

st.markdown("---")
left, right = st.columns(2)
with left:
    render_top_table(metrics["top_value"], "Top 3 by Value (60-day proxy)")
with right:
    render_top_table(metrics["top_potential"], "Top 3 by Potential (Momentum = MTD − LastMonth)")

# -----------------------------
# Downloads
# -----------------------------

st.markdown("---")
st.subheader("Downloads")

# Build downloadable tables
merchant_summary_df = pd.DataFrame([metrics["merchant_summary"]])
customer_summary_df = pd.DataFrame([metrics["customer_summary"]])
platform_volume_df = pd.DataFrame([metrics["platform_volume"]])
active_volume_df = pd.DataFrame([metrics["active_volume"]])
forecast_df = pd.DataFrame([metrics["platform_forecast"]])
top_value_df = metrics["top_value"].copy()
top_potential_df = metrics["top_potential"].copy()

def to_csv_bytes(df):
    return df.to_csv(index=False).encode("utf-8")

d1, d2, d3 = st.columns(3)
with d1:
    st.download_button("Merchants Summary (CSV)", data=to_csv_bytes(merchant_summary_df), file_name="merchants_summary.csv", mime="text/csv")
    st.download_button("Customers Summary (CSV)", data=to_csv_bytes(customer_summary_df), file_name="customers_summary.csv", mime="text/csv")
with d2:
    st.download_button("Platform Volume (CSV)", data=to_csv_bytes(platform_volume_df), file_name="platform_volume_summary.csv", mime="text/csv")
    st.download_button("Active Volume (CSV)", data=to_csv_bytes(active_volume_df), file_name="active_merchants_volume_summary.csv", mime="text/csv")
with d3:
    st.download_button("Forecast (CSV)", data=to_csv_bytes(forecast_df), file_name="platform_forecast.csv", mime="text/csv")
    st.download_button("Top 3 Value (CSV)", data=to_csv_bytes(top_value_df), file_name="top3_value.csv", mime="text/csv")
st.download_button("Top 3 Potential (CSV)", data=to_csv_bytes(top_potential_df), file_name="top3_potential.csv", mime="text/csv")

st.success("Done. Upload a different ZIP anytime to refresh numbers.")
