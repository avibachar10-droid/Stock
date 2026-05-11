import io
import contextlib
import logging
import warnings
from datetime import datetime, date
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
import yfinance as yf
import v65_overrides

warnings.filterwarnings("ignore", category=DeprecationWarning)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

try:
    from sklearn.ensemble import RandomForestClassifier
    SKLEARN_AVAILABLE = True
except Exception:
    RandomForestClassifier = None
    SKLEARN_AVAILABLE = False



# =========================
# v57.1 Arrow-safe dataframe display helper
# Streamlit/pyarrow can warn when one column mixes numbers and text
# (for example: Previous = 100 and Previous = "Normal").
# This helper converts only mixed object columns to strings before display.
# =========================
def _v571_is_missing_value(x):
    try:
        return bool(pd.isna(x))
    except Exception:
        return False


def _v571_to_display_value(x):
    if _v571_is_missing_value(x):
        return ""
    if isinstance(x, (list, tuple, set)):
        return ", ".join(map(str, x))
    if isinstance(x, dict):
        return str(x)
    return str(x)


def _v571_arrow_safe_df(df):
    if df is None or not isinstance(df, pd.DataFrame):
        return df
    safe = df.copy()
    for col in safe.columns:
        s = safe[col]
        if str(s.dtype) == "object":
            non_null = [x for x in s.tolist() if not _v571_is_missing_value(x)]
            sample = non_null[:80]
            type_names = {type(x).__name__ for x in sample}
            has_complex = any(isinstance(x, (list, tuple, dict, set)) for x in sample)
            # Convert only columns that are clearly mixed/complex. Pure text columns stay text anyway.
            if len(type_names) > 1 or has_complex:
                safe[col] = safe[col].map(_v571_to_display_value)
    return safe


def safe_dataframe(df, *args, **kwargs):
    try:
        return st.dataframe(_v571_arrow_safe_df(df), *args, **kwargs)
    except Exception:
        try:
            if isinstance(df, pd.DataFrame):
                return st.dataframe(df.astype(str), *args, **kwargs)
        except Exception:
            pass
        return st.dataframe(df, *args, **kwargs)


# =========================
# v47 Fear Intelligence Lab additions
# Adds selectable recent / modern test windows on top of the clean v43 IPO/Data Availability filter.
# =========================
st.set_page_config(page_title="Smart Stock Dashboard Pro V64.8.10 Live Workflow", page_icon="🤖", layout="wide")

V43_RECENT_LIVE_WINDOW = {"Window": "Recent Live Environment 2025-2026", "Market Type": "Mixed/Live", "Start": "2025-05-01", "End": "2026-05-01"}

SP500 = [
    "AAPL","MSFT","NVDA","GOOGL","AMZN","META","BRK-B","LLY","AVGO","TSLA",
    "JPM","V","UNH","XOM","MA","PG","HD","COST","MRK","ABBV",
    "PEP","KO","CVX","ADBE","CRM","NFLX","AMD","INTC","WMT","BAC",
    "ORCL","ACN","CSCO","MCD","DHR","LIN","TXN","NEE","QCOM","PM",
    "GE","IBM","CAT","GS","RTX","HON","LOW","AXP","BKNG","SPGI",
    "TMO","AMGN","PFE","ISRG","NOW","UBER","UNP","PLD","BLK","SYK"
]
NASDAQ100 = [
    "AAPL","MSFT","NVDA","GOOGL","AMZN","META","TSLA","AVGO","COST","AMD",
    "INTC","ADBE","CSCO","QCOM","NFLX","TXN","AMAT","INTU","ISRG","BKNG",
    "ADI","MU","LRCX","KLAC","PANW","SNPS","CDNS","CRWD","WDAY","MDB",
    "REGN","VRTX","MELI","ADP","MAR","SBUX","GILD","CSX","MRVL","NXPI"
]
DEFENSE_AEROSPACE = ["LMT", "RTX", "NOC", "GD", "BA", "HWM", "TDG", "TXT", "LHX"]
OPPORTUNISTIC_GROWTH = ["PLTR", "SNOW", "NET", "DDOG", "SHOP", "CRWD", "MDB", "TSLA", "AMD", "SMCI", "ARM"]
BENCHMARK_ETFS = ["QQQM"]
UNIVERSE = sorted(list(set(SP500 + NASDAQ100 + DEFENSE_AEROSPACE + OPPORTUNISTIC_GROWTH + BENCHMARK_ETFS)))


# =========================
# V59 Stock Taxonomy & Role Engine
# V60 Category Caps + Recovery Leadership + Performance Attribution
# =========================
V59_TAXONOMY_COLUMNS = [
    "Ticker", "Primary Category", "Sector Group", "Style Tag", "Portfolio Role",
    "Risk Type", "Mega Eligible", "High Beta", "Notes"
]


def _v59_taxonomy_path():
    """Persistent local taxonomy file. Saved in the build/ output folder."""
    build_dir = Path(__file__).parent.parent / "build"
    build_dir.mkdir(exist_ok=True)
    return build_dir / "v59_stock_taxonomy_memory.xlsx"


def _v59_row(ticker, primary, sector_group, style, role, risk="Medium", mega=False, high_beta=False, notes=""):
    return {
        "Ticker": str(ticker).upper().strip(),
        "Primary Category": primary,
        "Sector Group": sector_group,
        "Style Tag": style,
        "Portfolio Role": role,
        "Risk Type": risk,
        "Mega Eligible": bool(mega),
        "High Beta": bool(high_beta),
        "Notes": notes,
    }


def _v59_default_stock_taxonomy():
    """Built-in taxonomy. The app works even if no external Excel was ever loaded.

    Design principle:
    - Primary Category is the richer investor-facing category.
    - Sector Group remains compatible with the existing selection engine.
    - Mega Eligible is narrower than market-cap size: only core mega-quality names.
    """
    rows = []
    add = rows.append
    for t in BENCHMARK_ETFS:
        add(_v59_row(t, "Benchmark ETF", "Benchmark ETF", "QQQ Participation", "Benchmark Sleeve", "Medium", False, False, "Allowed portfolio ETF sleeve when QQQ itself is the best risk/reward choice"))
    for t in ["AAPL", "MSFT", "GOOGL", "META", "AMZN"]:
        add(_v59_row(t, "Mega Cap Core Quality", "Mega Cap Quality", "Quality + Platform + AI", "Core", "Medium", True, False, "Mega Guard eligible core-quality anchor"))
    for t in ["NFLX", "TSLA", "MELI", "SHOP"]:
        add(_v59_row(t, "Mega Growth / Platform", "Opportunistic/Growth", "Growth + Platform", "Satellite", "Medium/High", False, True, "Large platform, but not Mega Core for guard purposes"))
    for t in ["NVDA", "AMD", "AVGO", "ARM", "SMCI", "MU", "QCOM", "AMAT", "LRCX", "KLAC", "MRVL", "ADI", "TXN", "NXPI", "INTC"]:
        add(_v59_row(t, "AI / Semiconductors", "Semiconductors/AI", "AI Infrastructure + Momentum", "Core/Satellite", "Medium/High", False, t in ["NVDA", "AMD", "ARM", "SMCI", "MU", "MRVL"], "AI/semi engine; can justify volatility when momentum is strong"))
    for t in ["CRM", "NOW", "ADBE", "ORCL", "WDAY", "INTU", "ACN", "SNPS", "CDNS", "IBM", "CSCO"]:
        add(_v59_row(t, "Enterprise Software / AI Cloud", "Core/Balanced", "Quality Software + Enterprise AI", "Core", "Medium", False, False, "Software quality / enterprise technology exposure"))
    for t in ["SNOW", "DDOG", "MDB", "NET"]:
        add(_v59_row(t, "Cloud High Beta", "Cloud Software / High Beta", "High Beta Growth", "Satellite", "High", False, True, "Requires stronger proof due to volatility/drawdown risk"))
    for t in ["CRWD", "PANW"]:
        add(_v59_row(t, "Cybersecurity", "Opportunistic/Growth", "Cyber Growth + Quality", "Satellite/Core", "Medium/High", False, True, "Security growth bucket; should not be mixed with generic Core"))
    for t in DEFENSE_AEROSPACE:
        add(_v59_row(t, "Defense / Aerospace", "Defense/Aerospace", "Defensive + Geopolitical", "Satellite/Core", "Medium", False, False, "Defense/aerospace stabilizer and geopolitical theme"))
    for t in ["XOM", "CVX", "NEE", "PM", "KO", "PEP", "PG", "WMT", "COST"]:
        add(_v59_row(t, "Energy / Utilities / Defensive Yield", "Core/Balanced", "Defensive + Cashflow", "Core Balance", "Low/Medium", False, False, "Balance, cashflow, lower-beta or defensive role"))
    for t in ["JPM", "BAC", "GS", "BLK", "AXP", "V", "MA", "SPGI", "BRK-B"]:
        add(_v59_row(t, "Financials / Payments", "Core/Balanced", "Financial Quality + Payments", "Core Balance", "Medium", False, False, "Financial/payment infrastructure exposure"))
    for t in ["LLY", "UNH", "MRK", "ABBV", "AMGN", "PFE", "ISRG", "REGN", "VRTX", "TMO", "DHR", "SYK", "GILD"]:
        add(_v59_row(t, "Healthcare Quality", "Core/Balanced", "Healthcare Quality / Defensive", "Core Balance", "Low/Medium", False, False, "Healthcare quality and defensive balance"))
    for t in ["GE", "CAT", "HON", "LIN", "UNP", "CSX", "ADP", "MAR", "BKNG", "HD", "LOW", "MCD", "SBUX", "PLD", "UBER"]:
        add(_v59_row(t, "Industrials / Infrastructure / Consumer", "Core/Balanced", "Real Economy + Infrastructure", "Core/Satellite", "Medium", False, False, "Real economy, transport, travel, infrastructure or consumer compounder"))

    df = pd.DataFrame(rows).drop_duplicates("Ticker", keep="first")
    missing = [t for t in UNIVERSE if t not in set(df["Ticker"].astype(str))]
    if missing:
        extra = pd.DataFrame([_v59_row(t, "Core/Balanced", "Core/Balanced", "General Quality", "Core Balance", "Medium", False, False, "Default fallback classification") for t in missing])
        df = pd.concat([df, extra], ignore_index=True)
    return df[V59_TAXONOMY_COLUMNS].sort_values(["Primary Category", "Ticker"]).reset_index(drop=True)


def _v59_normalize_taxonomy(df):
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return _v59_default_stock_taxonomy()
    out = df.copy()
    # Accept a few likely user column names.
    rename_map = {
        "Category": "Primary Category", "PrimaryCategory": "Primary Category", "SectorGroup": "Sector Group",
        "Style": "Style Tag", "Role": "Portfolio Role", "Risk": "Risk Type", "Mega": "Mega Eligible",
        "MegaGuard": "Mega Eligible", "HighBeta": "High Beta", "Comment": "Notes", "Note": "Notes",
    }
    out = out.rename(columns={c: rename_map.get(c, c) for c in out.columns})
    if "Ticker" not in out.columns:
        return _v59_default_stock_taxonomy()
    out["Ticker"] = out["Ticker"].astype(str).str.upper().str.strip()
    out = out[out["Ticker"].ne("")].copy()
    defaults = _v59_default_stock_taxonomy()
    for c in V59_TAXONOMY_COLUMNS:
        if c not in out.columns:
            out[c] = np.nan
    # Coerce booleans robustly.
    for c in ["Mega Eligible", "High Beta"]:
        out[c] = out[c].map(lambda x: str(x).strip().lower() in ["true", "1", "yes", "y", "כן", "v", "t"] if not isinstance(x, bool) else x)
    out = out[V59_TAXONOMY_COLUMNS].drop_duplicates("Ticker", keep="last")
    merged = defaults.set_index("Ticker")
    user = out.set_index("Ticker")
    merged.update(user)
    # Add any user tickers not in default universe.
    for t in user.index:
        if t not in merged.index:
            merged.loc[t] = user.loc[t]
    merged = merged.reset_index()
    # Fill critical blanks.
    merged["Primary Category"] = merged["Primary Category"].fillna("Core/Balanced")
    merged["Sector Group"] = merged["Sector Group"].fillna("Core/Balanced")
    merged["Style Tag"] = merged["Style Tag"].fillna("General Quality")
    merged["Portfolio Role"] = merged["Portfolio Role"].fillna("Core Balance")
    merged["Risk Type"] = merged["Risk Type"].fillna("Medium")
    merged["Notes"] = merged["Notes"].fillna("")
    return merged[V59_TAXONOMY_COLUMNS].sort_values(["Primary Category", "Ticker"]).reset_index(drop=True)


def _v59_load_taxonomy():
    p = _v59_taxonomy_path()
    if p.exists():
        try:
            return _v59_normalize_taxonomy(pd.read_excel(p))
        except Exception:
            return _v59_default_stock_taxonomy()
    return _v59_default_stock_taxonomy()


def _v59_save_taxonomy(df):
    try:
        tx = _v59_normalize_taxonomy(df)
        tx.to_excel(_v59_taxonomy_path(), index=False)
        return True, f"Saved taxonomy to {_v59_taxonomy_path()}"
    except Exception as e:
        return False, str(e)


def _v59_apply_taxonomy_to_scores(df):
    """Attach taxonomy to score tables and override legacy Sector Group where appropriate."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty or "Ticker" not in df.columns:
        return df
    out = df.copy()
    out["Ticker"] = out["Ticker"].astype(str).str.upper().str.strip()
    tx = _v59_load_taxonomy().copy()
    tx["Ticker"] = tx["Ticker"].astype(str).str.upper().str.strip()
    add_cols = [c for c in V59_TAXONOMY_COLUMNS if c != "Ticker"]
    out = out.merge(tx[["Ticker"] + add_cols], on="Ticker", how="left", suffixes=("", "_V59"))
    # Fill taxonomy fields. If a column already existed, prefer taxonomy when present but do not lose old data entirely.
    for c in add_cols:
        vcol = f"{c}_V59"
        if vcol in out.columns:
            if c in out.columns:
                out[c] = out[vcol].where(out[vcol].notna(), out[c])
                out = out.drop(columns=[vcol])
            else:
                out[c] = out[vcol]
                out = out.drop(columns=[vcol])
    # Make sure legacy engine sees the taxonomy-compatible Sector Group.
    if "Sector Group" not in out.columns:
        out["Sector Group"] = "Core/Balanced"
    out["Primary Category"] = out.get("Primary Category", out["Sector Group"])
    return out


def _v59_taxonomy_category_summary(taxonomy_df=None, universe_df=None):
    tx = _v59_normalize_taxonomy(taxonomy_df if taxonomy_df is not None else _v59_load_taxonomy())
    summary = tx.groupby("Primary Category", dropna=False).agg(
        Tickers=("Ticker", "count"),
        Mega_Eligible=("Mega Eligible", "sum"),
        High_Beta=("High Beta", "sum"),
    ).reset_index()
    if universe_df is not None and isinstance(universe_df, pd.DataFrame) and not universe_df.empty and "Ticker" in universe_df.columns:
        u = universe_df.copy(); u["Ticker"] = u["Ticker"].astype(str).str.upper().str.strip()
        tmp = u.merge(tx[["Ticker", "Primary Category"]], on="Ticker", how="left", suffixes=("", "_Tax"))
        if "Universe Status" in tmp.columns:
            selected = tmp[tmp["Universe Status"].astype(str).eq("Selected")].groupby("Primary Category").size().rename("Selected")
            watch = tmp[tmp["Universe Status"].astype(str).str.contains("Watch", case=False, na=False)].groupby("Primary Category").size().rename("Watchlist")
            summary = summary.merge(selected, on="Primary Category", how="left").merge(watch, on="Primary Category", how="left")
        for c in ["Selected", "Watchlist"]:
            if c in summary.columns: summary[c] = summary[c].fillna(0).astype(int)
    return summary.sort_values("Tickers", ascending=False).reset_index(drop=True)


def _v59_taxonomy_template_bytes():
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        _v59_load_taxonomy().to_excel(writer, index=False, sheet_name="Stock Taxonomy")
        pd.DataFrame([
            {"Column": "Ticker", "Meaning": "US ticker symbol, required"},
            {"Column": "Primary Category", "Meaning": "Investor-facing category, e.g. Mega Cap Core Quality"},
            {"Column": "Sector Group", "Meaning": "Engine-compatible group, e.g. Mega Cap Quality / Semiconductors/AI / Core/Balanced"},
            {"Column": "Style Tag", "Meaning": "Quality, Momentum, Defensive, High Beta, AI etc."},
            {"Column": "Portfolio Role", "Meaning": "Core, Satellite, Core Balance, Hedge/Defensive"},
            {"Column": "Risk Type", "Meaning": "Low, Medium, Medium/High, High"},
            {"Column": "Mega Eligible", "Meaning": "TRUE only for Mega Guard eligible core-quality names"},
            {"Column": "High Beta", "Meaning": "TRUE for names that need stricter proof"},
            {"Column": "Notes", "Meaning": "Human explanation / override note"},
        ]).to_excel(writer, index=False, sheet_name="Instructions")
    out.seek(0)
    return out.getvalue()


def render_v59_stock_taxonomy_center(current_universe_df=None):
    st.header("🧬 Stock Taxonomy / Classification Center")
    st.caption("V59: טבלת סיווג מובנית בקוד + אפשרות טעינת Excel + שמירה מקומית קבועה. אחרי טעינה אחת אין צורך לטעון מחדש בכל פתיחה.")
    tx = _v59_load_taxonomy()
    c1, c2, c3 = st.columns(3)
    c1.metric("Taxonomy Rows", len(tx))
    c2.metric("Mega Eligible", int(tx["Mega Eligible"].sum()) if "Mega Eligible" in tx.columns else 0)
    c3.metric("High Beta", int(tx["High Beta"].sum()) if "High Beta" in tx.columns else 0)
    st.code(str(_v59_taxonomy_path()))

    t1, t2, t3, t4 = st.tabs(["Current Taxonomy", "Import / Restore", "Category Summary", "Export Template"])
    with t1:
        safe_dataframe(tx, width='stretch', hide_index=True)
    with t2:
        uploaded = st.file_uploader("Upload Stock Taxonomy Excel", type=["xlsx"], key="v59_taxonomy_upload")
        if uploaded is not None:
            try:
                new_tx = pd.read_excel(uploaded)
                normalized = _v59_normalize_taxonomy(new_tx)
                st.write("Preview after normalization")
                safe_dataframe(normalized, width='stretch', hide_index=True)
                if st.button("💾 Save uploaded taxonomy as persistent local memory", key="v59_save_uploaded_taxonomy"):
                    ok, msg = _v59_save_taxonomy(normalized)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)
            except Exception as e:
                st.error(f"Could not read taxonomy Excel: {e}")
        if st.button("♻️ Reset to built-in default taxonomy", key="v59_reset_taxonomy"):
            ok, msg = _v59_save_taxonomy(_v59_default_stock_taxonomy())
            if ok:
                st.success("Reset completed: " + msg)
            else:
                st.error(msg)
    with t3:
        safe_dataframe(_v59_taxonomy_category_summary(tx, current_universe_df), width='stretch', hide_index=True)
        st.info("Mega Guard משתמש ב-Mega Eligible, ולכן NFLX/TSLA/SHOP אינן נכנסות אוטומטית כ-Mega Core אלא אם תשנה זאת בטבלה.")
    with t4:
        st.download_button("⬇️ Download taxonomy template", _v59_taxonomy_template_bytes(), "v59_stock_taxonomy_template.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        st.caption("ערוך את הקובץ באקסל, העלה אותו בטאב Import, ואז המערכת תשמור אותו מקומית ותשתמש בו אוטומטית.")

# =========================
# v43 IPO / Data Availability Filter
# =========================
# Purpose: keep historical backtests clean. yfinance prints "possibly delisted"
# for tickers that simply did not trade yet in older windows. This table prevents
# those symbols from being requested before they were public / available.
TICKER_FIRST_TRADE_DATE = {
    "ARM": "2023-09-14",
    "PLTR": "2020-09-30",
    "SNOW": "2020-09-16",
    "DDOG": "2019-09-19",
    "CRWD": "2019-06-12",
    "NET": "2019-09-13",
    "UBER": "2019-05-10",
    "MDB": "2017-10-19",
    "HWM": "2020-04-01",
    "SHOP": "2015-05-21",
}

LAST_EXCLUDED_TICKERS = []


def _parse_period_range(period):
    """Return (start, end) for exact historical labels / ranges, else (None, None)."""
    p = str(period).strip()
    if p == "2015-2020":
        return "2015-01-01", "2020-12-31"
    if p == "2018-2020":
        return "2018-01-01", "2020-12-31"
    if ":" in p:
        parts = p.split(":", 1)
        if len(parts) == 2 and parts[0].strip() and parts[1].strip():
            return parts[0].strip(), parts[1].strip()
    return None, None


def _filter_universe_by_first_trade(tickers, start=None, end=None, min_calendar_days_after_ipo=0):
    """Filter out tickers that were not public/available during the requested period.

    We keep a ticker if its first-trade date is before the requested end date.
    Optional min_calendar_days_after_ipo can require more history before inclusion.
    """
    import pandas as _pd
    global LAST_EXCLUDED_TICKERS
    original_is_string = isinstance(tickers, str)
    tickers_list = [tickers] if original_is_string else list(dict.fromkeys(tickers))
    excluded = []
    if end:
        end_ts = _pd.to_datetime(end, errors="coerce")
        filtered = []
        for t in tickers_list:
            tu = str(t).strip().upper()
            first = TICKER_FIRST_TRADE_DATE.get(tu)
            if first:
                first_ts = _pd.to_datetime(first, errors="coerce")
                allowed_from = first_ts + _pd.Timedelta(days=int(min_calendar_days_after_ipo))
                if _pd.notna(end_ts) and _pd.notna(allowed_from) and end_ts < allowed_from:
                    excluded.append({
                        "Ticker": tu,
                        "Requested Start": start,
                        "Requested End": end,
                        "First Trade Date": first,
                        "Reason": "Not public / insufficient history for this test window",
                    })
                    continue
            filtered.append(t)
        tickers_list = filtered
    LAST_EXCLUDED_TICKERS = excluded
    return tickers_list, excluded


def get_excluded_tickers_for_period(period, tickers=None):
    """Build a clean diagnostic table for Excel / UI without triggering yfinance."""
    if tickers is None:
        tickers = UNIVERSE
    start, end = _parse_period_range(period)
    _, excluded = _filter_universe_by_first_trade(tickers, start=start, end=end)
    return pd.DataFrame(excluded)


def safe_number(value, default=None):
    try:
        if value is None or pd.isna(value):
            return default
        return float(value)
    except Exception:
        return default


def format_big_number(value):
    value = safe_number(value)
    if value is None:
        return "N/A"
    if abs(value) >= 1_000_000_000_000:
        return f"{value / 1_000_000_000_000:.2f}T"
    if abs(value) >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B"
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    return f"{value:,.0f}"


@st.cache_data(ttl=300)
def get_stock_data(ticker: str, period: str = "1y", interval: str = "1d"):
    ticker = ticker.strip().upper()
    stock = yf.Ticker(ticker)
    info = stock.info or {}
    hist = stock.history(period=period, interval=interval)
    try:
        news = stock.news or []
    except Exception:
        news = []
    return info, hist, news


@st.cache_data(ttl=900)
def get_vix_data(period="3y"):
    hist = yf.Ticker("^VIX").history(period=period, interval="1d")
    return _v6488_normalize_price_index(hist)


def _v6488_normalize_price_index(data):
    """Make yfinance indexes timezone-naive so historical date filters are stable."""
    if data is None or not isinstance(data, (pd.DataFrame, pd.Series)) or data.empty:
        return data
    out = data.copy()
    idx = pd.to_datetime(out.index)
    try:
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_convert(None)
    except Exception:
        try:
            idx = idx.tz_localize(None)
        except Exception:
            pass
    out.index = pd.DatetimeIndex(idx).tz_localize(None) if getattr(pd.DatetimeIndex(idx), "tz", None) is not None else pd.DatetimeIndex(idx)
    return out


@st.cache_data(ttl=1800)
def download_prices(tickers, period="3y"):
    """Download adjusted close prices with v43 clean historical filtering.

    Supports normal yfinance periods and exact historical range labels:
    - "2015-2020" -> 2015-01-01 through 2020-12-31
    - "2018-2020" -> 2018-01-01 through 2020-12-31
    - "YYYY-MM-DD:YYYY-MM-DD" exact range

    v43 FIX:
    - skips tickers that were not public/available during old backtest windows
    - suppresses noisy yfinance "possibly delisted" messages
    - drops all-empty columns so failed individual tickers do not contaminate results
    """
    start, end = _parse_period_range(period)

    original_is_string = isinstance(tickers, str)
    tickers_list = [tickers] if original_is_string else list(dict.fromkeys(tickers))
    tickers_list = [str(t).strip().upper() for t in tickers_list if str(t).strip()]

    if start and end:
        tickers_list, _ = _filter_universe_by_first_trade(tickers_list, start=start, end=end)

    if not tickers_list:
        return pd.DataFrame()

    yf_arg = tickers_list[0] if original_is_string and len(tickers_list) == 1 else tickers_list

    try:
        # yfinance may print noisy messages to stdout/stderr for unavailable historical symbols.
        # The data frame result is still reliable after dropping all-empty columns.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            if start and end:
                raw = yf.download(yf_arg, start=start, end=end, auto_adjust=True, progress=False, threads=False)
            else:
                raw = yf.download(yf_arg, period=period, auto_adjust=True, progress=False, threads=False)
    except Exception:
        return pd.DataFrame()

    if raw is None or raw.empty:
        return pd.DataFrame()

    if isinstance(raw.columns, pd.MultiIndex):
        if "Close" in raw.columns.get_level_values(0):
            data = raw["Close"]
        elif "Adj Close" in raw.columns.get_level_values(0):
            data = raw["Adj Close"]
        else:
            data = raw.xs(raw.columns.get_level_values(0)[0], axis=1, level=0)
    else:
        if "Close" in raw.columns:
            data = raw["Close"]
        elif "Adj Close" in raw.columns:
            data = raw["Adj Close"]
        else:
            return pd.DataFrame()

    if isinstance(data, pd.Series):
        col_name = tickers_list[0] if len(tickers_list) == 1 else (tickers if isinstance(tickers, str) else "Ticker")
        data = data.to_frame(col_name)

    data = _v6488_normalize_price_index(data)
    data = data.dropna(axis=1, how="all").dropna(how="all")
    # Keep column order predictable and only include requested columns that actually returned data.
    if isinstance(data, pd.DataFrame):
        data.columns = [str(c).upper() for c in data.columns]
    return data


def get_vix_state(vix_value):
    if vix_value is None:
        return "לא זמין", 1.0
    if vix_value < 18:
        return "רגוע", 1.08
    if vix_value < 25:
        return "ניטרלי", 1.0
    if vix_value < 32:
        return "לחץ", 0.82
    return "פאניקה", 0.65



def market_drawdown(series, window=252):
    if series is None or series.dropna().empty:
        return None
    s = series.dropna().tail(window)
    if s.empty:
        return None
    peak = s.cummax()
    return float((s.iloc[-1] / peak.iloc[-1] - 1) * 100)


def compute_market_regime_from_prices(prices, as_of_date=None):
    """
    Market Regime Engine:
    combines VIX level, VIX momentum, SPY/QQQ trend and market drawdown.
    Returns: dict with Risk Score 0-100 and Regime label.
    """
    if prices is None or prices.empty:
        return {
            "Risk Score": 50,
            "Regime": "Medium",
            "VIX": None,
            "VIX 5D Change %": None,
            "VIX 20D Change %": None,
            "SPY Trend": "N/A",
            "QQQ Trend": "N/A",
            "SPY Drawdown %": None,
            "QQQ Drawdown %": None,
            "Satellite Multiplier": 1.0,
            "Growth Multiplier": 1.0,
            "Defensive Bias": 0,
        }

    data = prices.copy()
    if as_of_date is not None:
        data = data[data.index <= as_of_date]

    risk = 0

    vix = None
    vix_5 = None
    vix_20 = None
    if "^VIX" in data.columns:
        v = data["^VIX"].dropna()
        if len(v) > 21:
            vix = float(v.iloc[-1])
            vix_5 = float((v.iloc[-1] / v.iloc[-6] - 1) * 100)
            vix_20 = float((v.iloc[-1] / v.iloc[-21] - 1) * 100)

            if vix >= 32:
                risk += 30
            elif vix >= 25:
                risk += 22
            elif vix >= 18:
                risk += 12
            else:
                risk += 4

            if vix_5 >= 25:
                risk += 14
            elif vix_5 >= 12:
                risk += 8

            if vix_20 >= 35:
                risk += 10
            elif vix_20 >= 18:
                risk += 6

    def trend_and_dd(symbol):
        if symbol not in data.columns:
            return "N/A", None
        s = data[symbol].dropna()
        if len(s) < 220:
            return "N/A", None
        ma200 = s.rolling(200).mean().iloc[-1]
        trend = "Above 200MA" if s.iloc[-1] >= ma200 else "Below 200MA"
        peak = s.tail(252).cummax().iloc[-1]
        dd = float((s.iloc[-1] / peak - 1) * 100)
        return trend, dd

    spy_trend, spy_dd = trend_and_dd("SPY")
    qqq_trend, qqq_dd = trend_and_dd("QQQ")

    if spy_trend == "Below 200MA":
        risk += 18
    if qqq_trend == "Below 200MA":
        risk += 16

    for dd, mild, severe in [(spy_dd, -5, -12), (qqq_dd, -7, -15)]:
        if dd is None:
            continue
        if dd <= severe:
            risk += 16
        elif dd <= mild:
            risk += 8

    risk = int(max(0, min(100, risk)))

    if risk < 25:
        regime = "Low"
        sat_mult = 1.15
        growth_mult = 1.08
        defensive_bias = 0
    elif risk < 50:
        regime = "Medium"
        sat_mult = 1.0
        growth_mult = 1.0
        defensive_bias = 1
    elif risk < 75:
        regime = "High"
        sat_mult = 0.60
        growth_mult = 0.86
        defensive_bias = 3
    else:
        regime = "Panic"
        # Balanced Panic: reduce risk strongly, but do not eliminate growth completely.
        sat_mult = 0.35
        growth_mult = 0.72
        defensive_bias = 5

    return {
        "Risk Score": risk,
        "Regime": regime,
        "VIX": round(vix, 2) if vix is not None else None,
        "VIX 5D Change %": round(vix_5, 2) if vix_5 is not None else None,
        "VIX 20D Change %": round(vix_20, 2) if vix_20 is not None else None,
        "SPY Trend": spy_trend,
        "QQQ Trend": qqq_trend,
        "SPY Drawdown %": round(spy_dd, 2) if spy_dd is not None else None,
        "QQQ Drawdown %": round(qqq_dd, 2) if qqq_dd is not None else None,
        "Satellite Multiplier": sat_mult,
        "Growth Multiplier": growth_mult,
        "Defensive Bias": defensive_bias,
    }


def apply_market_regime_overlay(params, satellite_weight, regime):
    adjusted = params.copy()
    r = regime.get("Regime", "Medium")
    sat_mult = regime.get("Satellite Multiplier", 1.0)

    if r == "Low":
        adjusted["min_buy_score"] = max(60, params["min_buy_score"] - 2)
        adjusted["max_buy_vol"] = params["max_buy_vol"] + 3
    elif r == "Medium":
        pass
    elif r == "High":
        adjusted["min_buy_score"] = min(95, params["min_buy_score"] + 5)
        adjusted["max_buy_vol"] = max(20, params["max_buy_vol"] - 5)
        adjusted["reduce_vol"] = max(30, params["reduce_vol"] - 5)
    else:
        # Balanced Panic: strong brake, not total shutdown.
        adjusted["min_buy_score"] = min(95, params["min_buy_score"] + 9)
        adjusted["max_buy_vol"] = max(18, params["max_buy_vol"] - 9)
        adjusted["reduce_vol"] = max(28, params["reduce_vol"] - 8)
        adjusted["max_opp_vol"] = max(35, params["max_opp_vol"] - 15)

    adjusted_sat = round(max(0, min(20, satellite_weight * sat_mult)), 1)
    return adjusted, adjusted_sat


def apply_vix_overlay(params, satellite_weight, vix_value):
    adjusted = params.copy()
    state, sat_mult = get_vix_state(vix_value)

    if state == "רגוע":
        adjusted["min_buy_score"] = max(60, params["min_buy_score"] - 2)
        adjusted["max_buy_vol"] = params["max_buy_vol"] + 3
    elif state == "ניטרלי":
        adjusted["min_buy_score"] = params["min_buy_score"]
        adjusted["max_buy_vol"] = params["max_buy_vol"]
    elif state == "לחץ":
        adjusted["min_buy_score"] = min(95, params["min_buy_score"] + 4)
        adjusted["max_buy_vol"] = max(20, params["max_buy_vol"] - 4)
    else:
        adjusted["min_buy_score"] = min(95, params["min_buy_score"] + 8)
        adjusted["max_buy_vol"] = max(18, params["max_buy_vol"] - 8)

    adjusted_sat = round(max(0, min(20, satellite_weight * sat_mult)), 1)
    return adjusted, adjusted_sat, state


def calc_return(hist, days):
    if hist is None or hist.empty or "Close" not in hist.columns:
        return None
    close = hist["Close"].dropna()
    if len(close) < 2:
        return None
    sliced = close.tail(days)
    if len(sliced) < 2:
        return None
    return ((sliced.iloc[-1] / sliced.iloc[0]) - 1) * 100


def calc_volatility(hist):
    if hist is None or hist.empty or "Close" not in hist.columns:
        return None
    returns = hist["Close"].pct_change().dropna()
    if returns.empty:
        return None
    return returns.std() * (252 ** 0.5) * 100


def calc_max_drawdown(hist):
    if hist is None or hist.empty or "Close" not in hist.columns:
        return None
    close = hist["Close"].dropna()
    if close.empty:
        return None
    peak = close.cummax()
    drawdown = (close / peak - 1) * 100
    return drawdown.min()


def calc_rsi(hist, window=14):
    if hist is None or hist.empty or "Close" not in hist.columns:
        return None, None
    close = hist["Close"].dropna()
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(window).mean()
    avg_loss = loss.rolling(window).mean()
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    latest = rsi.dropna().iloc[-1] if not rsi.dropna().empty else None
    return rsi, latest


def calc_macd(hist):
    if hist is None or hist.empty or "Close" not in hist.columns:
        return None, None, None, None
    close = hist["Close"].dropna()
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    signal = macd.ewm(span=9, adjust=False).mean()
    macd_hist = macd - signal
    trend = "Bullish" if macd.iloc[-1] > signal.iloc[-1] else "Bearish"
    return macd, signal, macd_hist, trend


def score_stock(info, hist):
    score = 50
    reasons = []
    pe = safe_number(info.get("trailingPE"))
    fpe = safe_number(info.get("forwardPE"))
    pm = safe_number(info.get("profitMargins"))
    rg = safe_number(info.get("revenueGrowth"))
    debt = safe_number(info.get("debtToEquity"))
    mcap = safe_number(info.get("marketCap"))
    ret = calc_return(hist, 252)
    vol = calc_volatility(hist)
    dd = calc_max_drawdown(hist)

    if pe is not None:
        if 8 <= pe <= 30:
            score += 10; reasons.append("מכפיל רווח סביר")
        elif pe > 45:
            score -= 10; reasons.append("מכפיל רווח גבוה")
        elif pe < 8:
            score -= 4; reasons.append("מכפיל רווח נמוך מאוד")
    if fpe is not None and pe is not None and fpe < pe:
        score += 6; reasons.append("Forward PE נמוך מהנוכחי")
    if pm is not None:
        if pm > 0.18:
            score += 10; reasons.append("שולי רווח גבוהים")
        elif pm < 0.05:
            score -= 8; reasons.append("שולי רווח נמוכים")
    if rg is not None:
        if rg > 0.10:
            score += 10; reasons.append("צמיחת הכנסות חזקה")
        elif rg < 0:
            score -= 10; reasons.append("ירידה בהכנסות")
    if debt is not None:
        if debt < 80:
            score += 6; reasons.append("מינוף סביר")
        elif debt > 180:
            score -= 8; reasons.append("מינוף גבוה")
    if mcap is not None and mcap > 200_000_000_000:
        score += 6; reasons.append("חברה גדולה ובעלת עומק שוק")
    if ret is not None:
        if ret > 20:
            score += 6; reasons.append("מומנטום חיובי")
        elif ret < -20:
            score -= 8; reasons.append("חולשה בשנה האחרונה")
    if vol is not None:
        if vol > 45:
            score -= 8; reasons.append("תנודתיות גבוהה")
        elif vol < 25:
            score += 4; reasons.append("תנודתיות מתונה")
    if dd is not None:
        if dd < -45:
            score -= 8; reasons.append("Drawdown עמוק")
        elif dd > -20:
            score += 4; reasons.append("Drawdown מתון")
    return max(0, min(100, round(score))), reasons


def rating_label(score):
    if score >= 80:
        return "חזקה למעקב"
    if score >= 65:
        return "מעניינת"
    if score >= 50:
        return "ניטרלית"
    if score >= 35:
        return "זהירות"
    return "סיכון גבוה"


def classify_stock(row):
    t = row.get("Ticker")
    sector = row.get("Sector") or ""
    industry = row.get("Industry") or ""
    score = safe_number(row.get("Score"), 0)
    ret = safe_number(row.get("1Y Return %"), 0)
    vol = safe_number(row.get("Volatility %"), 0)
    dd = safe_number(row.get("Max Drawdown %"), 0)

    if t in DEFENSE_AEROSPACE or "Aerospace" in industry:
        return "Defense"
    if t in OPPORTUNISTIC_GROWTH and (ret >= 20 or vol >= 35):
        return "Opportunistic"
    if sector in ["Consumer Defensive", "Utilities", "Healthcare"] and vol <= 26:
        return "Defensive"
    if score >= 90 and ret >= 20 and vol <= 48:
        return "Growth"
    if dd <= -30 and score >= 80:
        return "Opportunistic"
    if score >= 85 and vol <= 30:
        return "Core"
    return "Balanced"


def smart_weight(row, vix_value=None):
    score = safe_number(row.get("Score"), 50)
    ret = safe_number(row.get("1Y Return %"), 0)
    vol = safe_number(row.get("Volatility %"), 25)
    dd = safe_number(row.get("Max Drawdown %"), -15)
    stype = row.get("Stock Type", "")

    val = score + max(min(ret, 85), -30) * 0.25
    val -= max(vol - 25, 0) * 0.55
    val -= max(abs(dd) - 20, 0) * 0.45

    if stype == "Growth":
        val += 6
    elif stype == "Defense":
        val += 5
    elif stype == "Opportunistic":
        val += 4
    elif stype == "Defensive":
        val += 2

    if vix_value is not None:
        state, _ = get_vix_state(vix_value)
        if state == "לחץ":
            val -= max(vol - 30, 0) * 0.25
        elif state == "פאניקה":
            val -= max(vol - 25, 0) * 0.45
            if stype == "Opportunistic":
                val -= 8

    return max(val, 10)



def compute_relative_strength_from_prices(prices, ticker, as_of_date=None, lookback_days=126):
    """
    Soft Relative Strength = stock return minus SPY return.
    v10 uses it as a preference, not a harsh filter.
    """
    if prices is None or ticker not in prices.columns or "SPY" not in prices.columns:
        return None
    data = prices.copy()
    if as_of_date is not None:
        data = data[data.index <= as_of_date]
    stock = data[ticker].dropna().tail(lookback_days)
    spy = data["SPY"].dropna().tail(lookback_days)
    if len(stock) < 40 or len(spy) < 40:
        return None
    stock_ret = (stock.iloc[-1] / stock.iloc[0] - 1) * 100
    spy_ret = (spy.iloc[-1] / spy.iloc[0] - 1) * 100
    return float(stock_ret - spy_ret)


def compute_soft_momentum_score(ret_3m, ret_6m, relative_strength):
    """
    Softer than v8/v9:
    momentum is supportive, not dominant.
    """
    r3 = safe_number(ret_3m, 0)
    r6 = safe_number(ret_6m, 0)
    rs = safe_number(relative_strength, 0)
    score = (0.25 * r3) + (0.25 * r6) + (0.20 * rs)
    return round(score, 2)


def hybrid_weight(row):
    """
    v10 hybrid weight:
    Mostly v7 Smart Weight, with a gentle bonus for momentum and relative strength.
    This keeps winners running without turning the model into a hyperactive trader.
    """
    base = safe_number(row.get("Smart Weight"), 50)
    mom = safe_number(row.get("Momentum Score"), 0)
    rs = safe_number(row.get("Relative Strength vs SPY %"), 0)
    vol = safe_number(row.get("Volatility %"), 30)

    # Soft boost, capped.
    boost = max(min(mom, 45), -25) * 0.18 + max(min(rs, 35), -25) * 0.12

    # Soft volatility awareness, much lighter than v9.
    vol_penalty = max(vol - 38, 0) * 0.12

    return max(base + boost - vol_penalty, 10)


def decision_engine(row, params):
    score = safe_number(row.get("Score"), 0)
    vol = safe_number(row.get("Volatility %"), 999)
    dd = safe_number(row.get("Max Drawdown %"), -999)
    rsi = safe_number(row.get("RSI"), None)
    macd = row.get("MACD Trend", "Unknown")
    stype = row.get("Stock Type", "")

    if score < params["sell_score"] and dd < params["sell_drawdown"]:
        return "SELL", "ציון נמוך יחד עם Drawdown עמוק"
    if vol > params["reduce_vol"] and dd < params["max_drawdown_allowed"]:
        return "REDUCE", "תנודתיות גבוהה יחד עם Drawdown משמעותי"
    if rsi is not None and rsi > params["rsi_high"] and vol > params["max_buy_vol"]:
        return "REDUCE", "RSI גבוה ותנודתיות גבוהה"
    if stype == "Opportunistic" and (vol > params["reduce_vol"] or dd < params["sell_drawdown"]):
        return "REDUCE", "מניית Satellite מסוכנת"
    if score >= params["min_buy_score"] and vol <= params["max_buy_vol"] and dd >= params["max_drawdown_allowed"]:
        if (rsi is None or rsi < params["rsi_high"]) and (macd == "Bullish" or safe_number(row.get("1Y Return %"), 0) > 15):
            return "BUY", "ציון גבוה, סיכון נשלט ומומנטום חיובי"
    if score >= 65 and dd >= params["sell_drawdown"]:
        return "HOLD", "אין איתות חזק לשינוי"
    return "WATCH", "דורש מעקב"


@st.cache_data(ttl=1800)
def run_screener(vix_value=None):
    results = []
    progress = st.progress(0)
    status = st.empty()
    for i, ticker in enumerate(UNIVERSE):
        try:
            status.write(f"סורק: {ticker}")
            info, hist, _ = get_stock_data(ticker, "1y", "1d")
            if hist is None or hist.empty:
                continue
            score, reasons = score_stock(info, hist)
            ret = calc_return(hist, 252)
            ret_3m = calc_return(hist, 63)
            ret_6m = calc_return(hist, 126)
            vol = calc_volatility(hist)
            dd = calc_max_drawdown(hist)
            _, rsi = calc_rsi(hist)
            _, _, _, macd = calc_macd(hist)
            results.append({
                "Ticker": ticker,
                "Company": info.get("shortName") or ticker,
                "Sector": info.get("sector"),
                "Industry": info.get("industry"),
                "Price": round(info.get("currentPrice") or hist["Close"].iloc[-1], 2),
                "Market Cap": format_big_number(info.get("marketCap")),
                "PE": round(info.get("trailingPE"), 2) if info.get("trailingPE") else None,
                "1Y Return %": round(ret, 2) if ret is not None else None,
                "3M Return %": round(ret_3m, 2) if ret_3m is not None else None,
                "6M Return %": round(ret_6m, 2) if ret_6m is not None else None,
                "Volatility %": round(vol, 2) if vol is not None else None,
                "Max Drawdown %": round(dd, 2) if dd is not None else None,
                "RSI": round(rsi, 2) if rsi is not None else None,
                "MACD Trend": macd,
                "Score": score,
                "Short Explanation": ", ".join(reasons[:3]),
            })
        except Exception:
            pass
        progress.progress((i + 1) / len(UNIVERSE))
    status.empty()
    progress.empty()
    df = pd.DataFrame(results)
    if not df.empty:
        df["Stock Type"] = df.apply(classify_stock, axis=1)
        df["Smart Weight"] = df.apply(lambda r: smart_weight(r, vix_value), axis=1)

        try:
            rs_prices = download_prices(df["Ticker"].dropna().unique().tolist() + ["SPY"], period="1y")
            df["Relative Strength vs SPY %"] = df["Ticker"].apply(lambda t: compute_relative_strength_from_prices(rs_prices, t, lookback_days=126))
        except Exception:
            df["Relative Strength vs SPY %"] = None

        df["Momentum Score"] = df.apply(
            lambda r: compute_soft_momentum_score(r.get("3M Return %"), r.get("6M Return %"), r.get("Relative Strength vs SPY %")),
            axis=1
        )
        df["Hybrid Weight"] = df.apply(hybrid_weight, axis=1)

        # v10: quality first, then gentle momentum preference.
        df = df.sort_values(["Score", "Hybrid Weight", "Momentum Score"], ascending=[False, False, False]).head(120)
    return df


def enforce_sector_cap(portfolio, max_sector_weight):
    for _ in range(8):
        sector_weights = portfolio.groupby("Sector")["Weight %"].sum()
        over = sector_weights[sector_weights > max_sector_weight]
        if over.empty:
            break
        for sector, total in over.items():
            excess = total - max_sector_weight
            sec = portfolio["Sector"] == sector
            non = ~sec
            if not non.any():
                continue
            portfolio.loc[sec, "Weight %"] *= max_sector_weight / total
            weight_col = "Hybrid Weight" if "Hybrid Weight" in portfolio.columns else "Smart Weight"
            non_total = portfolio.loc[non, weight_col].sum()
            if non_total > 0:
                portfolio.loc[non, "Weight %"] += portfolio.loc[non, weight_col] / non_total * excess
    portfolio["Weight %"] = portfolio["Weight %"] / portfolio["Weight %"].sum() * 100
    return portfolio


def select_best(df, tickers, stock_type=None, exclude=None):
    exclude = exclude or set()
    c = df[df["Ticker"].isin(tickers) & ~df["Ticker"].isin(exclude)].copy()
    if stock_type:
        c = c[c["Stock Type"] == stock_type]
    if c.empty:
        return None
    return c.sort_values(["Hybrid Weight", "Score", "Momentum Score"], ascending=[False, False, False]).iloc[0]


def build_portfolio(df, amount, min_stocks, max_stocks, max_sector, sat_weight, params, vix_value=None):
    if df is None or df.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}
    df = df.copy()
    for c in ["Score","1Y Return %","3M Return %","6M Return %","Relative Strength vs SPY %","Momentum Score","Volatility %","Max Drawdown %","Price","RSI","Smart Weight","Hybrid Weight"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["Stock Type"] = df.apply(classify_stock, axis=1)
    df["Smart Weight"] = df.apply(lambda r: smart_weight(r, vix_value), axis=1)
    if "Momentum Score" not in df.columns:
        df["Momentum Score"] = df.apply(lambda r: compute_soft_momentum_score(r.get("3M Return %"), r.get("6M Return %"), r.get("Relative Strength vs SPY %")), axis=1)
    df["Hybrid Weight"] = df.apply(hybrid_weight, axis=1)

    df = df[df["Score"] >= params["min_score_filter"]]
    df = df[(df["Volatility %"].isna()) | (df["Volatility %"] <= params["max_vol_filter"])]
    df = df[(df["Max Drawdown %"].isna()) | (df["Max Drawdown %"] >= params["max_dd_filter"])]

    # v10 soft Relative Strength filter:
    # only remove severe laggards; do not over-filter.
    if "Relative Strength vs SPY %" in df.columns:
        df = df[(df["Relative Strength vs SPY %"].isna()) | (df["Relative Strength vs SPY %"] >= params.get("min_relative_strength", -15))]

    if df.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}

    selected, tickers = [], set()
    d = select_best(df, DEFENSE_AEROSPACE, exclude=tickers)
    if d is not None:
        selected.append(d); tickers.add(d["Ticker"])

    o = select_best(df, OPPORTUNISTIC_GROWTH, "Opportunistic", tickers)
    if o is None:
        o = select_best(df, OPPORTUNISTIC_GROWTH, exclude=tickers)
    if o is not None and safe_number(o.get("Volatility %"), 0) <= params["max_opp_vol"]:
        selected.append(o); tickers.add(o["Ticker"])

    main = df[~df["Ticker"].isin(tickers)].sort_values(["Hybrid Weight","Score","Momentum Score"], ascending=[False,False,False])
    sector_count = {}
    for _, row in main.iterrows():
        sec = row.get("Sector") or "Unknown"
        lim = 3 if sec in ["Technology", "Communication Services"] else 2
        if sector_count.get(sec, 0) >= lim:
            continue
        selected.append(row); tickers.add(row["Ticker"])
        sector_count[sec] = sector_count.get(sec, 0) + 1
        if len(selected) >= max_stocks:
            break

    if len(selected) < min_stocks:
        for _, row in df[~df["Ticker"].isin(tickers)].iterrows():
            selected.append(row); tickers.add(row["Ticker"])
            if len(selected) >= min_stocks:
                break

    p = pd.DataFrame(selected).head(max_stocks)
    if p.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}

    p["Sleeve"] = p["Stock Type"].apply(lambda x: "Satellite" if x in ["Defense","Opportunistic"] else "Core")
    sat = p["Sleeve"] == "Satellite"
    core = ~sat
    sat_total = sat_weight if sat.sum() else 0
    p["Weight %"] = 0.0
    if core.sum():
        p.loc[core, "Weight %"] = p.loc[core, "Hybrid Weight"] / p.loc[core, "Hybrid Weight"].sum() * (100 - sat_total)
    if sat.sum():
        p.loc[sat, "Weight %"] = p.loc[sat, "Hybrid Weight"] / p.loc[sat, "Hybrid Weight"].sum() * sat_total

    p["Weight %"] = p["Weight %"].clip(lower=params["min_position_weight"], upper=params["max_position_weight"])
    p["Weight %"] = p["Weight %"] / p["Weight %"].sum() * 100
    p = enforce_sector_cap(p, max_sector)

    p["Investment Amount"] = p["Weight %"] / 100 * amount
    p["Approx Shares"] = p.apply(lambda r: int(r["Investment Amount"] // r["Price"]) if pd.notna(r["Price"]) and r["Price"] > 0 else None, axis=1)
    p["Decision"], p["Decision Reason"] = zip(*p.apply(lambda r: decision_engine(r, params), axis=1))
    p["Why Included"] = p.apply(lambda r: f"{r['Sleeve']} | {r['Stock Type']} | Score {int(r['Score'])} | Momentum {r.get('Momentum Score')} | RS vs SPY {r.get('Relative Strength vs SPY %')}% | RSI {r.get('RSI')} | MACD {r.get('MACD Trend')}", axis=1)

    sector_df = p.groupby("Sector", dropna=False)["Weight %"].sum().reset_index().sort_values("Weight %", ascending=False)
    sleeve_df = p.groupby("Sleeve", dropna=False)["Weight %"].sum().reset_index()
    action_df = p[["Ticker","Company","Decision","Decision Reason","Score","Momentum Score","Relative Strength vs SPY %","RSI","MACD Trend","Volatility %","Max Drawdown %","Weight %"]].copy()
    stats = {
        "Weighted Score": round((p["Score"] * p["Weight %"] / 100).sum(), 2),
        "Weighted Volatility %": round((p["Volatility %"].fillna(0) * p["Weight %"] / 100).sum(), 2),
        "Weighted Drawdown %": round((p["Max Drawdown %"].fillna(0) * p["Weight %"] / 100).sum(), 2),
        "Satellite %": sat_weight,
        "VIX": round(vix_value, 2) if vix_value is not None else None,
        "VIX State": get_vix_state(vix_value)[0] if vix_value is not None else "לא זמין",
        "Market Regime": current_regime.get("Regime") if "current_regime" in globals() else None,
        "Market Risk Score": current_regime.get("Risk Score") if "current_regime" in globals() else None
    }
    for c in ["Weight %","Investment Amount","Smart Weight","Hybrid Weight"]:
        p[c] = p[c].round(2)
    sector_df["Weight %"] = sector_df["Weight %"].round(2)
    sleeve_df["Weight %"] = sleeve_df["Weight %"].round(2)
    return p, sector_df, sleeve_df, action_df, stats


def portfolio_backtest_static(portfolio_df, initial_amount=50000, period="3y"):
    if portfolio_df is None or portfolio_df.empty:
        return pd.DataFrame(), {}
    tickers = portfolio_df["Ticker"].dropna().unique().tolist()
    weights = portfolio_df.set_index("Ticker")["Weight %"] / 100
    weights = weights / weights.sum()
    prices = download_prices(tickers + ["SPY", "QQQ", "^VIX"], period=period)
    stock_prices = prices[[t for t in tickers if t in prices.columns]].dropna(how="all")
    weights = weights[weights.index.isin(stock_prices.columns)]
    if stock_prices.empty or weights.empty or weights.sum() == 0:
        return pd.DataFrame(), {}
    weights = weights / weights.sum()
    rets = stock_prices.pct_change().fillna(0)
    port_rets = (rets * weights).sum(axis=1)

    result = pd.DataFrame(index=port_rets.index)
    result["Portfolio"] = (1 + port_rets).cumprod() * initial_amount
    for bench in ["SPY", "QQQ"]:
        if bench in prices.columns:
            bench_rets = prices[bench].pct_change().fillna(0)
            result[bench] = (1 + bench_rets).cumprod() * initial_amount
    if "^VIX" in prices.columns:
        result["VIX"] = prices["^VIX"]
    return result, performance_metrics(result)


def _v6485_rsi_from_series(series, window=14):
    try:
        s = pd.Series(series).dropna()
        if len(s) < window + 2:
            return np.nan
        delta = s.diff()
        gain = delta.clip(lower=0).rolling(window).mean()
        loss = (-delta.clip(upper=0)).rolling(window).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        return float(rsi.iloc[-1]) if pd.notna(rsi.iloc[-1]) else np.nan
    except Exception:
        return np.nan


def _v6485_macd_from_series(series):
    try:
        s = pd.Series(series).dropna()
        if len(s) < 35:
            return np.nan, np.nan, np.nan, False
        ema12 = s.ewm(span=12, adjust=False).mean()
        ema26 = s.ewm(span=26, adjust=False).mean()
        macd = ema12 - ema26
        signal = macd.ewm(span=9, adjust=False).mean()
        hist = macd - signal
        hist_now = float(hist.iloc[-1]) if pd.notna(hist.iloc[-1]) else np.nan
        hist_prev = float(hist.iloc[-3]) if len(hist) >= 3 and pd.notna(hist.iloc[-3]) else hist_now
        return float(macd.iloc[-1]), float(signal.iloc[-1]), hist_now, bool(pd.notna(hist_now) and pd.notna(hist_prev) and hist_now > hist_prev)
    except Exception:
        return np.nan, np.nan, np.nan, False


def _v6485_technical_profile(hist_series, rs_spy=None):
    """V64.8.5 stock-level technical health layer.

    It is intentionally an overlay: it helps entry/exit quality without replacing
    the model's ML, regime, and category-selection logic.
    """
    out = {
        "Technical Health Score": 50.0,
        "Technical Entry Gate": "Neutral",
        "Technical Exit Risk": "Normal",
        "Price vs MA50 %": np.nan,
        "Price vs MA150 %": np.nan,
        "Price vs MA200 %": np.nan,
        "MA50 Slope 20D %": np.nan,
        "MA50 Above MA150": False,
        "Above MA50": False,
        "Above MA150": False,
        "Above MA200": False,
        "RSI": np.nan,
        "MACD Histogram": np.nan,
        "MACD Rising": False,
        "Entry Extended": False,
        "Technical Notes": "",
    }
    try:
        s = pd.Series(hist_series).dropna()
        if len(s) < 160:
            return out
        price = float(s.iloc[-1])
        ma50 = float(s.rolling(50).mean().iloc[-1])
        ma150 = float(s.rolling(150).mean().iloc[-1])
        ma200 = float(s.rolling(200).mean().iloc[-1]) if len(s) >= 205 else np.nan
        ma50_prev = float(s.rolling(50).mean().iloc[-21]) if len(s) >= 171 else np.nan
        rsi = _v6485_rsi_from_series(s)
        _, _, macd_hist, macd_rising = _v6485_macd_from_series(s)

        rel50 = (price / ma50 - 1) * 100 if ma50 else np.nan
        rel150 = (price / ma150 - 1) * 100 if ma150 else np.nan
        rel200 = (price / ma200 - 1) * 100 if pd.notna(ma200) and ma200 else np.nan
        ma50_slope = (ma50 / ma50_prev - 1) * 100 if pd.notna(ma50_prev) and ma50_prev else np.nan
        above50 = bool(pd.notna(rel50) and rel50 >= 0)
        above150 = bool(pd.notna(rel150) and rel150 >= 0)
        above200 = bool(pd.notna(rel200) and rel200 >= 0)
        ma50_above150 = bool(pd.notna(ma50) and pd.notna(ma150) and ma50 >= ma150)
        macd_positive = bool(pd.notna(macd_hist) and macd_hist >= 0)
        rs_val = safe_number(rs_spy, 0)

        health = 50.0
        notes = []
        if above50:
            health += 10
            notes.append("Above MA50")
        else:
            health -= 9
            notes.append("Below MA50")
        if above150:
            health += 11
        else:
            health -= 12
            notes.append("Below MA150")
        if ma50_above150:
            health += 8
        else:
            health -= 5
            notes.append("MA50 below MA150")
        if pd.notna(ma50_slope):
            health += 7 if ma50_slope > 0 else -6
            if ma50_slope <= 0:
                notes.append("MA50 slope negative")
        if macd_positive:
            health += 7
        else:
            health -= 7
            notes.append("MACD negative")
        if macd_rising:
            health += 4
        if pd.notna(rsi):
            if 45 <= rsi <= 70:
                health += 7
            elif rsi < 35:
                health -= 8
                notes.append("RSI weak")
            elif rsi > 78:
                health -= 4
                notes.append("RSI extended")
        if rs_val >= 8:
            health += 7
        elif rs_val <= -8:
            health -= 8
            notes.append("RS weak")
        entry_extended = bool(pd.notna(rsi) and rsi > 78 and pd.notna(rel50) and rel50 > 12)
        if entry_extended:
            health -= 5
            notes.append("Entry extended")

        gate = "Healthy"
        if health < 45 or ((not above50) and (not above150) and not macd_positive):
            gate = "Blocked"
        elif health < 58 or (not above50 and not macd_positive):
            gate = "Caution"
        exit_risk = "Normal"
        if (not above50) and (not macd_positive) and rs_val <= -5:
            exit_risk = "Reduce Review"
        if (not above150) and pd.notna(ma50_slope) and ma50_slope < 0 and rs_val <= -8:
            exit_risk = "High"

        out.update({
            "Technical Health Score": round(float(np.clip(health, 0, 100)), 2),
            "Technical Entry Gate": gate,
            "Technical Exit Risk": exit_risk,
            "Price vs MA50 %": round(rel50, 2) if pd.notna(rel50) else np.nan,
            "Price vs MA150 %": round(rel150, 2) if pd.notna(rel150) else np.nan,
            "Price vs MA200 %": round(rel200, 2) if pd.notna(rel200) else np.nan,
            "MA50 Slope 20D %": round(ma50_slope, 2) if pd.notna(ma50_slope) else np.nan,
            "MA50 Above MA150": ma50_above150,
            "Above MA50": above50,
            "Above MA150": above150,
            "Above MA200": above200,
            "RSI": round(rsi, 2) if pd.notna(rsi) else np.nan,
            "MACD Histogram": round(macd_hist, 4) if pd.notna(macd_hist) else np.nan,
            "MACD Rising": bool(macd_rising),
            "Entry Extended": entry_extended,
            "Technical Notes": "; ".join(dict.fromkeys(notes)),
        })
        return out
    except Exception:
        return out


def compute_walk_forward_scores(prices, as_of_date, lookback_days=252):
    rows = []
    data_to_date = prices[prices.index <= as_of_date].copy() if prices is not None and not prices.empty else pd.DataFrame()
    qqq_hist = data_to_date["QQQ"].dropna() if "QQQ" in data_to_date.columns else pd.Series(dtype=float)

    def _window_return(s, n):
        try:
            s = pd.Series(s).dropna()
            if len(s) >= n + 1 and s.iloc[-(n + 1)] != 0:
                return float((s.iloc[-1] / s.iloc[-(n + 1)] - 1) * 100)
        except Exception:
            pass
        return np.nan

    qqq_5d = _window_return(qqq_hist, 5)
    qqq_10d = _window_return(qqq_hist, 10)
    qqq_20d = _window_return(qqq_hist, 20)
    for ticker in [symbol for symbol in UNIVERSE if symbol in prices.columns]:
        series = prices[ticker].dropna()
        hist_series = series[series.index <= as_of_date].tail(lookback_days)
        if len(hist_series) < 120:
            continue
        ret = (hist_series.iloc[-1] / hist_series.iloc[0] - 1) * 100
        hist_3m = hist_series.tail(63)
        hist_6m = hist_series.tail(126)
        ret_3m = (hist_3m.iloc[-1] / hist_3m.iloc[0] - 1) * 100 if len(hist_3m) >= 40 else np.nan
        ret_6m = (hist_6m.iloc[-1] / hist_6m.iloc[0] - 1) * 100 if len(hist_6m) >= 80 else np.nan
        ret_5d = _window_return(hist_series, 5)
        ret_10d = _window_return(hist_series, 10)
        ret_20d = _window_return(hist_series, 20)
        rs_qqq_5d = ret_5d - qqq_5d if pd.notna(ret_5d) and pd.notna(qqq_5d) else np.nan
        rs_qqq_10d = ret_10d - qqq_10d if pd.notna(ret_10d) and pd.notna(qqq_10d) else np.nan
        rs_qqq_20d = ret_20d - qqq_20d if pd.notna(ret_20d) and pd.notna(qqq_20d) else np.nan
        rs_spy = compute_relative_strength_from_prices(prices, ticker, as_of_date=as_of_date, lookback_days=126)
        mom_score = compute_soft_momentum_score(ret_3m, ret_6m, rs_spy)
        technical = _v6485_technical_profile(hist_series, rs_spy=rs_spy)

        daily = hist_series.pct_change().dropna()
        vol = daily.std() * np.sqrt(252) * 100
        peak = hist_series.cummax()
        dd = (hist_series / peak - 1).min() * 100

        score = 50
        if ret > 30:
            score += 16
        elif ret > 15:
            score += 10
        elif ret < -20:
            score -= 10

        if vol < 25:
            score += 8
        elif vol > 45:
            score -= 10

        if dd > -20:
            score += 8
        elif dd < -40:
            score -= 10

        stock_type = "Balanced"
        if ticker in DEFENSE_AEROSPACE:
            stock_type = "Defense"
            score += 5
        elif ticker in BENCHMARK_ETFS:
            stock_type = "Benchmark ETF"
            score += 4
        elif ticker in OPPORTUNISTIC_GROWTH and (ret > 25 or vol > 35):
            stock_type = "Opportunistic"
            score += 3
        elif score >= 75 and ret > 15:
            stock_type = "Growth"
        elif vol < 25 and dd > -20:
            stock_type = "Core"

        smart = score + min(max(ret, -30), 80) * 0.25 - max(vol - 25, 0) * 0.55 - max(abs(dd) - 20, 0) * 0.45
        if stock_type == "Defense":
            smart += 5
        elif stock_type == "Opportunistic":
            smart += 4
        elif stock_type == "Growth":
            smart += 6

        tech_score = safe_number(technical.get("Technical Health Score"), 50)
        tech_adj = (tech_score - 50) * 0.10
        if technical.get("Technical Entry Gate") == "Blocked":
            tech_adj -= 4
        elif technical.get("Technical Entry Gate") == "Healthy":
            tech_adj += 1.5
        hybrid = max(smart + max(min(mom_score, 45), -25) * 0.18 + max(min(safe_number(rs_spy, 0), 35), -25) * 0.12 + tech_adj - max(vol - 38, 0) * 0.12, 10)

        row = {
            "Ticker": ticker,
            "Score": max(0, min(100, round(score))),
            "1Y Return %": round(ret, 2),
            "3M Return %": round(ret_3m, 2) if pd.notna(ret_3m) else None,
            "6M Return %": round(ret_6m, 2) if pd.notna(ret_6m) else None,
            "5D Return %": round(ret_5d, 2) if pd.notna(ret_5d) else None,
            "10D Return %": round(ret_10d, 2) if pd.notna(ret_10d) else None,
            "20D Return %": round(ret_20d, 2) if pd.notna(ret_20d) else None,
            "Relative Strength vs SPY %": round(rs_spy, 2) if rs_spy is not None else None,
            "Relative Strength vs QQQ 5D %": round(rs_qqq_5d, 2) if pd.notna(rs_qqq_5d) else None,
            "Relative Strength vs QQQ 10D %": round(rs_qqq_10d, 2) if pd.notna(rs_qqq_10d) else None,
            "Relative Strength vs QQQ 20D %": round(rs_qqq_20d, 2) if pd.notna(rs_qqq_20d) else None,
            "Momentum Score": mom_score,
            "Volatility %": round(vol, 2),
            "Max Drawdown %": round(dd, 2),
            "Stock Type": stock_type,
            "Smart Weight": max(smart, 10),
            "Hybrid Weight": hybrid
        }
        row.update(technical)
        rows.append(row)
    return pd.DataFrame(rows)


def walk_forward_backtest(initial_amount=50000, period="3y", rebalance="M", min_stocks=8, max_stocks=10, max_sector_weight=35, satellite_weight=10):
    prices = download_prices(UNIVERSE + ["SPY", "QQQ", "^VIX"], period=period)
    if prices.empty:
        return pd.DataFrame(), pd.DataFrame(), {}

    stock_prices = prices[[c for c in UNIVERSE if c in prices.columns]].dropna(how="all")
    dates = stock_prices.index
    if len(dates) < 300:
        return pd.DataFrame(), pd.DataFrame(), {}

    rebalance_dates = pd.date_range(dates.min() + pd.Timedelta(days=365), dates.max(), freq=('ME' if rebalance == 'M' else rebalance))
    rebalance_dates = [dates[dates <= d][-1] for d in rebalance_dates if len(dates[dates <= d]) > 0]
    rebalance_dates = sorted(list(dict.fromkeys(rebalance_dates)))

    value = initial_amount
    holdings = {}
    portfolio_values = []
    trades = []

    current_weights = None
    last_rebalance_date = None
    entry_prices = {}
    active_mask = {}

    for idx, date in enumerate(dates):
        if date in rebalance_dates or current_weights is None:
            vix_value = None
            if "^VIX" in prices.columns:
                vix_series = prices["^VIX"].dropna()
                vix_series = vix_series[vix_series.index <= date]
                if len(vix_series):
                    vix_value = float(vix_series.iloc[-1])
            _, sat_mult = get_vix_state(vix_value)
            adj_sat = max(0, min(20, satellite_weight * sat_mult))

            scores = compute_walk_forward_scores(prices, date)
            if not scores.empty:
                scores = scores[scores["Score"] >= 55].copy()
                if "Relative Strength vs SPY %" in scores.columns:
                    scores = scores[(scores["Relative Strength vs SPY %"].isna()) | (scores["Relative Strength vs SPY %"] >= -15)]

                # v10: quality first, soft momentum preference.
                scores = scores.sort_values(["Score", "Hybrid Weight", "Momentum Score"], ascending=[False, False, False]).head(45)
                selected = []

                defense = scores[scores["Ticker"].isin(DEFENSE_AEROSPACE)].sort_values("Hybrid Weight", ascending=False)
                if not defense.empty:
                    selected.append(defense.iloc[0])

                opp = scores[scores["Ticker"].isin(OPPORTUNISTIC_GROWTH)].sort_values("Hybrid Weight", ascending=False)
                if not opp.empty:
                    selected.append(opp.iloc[0])

                selected_tickers = {r["Ticker"] for r in selected}
                main = scores[~scores["Ticker"].isin(selected_tickers)].sort_values(["Hybrid Weight", "Score"], ascending=[False, False])

                for _, row in main.iterrows():
                    selected.append(row)
                    if len(selected) >= max_stocks:
                        break

                sel = pd.DataFrame(selected).head(max_stocks)
                if not sel.empty:
                    sel["Sleeve"] = sel["Stock Type"].apply(lambda x: "Satellite" if x in ["Defense", "Opportunistic"] else "Core")
                    sat_mask = sel["Sleeve"] == "Satellite"
                    core_mask = ~sat_mask
                    sel["Weight"] = 0.0
                    if core_mask.sum() > 0:
                        sel.loc[core_mask, "Weight"] = sel.loc[core_mask, "Hybrid Weight"] / sel.loc[core_mask, "Hybrid Weight"].sum() * (100 - adj_sat)
                    if sat_mask.sum() > 0:
                        sel.loc[sat_mask, "Weight"] = sel.loc[sat_mask, "Hybrid Weight"] / sel.loc[sat_mask, "Hybrid Weight"].sum() * adj_sat
                    sel["Weight"] = sel["Weight"].clip(lower=3, upper=16)
                    sel["Weight"] = sel["Weight"] / sel["Weight"].sum()
                    current_weights = sel.set_index("Ticker")["Weight"]
                    entry_prices = {t: stock_prices.loc[date, t] for t in current_weights.index if t in stock_prices.columns and pd.notna(stock_prices.loc[date, t])}
                    active_mask = {t: True for t in current_weights.index}

                    trades.append({
                        "Date": date,
                        "Tickers": ", ".join(current_weights.index.tolist()),
                        "VIX": round(vix_value, 2) if vix_value is not None else None,
                        "VIX State": get_vix_state(vix_value)[0] if vix_value is not None else "N/A",
                        "Satellite Target %": round(adj_sat, 2)
                    })
                    last_rebalance_date = date

        if current_weights is not None:
            available = [t for t in current_weights.index if t in stock_prices.columns and not pd.isna(stock_prices.loc[date, t])]
            if available:
                if len(portfolio_values) == 0:
                    value = initial_amount
                else:
                    prev_date = portfolio_values[-1]["Date"]
                    daily_rets = []
                    stop_loss_threshold = 0.14  # v10 softer stop loss: lets winners breathe.
                    for t in available:
                        if not active_mask.get(t, True):
                            continue

                        if t in entry_prices and entry_prices[t] and stock_prices.loc[date, t] / entry_prices[t] - 1 <= -stop_loss_threshold:
                            active_mask[t] = False
                            trades.append({
                                "Date": date,
                                "Tickers": f"SOFT STOP LOSS: {t}",
                                "VIX": None,
                                "VIX State": "StopLoss14",
                                "Satellite Target %": None
                            })
                            continue

                        if prev_date in stock_prices.index and pd.notna(stock_prices.loc[prev_date, t]) and stock_prices.loc[prev_date, t] != 0:
                            daily_rets.append(current_weights[t] * (stock_prices.loc[date, t] / stock_prices.loc[prev_date, t] - 1))

                    if daily_rets:
                        raw_ret = np.sum(daily_rets)

                        current_regime_day = compute_market_regime_from_prices(prices, date)
                        regime_name = current_regime_day.get("Regime", "Medium")
                        exposure = 1.0
                        if regime_name == "High":
                            exposure = 0.88
                        elif regime_name == "Panic":
                            exposure = 0.75

                        value *= (1 + raw_ret * exposure)
                portfolio_values.append({"Date": date, "Walk Forward Portfolio": value})

    result = pd.DataFrame(portfolio_values).set_index("Date")
    for bench in ["SPY", "QQQ"]:
        if bench in prices.columns:
            bench_series = prices[bench].dropna()
            bench_series = bench_series[bench_series.index >= result.index.min()]
            result[bench] = (bench_series / bench_series.iloc[0] * initial_amount).reindex(result.index).ffill()

    if "^VIX" in prices.columns:
        result["VIX"] = prices["^VIX"].reindex(result.index).ffill()

    trades_df = pd.DataFrame(trades)
    return result, trades_df, performance_metrics(result)




def walk_forward_debug_backtest(initial_amount=50000, period="3y", rebalance="M", min_stocks=8, max_stocks=10, max_sector_weight=35, satellite_weight=10):
    """
    Debug Mode:
    Same engine as walk_forward_backtest, but returns detailed diagnostics:
    - planned vs actual rebalance dates
    - active holdings per day
    - stop-loss hits
    - exposure by market regime
    """
    prices = download_prices(UNIVERSE + ["SPY", "QQQ", "^VIX"], period=period)
    if prices.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}

    stock_prices = prices[[c for c in UNIVERSE if c in prices.columns]].dropna(how="all")
    dates = stock_prices.index
    if len(dates) < 300:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}

    planned_rebalance_dates = pd.date_range(dates.min() + pd.Timedelta(days=365), dates.max(), freq=('ME' if rebalance == 'M' else rebalance))
    rebalance_dates = [dates[dates <= d][-1] for d in planned_rebalance_dates if len(dates[dates <= d]) > 0]
    rebalance_dates = sorted(list(dict.fromkeys(rebalance_dates)))

    debug_rows = []
    stop_rows = []
    value = initial_amount
    portfolio_values = []
    trades = []

    current_weights = None
    entry_prices = {}
    active_mask = {}
    current_regime_day = {"Regime": "Medium"}
    exposure = 1.0

    for idx, date in enumerate(dates):
        did_rebalance = False
        selected_tickers_text = ""
        vix_value = None

        if date in rebalance_dates or current_weights is None:
            did_rebalance = True
            if "^VIX" in prices.columns:
                vix_series = prices["^VIX"].dropna()
                vix_series = vix_series[vix_series.index <= date]
                if len(vix_series):
                    vix_value = float(vix_series.iloc[-1])
            _, sat_mult = get_vix_state(vix_value)
            adj_sat = max(0, min(20, satellite_weight * sat_mult))

            scores = compute_walk_forward_scores(prices, date)
            candidates_before = len(scores)
            candidates_after_score = 0
            candidates_after_rs = 0

            if not scores.empty:
                scores = scores[scores["Score"] >= 55].copy()
                candidates_after_score = len(scores)
                if "Relative Strength vs SPY %" in scores.columns:
                    scores = scores[(scores["Relative Strength vs SPY %"].isna()) | (scores["Relative Strength vs SPY %"] >= -15)]
                candidates_after_rs = len(scores)

                scores = scores.sort_values(["Score", "Hybrid Weight", "Momentum Score"], ascending=[False, False, False]).head(45)
                selected = []

                defense = scores[scores["Ticker"].isin(DEFENSE_AEROSPACE)].sort_values("Hybrid Weight", ascending=False)
                if not defense.empty:
                    selected.append(defense.iloc[0])

                opp = scores[scores["Ticker"].isin(OPPORTUNISTIC_GROWTH)].sort_values("Hybrid Weight", ascending=False)
                if not opp.empty:
                    selected.append(opp.iloc[0])

                selected_tickers = {r["Ticker"] for r in selected}
                main = scores[~scores["Ticker"].isin(selected_tickers)].sort_values(["Hybrid Weight", "Score"], ascending=[False, False])

                for _, row in main.iterrows():
                    selected.append(row)
                    if len(selected) >= max_stocks:
                        break

                sel = pd.DataFrame(selected).head(max_stocks)
                if not sel.empty:
                    sel["Sleeve"] = sel["Stock Type"].apply(lambda x: "Satellite" if x in ["Defense", "Opportunistic"] else "Core")
                    sat_mask = sel["Sleeve"] == "Satellite"
                    core_mask = ~sat_mask
                    sel["Weight"] = 0.0
                    if core_mask.sum() > 0:
                        sel.loc[core_mask, "Weight"] = sel.loc[core_mask, "Hybrid Weight"] / sel.loc[core_mask, "Hybrid Weight"].sum() * (100 - adj_sat)
                    if sat_mask.sum() > 0:
                        sel.loc[sat_mask, "Weight"] = sel.loc[sat_mask, "Hybrid Weight"] / sel.loc[sat_mask, "Hybrid Weight"].sum() * adj_sat
                    sel["Weight"] = sel["Weight"].clip(lower=3, upper=16)
                    sel["Weight"] = sel["Weight"] / sel["Weight"].sum()
                    current_weights = sel.set_index("Ticker")["Weight"]
                    entry_prices = {t: stock_prices.loc[date, t] for t in current_weights.index if t in stock_prices.columns and pd.notna(stock_prices.loc[date, t])}
                    active_mask = {t: True for t in current_weights.index}
                    selected_tickers_text = ", ".join(current_weights.index.tolist())

                    trades.append({
                        "Date": date,
                        "Event": "REBALANCE",
                        "Tickers": selected_tickers_text,
                        "Selected Count": len(current_weights),
                        "Candidates Raw": candidates_before,
                        "Candidates After Score": candidates_after_score,
                        "Candidates After RS": candidates_after_rs,
                        "VIX": round(vix_value, 2) if vix_value is not None else None,
                        "VIX State": get_vix_state(vix_value)[0] if vix_value is not None else "N/A",
                        "Satellite Target %": round(adj_sat, 2)
                    })

        if current_weights is not None:
            available = [t for t in current_weights.index if t in stock_prices.columns and not pd.isna(stock_prices.loc[date, t])]
            active_before = sum(active_mask.get(t, True) for t in current_weights.index)
            stops_today = []

            if available:
                if len(portfolio_values) == 0:
                    value = initial_amount
                else:
                    prev_date = portfolio_values[-1]["Date"]
                    daily_rets = []
                    stop_loss_threshold = 0.14

                    for t in available:
                        if not active_mask.get(t, True):
                            continue

                        if t in entry_prices and entry_prices[t] and stock_prices.loc[date, t] / entry_prices[t] - 1 <= -stop_loss_threshold:
                            active_mask[t] = False
                            hit_pct = (stock_prices.loc[date, t] / entry_prices[t] - 1) * 100
                            stops_today.append(t)
                            stop_rows.append({
                                "Date": date,
                                "Ticker": t,
                                "Entry Price": round(entry_prices[t], 2),
                                "Stop Price": round(stock_prices.loc[date, t], 2),
                                "Loss From Entry %": round(hit_pct, 2),
                                "Active Before": active_before
                            })
                            trades.append({
                                "Date": date,
                                "Event": "STOP LOSS",
                                "Tickers": t,
                                "Selected Count": None,
                                "Candidates Raw": None,
                                "Candidates After Score": None,
                                "Candidates After RS": None,
                                "VIX": None,
                                "VIX State": "StopLoss14",
                                "Satellite Target %": None
                            })
                            continue

                        if prev_date in stock_prices.index and pd.notna(stock_prices.loc[prev_date, t]) and stock_prices.loc[prev_date, t] != 0:
                            daily_rets.append(current_weights[t] * (stock_prices.loc[date, t] / stock_prices.loc[prev_date, t] - 1))

                    if daily_rets:
                        raw_ret = np.sum(daily_rets)
                        current_regime_day = compute_market_regime_from_prices(prices, date)
                        regime_name = current_regime_day.get("Regime", "Medium")
                        exposure = 1.0
                        if regime_name == "High":
                            exposure = 0.88
                        elif regime_name == "Panic":
                            exposure = 0.75
                        value *= (1 + raw_ret * exposure)

                portfolio_values.append({"Date": date, "Walk Forward Portfolio": value})

            active_after = sum(active_mask.get(t, True) for t in current_weights.index)
            debug_rows.append({
                "Date": date,
                "Did Rebalance": did_rebalance,
                "Selected Tickers": selected_tickers_text if did_rebalance else "",
                "Total Holdings": len(current_weights),
                "Active Holdings": active_after,
                "Inactive / Stopped": len(current_weights) - active_after,
                "Stops Today": len(stops_today),
                "Stopped Tickers Today": ", ".join(stops_today),
                "Regime": current_regime_day.get("Regime", "Medium"),
                "Exposure": exposure,
                "Portfolio Value": round(value, 2)
            })

    result = pd.DataFrame(portfolio_values).set_index("Date")
    for bench in ["SPY", "QQQ"]:
        if bench in prices.columns and not result.empty:
            bench_series = prices[bench].dropna()
            bench_series = bench_series[bench_series.index >= result.index.min()]
            result[bench] = (bench_series / bench_series.iloc[0] * initial_amount).reindex(result.index).ffill()
    if "^VIX" in prices.columns and not result.empty:
        result["VIX"] = prices["^VIX"].reindex(result.index).ffill()

    debug_df = pd.DataFrame(debug_rows)
    trades_df = pd.DataFrame(trades)
    stops_df = pd.DataFrame(stop_rows)

    summary = {
        "Trading Days": len(debug_df),
        "Rebalance Count": int(debug_df["Did Rebalance"].sum()) if not debug_df.empty else 0,
        "Stop Loss Hits": len(stops_df),
        "Avg Active Holdings": round(debug_df["Active Holdings"].mean(), 2) if not debug_df.empty else None,
        "Min Active Holdings": int(debug_df["Active Holdings"].min()) if not debug_df.empty else None,
        "Days With Less Than 5 Active": int((debug_df["Active Holdings"] < 5).sum()) if not debug_df.empty else 0,
        "High/Panic Days": int(debug_df["Regime"].isin(["High", "Panic"]).sum()) if not debug_df.empty else 0,
        "Avg Exposure": round(debug_df["Exposure"].mean(), 3) if not debug_df.empty else None,
    }

    return result, debug_df, trades_df, stops_df, summary




def _select_walk_forward_rows(scores, max_stocks, current_weights=None, active_mask=None, use_persistence=False, persist_score=65, persist_rs=-10):
    """Select rows for walk-forward. If use_persistence=True, keep existing good holdings first."""
    selected = []
    persisted_tickers = set()

    if use_persistence and current_weights is not None and not scores.empty:
        for t in current_weights.index:
            if t in scores["Ticker"].values and (active_mask is None or active_mask.get(t, True)):
                row = scores[scores["Ticker"] == t].iloc[0]
                rs_val = row.get("Relative Strength vs SPY %")
                if row.get("Score", 0) >= persist_score and (pd.isna(rs_val) or rs_val >= persist_rs):
                    selected.append(row)
                    persisted_tickers.add(t)

    # Keep one defense and one opportunistic only if not already persisted and there is room.
    if len(selected) < max_stocks:
        defense = scores[(scores["Ticker"].isin(DEFENSE_AEROSPACE)) & (~scores["Ticker"].isin(persisted_tickers))].sort_values("Hybrid Weight", ascending=False)
        if not defense.empty:
            selected.append(defense.iloc[0])
            persisted_tickers.add(defense.iloc[0]["Ticker"])

    if len(selected) < max_stocks:
        opp = scores[(scores["Ticker"].isin(OPPORTUNISTIC_GROWTH)) & (~scores["Ticker"].isin(persisted_tickers))].sort_values("Hybrid Weight", ascending=False)
        if not opp.empty:
            selected.append(opp.iloc[0])
            persisted_tickers.add(opp.iloc[0]["Ticker"])

    main = scores[~scores["Ticker"].isin(persisted_tickers)].sort_values(["Hybrid Weight", "Score"], ascending=[False, False])
    for _, row in main.iterrows():
        selected.append(row)
        persisted_tickers.add(row["Ticker"])
        if len(selected) >= max_stocks:
            break

    if not selected:
        return pd.DataFrame(), 0
    return pd.DataFrame(selected).head(max_stocks), len([r for r in selected[:max_stocks] if use_persistence and current_weights is not None and r["Ticker"] in current_weights.index])


def walk_forward_persistence_experiment(initial_amount=50000, period="3y", rebalance="M", min_stocks=8, max_stocks=10, max_sector_weight=35, satellite_weight=10, use_persistence=False, persist_score=65, persist_rs=-10):
    """
    Walk-forward engine with optional Persistence.
    Persistence keeps existing holdings that still pass quality thresholds, then fills only missing slots.
    Returns: values, rebalance log, stops log, metrics, summary.
    """
    prices = download_prices(UNIVERSE + ["SPY", "QQQ", "^VIX"], period=period)
    if prices.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    stock_prices = prices[[c for c in UNIVERSE if c in prices.columns]].dropna(how="all")
    dates = stock_prices.index
    if len(dates) < 300:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    rebalance_dates = pd.date_range(dates.min() + pd.Timedelta(days=365), dates.max(), freq=('ME' if rebalance == 'M' else rebalance))
    rebalance_dates = [dates[dates <= d][-1] for d in rebalance_dates if len(dates[dates <= d]) > 0]
    rebalance_dates = sorted(list(dict.fromkeys(rebalance_dates)))

    value = initial_amount
    portfolio_values = []
    rebalance_rows = []
    stop_rows = []

    current_weights = None
    prev_tickers = set()
    entry_prices = {}
    active_mask = {}
    turnover_sum = 0

    for idx, date in enumerate(dates):
        if date in rebalance_dates or current_weights is None:
            vix_value = None
            if "^VIX" in prices.columns:
                vix_series = prices["^VIX"].dropna()
                vix_series = vix_series[vix_series.index <= date]
                if len(vix_series):
                    vix_value = float(vix_series.iloc[-1])
            _, sat_mult = get_vix_state(vix_value)
            adj_sat = max(0, min(20, satellite_weight * sat_mult))

            scores = compute_walk_forward_scores(prices, date)
            candidates_raw = len(scores)
            candidates_after_score = 0
            candidates_after_rs = 0

            if not scores.empty:
                scores = scores[scores["Score"] >= 55].copy()
                candidates_after_score = len(scores)
                if "Relative Strength vs SPY %" in scores.columns:
                    scores = scores[(scores["Relative Strength vs SPY %"].isna()) | (scores["Relative Strength vs SPY %"] >= -15)]
                candidates_after_rs = len(scores)
                scores = scores.sort_values(["Score", "Hybrid Weight", "Momentum Score"], ascending=[False, False, False]).head(45)

                sel, persisted_count = _select_walk_forward_rows(
                    scores, max_stocks, current_weights=current_weights, active_mask=active_mask,
                    use_persistence=use_persistence, persist_score=persist_score, persist_rs=persist_rs
                )

                if not sel.empty:
                    sel["Sleeve"] = sel["Stock Type"].apply(lambda x: "Satellite" if x in ["Defense", "Opportunistic"] else "Core")
                    sat_mask = sel["Sleeve"] == "Satellite"
                    core_mask = ~sat_mask
                    sel["Weight"] = 0.0
                    if core_mask.sum() > 0:
                        sel.loc[core_mask, "Weight"] = sel.loc[core_mask, "Hybrid Weight"] / sel.loc[core_mask, "Hybrid Weight"].sum() * (100 - adj_sat)
                    if sat_mask.sum() > 0:
                        sel.loc[sat_mask, "Weight"] = sel.loc[sat_mask, "Hybrid Weight"] / sel.loc[sat_mask, "Hybrid Weight"].sum() * adj_sat
                    sel["Weight"] = sel["Weight"].clip(lower=3, upper=16)
                    sel["Weight"] = sel["Weight"] / sel["Weight"].sum()

                    new_tickers = set(sel["Ticker"].tolist())
                    added = sorted(list(new_tickers - prev_tickers))
                    removed = sorted(list(prev_tickers - new_tickers))
                    turnover = len(added) + len(removed)
                    turnover_sum += turnover

                    current_weights = sel.set_index("Ticker")["Weight"]
                    # For persisted holdings, preserve original entry price; for new/re-added, set new entry.
                    new_entry_prices = {}
                    for t in current_weights.index:
                        if use_persistence and t in entry_prices and t in prev_tickers and active_mask.get(t, True):
                            new_entry_prices[t] = entry_prices[t]
                        elif t in stock_prices.columns and pd.notna(stock_prices.loc[date, t]):
                            new_entry_prices[t] = stock_prices.loc[date, t]
                    entry_prices = new_entry_prices
                    active_mask = {t: True for t in current_weights.index}

                    rebalance_rows.append({
                        "Date": date,
                        "Mode": "With Persistence" if use_persistence else "No Persistence",
                        "Tickers": ", ".join(current_weights.index.tolist()),
                        "Selected Count": len(current_weights),
                        "Persisted Count": persisted_count if use_persistence else 0,
                        "Added Count": len(added),
                        "Removed Count": len(removed),
                        "Turnover Count": turnover,
                        "Added Tickers": ", ".join(added),
                        "Removed Tickers": ", ".join(removed),
                        "Candidates Raw": candidates_raw,
                        "Candidates After Score": candidates_after_score,
                        "Candidates After RS": candidates_after_rs,
                        "VIX": round(vix_value, 2) if vix_value is not None else None,
                        "VIX State": get_vix_state(vix_value)[0] if vix_value is not None else "N/A",
                        "Satellite Target %": round(adj_sat, 2)
                    })
                    prev_tickers = new_tickers

        if current_weights is not None:
            available = [t for t in current_weights.index if t in stock_prices.columns and not pd.isna(stock_prices.loc[date, t])]
            if available:
                if len(portfolio_values) == 0:
                    value = initial_amount
                else:
                    prev_date = portfolio_values[-1]["Date"]
                    daily_rets = []
                    stop_loss_threshold = 0.14
                    for t in available:
                        if not active_mask.get(t, True):
                            continue
                        if t in entry_prices and entry_prices[t] and stock_prices.loc[date, t] / entry_prices[t] - 1 <= -stop_loss_threshold:
                            active_mask[t] = False
                            hit_pct = (stock_prices.loc[date, t] / entry_prices[t] - 1) * 100
                            stop_rows.append({
                                "Date": date,
                                "Mode": "With Persistence" if use_persistence else "No Persistence",
                                "Ticker": t,
                                "Entry Price": round(entry_prices[t], 2),
                                "Stop Price": round(stock_prices.loc[date, t], 2),
                                "Loss From Entry %": round(hit_pct, 2),
                                "Active Before": sum(active_mask.get(x, True) for x in current_weights.index) + 1
                            })
                            continue
                        if prev_date in stock_prices.index and pd.notna(stock_prices.loc[prev_date, t]) and stock_prices.loc[prev_date, t] != 0:
                            daily_rets.append(current_weights[t] * (stock_prices.loc[date, t] / stock_prices.loc[prev_date, t] - 1))
                    if daily_rets:
                        raw_ret = np.sum(daily_rets)
                        current_regime_day = compute_market_regime_from_prices(prices, date)
                        regime_name = current_regime_day.get("Regime", "Medium")
                        exposure = 1.0
                        if regime_name == "High":
                            exposure = 0.88
                        elif regime_name == "Panic":
                            exposure = 0.75
                        value *= (1 + raw_ret * exposure)
                portfolio_values.append({"Date": date, "Walk Forward Portfolio": value})

    result = pd.DataFrame(portfolio_values).set_index("Date") if portfolio_values else pd.DataFrame()
    for bench in ["SPY", "QQQ"]:
        if bench in prices.columns and not result.empty:
            bench_series = prices[bench].dropna()
            bench_series = bench_series[bench_series.index >= result.index.min()]
            result[bench] = (bench_series / bench_series.iloc[0] * initial_amount).reindex(result.index).ffill()
    if "^VIX" in prices.columns and not result.empty:
        result["VIX"] = prices["^VIX"].reindex(result.index).ffill()

    rebalance_df = pd.DataFrame(rebalance_rows)
    stops_df = pd.DataFrame(stop_rows)
    metrics = performance_metrics(result)
    summary = {
        "Mode": "With Persistence" if use_persistence else "No Persistence",
        "Rebalance Count": len(rebalance_df),
        "Stop Loss Hits": len(stops_df),
        "Total Turnover Count": int(rebalance_df["Turnover Count"].sum()) if not rebalance_df.empty else 0,
        "Total Buys": int(rebalance_df["Added Count"].sum()) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else 0,
        "Total Sells": int(rebalance_df["Removed Count"].sum()) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else 0,
        "Years Covered": round(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 2) if not rebalance_df.empty and "Date" in rebalance_df.columns else None,
        "Annual Buys": round((rebalance_df["Added Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else None,
        "Annual Sells": round((rebalance_df["Removed Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else None,
        "Annual Actions": round((rebalance_df["Turnover Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty else None,
        "Avg Target Exposure": round(rebalance_df["Target Exposure"].mean(), 3) if not rebalance_df.empty and "Target Exposure" in rebalance_df.columns else None,
        "Avg Market Cash %": round(rebalance_df["Market Cash %"].mean(), 2) if not rebalance_df.empty and "Market Cash %" in rebalance_df.columns else None,
        "Avg Target Positions": round(rebalance_df["Target Positions"].mean(), 2) if not rebalance_df.empty and "Target Positions" in rebalance_df.columns else None,
        "Protected Winners Avg": round(rebalance_df["Protected Winners"].mean(), 2) if not rebalance_df.empty and "Protected Winners" in rebalance_df.columns else 0,
        "Avg Turnover/Rebalance": round(rebalance_df["Turnover Count"].mean(), 2) if not rebalance_df.empty else None,
        "Avg Persisted/Rebalance": round(rebalance_df["Persisted Count"].mean(), 2) if use_persistence and not rebalance_df.empty else 0,
    }
    if metrics and "Walk Forward Portfolio" in metrics:
        summary.update(metrics["Walk Forward Portfolio"])
    return result, rebalance_df, stops_df, metrics, summary



def _select_walk_forward_rows_v15(scores, max_stocks, current_weights=None, active_mask=None,
                                  selection_mode="No Persistence",
                                  persist_score=65, persist_rs=-10,
                                  smart_score=70, smart_rs=-5, smart_momentum=0,
                                  smart_max_persist_pct=50, smart_max_rank=25):
    """
    v15 Smart Selection Engine.
    Modes:
    - No Persistence: rebuilds the portfolio from scratch.
    - Full Persistence: keeps existing holdings that still pass basic quality thresholds.
    - Smart Selection: keeps only the best existing holdings, up to a cap, and fills the rest with strongest current candidates.
    """
    if scores is None or scores.empty:
        return pd.DataFrame(), 0

    ranked = scores.copy().sort_values(["Hybrid Weight", "Score", "Momentum Score"], ascending=[False, False, False]).reset_index(drop=True)
    ranked["Rank"] = np.arange(1, len(ranked) + 1)

    selected = []
    used = set()
    persisted_tickers = set()

    if selection_mode in ["Full Persistence", "Smart Selection"] and current_weights is not None:
        existing = []
        for t in current_weights.index:
            if t not in ranked["Ticker"].values:
                continue
            if active_mask is not None and not active_mask.get(t, True):
                continue
            row = ranked[ranked["Ticker"] == t].iloc[0]
            rs_val = row.get("Relative Strength vs SPY %")
            mom_val = safe_number(row.get("Momentum Score"), 0)
            score_val = safe_number(row.get("Score"), 0)
            rank_val = int(row.get("Rank", 999))

            if selection_mode == "Full Persistence":
                keep = score_val >= persist_score and (pd.isna(rs_val) or rs_val >= persist_rs)
            else:
                keep = (
                    score_val >= smart_score
                    and (pd.isna(rs_val) or rs_val >= smart_rs)
                    and mom_val >= smart_momentum
                    and rank_val <= smart_max_rank
                )
            if keep:
                existing.append(row)

        if selection_mode == "Smart Selection":
            max_persist = max(1, int(round(max_stocks * smart_max_persist_pct / 100)))
            existing = sorted(existing, key=lambda r: (safe_number(r.get("Hybrid Weight"), 0), safe_number(r.get("Score"), 0)), reverse=True)[:max_persist]

        for row in existing:
            if len(selected) >= max_stocks:
                break
            selected.append(row)
            used.add(row["Ticker"])
            persisted_tickers.add(row["Ticker"])

    # Preserve the model's original architecture: prefer one Defense and one Opportunistic candidate,
    # but do not force them if they are already kept or no slot is available.
    if len(selected) < max_stocks:
        defense = ranked[(ranked["Ticker"].isin(DEFENSE_AEROSPACE)) & (~ranked["Ticker"].isin(used))].sort_values("Hybrid Weight", ascending=False)
        if not defense.empty:
            row = defense.iloc[0]
            selected.append(row)
            used.add(row["Ticker"])

    if len(selected) < max_stocks:
        opp = ranked[(ranked["Ticker"].isin(OPPORTUNISTIC_GROWTH)) & (~ranked["Ticker"].isin(used))].sort_values("Hybrid Weight", ascending=False)
        if not opp.empty:
            row = opp.iloc[0]
            selected.append(row)
            used.add(row["Ticker"])

    main = ranked[~ranked["Ticker"].isin(used)].sort_values(["Hybrid Weight", "Score", "Momentum Score"], ascending=[False, False, False])
    for _, row in main.iterrows():
        selected.append(row)
        used.add(row["Ticker"])
        if len(selected) >= max_stocks:
            break

    if not selected:
        return pd.DataFrame(), 0
    sel = pd.DataFrame(selected).head(max_stocks)
    return sel, len([t for t in sel["Ticker"].tolist() if t in persisted_tickers])


def walk_forward_smart_selection_v15(initial_amount=50000, period="3y", rebalance="M", min_stocks=8, max_stocks=10,
                                     max_sector_weight=35, satellite_weight=10, selection_mode="Smart Selection",
                                     persist_score=65, persist_rs=-10,
                                     smart_score=70, smart_rs=-5, smart_momentum=0,
                                     smart_max_persist_pct=50, smart_max_rank=25,
                                     stop_loss_threshold=0.14):
    """v15 comparison engine. Returns values, rebalance log, stops log, metrics, summary."""
    prices = download_prices(UNIVERSE + ["SPY", "QQQ", "^VIX"], period=period)
    if prices.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    stock_prices = prices[[c for c in UNIVERSE if c in prices.columns]].dropna(how="all")
    dates = stock_prices.index
    if len(dates) < 300:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    rebalance_dates = pd.date_range(dates.min() + pd.Timedelta(days=365), dates.max(), freq=('ME' if rebalance == 'M' else rebalance))
    rebalance_dates = [dates[dates <= d][-1] for d in rebalance_dates if len(dates[dates <= d]) > 0]
    rebalance_dates = sorted(list(dict.fromkeys(rebalance_dates)))

    value = initial_amount
    portfolio_values = []
    rebalance_rows = []
    stop_rows = []
    current_weights = None
    prev_tickers = set()
    entry_prices = {}
    active_mask = {}

    for idx, date in enumerate(dates):
        if date in rebalance_dates or current_weights is None:
            vix_value = None
            if "^VIX" in prices.columns:
                vix_series = prices["^VIX"].dropna()
                vix_series = vix_series[vix_series.index <= date]
                if len(vix_series):
                    vix_value = float(vix_series.iloc[-1])
            _, sat_mult = get_vix_state(vix_value)
            adj_sat = max(0, min(20, satellite_weight * sat_mult))

            scores = compute_walk_forward_scores(prices, date)
            candidates_raw = len(scores)
            candidates_after_score = 0
            candidates_after_rs = 0
            if not scores.empty:
                scores = scores[scores["Score"] >= 55].copy()
                candidates_after_score = len(scores)
                if "Relative Strength vs SPY %" in scores.columns:
                    scores = scores[(scores["Relative Strength vs SPY %"].isna()) | (scores["Relative Strength vs SPY %"] >= -15)]
                candidates_after_rs = len(scores)
                scores = scores.sort_values(["Score", "Hybrid Weight", "Momentum Score"], ascending=[False, False, False]).head(45)

                sel, persisted_count = _select_walk_forward_rows_v15(
                    scores, max_stocks, current_weights=current_weights, active_mask=active_mask,
                    selection_mode=selection_mode, persist_score=persist_score, persist_rs=persist_rs,
                    smart_score=smart_score, smart_rs=smart_rs, smart_momentum=smart_momentum,
                    smart_max_persist_pct=smart_max_persist_pct, smart_max_rank=smart_max_rank
                )

                if not sel.empty:
                    sel["Sleeve"] = sel["Stock Type"].apply(lambda x: "Satellite" if x in ["Defense", "Opportunistic"] else "Core")
                    sat_mask = sel["Sleeve"] == "Satellite"
                    core_mask = ~sat_mask
                    sel["Weight"] = 0.0
                    if core_mask.sum() > 0:
                        sel.loc[core_mask, "Weight"] = sel.loc[core_mask, "Hybrid Weight"] / sel.loc[core_mask, "Hybrid Weight"].sum() * (100 - adj_sat)
                    if sat_mask.sum() > 0:
                        sel.loc[sat_mask, "Weight"] = sel.loc[sat_mask, "Hybrid Weight"] / sel.loc[sat_mask, "Hybrid Weight"].sum() * adj_sat
                    sel["Weight"] = sel["Weight"].clip(lower=3, upper=16)
                    sel["Weight"] = sel["Weight"] / sel["Weight"].sum()

                    new_tickers = set(sel["Ticker"].tolist())
                    added = sorted(list(new_tickers - prev_tickers))
                    removed = sorted(list(prev_tickers - new_tickers))
                    turnover = len(added) + len(removed)

                    current_weights = sel.set_index("Ticker")["Weight"]
                    new_entry_prices = {}
                    for t in current_weights.index:
                        if selection_mode != "No Persistence" and t in entry_prices and t in prev_tickers and active_mask.get(t, True):
                            new_entry_prices[t] = entry_prices[t]
                        elif t in stock_prices.columns and pd.notna(stock_prices.loc[date, t]):
                            new_entry_prices[t] = stock_prices.loc[date, t]
                    entry_prices = new_entry_prices
                    active_mask = {t: True for t in current_weights.index}

                    rebalance_rows.append({
                        "Period": period,
                        "Mode": selection_mode,
                        "Date": date,
                        "Tickers": ", ".join(current_weights.index.tolist()),
                        "Selected Count": len(current_weights),
                        "Persisted Count": persisted_count,
                        "Added Count": len(added),
                        "Removed Count": len(removed),
                        "Turnover Count": turnover,
                        "Added Tickers": ", ".join(added),
                        "Removed Tickers": ", ".join(removed),
                        "Candidates Raw": candidates_raw,
                        "Candidates After Score": candidates_after_score,
                        "Candidates After RS": candidates_after_rs,
                        "VIX": round(vix_value, 2) if vix_value is not None else None,
                        "VIX State": get_vix_state(vix_value)[0] if vix_value is not None else "N/A",
                        "Satellite Target %": round(adj_sat, 2)
                    })
                    prev_tickers = new_tickers

        if current_weights is not None:
            available = [t for t in current_weights.index if t in stock_prices.columns and not pd.isna(stock_prices.loc[date, t])]
            if available:
                if len(portfolio_values) == 0:
                    value = initial_amount
                else:
                    prev_date = portfolio_values[-1]["Date"]
                    daily_rets = []
                    for t in available:
                        if not active_mask.get(t, True):
                            continue
                        if t in entry_prices and entry_prices[t] and stock_prices.loc[date, t] / entry_prices[t] - 1 <= -stop_loss_threshold:
                            active_mask[t] = False
                            hit_pct = (stock_prices.loc[date, t] / entry_prices[t] - 1) * 100
                            stop_rows.append({
                                "Period": period,
                                "Mode": selection_mode,
                                "Date": date,
                                "Ticker": t,
                                "Entry Price": round(entry_prices[t], 2),
                                "Stop Price": round(stock_prices.loc[date, t], 2),
                                "Loss From Entry %": round(hit_pct, 2),
                                "Active Before": sum(active_mask.get(x, True) for x in current_weights.index) + 1
                            })
                            continue
                        if prev_date in stock_prices.index and pd.notna(stock_prices.loc[prev_date, t]) and stock_prices.loc[prev_date, t] != 0:
                            daily_rets.append(current_weights[t] * (stock_prices.loc[date, t] / stock_prices.loc[prev_date, t] - 1))
                    if daily_rets:
                        raw_ret = np.sum(daily_rets)
                        current_regime_day = compute_market_regime_from_prices(prices, date)
                        regime_name = current_regime_day.get("Regime", "Medium")
                        exposure = 1.0
                        if regime_name == "High":
                            exposure = 0.88
                        elif regime_name == "Panic":
                            exposure = 0.75
                        value *= (1 + raw_ret * exposure)
                portfolio_values.append({"Date": date, selection_mode: value})

    result = pd.DataFrame(portfolio_values).set_index("Date") if portfolio_values else pd.DataFrame()
    for bench in ["SPY", "QQQ"]:
        if bench in prices.columns and not result.empty:
            bench_series = prices[bench].dropna()
            bench_series = bench_series[bench_series.index >= result.index.min()]
            result[bench] = (bench_series / bench_series.iloc[0] * initial_amount).reindex(result.index).ffill()
    if "^VIX" in prices.columns and not result.empty:
        result["VIX"] = prices["^VIX"].reindex(result.index).ffill()

    rebalance_df = pd.DataFrame(rebalance_rows)
    stops_df = pd.DataFrame(stop_rows)
    metrics = performance_metrics(result)
    summary = {
        "Period": period,
        "Mode": selection_mode,
        "Rebalance Count": len(rebalance_df),
        "Stop Loss Hits": len(stops_df),
        "Total Turnover Count": int(rebalance_df["Turnover Count"].sum()) if not rebalance_df.empty else 0,
        "Total Buys": int(rebalance_df["Added Count"].sum()) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else 0,
        "Total Sells": int(rebalance_df["Removed Count"].sum()) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else 0,
        "Years Covered": round(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 2) if not rebalance_df.empty and "Date" in rebalance_df.columns else None,
        "Annual Buys": round((rebalance_df["Added Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else None,
        "Annual Sells": round((rebalance_df["Removed Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else None,
        "Annual Actions": round((rebalance_df["Turnover Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty else None,
        "Avg Target Exposure": round(rebalance_df["Target Exposure"].mean(), 3) if not rebalance_df.empty and "Target Exposure" in rebalance_df.columns else None,
        "Avg Market Cash %": round(rebalance_df["Market Cash %"].mean(), 2) if not rebalance_df.empty and "Market Cash %" in rebalance_df.columns else None,
        "Avg Target Positions": round(rebalance_df["Target Positions"].mean(), 2) if not rebalance_df.empty and "Target Positions" in rebalance_df.columns else None,
        "Protected Winners Avg": round(rebalance_df["Protected Winners"].mean(), 2) if not rebalance_df.empty and "Protected Winners" in rebalance_df.columns else 0,
        "Avg Turnover/Rebalance": round(rebalance_df["Turnover Count"].mean(), 2) if not rebalance_df.empty else None,
        "Avg Persisted/Rebalance": round(rebalance_df["Persisted Count"].mean(), 2) if not rebalance_df.empty else 0,
    }
    if metrics and selection_mode in metrics:
        summary.update(metrics[selection_mode])
    return result, rebalance_df, stops_df, metrics, summary



def compute_vix_intelligence_from_prices(prices, as_of_date=None):
    """
    v16 VIX Intelligence Layer:
    Looks not only at the VIX level, but also how fast VIX is rising.
    Returns a compact warning state and suggested risk adjustments.
    """
    base = {
        "VIX": None,
        "VIX State": "N/A",
        "VIX 5D Change %": None,
        "VIX 20D Change %": None,
        "VIX Spike State": "Normal",
        "VIX Warning": False,
        "Risk Bump": 0,
        "Exposure Multiplier": 1.0,
        "Score Bump": 0,
        "RS Floor Bump": 0,
        "Satellite Multiplier": 1.0,
        "Reason": "No VIX data",
    }
    if prices is None or prices.empty or "^VIX" not in prices.columns:
        return base
    data = prices.copy()
    if as_of_date is not None:
        data = data[data.index <= as_of_date]
    v = data["^VIX"].dropna()
    if len(v) < 22:
        return base

    vix = float(v.iloc[-1])
    vix_5 = float((v.iloc[-1] / v.iloc[-6] - 1) * 100)
    vix_20 = float((v.iloc[-1] / v.iloc[-21] - 1) * 100)
    level_state, sat_mult_level = get_vix_state(vix)

    spike_state = "Normal"
    exposure = 1.0
    score_bump = 0
    rs_floor_bump = 0
    sat_mult = sat_mult_level
    risk_bump = 0
    warning = False
    reason = "VIX normal"

    # Early warning: VIX still low, but rising fast.
    if vix_5 >= 35 or vix_20 >= 55:
        spike_state = "Shock"
        exposure = 0.82
        score_bump = 6
        rs_floor_bump = 4
        sat_mult *= 0.70
        risk_bump = 22
        warning = True
        reason = "VIX shock: very fast volatility expansion"
    elif vix_5 >= 22 or vix_20 >= 35:
        spike_state = "Spike"
        exposure = 0.88
        score_bump = 4
        rs_floor_bump = 3
        sat_mult *= 0.82
        risk_bump = 14
        warning = True
        reason = "VIX spike: fast volatility expansion"
    elif vix_5 >= 12 or vix_20 >= 20:
        spike_state = "Early Warning"
        exposure = 0.94
        score_bump = 2
        rs_floor_bump = 2
        sat_mult *= 0.92
        risk_bump = 7
        warning = True
        reason = "VIX early warning: volatility is rising"

    # If VIX is already high, keep an additional brake even if the rate of change is not extreme.
    if vix >= 25:
        exposure = min(exposure, 0.88)
        score_bump = max(score_bump, 3)
        sat_mult = min(sat_mult, 0.82)
        warning = True
        if spike_state == "Normal":
            spike_state = "High Level"
            reason = "VIX high level"
    if vix >= 32:
        exposure = min(exposure, 0.75)
        score_bump = max(score_bump, 6)
        sat_mult = min(sat_mult, 0.65)
        warning = True
        spike_state = "Panic Level" if spike_state == "Normal" else spike_state
        reason = "VIX panic/high level"

    return {
        "VIX": round(vix, 2),
        "VIX State": level_state,
        "VIX 5D Change %": round(vix_5, 2),
        "VIX 20D Change %": round(vix_20, 2),
        "VIX Spike State": spike_state,
        "VIX Warning": warning,
        "Risk Bump": risk_bump,
        "Exposure Multiplier": round(exposure, 3),
        "Score Bump": score_bump,
        "RS Floor Bump": rs_floor_bump,
        "Satellite Multiplier": round(sat_mult, 3),
        "Reason": reason,
    }


def walk_forward_vix_intelligence_v16(initial_amount=50000, period="3y", rebalance="M", min_stocks=8, max_stocks=10,
                                      max_sector_weight=35, satellite_weight=10, selection_mode="Smart Selection + VIX",
                                      persist_score=65, persist_rs=-10,
                                      smart_score=70, smart_rs=-5, smart_momentum=0,
                                      smart_max_persist_pct=50, smart_max_rank=25,
                                      stop_loss_threshold=0.14,
                                      vix_score_sensitivity=1.0,
                                      vix_exposure_sensitivity=1.0):
    """v16 Smart Selection + VIX Intelligence comparison engine."""
    prices = download_prices(UNIVERSE + ["SPY", "QQQ", "^VIX"], period=period)
    if prices.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    stock_prices = prices[[c for c in UNIVERSE if c in prices.columns]].dropna(how="all")
    dates = stock_prices.index
    if len(dates) < 300:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    rebalance_dates = pd.date_range(dates.min() + pd.Timedelta(days=365), dates.max(), freq=('ME' if rebalance == 'M' else rebalance))
    rebalance_dates = [dates[dates <= d][-1] for d in rebalance_dates if len(dates[dates <= d]) > 0]
    rebalance_dates = sorted(list(dict.fromkeys(rebalance_dates)))

    value = initial_amount
    portfolio_values = []
    rebalance_rows = []
    stop_rows = []
    vix_rows = []
    current_weights = None
    prev_tickers = set()
    entry_prices = {}
    active_mask = {}

    for idx, date in enumerate(dates):
        vix_intel_day = compute_vix_intelligence_from_prices(prices, date)
        if vix_intel_day.get("VIX Warning"):
            vix_rows.append({"Period": period, "Mode": selection_mode, "Date": date, **vix_intel_day})

        if date in rebalance_dates or current_weights is None:
            vix_value = vix_intel_day.get("VIX")
            adj_sat = max(0, min(20, satellite_weight * safe_number(vix_intel_day.get("Satellite Multiplier"), 1.0)))

            scores = compute_walk_forward_scores(prices, date)
            candidates_raw = len(scores)
            candidates_after_score = 0
            candidates_after_rs = 0
            effective_score_floor = int(round(55 + safe_number(vix_intel_day.get("Score Bump"), 0) * vix_score_sensitivity))
            effective_rs_floor = -15 + int(round(safe_number(vix_intel_day.get("RS Floor Bump"), 0) * vix_score_sensitivity))

            if not scores.empty:
                scores = _v6487_score_floor_with_benchmark_etf(scores, effective_score_floor, current_exposure_profile)
                candidates_after_score = len(scores)
                if "Relative Strength vs SPY %" in scores.columns:
                    scores = scores[(scores["Relative Strength vs SPY %"].isna()) | (scores["Relative Strength vs SPY %"] >= effective_rs_floor)]
                candidates_after_rs = len(scores)

                # VIX intelligence gently prefers lower volatility candidates during warnings.
                if vix_intel_day.get("VIX Warning") and not scores.empty:
                    scores["Hybrid Weight"] = scores["Hybrid Weight"] - (scores["Volatility %"].fillna(30) - 25).clip(lower=0) * 0.10 * vix_score_sensitivity

                scores = scores.sort_values(["Score", "Hybrid Weight", "Momentum Score"], ascending=[False, False, False]).head(45)

                sel, persisted_count = _select_walk_forward_rows_v15(
                    scores, max_stocks, current_weights=current_weights, active_mask=active_mask,
                    selection_mode="Smart Selection", persist_score=persist_score, persist_rs=persist_rs,
                    smart_score=smart_score + int(round(safe_number(vix_intel_day.get("Score Bump"), 0) * 0.5 * vix_score_sensitivity)),
                    smart_rs=smart_rs + int(round(safe_number(vix_intel_day.get("RS Floor Bump"), 0) * 0.5 * vix_score_sensitivity)),
                    smart_momentum=smart_momentum,
                    smart_max_persist_pct=smart_max_persist_pct, smart_max_rank=smart_max_rank
                )

                if not sel.empty:
                    sel["Sleeve"] = sel["Stock Type"].apply(lambda x: "Satellite" if x in ["Defense", "Opportunistic"] else "Core")
                    sat_mask = sel["Sleeve"] == "Satellite"
                    core_mask = ~sat_mask
                    sel["Weight"] = 0.0
                    if core_mask.sum() > 0:
                        sel.loc[core_mask, "Weight"] = sel.loc[core_mask, "Hybrid Weight"] / sel.loc[core_mask, "Hybrid Weight"].sum() * (100 - adj_sat)
                    if sat_mask.sum() > 0:
                        sel.loc[sat_mask, "Weight"] = sel.loc[sat_mask, "Hybrid Weight"] / sel.loc[sat_mask, "Hybrid Weight"].sum() * adj_sat
                    sel["Weight"] = sel["Weight"].clip(lower=3, upper=16)
                    sel["Weight"] = sel["Weight"] / sel["Weight"].sum()

                    new_tickers = set(sel["Ticker"].tolist())
                    added = sorted(list(new_tickers - prev_tickers))
                    removed = sorted(list(prev_tickers - new_tickers))
                    turnover = len(added) + len(removed)

                    current_weights = sel.set_index("Ticker")["Weight"]
                    new_entry_prices = {}
                    for t in current_weights.index:
                        if t in entry_prices and t in prev_tickers and active_mask.get(t, True):
                            new_entry_prices[t] = entry_prices[t]
                        elif t in stock_prices.columns and pd.notna(stock_prices.loc[date, t]):
                            new_entry_prices[t] = stock_prices.loc[date, t]
                    entry_prices = new_entry_prices
                    active_mask = {t: True for t in current_weights.index}

                    rebalance_rows.append({
                        "Period": period,
                        "Mode": selection_mode,
                        "Date": date,
                        "Tickers": ", ".join(current_weights.index.tolist()),
                        "Selected Count": len(current_weights),
                        "Persisted Count": persisted_count,
                        "Added Count": len(added),
                        "Removed Count": len(removed),
                        "Turnover Count": turnover,
                        "Added Tickers": ", ".join(added),
                        "Removed Tickers": ", ".join(removed),
                        "Candidates Raw": candidates_raw,
                        "Candidates After Score": candidates_after_score,
                        "Candidates After RS": candidates_after_rs,
                        "Effective Score Floor": effective_score_floor,
                        "Effective RS Floor": effective_rs_floor,
                        "VIX": vix_value,
                        "VIX State": vix_intel_day.get("VIX State"),
                        "VIX 5D Change %": vix_intel_day.get("VIX 5D Change %"),
                        "VIX 20D Change %": vix_intel_day.get("VIX 20D Change %"),
                        "VIX Spike State": vix_intel_day.get("VIX Spike State"),
                        "VIX Warning": vix_intel_day.get("VIX Warning"),
                        "VIX Reason": vix_intel_day.get("Reason"),
                        "Satellite Target %": round(adj_sat, 2)
                    })
                    prev_tickers = new_tickers

        if current_weights is not None:
            available = [t for t in current_weights.index if t in stock_prices.columns and not pd.isna(stock_prices.loc[date, t])]
            if available:
                if len(portfolio_values) == 0:
                    value = initial_amount
                else:
                    prev_date = portfolio_values[-1]["Date"]
                    daily_rets = []
                    for t in available:
                        if not active_mask.get(t, True):
                            continue
                        if t in entry_prices and entry_prices[t] and stock_prices.loc[date, t] / entry_prices[t] - 1 <= -stop_loss_threshold:
                            active_mask[t] = False
                            hit_pct = (stock_prices.loc[date, t] / entry_prices[t] - 1) * 100
                            stop_rows.append({
                                "Period": period,
                                "Mode": selection_mode,
                                "Date": date,
                                "Ticker": t,
                                "Entry Price": round(entry_prices[t], 2),
                                "Stop Price": round(stock_prices.loc[date, t], 2),
                                "Loss From Entry %": round(hit_pct, 2),
                                "Active Before": sum(active_mask.get(x, True) for x in current_weights.index) + 1
                            })
                            continue
                        if prev_date in stock_prices.index and pd.notna(stock_prices.loc[prev_date, t]) and stock_prices.loc[prev_date, t] != 0:
                            daily_rets.append(current_weights[t] * (stock_prices.loc[date, t] / stock_prices.loc[prev_date, t] - 1))
                    if daily_rets:
                        raw_ret = np.sum(daily_rets)
                        current_regime_day = compute_market_regime_from_prices(prices, date)
                        regime_name = current_regime_day.get("Regime", "Medium")
                        exposure = 1.0
                        if regime_name == "High":
                            exposure = 0.90
                        elif regime_name == "Panic":
                            exposure = 0.78
                        vix_exp = safe_number(vix_intel_day.get("Exposure Multiplier"), 1.0)
                        # Blend to control aggressiveness: 1.0 = full v16 brake; 0.0 = ignore VIX momentum.
                        exposure *= (1 - vix_exposure_sensitivity) + vix_exposure_sensitivity * vix_exp
                        value *= (1 + raw_ret * exposure)
                portfolio_values.append({"Date": date, selection_mode: value})

    result = pd.DataFrame(portfolio_values).set_index("Date") if portfolio_values else pd.DataFrame()
    for bench in ["SPY", "QQQ"]:
        if bench in prices.columns and not result.empty:
            bench_series = prices[bench].dropna()
            bench_series = bench_series[bench_series.index >= result.index.min()]
            result[bench] = (bench_series / bench_series.iloc[0] * initial_amount).reindex(result.index).ffill()
    if "^VIX" in prices.columns and not result.empty:
        result["VIX"] = prices["^VIX"].reindex(result.index).ffill()

    rebalance_df = pd.DataFrame(rebalance_rows)
    stops_df = pd.DataFrame(stop_rows)
    vix_df = pd.DataFrame(vix_rows).drop_duplicates(subset=["Date"]) if vix_rows else pd.DataFrame()
    metrics = performance_metrics(result)
    summary = {
        "Period": period,
        "Mode": selection_mode,
        "Rebalance Count": len(rebalance_df),
        "Stop Loss Hits": len(stops_df),
        "VIX Warning Days": len(vix_df),
        "Total Turnover Count": int(rebalance_df["Turnover Count"].sum()) if not rebalance_df.empty else 0,
        "Total Buys": int(rebalance_df["Added Count"].sum()) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else 0,
        "Total Sells": int(rebalance_df["Removed Count"].sum()) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else 0,
        "Years Covered": round(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 2) if not rebalance_df.empty and "Date" in rebalance_df.columns else None,
        "Annual Buys": round((rebalance_df["Added Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else None,
        "Annual Sells": round((rebalance_df["Removed Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else None,
        "Annual Actions": round((rebalance_df["Turnover Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty else None,
        "Avg Target Exposure": round(rebalance_df["Target Exposure"].mean(), 3) if not rebalance_df.empty and "Target Exposure" in rebalance_df.columns else None,
        "Avg Market Cash %": round(rebalance_df["Market Cash %"].mean(), 2) if not rebalance_df.empty and "Market Cash %" in rebalance_df.columns else None,
        "Avg Target Positions": round(rebalance_df["Target Positions"].mean(), 2) if not rebalance_df.empty and "Target Positions" in rebalance_df.columns else None,
        "Protected Winners Avg": round(rebalance_df["Protected Winners"].mean(), 2) if not rebalance_df.empty and "Protected Winners" in rebalance_df.columns else 0,
        "Avg Turnover/Rebalance": round(rebalance_df["Turnover Count"].mean(), 2) if not rebalance_df.empty else None,
        "Avg Persisted/Rebalance": round(rebalance_df["Persisted Count"].mean(), 2) if not rebalance_df.empty else 0,
    }
    if metrics and selection_mode in metrics:
        summary.update(metrics[selection_mode])
    return result, rebalance_df, stops_df, vix_df, metrics, summary



def compute_vix_adaptive_from_prices(prices, as_of_date=None):
    """
    v17 VIX Adaptive Engine:
    Adds Recovery Detection to the v16 VIX spike logic.
    It can brake when volatility expands, and return exposure when volatility contracts.
    """
    base = compute_vix_intelligence_from_prices(prices, as_of_date)
    if prices is None or prices.empty or "^VIX" not in prices.columns:
        base.update({"VIX Mode": "No Data", "Recovery Signal": False, "Threshold Adjustment": 0})
        return base
    data = prices.copy()
    if as_of_date is not None:
        data = data[data.index <= as_of_date]
    v = data["^VIX"].dropna()
    if len(v) < 22:
        base.update({"VIX Mode": "Insufficient Data", "Recovery Signal": False, "Threshold Adjustment": 0})
        return base

    vix = float(v.iloc[-1])
    vix_5 = float((v.iloc[-1] / v.iloc[-6] - 1) * 100)
    vix_20 = float((v.iloc[-1] / v.iloc[-21] - 1) * 100)

    recovery = False
    mode = base.get("VIX Spike State", "Normal")
    reason = base.get("Reason", "VIX normal")
    exposure = safe_number(base.get("Exposure Multiplier"), 1.0)
    score_bump = safe_number(base.get("Score Bump"), 0)
    rs_bump = safe_number(base.get("RS Floor Bump"), 0)
    sat_mult = safe_number(base.get("Satellite Multiplier"), 1.0)
    threshold_adj = 0

    # Recovery: VIX is falling fast. The market fear is cooling, so v17 returns to risk faster than v16.
    if vix_5 <= -18 or vix_20 <= -28:
        recovery = True
        mode = "Strong Recovery"
        exposure = max(exposure, 1.03)
        score_bump = min(score_bump, 0)
        rs_bump = min(rs_bump, 0)
        sat_mult = max(sat_mult, 1.04)
        threshold_adj = -2
        reason = "VIX recovery: volatility is contracting fast"
    elif vix_5 <= -10 or vix_20 <= -18:
        recovery = True
        mode = "Recovery"
        exposure = max(exposure, 1.0)
        score_bump = min(score_bump, 0)
        rs_bump = min(rs_bump, 0)
        sat_mult = max(sat_mult, 1.0)
        threshold_adj = -1
        reason = "VIX recovery: volatility is cooling"

    # If VIX is still very high, recovery should not fully override protection.
    if vix >= 28 and recovery:
        mode = "Cautious Recovery"
        exposure = min(exposure, 0.92)
        score_bump = max(score_bump, 2)
        rs_bump = max(rs_bump, 1)
        sat_mult = min(sat_mult, 0.90)
        threshold_adj = 0
        reason = "VIX recovery, but level is still high"

    base.update({
        "VIX": round(vix, 2),
        "VIX 5D Change %": round(vix_5, 2),
        "VIX 20D Change %": round(vix_20, 2),
        "VIX Mode": mode,
        "Recovery Signal": recovery,
        "Exposure Multiplier": round(exposure, 3),
        "Score Bump": score_bump,
        "RS Floor Bump": rs_bump,
        "Satellite Multiplier": round(sat_mult, 3),
        "Threshold Adjustment": threshold_adj,
        "Reason": reason,
    })
    return base


def walk_forward_vix_adaptive_v17(initial_amount=50000, period="3y", rebalance="M", min_stocks=8, max_stocks=10,
                                  max_sector_weight=35, satellite_weight=10, selection_mode="v17 VIX Adaptive",
                                  persist_score=65, persist_rs=-10,
                                  smart_score=70, smart_rs=-5, smart_momentum=0,
                                  smart_max_persist_pct=50, smart_max_rank=25,
                                  stop_loss_threshold=0.14,
                                  vix_score_sensitivity=1.0,
                                  vix_exposure_sensitivity=1.0,
                                  recovery_sensitivity=1.0):
    """v17 Smart Selection + VIX Adaptive Engine with recovery logic."""
    prices = download_prices(UNIVERSE + ["SPY", "QQQ", "^VIX"], period=period)
    if prices.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    stock_prices = prices[[c for c in UNIVERSE if c in prices.columns]].dropna(how="all")
    dates = stock_prices.index
    if len(dates) < 300:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    rebalance_dates = pd.date_range(dates.min() + pd.Timedelta(days=365), dates.max(), freq=('ME' if rebalance == 'M' else rebalance))
    rebalance_dates = [dates[dates <= d][-1] for d in rebalance_dates if len(dates[dates <= d]) > 0]
    rebalance_dates = sorted(list(dict.fromkeys(rebalance_dates)))

    value = initial_amount
    portfolio_values = []
    rebalance_rows = []
    stop_rows = []
    vix_rows = []
    current_weights = None
    prev_tickers = set()
    entry_prices = {}
    active_mask = {}

    for idx, date in enumerate(dates):
        vix_adapt_day = compute_vix_adaptive_from_prices(prices, date)
        if vix_adapt_day.get("VIX Warning") or vix_adapt_day.get("Recovery Signal"):
            vix_rows.append({"Period": period, "Mode": selection_mode, "Date": date, **vix_adapt_day})

        if date in rebalance_dates or current_weights is None:
            adj_sat = max(0, min(20, satellite_weight * safe_number(vix_adapt_day.get("Satellite Multiplier"), 1.0)))
            exposure_profile = compute_exposure_engine(prices, date)
            globals()["CURRENT_ROTATION_PROFILE"] = exposure_profile
            if any(tag in str(selection_mode).lower() for tag in ["v27.2", "v27.3", "v27.4", "v27.5", "v28", "v31", "v32", "v33", "v34"]):
                dynamic_max_stocks = int(min(max_stocks, max(2, exposure_profile.get("Target Positions", max_stocks))))
                dynamic_min_stocks = int(min(min_stocks, dynamic_max_stocks))
                current_exposure_target = float(exposure_profile.get("Target Exposure", 1.0))
                current_exposure_profile = exposure_profile.copy()
            else:
                dynamic_max_stocks = max_stocks
                dynamic_min_stocks = min_stocks
                current_exposure_target = 1.0
                current_exposure_profile = {}
            scores = compute_walk_forward_scores(prices, date)
            candidates_raw = len(scores)
            candidates_after_score = 0
            candidates_after_rs = 0

            threshold_adjustment = safe_number(vix_adapt_day.get("Threshold Adjustment"), 0) * recovery_sensitivity
            effective_score_floor = int(round(55 + safe_number(vix_adapt_day.get("Score Bump"), 0) * vix_score_sensitivity + threshold_adjustment))
            effective_rs_floor = -15 + int(round(safe_number(vix_adapt_day.get("RS Floor Bump"), 0) * vix_score_sensitivity + threshold_adjustment))

            if not scores.empty:
                scores = scores[scores["Score"] >= effective_score_floor].copy()
                candidates_after_score = len(scores)
                if "Relative Strength vs SPY %" in scores.columns:
                    scores = scores[(scores["Relative Strength vs SPY %"].isna()) | (scores["Relative Strength vs SPY %"] >= effective_rs_floor)]
                candidates_after_rs = len(scores)

                if vix_adapt_day.get("VIX Warning") and not scores.empty:
                    scores["Hybrid Weight"] = scores["Hybrid Weight"] - (scores["Volatility %"].fillna(30) - 25).clip(lower=0) * 0.10 * vix_score_sensitivity
                if vix_adapt_day.get("Recovery Signal") and not scores.empty:
                    # Recovery mode: reward momentum and RS so the model comes back to risk faster.
                    scores["Hybrid Weight"] = scores["Hybrid Weight"] + scores["Momentum Score"].fillna(0).clip(lower=0, upper=30) * 0.08 * recovery_sensitivity
                    scores["Hybrid Weight"] = scores["Hybrid Weight"] + scores["Relative Strength vs SPY %"].fillna(0).clip(lower=0, upper=25) * 0.05 * recovery_sensitivity

                scores = scores.sort_values(["Score", "Hybrid Weight", "Momentum Score"], ascending=[False, False, False]).head(45)

                smart_score_eff = smart_score + int(round(safe_number(vix_adapt_day.get("Score Bump"), 0) * 0.5 * vix_score_sensitivity + threshold_adjustment))
                smart_rs_eff = smart_rs + int(round(safe_number(vix_adapt_day.get("RS Floor Bump"), 0) * 0.5 * vix_score_sensitivity + threshold_adjustment))
                smart_pct_eff = smart_max_persist_pct
                if vix_adapt_day.get("Recovery Signal"):
                    smart_pct_eff = max(10, int(round(smart_max_persist_pct - 10 * recovery_sensitivity)))
                elif vix_adapt_day.get("VIX Warning"):
                    smart_pct_eff = min(90, int(round(smart_max_persist_pct + 10 * vix_score_sensitivity)))

                sel, persisted_count = _select_walk_forward_rows_v15(
                    scores, max_stocks, current_weights=current_weights, active_mask=active_mask,
                    selection_mode="Smart Selection", persist_score=persist_score, persist_rs=persist_rs,
                    smart_score=smart_score_eff,
                    smart_rs=smart_rs_eff,
                    smart_momentum=smart_momentum,
                    smart_max_persist_pct=smart_pct_eff, smart_max_rank=smart_max_rank
                )

                if not sel.empty:
                    sel["Sleeve"] = sel["Stock Type"].apply(lambda x: "Satellite" if x in ["Defense", "Opportunistic"] else "Core")
                    sat_mask = sel["Sleeve"] == "Satellite"
                    core_mask = ~sat_mask
                    sel["Weight"] = 0.0
                    if core_mask.sum() > 0:
                        sel.loc[core_mask, "Weight"] = sel.loc[core_mask, "Hybrid Weight"] / sel.loc[core_mask, "Hybrid Weight"].sum() * (100 - adj_sat)
                    if sat_mask.sum() > 0:
                        sel.loc[sat_mask, "Weight"] = sel.loc[sat_mask, "Hybrid Weight"] / sel.loc[sat_mask, "Hybrid Weight"].sum() * adj_sat
                    sel["Weight"] = sel["Weight"].clip(lower=3, upper=16)
                    sel["Weight"] = sel["Weight"] / sel["Weight"].sum()

                    new_tickers = set(sel["Ticker"].tolist())
                    added = sorted(list(new_tickers - prev_tickers))
                    removed = sorted(list(prev_tickers - new_tickers))
                    turnover = len(added) + len(removed)

                    current_weights = sel.set_index("Ticker")["Weight"]
                    new_entry_prices = {}
                    for t in current_weights.index:
                        if t in entry_prices and t in prev_tickers and active_mask.get(t, True):
                            new_entry_prices[t] = entry_prices[t]
                        elif t in stock_prices.columns and pd.notna(stock_prices.loc[date, t]):
                            new_entry_prices[t] = stock_prices.loc[date, t]
                    entry_prices = new_entry_prices
                    active_mask = {t: True for t in current_weights.index}

                    rebalance_rows.append({
                        "Period": period,
                        "Mode": selection_mode,
                        "Date": date,
                        "Tickers": ", ".join(current_weights.index.tolist()),
                        "Selected Count": len(current_weights),
                        "Persisted Count": persisted_count,
                        "Added Count": len(added),
                        "Removed Count": len(removed),
                        "Turnover Count": turnover,
                        "Added Tickers": ", ".join(added),
                        "Removed Tickers": ", ".join(removed),
                        "Candidates Raw": candidates_raw,
                        "Candidates After Score": candidates_after_score,
                        "Candidates After RS": candidates_after_rs,
                        "Effective Score Floor": effective_score_floor,
                        "Effective RS Floor": effective_rs_floor,
                        "VIX": vix_adapt_day.get("VIX"),
                        "VIX Mode": vix_adapt_day.get("VIX Mode"),
                        "VIX State": vix_adapt_day.get("VIX State"),
                        "VIX 5D Change %": vix_adapt_day.get("VIX 5D Change %"),
                        "VIX 20D Change %": vix_adapt_day.get("VIX 20D Change %"),
                        "VIX Warning": vix_adapt_day.get("VIX Warning"),
                        "Recovery Signal": vix_adapt_day.get("Recovery Signal"),
                        "Exposure Multiplier": vix_adapt_day.get("Exposure Multiplier"),
                        "Satellite Target %": round(adj_sat, 2),
                    })
                    prev_tickers = new_tickers

        if current_weights is not None:
            available = [t for t in current_weights.index if t in stock_prices.columns and not pd.isna(stock_prices.loc[date, t])]
            if available:
                if len(portfolio_values) == 0:
                    value = initial_amount
                else:
                    prev_date = portfolio_values[-1]["Date"]
                    daily_rets = []
                    for t in available:
                        if not active_mask.get(t, True):
                            continue
                        if t in entry_prices and entry_prices[t] and stock_prices.loc[date, t] / entry_prices[t] - 1 <= -stop_loss_threshold:
                            active_mask[t] = False
                            hit_pct = (stock_prices.loc[date, t] / entry_prices[t] - 1) * 100
                            stop_rows.append({
                                "Period": period,
                                "Mode": selection_mode,
                                "Date": date,
                                "Ticker": t,
                                "Entry Price": round(entry_prices[t], 2),
                                "Stop Price": round(stock_prices.loc[date, t], 2),
                                "Loss From Entry %": round(hit_pct, 2),
                                "Active Before": sum(active_mask.get(x, True) for x in current_weights.index) + 1
                            })
                            continue
                        if prev_date in stock_prices.index and pd.notna(stock_prices.loc[prev_date, t]) and stock_prices.loc[prev_date, t] != 0:
                            daily_rets.append(current_weights[t] * (stock_prices.loc[date, t] / stock_prices.loc[prev_date, t] - 1))
                    if daily_rets:
                        raw_ret = np.sum(daily_rets)
                        current_regime_day = compute_market_regime_from_prices(prices, date)
                        regime_name = current_regime_day.get("Regime", "Medium")
                        exposure = 1.0
                        if regime_name == "High":
                            exposure = 0.90
                        elif regime_name == "Panic":
                            exposure = 0.78
                        vix_exp = safe_number(vix_adapt_day.get("Exposure Multiplier"), 1.0)
                        exposure *= (1 - vix_exposure_sensitivity) + vix_exposure_sensitivity * vix_exp
                        # Recovery sensitivity lets the model step back on the gas when volatility cools.
                        if vix_adapt_day.get("Recovery Signal"):
                            exposure = max(exposure, 1.0 + 0.03 * recovery_sensitivity)
                        value *= (1 + raw_ret * exposure)
                portfolio_values.append({"Date": date, selection_mode: value})

    result = pd.DataFrame(portfolio_values).set_index("Date") if portfolio_values else pd.DataFrame()
    for bench in ["SPY", "QQQ"]:
        if bench in prices.columns and not result.empty:
            bench_series = prices[bench].dropna()
            bench_series = bench_series[bench_series.index >= result.index.min()]
            result[bench] = (bench_series / bench_series.iloc[0] * initial_amount).reindex(result.index).ffill()
    if "^VIX" in prices.columns and not result.empty:
        result["VIX"] = prices["^VIX"].reindex(result.index).ffill()

    rebalance_df = pd.DataFrame(rebalance_rows)
    stops_df = pd.DataFrame(stop_rows)
    vix_df = pd.DataFrame(vix_rows).drop_duplicates(subset=["Date"]) if vix_rows else pd.DataFrame()
    metrics = performance_metrics(result)
    summary = {
        "Period": period,
        "Mode": selection_mode,
        "Rebalance Count": len(rebalance_df),
        "Stop Loss Hits": len(stops_df),
        "VIX Warning/Recovery Days": len(vix_df),
        "Recovery Days": int(vix_df["Recovery Signal"].sum()) if not vix_df.empty and "Recovery Signal" in vix_df.columns else 0,
        "Total Turnover Count": int(rebalance_df["Turnover Count"].sum()) if not rebalance_df.empty else 0,
        "Total Buys": int(rebalance_df["Added Count"].sum()) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else 0,
        "Total Sells": int(rebalance_df["Removed Count"].sum()) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else 0,
        "Years Covered": round(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 2) if not rebalance_df.empty and "Date" in rebalance_df.columns else None,
        "Annual Buys": round((rebalance_df["Added Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else None,
        "Annual Sells": round((rebalance_df["Removed Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else None,
        "Annual Actions": round((rebalance_df["Turnover Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty else None,
        "Avg Target Exposure": round(rebalance_df["Target Exposure"].mean(), 3) if not rebalance_df.empty and "Target Exposure" in rebalance_df.columns else None,
        "Avg Market Cash %": round(rebalance_df["Market Cash %"].mean(), 2) if not rebalance_df.empty and "Market Cash %" in rebalance_df.columns else None,
        "Avg Target Positions": round(rebalance_df["Target Positions"].mean(), 2) if not rebalance_df.empty and "Target Positions" in rebalance_df.columns else None,
        "Protected Winners Avg": round(rebalance_df["Protected Winners"].mean(), 2) if not rebalance_df.empty and "Protected Winners" in rebalance_df.columns else 0,
        "Avg Turnover/Rebalance": round(rebalance_df["Turnover Count"].mean(), 2) if not rebalance_df.empty else None,
        "Avg Persisted/Rebalance": round(rebalance_df["Persisted Count"].mean(), 2) if not rebalance_df.empty else 0,
    }
    if metrics and selection_mode in metrics:
        summary.update(metrics[selection_mode])
    return result, rebalance_df, stops_df, vix_df, metrics, summary


# =========================
# v21 Hybrid Low Turnover Layer
# =========================

def _v19_sigmoid(x):
    return 1 / (1 + np.exp(-max(min(x, 20), -20)))


def _v19_feature_row(row, date=None, period=None, mode=None):
    ticker = row.get("Ticker")
    stype = row.get("Stock Type", "Balanced")
    return {
        "Period": period,
        "Mode": mode,
        "Date": date,
        "Ticker": ticker,
        "Stock Type": stype,
        "Is Defense": 1 if ticker in DEFENSE_AEROSPACE or stype == "Defense" else 0,
        "Is Opportunistic": 1 if ticker in OPPORTUNISTIC_GROWTH or stype == "Opportunistic" else 0,
        "Score": safe_number(row.get("Score"), 0),
        "1Y Return %": safe_number(row.get("1Y Return %"), 0),
        "3M Return %": safe_number(row.get("3M Return %"), 0),
        "6M Return %": safe_number(row.get("6M Return %"), 0),
        "Relative Strength vs SPY %": safe_number(row.get("Relative Strength vs SPY %"), 0),
        "Momentum Score": safe_number(row.get("Momentum Score"), 0),
        "Volatility %": safe_number(row.get("Volatility %"), 30),
        "Max Drawdown %": safe_number(row.get("Max Drawdown %"), -20),
        "Hybrid Weight": safe_number(row.get("Hybrid Weight"), 10),
        "VIX": safe_number(row.get("VIX"), 18),
        "VIX 5D Change %": safe_number(row.get("VIX 5D Change %"), 0),
        "VIX 20D Change %": safe_number(row.get("VIX 20D Change %"), 0),
        "VIX Warning": 1 if row.get("VIX Warning") else 0,
        "Recovery Signal": 1 if row.get("Recovery Signal") else 0,
    }


def _v19_training_matrix(train_df, cand_df):
    features = [
        "Score", "1Y Return %", "3M Return %", "6M Return %", "Relative Strength vs SPY %",
        "Momentum Score", "Volatility %", "Max Drawdown %", "Hybrid Weight", "Is Defense", "Is Opportunistic", "VIX", "VIX 5D Change %", "VIX 20D Change %", "VIX Warning", "Recovery Signal"
    ]
    X_train = train_df[features].fillna(0).astype(float)
    X_cand = cand_df[features].fillna(0).astype(float)
    y = train_df["Label"].astype(int)
    return X_train, y, X_cand


def _v19_apply_ml_layer(scores, train_rows, ml_threshold=0.50, min_train_samples=35, use_sklearn=True, current_date=None, train_window_days=540, vix_context=None):
    """
    Adds ML_Prob and ML_Adjusted_Weight to candidates.
    The model is walk-forward safe: it can only use completed historical trades supplied in train_rows.
    If scikit-learn is unavailable or there are too few examples, it falls back to a transparent mini-model.
    """
    scores = scores.copy()
    if scores.empty:
        return scores, "No candidates", pd.DataFrame()

    candidate_features = pd.DataFrame([_v19_feature_row(r) for _, r in scores.iterrows()])
    train_df_all = pd.DataFrame(train_rows)
    train_df = train_df_all.copy()
    if not train_df.empty and current_date is not None and "Date" in train_df.columns:
        try:
            cur = pd.to_datetime(current_date)
            train_df["Date"] = pd.to_datetime(train_df["Date"], errors="coerce")
            train_df = train_df[(train_df["Date"].notna()) & (train_df["Date"] < cur) & (train_df["Date"] >= cur - pd.Timedelta(days=int(train_window_days)))]
        except Exception:
            pass
    if vix_context is None:
        vix_context = {}
    candidate_features["VIX"] = safe_number(vix_context.get("VIX"), 18)
    candidate_features["VIX 5D Change %"] = safe_number(vix_context.get("VIX 5D Change %"), 0)
    candidate_features["VIX 20D Change %"] = safe_number(vix_context.get("VIX 20D Change %"), 0)
    candidate_features["VIX Warning"] = 1 if vix_context.get("VIX Warning") else 0
    candidate_features["Recovery Signal"] = 1 if vix_context.get("Recovery Signal") else 0

    # Default transparent probability model.
    prob = []
    model_status = "Heuristic fallback — not enough completed trades yet"
    if not train_df.empty and len(train_df) >= 8:
        ticker_stats = train_df.groupby("Ticker").agg(
            ticker_avg_return=("Forward Return %", "mean"),
            ticker_count=("Forward Return %", "count"),
            ticker_win_rate=("Label", "mean"),
        ).reset_index()
        candidate_features = candidate_features.merge(ticker_stats, on="Ticker", how="left")
    else:
        candidate_features["ticker_avg_return"] = np.nan
        candidate_features["ticker_count"] = np.nan
        candidate_features["ticker_win_rate"] = np.nan

    debug_components = []
    for _, r in candidate_features.iterrows():
        # small, transparent probability estimate: quality + momentum + risk + learned ticker history.
        quality_c = (safe_number(r.get("Score"), 60) - 62) * 0.035
        momentum_c = safe_number(r.get("Momentum Score"), 0) * 0.030 + safe_number(r.get("Relative Strength vs SPY %"), 0) * 0.020
        risk_c = -max(safe_number(r.get("Volatility %"), 30) - 34, 0) * 0.035 + (safe_number(r.get("Max Drawdown %"), -20) + 25) * 0.015
        bucket_c = 0.0
        if safe_number(r.get("Is Defense"), 0) == 1:
            bucket_c += 0.12
        if safe_number(r.get("Is Opportunistic"), 0) == 1:
            bucket_c -= 0.04
        cnt = safe_number(r.get("ticker_count"), 0)
        avg_ret = safe_number(r.get("ticker_avg_return"), 0)
        win_rate = safe_number(r.get("ticker_win_rate"), 0.5)
        history_c = 0.0
        if cnt >= 2:
            history_c += max(min(avg_ret / 18, 0.35), -0.35)
            history_c += (win_rate - 0.5) * 0.45
        vix_c = 0.0
        if safe_number(r.get("VIX Warning"), 0) == 1:
            vix_c -= 0.10
        if safe_number(r.get("Recovery Signal"), 0) == 1:
            vix_c += 0.06
        x = quality_c + momentum_c + risk_c + bucket_c + history_c + vix_c
        hprob = float(np.clip(_v19_sigmoid(x), 0.05, 0.95))
        prob.append(hprob)
        debug_components.append({
            "Heuristic Logit": round(x, 3),
            "Quality Component": round(quality_c, 3),
            "Momentum Component": round(momentum_c, 3),
            "Risk Component": round(risk_c, 3),
            "Bucket Component": round(bucket_c, 3),
            "History Component": round(history_c, 3),
            "VIX Component": round(vix_c, 3),
            "Heuristic Prob": round(hprob, 3),
        })
    debug_df = pd.DataFrame(debug_components)
    for c in debug_df.columns:
        candidate_features[c] = debug_df[c].values

    # Optional real ML: RandomForest once there are enough completed examples and both classes exist.
    if use_sklearn and SKLEARN_AVAILABLE and len(train_df) >= min_train_samples and train_df["Label"].nunique() == 2:
        try:
            X_train, y, X_cand = _v19_training_matrix(train_df, candidate_features)
            model = RandomForestClassifier(n_estimators=120, max_depth=4, min_samples_leaf=4, random_state=42)
            model.fit(X_train, y)
            ml_prob = model.predict_proba(X_cand)[:, 1]
            candidate_features["RF Prob"] = np.round(ml_prob, 3)
            # Blend ML with the transparent probability to reduce overfitting.
            prob = list(np.clip(0.60 * ml_prob + 0.40 * np.array(prob), 0.05, 0.95))
            model_status = f"RandomForest active — trained on {len(train_df)} completed trades"
        except Exception as e:
            model_status = f"Heuristic fallback — sklearn error: {e}"
    elif use_sklearn and not SKLEARN_AVAILABLE:
        model_status = "Heuristic fallback — install scikit-learn to activate RandomForest"
    elif len(train_df) >= min_train_samples:
        model_status = f"Heuristic active — trained history available: {len(train_df)} completed trades"

    scores["ML Prob"] = np.round(prob, 3)
    if "RF Prob" not in candidate_features.columns:
        candidate_features["RF Prob"] = np.nan
    for c in ["Heuristic Logit", "Quality Component", "Momentum Component", "Risk Component", "Bucket Component", "History Component", "VIX Component", "Heuristic Prob", "RF Prob", "VIX", "VIX 5D Change %", "VIX 20D Change %", "VIX Warning", "Recovery Signal", "Protected Winner", "Position Return %", "Protection Reason"]:
        if c in candidate_features.columns:
            scores[c] = candidate_features[c].values

    # Memory penalty: repeated historical losers get pushed down even if the classic rank likes them.
    if not train_df.empty:
        loser_stats = train_df.groupby("Ticker").agg(
            Hist_Trades=("Label", "count"),
            Hist_Win_Rate=("Label", "mean"),
            Hist_Avg_Return=("Forward Return %", "mean"),
        ).reset_index()
        scores = scores.merge(loser_stats, on="Ticker", how="left")
    else:
        scores["Hist_Trades"] = 0
        scores["Hist_Win_Rate"] = np.nan
        scores["Hist_Avg_Return"] = np.nan

    # v21 Hybrid Low Turnover:
    # 1) Soft ML: never kills a candidate by itself; it only changes the ranking.
    # 2) Momentum override: strong momentum can rescue a volatile winner.
    # 3) Sector-aware scoring: Defense is judged more by stability/RS, Growth by momentum/RS.
    # 4) Anti-SNOW logic: repeated historical losers receive a capped penalty, not a hard blacklist.
    scores["Loser Penalty"] = 0.0
    repeated_loser = (scores["Hist_Trades"].fillna(0) >= 2) & (scores["Hist_Avg_Return"].fillna(0) < -2)
    scores.loc[repeated_loser, "Loser Penalty"] = np.minimum(scores.loc[repeated_loser, "Hist_Trades"].fillna(0) * 2.0, 6.0)

    weak_prob = scores["ML Prob"].fillna(0.5) < ml_threshold
    scores["Soft ML Penalty"] = np.maximum((ml_threshold - scores["ML Prob"].fillna(0.5)) * 7.0, 0.0)
    scores.loc[weak_prob, "Loser Penalty"] += scores.loc[weak_prob, "Soft ML Penalty"]

    scores["Momentum Override"] = False
    strong_momentum = (
        (scores["Momentum Score"].fillna(0) >= 8.0) |
        (scores["6M Return %"].fillna(0) >= 28.0) |
        (scores["Relative Strength vs SPY %"].fillna(0) >= 12.0)
    )
    scores.loc[strong_momentum, "Momentum Override"] = True
    scores["Momentum Bonus"] = 0.0
    scores.loc[strong_momentum, "Momentum Bonus"] = 5.0

    scores["Sector Aware Bonus"] = 0.0
    is_defense = scores["Ticker"].isin(DEFENSE_AEROSPACE) | (scores["Stock Type"].fillna("") == "Defense")
    is_growth = scores["Ticker"].isin(OPPORTUNISTIC_GROWTH) | (scores["Stock Type"].fillna("").isin(["Growth", "Opportunistic"]))

    # Defense: reward relative strength and controlled volatility/drawdown.
    scores.loc[is_defense, "Sector Aware Bonus"] += (
        np.clip(scores.loc[is_defense, "Relative Strength vs SPY %"].fillna(0), -10, 25) * 0.12
        + np.clip(35 - scores.loc[is_defense, "Volatility %"].fillna(35), -10, 12) * 0.10
        + np.clip(scores.loc[is_defense, "Max Drawdown %"].fillna(-25) + 25, -15, 15) * 0.08
    )
    # Growth: reward momentum/RS, but penalize deep drawdown rather than raw volatility alone.
    scores.loc[is_growth, "Sector Aware Bonus"] += (
        np.clip(scores.loc[is_growth, "Momentum Score"].fillna(0), -10, 25) * 0.18
        + np.clip(scores.loc[is_growth, "Relative Strength vs SPY %"].fillna(0), -15, 30) * 0.10
        - np.maximum(-(scores.loc[is_growth, "Max Drawdown %"].fillna(-20) + 35), 0) * 0.12
    )

    # v21: Anti-SNOW only when there is no strong momentum. Volatile winners get a clean second chance.
    scores.loc[strong_momentum, "Loser Penalty"] = 0.0

    scores["ML Decision"] = np.where(scores["ML Prob"] < ml_threshold, "Soft Penalize", "Allow")
    scores["Penalty Reason"] = ""
    scores.loc[scores["ML Prob"] < ml_threshold, "Penalty Reason"] += "Low ML probability — soft penalty only; "
    scores.loc[repeated_loser, "Penalty Reason"] += "Repeated historical loser / Anti-SNOW penalty; "
    scores.loc[strong_momentum, "Penalty Reason"] += "Momentum override active; "
    scores.loc[(scores["Volatility %"].fillna(0) > 45), "Penalty Reason"] += "High volatility; "
    scores.loc[(scores["Max Drawdown %"].fillna(0) < -35), "Penalty Reason"] += "Deep drawdown; "

    scores["ML Adjusted Weight"] = (
        scores["Hybrid Weight"].astype(float)
        * (0.98 + (scores["ML Prob"].astype(float) - 0.50) * 0.20)
        + scores["Momentum Bonus"].astype(float)
        + scores["Sector Aware Bonus"].astype(float) * 0.65
        - scores["Loser Penalty"].astype(float)
    ).clip(lower=1)

    # v21: ML is only a soft overlay. v17-style persistence remains the anchor.
    return scores.copy(), model_status + " | v21 Soft Overlay active", train_df


def _v24_apply_sector_intelligence(scores, sector_stats=None):
    """
    v34.1 Precision on v33:
    - soft bias by stock type / sector behavior
    - stronger penalty only for weak Opportunistic/SNOW-like setups
    - preserves strong momentum winners
    - adds full debug columns explaining selection pressure
    """
    if scores is None or scores.empty:
        return scores
    scores = scores.copy()

    def _sector_group(ticker, stype):
        t = str(ticker).upper()
        if t in DEFENSE_AEROSPACE or stype == "Defense":
            return "Defense/Aerospace"
        if t in ["NVDA","AMD","AVGO","SMCI","MU","ARM","QCOM","LRCX","KLAC","AMAT","MRVL"]:
            return "Semiconductors/AI"
        if t in ["SNOW","DDOG","MDB","NET","CRM","NOW"]:
            return "Cloud Software / High Beta"
        if t in ["GOOGL","META","MSFT","AAPL","NFLX"]:
            return "Mega Cap Quality"
        if stype == "Opportunistic" or t in OPPORTUNISTIC_GROWTH:
            return "Opportunistic/Growth"
        return "Core/Balanced"

    scores["Sector Group"] = scores.apply(lambda r: _sector_group(r.get("Ticker"), r.get("Stock Type")), axis=1)
    mom = pd.to_numeric(scores.get("Momentum Score"), errors="coerce").fillna(0)
    rs = pd.to_numeric(scores.get("Relative Strength vs SPY %"), errors="coerce").fillna(0)
    vol = pd.to_numeric(scores.get("Volatility %"), errors="coerce").fillna(30)
    dd = pd.to_numeric(scores.get("Max Drawdown %"), errors="coerce").fillna(-20)
    mlp = pd.to_numeric(scores.get("ML Prob"), errors="coerce").fillna(0.5)
    hist_trades = pd.to_numeric(scores.get("Hist_Trades"), errors="coerce").fillna(0)
    hist_avg = pd.to_numeric(scores.get("Hist_Avg_Return"), errors="coerce").fillna(0)
    hist_wr = pd.to_numeric(scores.get("Hist_Win_Rate"), errors="coerce").fillna(0.5)

    scores["Sector Intelligence Bonus"] = 0.0
    scores["Sector Intelligence Penalty"] = 0.0
    scores["Sector Decision Notes"] = ""

    defense = scores["Sector Group"].eq("Defense/Aerospace")
    semis = scores["Sector Group"].eq("Semiconductors/AI")
    cloud = scores["Sector Group"].eq("Cloud Software / High Beta")
    mega = scores["Sector Group"].eq("Mega Cap Quality")
    opp = scores["Sector Group"].eq("Opportunistic/Growth") | cloud

    # Defense: reward stable relative strength; penalize very weak trend.
    scores.loc[defense, "Sector Intelligence Bonus"] += (rs[defense].clip(-10, 25) * 0.06 + (35 - vol[defense]).clip(-5, 12) * 0.05)
    scores.loc[defense & (rs < -8), "Sector Intelligence Penalty"] += 1.5
    scores.loc[defense, "Sector Decision Notes"] += "Defense: stability/RS bias; "

    # Semiconductors / AI: let momentum run, do not over-penalize volatility.
    scores.loc[semis, "Sector Intelligence Bonus"] += mom[semis].clip(0, 35) * 0.16 + rs[semis].clip(0, 35) * 0.08
    scores.loc[semis & (mom > 18), "Sector Decision Notes"] += "AI/Semis strong momentum override; "
    scores.loc[semis, "Sector Decision Notes"] += "Semis: momentum preferred; "

    # Mega cap quality: modest positive bias when RS and drawdown are controlled.
    scores.loc[mega, "Sector Intelligence Bonus"] += rs[mega].clip(0, 20) * 0.05 + (dd[mega] + 25).clip(0, 15) * 0.04
    scores.loc[mega, "Sector Decision Notes"] += "Mega-cap quality bias; "

    # Cloud/high beta and opportunistic: penalty only if weak momentum + bad history + high vol/deep drawdown.
    weak_opp = opp & (mom < 10) & ((vol > 45) | (dd < -30))
    repeat_bad = opp & (hist_trades >= 2) & ((hist_avg < 0) | (hist_wr < 0.45))
    scores.loc[weak_opp, "Sector Intelligence Penalty"] += 4.0
    scores.loc[repeat_bad, "Sector Intelligence Penalty"] += 5.0
    scores.loc[cloud, "Sector Decision Notes"] += "Cloud/high-beta: stricter proof required; "
    scores.loc[weak_opp, "Sector Decision Notes"] += "Weak opportunistic setup penalty; "
    scores.loc[repeat_bad, "Sector Decision Notes"] += "Anti-SNOW repeated-loss penalty; "

    # Strong momentum rescue: if price action is excellent, reduce penalties sharply.
    strong_mom = (mom >= 22) | ((rs >= 25) & (mom >= 15))
    scores.loc[strong_mom, "Sector Intelligence Penalty"] *= 0.30
    scores.loc[strong_mom, "Sector Intelligence Bonus"] += 2.0
    scores.loc[strong_mom, "Sector Decision Notes"] += "Strong momentum rescue; "

    # ML remains soft. Low ML adds only a small additional drag unless the stock is weak opportunistic.
    low_ml = mlp < 0.50
    scores.loc[low_ml & weak_opp, "Sector Intelligence Penalty"] += 2.0
    scores.loc[low_ml & ~weak_opp, "Sector Intelligence Penalty"] += 0.7
    scores.loc[low_ml, "Sector Decision Notes"] += "Low ML soft drag; "

    # v34.1 Precision on v33: change what we prefer by market regime, without going to cash.
    rot = str(globals().get("CURRENT_ROTATION_PROFILE", {}).get("Rotation Regime", "Neutral"))
    if rot == "Risk-Off":
        low_vol_quality = (vol <= 30) & (dd >= -25)
        scores.loc[defense | mega | low_vol_quality, "Sector Intelligence Bonus"] += 4.0
        scores.loc[semis & (mom < 10), "Sector Intelligence Penalty"] += 2.0
        scores.loc[opp & (rs < 10), "Sector Intelligence Penalty"] += 4.0
        scores.loc[:, "Sector Decision Notes"] += "v32 Risk-Off: quality/low-vol tilt; "
    elif rot == "Recovery":
        fresh_leader = (rs >= 15) | (mom >= 18)
        scores.loc[(semis | mega | opp) & fresh_leader, "Sector Intelligence Bonus"] += 5.0
        scores.loc[defense & (mom < 5) & (rs < 5), "Sector Intelligence Penalty"] += 2.5
        scores.loc[fresh_leader, "Sector Decision Notes"] += "v32 Recovery: fresh-leader boost; "
    elif rot == "Risk-On":
        scores.loc[semis | mega | (opp & (mom >= 12)), "Sector Intelligence Bonus"] += 3.5
        scores.loc[:, "Sector Decision Notes"] += "v32 Risk-On momentum bias; "
    else:
        scores.loc[defense | mega | semis, "Sector Intelligence Bonus"] += 1.0
        scores.loc[:, "Sector Decision Notes"] += "v32 Neutral balanced bias; "
    scores["Rotation Regime"] = rot

    # v45 Hybrid Core + AI/QQQ Momentum Sleeve:
    # Preserve v34.1 core, but when market regime is Risk-On/Recovery/Neutral,
    # allow a controlled momentum sleeve to prefer AI/Semis/Mega-cap leaders.
    try:
        v45_active = bool(globals().get("V45_AI_SLEEVE_ACTIVE", True))
        v45_weight = float(globals().get("V45_AI_SLEEVE_WEIGHT", 20.0))
        v45_strength = float(globals().get("V45_AI_SLEEVE_STRENGTH", 1.0))
    except Exception:
        v45_active, v45_weight, v45_strength = True, 20.0, 1.0
    if v45_active:
        sleeve_factor = max(0.0, min(1.5, (v45_weight / 20.0) * v45_strength))
        risk_on_like = rot in ["Risk-On", "Recovery", "Neutral"]
        ai_leader = semis | mega | scores["Ticker"].isin(["NVDA", "AMD", "AVGO", "SMCI", "ARM", "QCOM", "MSFT", "META", "GOOGL", "AMZN"])
        strong_ai_trend = ai_leader & ((mom >= 10) | (rs >= 12))
        if risk_on_like:
            scores.loc[strong_ai_trend, "Sector Intelligence Bonus"] += 4.0 * sleeve_factor
            scores.loc[strong_ai_trend, "Sector Intelligence Penalty"] *= 0.60
            scores.loc[strong_ai_trend, "Sector Decision Notes"] += "v45 AI/QQQ sleeve: controlled risk-on boost; "
        # In Risk-Off the sleeve is defensive: it does not boost, and it penalizes weak high-beta names.
        if rot == "Risk-Off":
            weak_ai = ai_leader & (mom < 5) & (rs < 5)
            scores.loc[weak_ai, "Sector Intelligence Penalty"] += 2.0 * sleeve_factor
            scores.loc[weak_ai, "Sector Decision Notes"] += "v45 sleeve off: weak AI during risk-off; "

    base_col = "ML Adjusted Weight" if "ML Adjusted Weight" in scores.columns else "Hybrid Weight"
    scores["v24 Final Score"] = (
        pd.to_numeric(scores[base_col], errors="coerce").fillna(0)
        + scores["Sector Intelligence Bonus"]
        - scores["Sector Intelligence Penalty"]
    ).clip(lower=1)

    scores["v24 Decision Pressure"] = np.where(
        scores["Sector Intelligence Penalty"] >= 6, "Negative",
        np.where(scores["Sector Intelligence Bonus"] >= 4, "Positive", "Neutral")
    )
    return scores


def _v24_decision_explanation(row, selected=False):
    parts = []
    if selected:
        parts.append("נבחרה")
    else:
        parts.append("לא נבחרה")
    sg = row.get("Sector Group", "N/A")
    parts.append(f"Sector={sg}")
    fs = safe_number(row.get("v24 Final Score"), None)
    if fs is not None:
        parts.append(f"FinalScore={fs:.1f}")
    mlp = safe_number(row.get("ML Prob"), None)
    if mlp is not None:
        parts.append(f"ML={mlp:.2f}")
    mom = safe_number(row.get("Momentum Score"), None)
    rs = safe_number(row.get("Relative Strength vs SPY %"), None)
    if mom is not None:
        parts.append(f"Momentum={mom:.1f}")
    if rs is not None:
        parts.append(f"RS={rs:.1f}")
    pen = safe_number(row.get("Sector Intelligence Penalty"), 0)
    bon = safe_number(row.get("Sector Intelligence Bonus"), 0)
    if bon:
        parts.append(f"SectorBonus={bon:.1f}")
    if pen:
        parts.append(f"SectorPenalty={pen:.1f}")
    notes = str(row.get("Sector Decision Notes", "")).strip()
    if notes:
        parts.append(notes)
    if not selected:
        parts.append("נדחתה בדרך כלל בגלל דירוג יחסי נמוך, מגבלת מספר מניות, או קנס סקטור/היסטוריה")
    return " | ".join(parts)




# =========================


# =========================
# V60 Category Caps + Recovery Leadership + Attribution
# =========================

def _v60_default_category_caps():
    return {
        "Defense/Aerospace": 3,
        "Semiconductors/AI": 3,
        "Cloud Software / High Beta": 1,
        "Opportunistic/Growth": 2,
        "Mega Cap Quality": 2,
        "Core/Balanced": 5,
    }


def _v60_get_category_caps():
    caps = _v60_default_category_caps()
    try:
        user_caps = globals().get("V60_CATEGORY_CAPS", {}) or {}
        caps.update({str(k): int(v) for k, v in user_caps.items() if v is not None})
    except Exception:
        pass
    return caps


def _v60_rank_value_col(df, rank_col):
    if df is None or df.empty:
        return "Score"
    for c in [rank_col, "v24 Final Score", "ML Adjusted Weight", "Hybrid Weight", "Score", "Momentum Score"]:
        if c in df.columns:
            return c
    return df.columns[0]


def _v60_selection_diag_reset():
    globals()["V60_STRUCTURE_DIAGNOSTICS"] = []


def _v60_diag_add(**kwargs):
    try:
        # V61.4 Fast Mode: keep the model logic unchanged, but avoid collecting
        # thousands of noisy diagnostics during long full-cycle runs.
        if bool(globals().get("V61_FAST_MODE", False)):
            noisy = {
                "V61.1 Candidate Skipped By Cap",
                "V61.1 Final Category Mix",
                "V61 Cap Blocked",
                "Cap Monitor",
            }
            if str(kwargs.get("Decision", "")) in noisy:
                return
        rows = globals().setdefault("V60_STRUCTURE_DIAGNOSTICS", [])
        base = {
            "Date": globals().get("V58_CURRENT_REBALANCE_DATE"),
            "Mode": globals().get("V58_CURRENT_SELECTION_MODE"),
            "Category Caps Active": bool(globals().get("V60_CATEGORY_CAPS_ACTIVE", True)),
            "Recovery Leadership Active": bool(globals().get("V60_RECOVERY_LEADERSHIP_ACTIVE", True)),
        }
        base.update(kwargs)
        rows.append(base)
    except Exception:
        pass


def _v60_diag_df():
    try:
        return pd.DataFrame(globals().get("V60_STRUCTURE_DIAGNOSTICS", []))
    except Exception:
        return pd.DataFrame()


def _v60_is_recovery_context():
    """A conservative context detector used only for portfolio composition rules.
    It intentionally does not replace the V52 engine; it tells the selector when it is reasonable
    to require at least one AI/Semi leader and one Mega Core candidate.
    """
    try:
        if bool(globals().get("V60_FORCE_RECOVERY_CONTEXT", False)):
            return True
        mode = str(globals().get("V58_CURRENT_SELECTION_MODE", "")).lower()
        if any(x in mode for x in ["recovery", "risk-on", "ai mania", "v52"]):
            return True
        return bool(globals().get("V45_AI_SLEEVE_ACTIVE", False))
    except Exception:
        return False


def _v60_prepare_scores_selected(scores, selected_df):
    scores2 = _v59_apply_taxonomy_to_scores(scores.copy()) if isinstance(scores, pd.DataFrame) else pd.DataFrame()
    selected2 = _v59_apply_taxonomy_to_scores(selected_df.copy()) if isinstance(selected_df, pd.DataFrame) else pd.DataFrame()
    for df in [scores2, selected2]:
        if df is not None and not df.empty:
            if "Sector Group" not in df.columns:
                df["Sector Group"] = "Core/Balanced"
            if "Primary Category" not in df.columns:
                df["Primary Category"] = df["Sector Group"]
            if "Mega Eligible" not in df.columns:
                df["Mega Eligible"] = False
    return scores2, selected2


def _v60_best_candidate(scores, selected_tickers, rank_col, category=None, mega=False, semi=False, max_rank=15, min_conviction=65):
    if scores is None or scores.empty:
        return None
    s = scores.copy()
    s["Ticker"] = s["Ticker"].astype(str).str.upper()
    s = s[~s["Ticker"].isin(selected_tickers)].copy()
    if category is not None and "Sector Group" in s.columns:
        s = s[s["Sector Group"].astype(str).eq(category)].copy()
    if mega and "Mega Eligible" in s.columns:
        s = s[pd.Series(s["Mega Eligible"], index=s.index).astype(bool)].copy()
    if semi and "Sector Group" in s.columns:
        s = s[s["Sector Group"].astype(str).eq("Semiconductors/AI")].copy()
    if s.empty:
        return None
    rankv = _v60_rank_value_col(s, rank_col)
    s = s.sort_values([rankv, "Score" if "Score" in s.columns else rankv], ascending=[False, False]).reset_index(drop=True)
    s["Daily Rank V60"] = range(1, len(s)+1)
    s["V60 Conviction"] = s.apply(_v58_simple_conviction_for_guard, axis=1)
    s = s[(s["Daily Rank V60"] <= int(max_rank)) & (pd.to_numeric(s["V60 Conviction"], errors="coerce") >= float(min_conviction))]
    if s.empty:
        return None
    return s.iloc[0].copy()


def _v60_weakest_replace_index(selected, rank_col, protected_categories=None):
    if selected is None or selected.empty:
        return None
    protected_categories = protected_categories or []
    sel = selected.copy()
    rankv = _v60_rank_value_col(sel, rank_col)
    sel["_v60_rank_value"] = pd.to_numeric(sel.get(rankv, 0), errors="coerce").fillna(0)
    sel["_v60_conviction"] = sel.apply(_v58_simple_conviction_for_guard, axis=1)
    # Prefer not to replace protected winners, Mega Core, or very high-conviction Top names.
    pool = sel.copy()
    if "Protected Winner" in pool.columns and (~pool["Protected Winner"].astype(bool)).any():
        pool = pool[~pool["Protected Winner"].astype(bool)]
    if "Mega Eligible" in pool.columns and (~pd.Series(pool["Mega Eligible"], index=pool.index).astype(bool)).any():
        pool = pool[~pd.Series(pool["Mega Eligible"], index=pool.index).astype(bool)]
    if protected_categories and "Sector Group" in pool.columns:
        tmp = pool[~pool["Sector Group"].astype(str).isin(protected_categories)]
        if not tmp.empty:
            pool = tmp
    if pool.empty:
        pool = sel
    idx = pool.sort_values(["_v60_rank_value", "_v60_conviction"], ascending=[True, True]).index[0]
    return idx


def _v60_apply_category_caps(scores, selected_df, max_stocks, rank_col):
    if not bool(globals().get("V60_CATEGORY_CAPS_ACTIVE", True)):
        return selected_df
    scores2, selected = _v60_prepare_scores_selected(scores, selected_df)
    if selected.empty:
        return selected_df
    caps = _v60_get_category_caps()
    rankv = _v60_rank_value_col(scores2, rank_col)
    selected["Ticker"] = selected["Ticker"].astype(str).str.upper()
    used = set(selected["Ticker"])
    changed = False
    max_loops = 20
    loop = 0
    while loop < max_loops:
        loop += 1
        counts = selected["Sector Group"].astype(str).value_counts().to_dict() if "Sector Group" in selected.columns else {}
        over_groups = [(g, counts.get(g, 0), caps.get(g, 99)) for g in counts if counts.get(g, 0) > caps.get(g, 99)]
        if not over_groups:
            break
        # Treat the most over-concentrated group first.
        over_groups = sorted(over_groups, key=lambda x: (x[1]-x[2], x[1]), reverse=True)
        g, cnt, cap = over_groups[0]
        group_rows = selected[selected["Sector Group"].astype(str).eq(g)].copy()
        group_rows["_v60_rank_value"] = pd.to_numeric(group_rows.get(rankv, group_rows.get("Score", 0)), errors="coerce").fillna(0)
        group_rows["_v60_conviction"] = group_rows.apply(_v58_simple_conviction_for_guard, axis=1)
        # Remove weakest non-protected row in the overfilled category.
        rem_idx = group_rows.sort_values(["_v60_rank_value", "_v60_conviction"], ascending=[True, True]).index[0]
        removed = selected.loc[rem_idx].copy()
        candidates = scores2[~scores2["Ticker"].astype(str).str.upper().isin(used)].copy()
        if candidates.empty:
            _v60_diag_add(Decision="Cap Monitor", Reason=f"{g} above cap {cnt}>{cap}, but no replacement candidate", Removed=str(removed.get("Ticker", "")))
            break
        # Avoid replacement that immediately violates another cap.
        candidates["Sector Group"] = candidates["Sector Group"].astype(str)
        candidates["_v60_rank_value"] = pd.to_numeric(candidates.get(rankv, candidates.get("Score", 0)), errors="coerce").fillna(0)
        candidates["_v60_conviction"] = candidates.apply(_v58_simple_conviction_for_guard, axis=1)
        def ok_candidate(r):
            cg = str(r.get("Sector Group", "Core/Balanced"))
            return counts.get(cg, 0) < caps.get(cg, 99)
        candidates = candidates[candidates.apply(ok_candidate, axis=1)].copy()
        if candidates.empty:
            _v60_diag_add(Decision="Cap Monitor", Reason=f"{g} above cap {cnt}>{cap}, but replacements violate caps", Removed=str(removed.get("Ticker", "")))
            break
        repl = candidates.sort_values(["_v60_rank_value", "_v60_conviction"], ascending=[False, False]).iloc[0].copy()
        repl_df = pd.DataFrame([repl])
        for c in selected.columns:
            if c not in repl_df.columns:
                repl_df[c] = np.nan
        repl_df = repl_df[selected.columns]
        selected = selected.drop(index=rem_idx)
        selected = pd.concat([selected, repl_df], ignore_index=True, sort=False)
        used = set(selected["Ticker"].astype(str).str.upper())
        changed = True
        _v60_diag_add(Decision="Category Cap Replacement", Category=g, Cap=cap, Count_Before=cnt, Removed=str(removed.get("Ticker", "")), Added=str(repl.get("Ticker", "")), Reason=f"Reduced {g} concentration")
    if changed:
        selected["V60 Structure Rule"] = selected.get("V60 Structure Rule", "")
        selected["V60 Structure Rule"] = selected["V60 Structure Rule"].fillna("").astype(str) + " Category cap checked;"
    return selected.head(max_stocks).reset_index(drop=True)


def _v60_apply_recovery_leadership_override(scores, selected_df, max_stocks, rank_col):
    if not bool(globals().get("V60_RECOVERY_LEADERSHIP_ACTIVE", True)) or not _v60_is_recovery_context():
        return selected_df
    scores2, selected = _v60_prepare_scores_selected(scores, selected_df)
    if selected.empty:
        return selected_df
    selected["Ticker"] = selected["Ticker"].astype(str).str.upper()
    used = set(selected["Ticker"])
    need_mega = not ("Mega Eligible" in selected.columns and pd.Series(selected["Mega Eligible"], index=selected.index).astype(bool).any())
    need_semi = not ("Sector Group" in selected.columns and selected["Sector Group"].astype(str).eq("Semiconductors/AI").any())
    max_rank = int(globals().get("V60_LEADERSHIP_MAX_RANK", 15))
    min_conv = float(globals().get("V60_LEADERSHIP_MIN_CONVICTION", 68))
    protected_cats = []
    if need_mega:
        cand = _v60_best_candidate(scores2, used, rank_col, mega=True, max_rank=max_rank, min_conviction=min_conv)
        if cand is not None:
            idx = _v60_weakest_replace_index(selected, rank_col, protected_categories=["Semiconductors/AI"])
            if idx is not None:
                removed = selected.loc[idx].copy()
                cand_df = pd.DataFrame([cand])
                for c in selected.columns:
                    if c not in cand_df.columns:
                        cand_df[c] = np.nan
                cand_df = cand_df[selected.columns]
                selected = selected.drop(index=idx)
                selected = pd.concat([selected, cand_df], ignore_index=True, sort=False)
                used = set(selected["Ticker"].astype(str).str.upper())
                _v60_diag_add(Decision="Recovery Leadership Override", Added=str(cand.get("Ticker", "")), Removed=str(removed.get("Ticker", "")), Reason="Recovery/Risk-On requires one Mega Core if available")
    if need_semi:
        cand = _v60_best_candidate(scores2, used, rank_col, semi=True, max_rank=max_rank, min_conviction=min_conv)
        if cand is not None:
            idx = _v60_weakest_replace_index(selected, rank_col, protected_categories=["Mega Cap Quality"])
            if idx is not None:
                removed = selected.loc[idx].copy()
                cand_df = pd.DataFrame([cand])
                for c in selected.columns:
                    if c not in cand_df.columns:
                        cand_df[c] = np.nan
                cand_df = cand_df[selected.columns]
                selected = selected.drop(index=idx)
                selected = pd.concat([selected, cand_df], ignore_index=True, sort=False)
                _v60_diag_add(Decision="Recovery Leadership Override", Added=str(cand.get("Ticker", "")), Removed=str(removed.get("Ticker", "")), Reason="Recovery/Risk-On requires one AI/Semi leader if available")
    selected["V60 Structure Rule"] = selected.get("V60 Structure Rule", "")
    selected["V60 Structure Rule"] = selected["V60 Structure Rule"].fillna("").astype(str) + " Recovery leadership checked;"
    return selected.head(max_stocks).reset_index(drop=True)


def _v60_apply_portfolio_structure_rules(scores, selected_df, max_stocks, rank_col):
    try:
        out = _v60_apply_recovery_leadership_override(scores, selected_df, max_stocks, rank_col)
        out = _v60_apply_category_caps(scores, out, max_stocks, rank_col)
        return out.head(max_stocks).reset_index(drop=True)
    except Exception as e:
        _v60_diag_add(Decision="Error", Reason=str(e))
        return selected_df


def _v60_build_performance_attribution(summary_df, all_rebalances=None):
    rows = []
    try:
        if summary_df is not None and not summary_df.empty:
            for win in summary_df["Window"].dropna().unique():
                sub = summary_df[summary_df["Window"].eq(win)]
                model = sub[sub["Asset"].astype(str).str.contains("v52|v58|v59|v60|v34|Model|Precision", case=False, na=False)]
                if model.empty:
                    model = sub.head(1)
                spy = sub[sub["Asset"].astype(str).eq("SPY")]
                qqq = sub[sub["Asset"].astype(str).eq("QQQ")]
                if not model.empty:
                    mret = safe_number(model.iloc[0].get("Total Return %"), np.nan)
                    sret = safe_number(spy.iloc[0].get("Total Return %"), np.nan) if not spy.empty else np.nan
                    qret = safe_number(qqq.iloc[0].get("Total Return %"), np.nan) if not qqq.empty else np.nan
                    note = ""
                    if pd.notna(sret) and mret < sret:
                        note += "Underperformed SPY; check exposure/sector mix. "
                    if pd.notna(qret) and mret < qret:
                        note += "Underperformed QQQ; check AI/Mega leadership participation. "
                    if not note:
                        note = "Model performed competitively versus benchmarks."
                    rows.append({"Window": win, "Model Return %": round(float(mret),2), "SPY Return %": round(float(sret),2) if pd.notna(sret) else None, "QQQ Return %": round(float(qret),2) if pd.notna(qret) else None, "Attribution Read": note})
        rb = all_rebalances if isinstance(all_rebalances, pd.DataFrame) else pd.DataFrame()
        if not rb.empty:
            # Try to detect concentration from Selected Tickers column or individual ticker columns.
            candidate_cols = [c for c in rb.columns if "ticker" in str(c).lower() or "selected" in str(c).lower() or "hold" in str(c).lower()]
            rows.append({"Window": "Rebalance Diagnostics", "Model Return %": None, "SPY Return %": None, "QQQ Return %": None, "Attribution Read": f"Rebalances available: {len(rb)} rows. Use V61 Structure Diagnostics for exact cap replacements."})
    except Exception as e:
        rows.append({"Window": "Error", "Attribution Read": str(e)})
    return pd.DataFrame(rows)


# V58.1 Selection Audit + Mega Cap Quality Guard
# =========================


def _df_to_excel_bytes(sheets):
    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        for name, df in sheets.items():
            safe_name = str(name).replace("/", "-").replace("\\", "-")[:31] or "Sheet1"
            (df if isinstance(df, pd.DataFrame) else pd.DataFrame(df)).to_excel(writer, index=False, sheet_name=safe_name)
    out.seek(0)
    return out


def _v58_simple_conviction_for_guard(row):
    """Explainable conviction helper used by the Mega Cap Quality Guard.
    It intentionally mirrors the V57 conviction idea but is safe to call from older selection paths.
    """
    try:
        if '_v57_conviction_score' in globals():
            return float(_v57_conviction_score(row))
    except Exception:
        pass
    score = safe_number(row.get("Score"), 50)
    mom = safe_number(row.get("Momentum Score"), 0)
    rs = safe_number(row.get("Relative Strength vs SPY %"), 0)
    vol = abs(safe_number(row.get("Volatility %"), 30))
    dd = abs(safe_number(row.get("Max Drawdown %"), 20))
    final = safe_number(row.get("v24 Final Score", row.get("ML Adjusted Weight", row.get("Hybrid Weight", score))), score)
    q = max(0, min(100, score)) * 0.25
    m = max(0, min(100, 50 + mom * 2.0)) * 0.22
    r = max(0, min(100, 50 + rs * 2.0)) * 0.20
    risk = max(0, min(100, 100 - vol * 1.1 - dd * 0.4)) * 0.15
    f = max(0, min(100, final)) * 0.18
    return round(q + m + r + risk + f, 1)




def _v58_mega_diag_reset():
    """Reset in-memory Mega Cap Guard diagnostic events for the current run."""
    globals()["V58_MEGA_CAP_GUARD_DIAGNOSTICS"] = []


def _v58_mega_diag_add(**kwargs):
    """Append one diagnostic event. Safe by design; diagnostics must never break trading logic."""
    try:
        rows = globals().setdefault("V58_MEGA_CAP_GUARD_DIAGNOSTICS", [])
        base = {
            "Date": globals().get("V58_CURRENT_REBALANCE_DATE"),
            "Mode": globals().get("V58_CURRENT_SELECTION_MODE"),
            "Guard Active": bool(globals().get("V58_MEGA_CAP_GUARD_ACTIVE", False)),
            "Threshold": float(globals().get("V58_MEGA_CAP_GUARD_THRESHOLD", 75.0)),
            "Max Rank": int(globals().get("V58_MEGA_CAP_GUARD_MAX_RANK", 12)),
            "Guard Style": str(globals().get("V58_MEGA_CAP_GUARD_STYLE", "Soft Bias")),
        }
        base.update(kwargs)
        rows.append(base)
    except Exception:
        pass



# =========================
# V61.1 Enforced Category Selection Layer
# =========================

def _v61_get_context():
    try:
        return globals().get("V61_CURRENT_VIX_CONTEXT", {}) or {}
    except Exception:
        return {}


def _v61_is_recovery_or_risk_on():
    """More explicit recovery detector than V60.
    Used only for composition rules, not for calculating market returns.
    """
    try:
        if bool(globals().get("V60_FORCE_RECOVERY_CONTEXT", False)) or bool(globals().get("V61_FORCE_RECOVERY_CONTEXT", False)):
            return True
        ctx = _v61_get_context()
        mode = str(globals().get("V58_CURRENT_SELECTION_MODE", "")).lower()
        exposure_regime = str(ctx.get("Exposure Regime", "")).lower()
        rotation = str(ctx.get("Rotation Regime", "")).lower()
        if any(x in mode for x in ["recovery", "risk-on", "ai mania", "v52", "v61"]):
            return True
        if bool(ctx.get("Nasdaq Participation Mode")) or bool(ctx.get("QQQ Leadership Signal")):
            return True
        if any(x in exposure_regime for x in ["risk-on", "recovery", "normal"]):
            if bool(ctx.get("Recovery Signal")) or safe_number(ctx.get("QQQ 1D %"), 0) > 0 or safe_number(ctx.get("Market Strength"), 0) >= 50:
                return True
        if any(x in rotation for x in ["risk-on", "recovery", "growth"]):
            return True
        return bool(globals().get("V45_AI_SLEEVE_ACTIVE", False))
    except Exception:
        return False


def _v61_category_counts(selected_df):
    if selected_df is None or selected_df.empty:
        return {}
    df = _v59_apply_taxonomy_to_scores(selected_df.copy())
    if "Sector Group" not in df.columns:
        df["Sector Group"] = "Core/Balanced"
    return df["Sector Group"].astype(str).value_counts().to_dict()


def _v61_candidate_quality(row, rank_col):
    try:
        rankv = _v60_rank_value_col(pd.DataFrame([row]), rank_col)
        score = safe_number(row.get(rankv), safe_number(row.get("Score"), 0))
        conviction = safe_number(_v58_simple_conviction_for_guard(row), 0)
        return float(score) + 0.20 * float(conviction)
    except Exception:
        return safe_number(row.get("Score"), 0)


def _v61_true_category_cap(scores, selected_df, max_stocks, rank_col):
    """Hard cap by taxonomy Sector Group, applied inside the selection result.
    This is stricter than the old sector-weight slider and should prevent 6-7 Defense names in an 8-stock portfolio.
    """
    if not bool(globals().get("V60_CATEGORY_CAPS_ACTIVE", True)):
        return selected_df
    scores2, selected = _v60_prepare_scores_selected(scores, selected_df)
    if selected.empty or scores2.empty:
        return selected_df
    caps = _v60_get_category_caps()
    # Use V61 defaults unless user changed sliders.
    caps.setdefault("Defense/Aerospace", 3)
    caps.setdefault("Semiconductors/AI", 3)
    caps.setdefault("Cloud Software / High Beta", 1)
    caps.setdefault("Opportunistic/Growth", 2)
    caps.setdefault("Mega Cap Quality", 2)
    caps.setdefault("Core/Balanced", 5)
    selected = selected.copy().reset_index(drop=True)
    selected["Ticker"] = selected["Ticker"].astype(str).str.upper()
    scores2["Ticker"] = scores2["Ticker"].astype(str).str.upper()
    changed = False
    for _loop in range(30):
        counts = selected["Sector Group"].astype(str).value_counts().to_dict()
        over = [(g, counts.get(g,0), int(caps.get(g,99))) for g in counts if counts.get(g,0) > int(caps.get(g,99))]
        if not over:
            break
        over.sort(key=lambda x: (x[1]-x[2], x[1]), reverse=True)
        g, cnt, cap = over[0]
        group = selected[selected["Sector Group"].astype(str).eq(g)].copy()
        if group.empty:
            break
        group["_v61_quality"] = group.apply(lambda r: _v61_candidate_quality(r, rank_col), axis=1)
        # Hard cap: remove weakest in over-filled group, but keep protected winners until there is no alternative.
        pool = group.copy()
        if "Protected Winner" in pool.columns and (~pool["Protected Winner"].fillna(False).astype(bool)).any():
            pool = pool[~pool["Protected Winner"].fillna(False).astype(bool)]
        rem_idx = pool.sort_values("_v61_quality", ascending=True).index[0]
        removed = selected.loc[rem_idx].copy()
        used = set(selected["Ticker"].astype(str).str.upper())
        candidates = scores2[~scores2["Ticker"].astype(str).str.upper().isin(used)].copy()
        if candidates.empty:
            _v60_diag_add(Decision="V61 Cap Blocked", Category=g, Cap=cap, Count_Before=cnt, Removed=str(removed.get("Ticker","")), Reason="No replacement candidate")
            break
        candidates["Sector Group"] = candidates["Sector Group"].astype(str)
        # candidate cannot be from same overfilled group and cannot push a different group above cap.
        def _candidate_ok(r):
            cg = str(r.get("Sector Group", "Core/Balanced"))
            if cg == g:
                return False
            return counts.get(cg, 0) < int(caps.get(cg, 99))
        candidates = candidates[candidates.apply(_candidate_ok, axis=1)].copy()
        if candidates.empty:
            _v60_diag_add(Decision="V61 Cap Blocked", Category=g, Cap=cap, Count_Before=cnt, Removed=str(removed.get("Ticker","")), Reason="All replacements violate another category cap")
            break
        candidates["_v61_quality"] = candidates.apply(lambda r: _v61_candidate_quality(r, rank_col), axis=1)
        repl = candidates.sort_values("_v61_quality", ascending=False).iloc[0].copy()
        repl_df = pd.DataFrame([repl])
        for c in selected.columns:
            if c not in repl_df.columns:
                repl_df[c] = np.nan
        repl_df = repl_df[selected.columns]
        selected = selected.drop(index=rem_idx).reset_index(drop=True)
        selected = pd.concat([selected, repl_df], ignore_index=True, sort=False)
        changed = True
        _v60_diag_add(Decision="V61 True Category Cap", Category=g, Cap=cap, Count_Before=cnt, Removed=str(removed.get("Ticker","")), Added=str(repl.get("Ticker","")), Reason=f"Hard cap prevented {cnt} names in {g}")
    if changed:
        selected["V61 Structure Rule"] = selected.get("V61 Structure Rule", "")
        selected["V61 Structure Rule"] = selected["V61 Structure Rule"].fillna("").astype(str) + " True category cap applied;"
    return selected.head(max_stocks).reset_index(drop=True)


def _v61_apply_recovery_leadership(scores, selected_df, max_stocks, rank_col):
    if not bool(globals().get("V60_RECOVERY_LEADERSHIP_ACTIVE", True)) or not _v61_is_recovery_or_risk_on():
        return selected_df
    scores2, selected = _v60_prepare_scores_selected(scores, selected_df)
    if selected.empty or scores2.empty:
        return selected_df
    selected = selected.copy().reset_index(drop=True)
    selected["Ticker"] = selected["Ticker"].astype(str).str.upper()
    used = set(selected["Ticker"])
    max_rank = int(globals().get("V60_LEADERSHIP_MAX_RANK", 15))
    min_conv = float(globals().get("V60_LEADERSHIP_MIN_CONVICTION", 68))
    if bool(_v61_get_context().get("Nasdaq Participation Mode")):
        max_rank = max(max_rank, 25)
        min_conv = min(min_conv, 62)
    changed = False
    has_mega = bool("Mega Eligible" in selected.columns and pd.Series(selected["Mega Eligible"], index=selected.index).astype(bool).any())
    has_ai = bool("Sector Group" in selected.columns and selected["Sector Group"].astype(str).eq("Semiconductors/AI").any())
    def _insert_candidate(cand, reason, protect_categories):
        nonlocal selected, used, changed
        if cand is None:
            return
        idx = _v60_weakest_replace_index(selected, rank_col, protected_categories=protect_categories)
        if idx is None:
            return
        removed = selected.loc[idx].copy()
        # Do not replace a much stronger holding just to satisfy leadership.
        if _v61_candidate_quality(removed, rank_col) > _v61_candidate_quality(cand, rank_col) + 7:
            _v60_diag_add(Decision="V61 Leadership Blocked", Added=str(cand.get("Ticker","")), Removed=str(removed.get("Ticker","")), Reason="Replacement was materially stronger than candidate")
            return
        cand_df = pd.DataFrame([cand])
        for c in selected.columns:
            if c not in cand_df.columns:
                cand_df[c] = np.nan
        cand_df = cand_df[selected.columns]
        selected = selected.drop(index=idx).reset_index(drop=True)
        selected = pd.concat([selected, cand_df], ignore_index=True, sort=False)
        used = set(selected["Ticker"].astype(str).str.upper())
        changed = True
        _v60_diag_add(Decision="V61 Recovery Leadership", Added=str(cand.get("Ticker","")), Removed=str(removed.get("Ticker","")), Reason=reason)
    if not has_mega:
        cand = _v60_best_candidate(scores2, used, rank_col, mega=True, max_rank=max_rank, min_conviction=min_conv)
        _insert_candidate(cand, "Recovery/Risk-On requires at least one Mega Core if a qualified candidate exists", ["Semiconductors/AI"])
    used = set(selected["Ticker"].astype(str).str.upper())
    has_ai = bool("Sector Group" in selected.columns and selected["Sector Group"].astype(str).eq("Semiconductors/AI").any())
    if not has_ai:
        cand = _v60_best_candidate(scores2, used, rank_col, semi=True, max_rank=max_rank, min_conviction=min_conv)
        _insert_candidate(cand, "Recovery/Risk-On requires at least one AI/Semi leader if a qualified candidate exists", ["Mega Cap Quality"])
    if bool(_v61_get_context().get("Nasdaq Participation Mode")):
        target_leaders = int(globals().get("V6485_NASDAQ_LEADER_FLOOR", 3))
        target_leaders = max(2, min(target_leaders, max_stocks))
        used = set(selected["Ticker"].astype(str).str.upper())
        sector_s = selected.get("Sector Group", pd.Series([""] * len(selected), index=selected.index)).astype(str)
        ticker_s = selected.get("Ticker", pd.Series([""] * len(selected), index=selected.index)).astype(str).str.upper()
        mega_s = selected.get("Mega Eligible", pd.Series(False, index=selected.index)).fillna(False).astype(bool)
        leader_count = int((sector_s.isin(["Mega Cap Quality", "Semiconductors/AI", "Cloud Software / High Beta"]) | mega_s | ticker_s.isin(["NVDA", "AMD", "AVGO", "MSFT", "META", "GOOGL", "AMZN", "AAPL", "TSLA", "NFLX", "CRWD", "ARM", "SMCI", "KLAC", "AMAT", "LRCX"])).sum())
        if leader_count < target_leaders:
            pool = scores2[~scores2["Ticker"].astype(str).str.upper().isin(used)].copy()
            if not pool.empty:
                pool = _v611_quality_sort_df(pool, rank_col).reset_index(drop=True)
                pool["Daily Rank V64.8.5"] = range(1, len(pool) + 1)
                psector = pool.get("Sector Group", pd.Series([""] * len(pool), index=pool.index)).astype(str)
                pticker = pool.get("Ticker", pd.Series([""] * len(pool), index=pool.index)).astype(str).str.upper()
                pmega = pool.get("Mega Eligible", pd.Series(False, index=pool.index)).fillna(False).astype(bool)
                ptech = pd.to_numeric(pool.get("Technical Health Score", 50), errors="coerce").fillna(50)
                pexit = pool.get("Technical Exit Risk", pd.Series([""] * len(pool), index=pool.index)).astype(str)
                qqq_pool = pool[
                    (psector.isin(["Mega Cap Quality", "Semiconductors/AI", "Cloud Software / High Beta"]) | pmega | pticker.isin(["NVDA", "AMD", "AVGO", "MSFT", "META", "GOOGL", "AMZN", "AAPL", "TSLA", "NFLX", "CRWD", "ARM", "SMCI", "KLAC", "AMAT", "LRCX"]))
                    & (pool["Daily Rank V64.8.5"] <= max(max_rank, 30))
                    & (ptech >= 55)
                    & (~pexit.isin(["High"]))
                ]
                for _, cand in qqq_pool.iterrows():
                    if leader_count >= target_leaders:
                        break
                    before = set(selected["Ticker"].astype(str).str.upper())
                    _insert_candidate(cand, "V64.8.5 Nasdaq leader floor: require enough technically viable QQQ-style participation", ["Mega Cap Quality", "Semiconductors/AI"])
                    after = set(selected["Ticker"].astype(str).str.upper())
                    if after != before:
                        leader_count += 1
    if changed:
        selected["V61 Structure Rule"] = selected.get("V61 Structure Rule", "")
        selected["V61 Structure Rule"] = selected["V61 Structure Rule"].fillna("").astype(str) + " Recovery leadership applied;"
    return selected.head(max_stocks).reset_index(drop=True)


def _v61_apply_portfolio_structure_rules(scores, selected_df, max_stocks, rank_col):
    try:
        out = _v61_apply_recovery_leadership(scores, selected_df, max_stocks, rank_col)
        out = _v61_true_category_cap(scores, out, max_stocks, rank_col)
        # Re-run leadership after caps in case the cap removed the only Mega/AI representative.
        out = _v61_apply_recovery_leadership(scores, out, max_stocks, rank_col)
        out = _v61_true_category_cap(scores, out, max_stocks, rank_col)
        return out.head(max_stocks).reset_index(drop=True)
    except Exception as e:
        _v60_diag_add(Decision="V61 Error", Reason=str(e))
        return selected_df


def _v61_event_attribution(values_sheets, rebalances):
    """Small event study for the two problem zones the user identified."""
    events = [
        {"Event": "July 2025 lag check", "Start": "2025-07-01", "End": "2025-08-15", "Focus Date": "2025-07-14"},
        {"Event": "April 2026 recovery lag check", "Start": "2026-04-01", "End": "2026-04-30", "Focus Date": "2026-04-21"},
    ]
    rows=[]
    try:
        for label, v in (values_sheets or {}).items():
            if v is None or v.empty:
                continue
            date_col = "Date" if "Date" in v.columns else v.columns[0]
            vv = v.copy()
            vv[date_col] = pd.to_datetime(vv[date_col], errors="coerce")
            model_cols = [c for c in vv.columns if c not in [date_col, "SPY", "QQQ", "VIX"]]
            model_col = model_cols[0] if model_cols else None
            if model_col is None:
                continue
            for ev in events:
                sub = vv[(vv[date_col] >= pd.to_datetime(ev["Start"])) & (vv[date_col] <= pd.to_datetime(ev["End"]))].copy()
                if sub.empty or len(sub) < 2:
                    continue
                def ret(col):
                    if col not in sub.columns:
                        return np.nan
                    a=safe_number(sub[col].iloc[0], np.nan); b=safe_number(sub[col].iloc[-1], np.nan)
                    return round((b/a-1)*100,2) if pd.notna(a) and a else np.nan
                rb_txt=""
                rb_key = next((k for k in (rebalances or {}) if str(k).startswith(label[:10]) or label[:24] in str(k)), None)
                rb = rebalances.get(rb_key, pd.DataFrame()) if rb_key else pd.DataFrame()
                if rb is not None and not rb.empty and "Date" in rb.columns:
                    rbc=rb.copy(); rbc["Date"]=pd.to_datetime(rbc["Date"], errors="coerce")
                    prev = rbc[rbc["Date"] <= pd.to_datetime(ev["Focus Date"])]
                    if not prev.empty:
                        rb_txt = str(prev.iloc[-1].get("Tickers", ""))
                mret, sret, qret = ret(model_col), ret("SPY"), ret("QQQ")
                note=[]
                if pd.notna(qret) and pd.notna(mret) and mret < qret - 3:
                    note.append("Model lagged QQQ materially; check AI/Mega participation and defensive concentration")
                if rb_txt and sum(t.strip() in DEFENSE_AEROSPACE for t in rb_txt.split(',')) >= 4:
                    note.append("Likely Defense/Aerospace concentration")
                rows.append({"Window": label, "Event": ev["Event"], "Focus Date": ev["Focus Date"], "Period": f"{ev['Start']} to {ev['End']}", "Model Return %": mret, "SPY Return %": sret, "QQQ Return %": qret, "Holdings Near Focus Date": rb_txt, "Read": "; ".join(note) if note else "OK / no obvious lag"})
    except Exception as e:
        rows.append({"Event":"Error", "Read":str(e)})
    return pd.DataFrame(rows)

def _v58_mega_diag_df():
    """Return collected Mega Guard diagnostics as a clean DataFrame."""
    try:
        return pd.DataFrame(globals().get("V58_MEGA_CAP_GUARD_DIAGNOSTICS", []))
    except Exception:
        return pd.DataFrame()

def _v58_apply_mega_cap_quality_guard(scores, selected_df, max_stocks, rank_col):
    """Optional V58.1 Mega Cap Quality Guard with full diagnostics.

    Rule:
    If Mega Cap Quality average conviction is high, no Mega is selected, and best Mega is within the max rank,
    force one Mega Cap into the portfolio by replacing the weakest selected non-protected holding.

    V58.1 adds diagnostics for every rebalance, including why the guard did or did not fire.
    """
    try:
        active = bool(globals().get("V58_MEGA_CAP_GUARD_ACTIVE", False))
        threshold = float(globals().get("V58_MEGA_CAP_GUARD_THRESHOLD", 75.0))
        max_rank = int(globals().get("V58_MEGA_CAP_GUARD_MAX_RANK", 12))
        guard_style = str(globals().get("V58_MEGA_CAP_GUARD_STYLE", "Soft Bias"))
        replacement_guard = bool(globals().get("V58_MEGA_CAP_REPLACEMENT_GUARD", True))
        protect_top_n = int(globals().get("V58_MEGA_PROTECT_TOP_N", 5))
        max_conviction_gap = float(globals().get("V58_MEGA_MAX_REPLACE_CONVICTION_GAP", 5.0))
        if scores is None or selected_df is None or scores.empty or selected_df.empty:
            _v58_mega_diag_add(Decision="Skipped", Reason="Missing scores or selected portfolio")
            return selected_df
        if "Sector Group" not in scores.columns:
            _v58_mega_diag_add(Decision="Skipped", Reason="No Sector Group column")
            return selected_df

        selected = selected_df.copy().reset_index(drop=True)
        selected_tickers_before = ", ".join(selected.get("Ticker", pd.Series(dtype=str)).astype(str).str.upper().tolist())
        selected_mega_count = int(pd.Series(selected.get("Mega Eligible", False)).astype(bool).sum()) if "Mega Eligible" in selected.columns else (int(selected["Sector Group"].astype(str).eq("Mega Cap Quality").sum()) if "Sector Group" in selected.columns else 0)

        s = scores.copy().reset_index(drop=True)
        sort_cols = [c for c in [rank_col, "Score", "Momentum Score"] if c in s.columns]
        if sort_cols:
            s = s.sort_values(sort_cols, ascending=[False]*len(sort_cols)).reset_index(drop=True)
        s["Daily Rank"] = range(1, len(s)+1)
        s["V58 Conviction"] = s.apply(_v58_simple_conviction_for_guard, axis=1)
        
        if "Mega Eligible" in s.columns:
            mega_mask = pd.Series(s["Mega Eligible"], index=s.index).astype(bool)
        elif "Sector Group" in s.columns:
            mega_mask = s["Sector Group"].astype(str).eq("Mega Cap Quality")
        else:
            mega_mask = pd.Series(False, index=s.index)
        mega = s[mega_mask].copy()
        if mega.empty:
            _v58_mega_diag_add(Decision="No Action", Reason="No Mega Cap Quality candidates", Selected_Mega_Count=selected_mega_count, Selected_Before=selected_tickers_before)
            return selected

        avg_conv = float(pd.to_numeric(mega["V58 Conviction"], errors="coerce").mean())
        # Best by actual selector rank for diagnostics + best by conviction for candidate choice.
        best_by_rank = mega.sort_values(["Daily Rank"], ascending=True).iloc[0].copy()
        best_rank_ticker = str(best_by_rank.get("Ticker", "")).upper()
        best_rank = int(safe_number(best_by_rank.get("Daily Rank"), 999))
        best_rank_conv = round(float(safe_number(best_by_rank.get("V58 Conviction"), 0)), 2)
        mega = mega.sort_values(["V58 Conviction", rank_col if rank_col in mega.columns else "Score", "Score"], ascending=[False, False, False])
        candidate = mega.iloc[0].copy()
        cand_ticker = str(candidate.get("Ticker", "")).upper()
        cand_rank = int(safe_number(candidate.get("Daily Rank"), 999))
        cand_conv = round(float(safe_number(candidate.get("V58 Conviction"), 0)), 2)

        common = dict(
            Avg_Mega_Conviction=round(avg_conv, 2),
            Selected_Mega_Count=selected_mega_count,
            Best_Mega_By_Rank=best_rank_ticker,
            Best_Mega_Rank=best_rank,
            Best_Mega_Conviction=best_rank_conv,
            Candidate_Ticker=cand_ticker,
            Candidate_Rank=cand_rank,
            Candidate_Conviction=cand_conv,
            Selected_Before=selected_tickers_before,
        )

        if not active:
            _v58_mega_diag_add(Decision="Monitor Only", Reason="Guard disabled", **common)
            selected["V58 Mega Cap Guard"] = selected.get("V58 Mega Cap Guard", "Disabled")
            return selected

        if selected_mega_count > 0:
            selected["V58 Mega Cap Guard"] = selected.get("V58 Mega Cap Guard", "Not needed: Mega already selected")
            _v58_mega_diag_add(Decision="No Action", Reason="Mega already selected", **common)
            return selected

        if avg_conv < threshold:
            selected["V58 Mega Cap Guard"] = selected.get("V58 Mega Cap Guard", f"Off: Avg Mega conviction {avg_conv:.1f} < {threshold}")
            _v58_mega_diag_add(Decision="No Action", Reason=f"Avg Mega conviction below threshold ({avg_conv:.1f} < {threshold})", **common)
            return selected

        if cand_rank > max_rank:
            selected["V58 Mega Cap Guard"] = selected.get("V58 Mega Cap Guard", f"Off: best Mega rank {cand_rank} > {max_rank}")
            _v58_mega_diag_add(Decision="No Action", Reason=f"Best Mega rank above max ({cand_rank} > {max_rank})", **common)
            return selected

        if cand_ticker in set(selected["Ticker"].astype(str).str.upper()):
            _v58_mega_diag_add(Decision="No Action", Reason="Candidate already selected", **common)
            return selected

        # V58.3: enrich selected holdings with daily rank + conviction so the guard does not
        # replace a genuinely stronger holding just to satisfy category representation.
        selected["_v58_rank_value"] = pd.to_numeric(selected.get(rank_col, selected.get("Score", 0)), errors="coerce").fillna(0)
        try:
            rank_map = s.set_index(s["Ticker"].astype(str).str.upper())["Daily Rank"].to_dict()
            selected["_v58_daily_rank"] = selected["Ticker"].astype(str).str.upper().map(rank_map).fillna(999)
        except Exception:
            selected["_v58_daily_rank"] = 999
        selected["_v58_conviction"] = selected.apply(_v58_simple_conviction_for_guard, axis=1)
        replace_pool = selected.copy()
        if "Protected Winner" in replace_pool.columns and (~replace_pool["Protected Winner"].astype(bool)).any():
            replace_pool = replace_pool[~replace_pool["Protected Winner"].astype(bool)]
        if "Sector Group" in replace_pool.columns:
            non_def = replace_pool[~replace_pool["Sector Group"].astype(str).eq("Defense/Aerospace")]
            if not non_def.empty:
                replace_pool = non_def
        replace_idx = replace_pool.sort_values("_v58_rank_value", ascending=True).index[0]
        removed = selected.loc[replace_idx].copy()
        removed_ticker = str(removed.get("Ticker", ""))
        removed_sector = str(removed.get("Sector Group", ""))
        removed_score = round(float(safe_number(removed.get(rank_col, removed.get("Score", 0)), 0)), 2)
        removed_conv = round(float(safe_number(removed.get("_v58_conviction"), _v58_simple_conviction_for_guard(removed))), 2)
        removed_daily_rank = int(safe_number(removed.get("_v58_daily_rank"), 999))

        # V58.3 Replacement Guard: the Mega rule is a soft portfolio-quality bias, not a bulldozer.
        # It may replace weak/low-ranked holdings, but should not remove a top-ranked winner or
        # a materially stronger AI/Semis holding.
        if replacement_guard:
            block_reason = None
            if removed_daily_rank <= protect_top_n:
                block_reason = f"Replacement Guard blocked: removed candidate {removed_ticker} is Top {protect_top_n} rank ({removed_daily_rank})"
            elif removed_conv > cand_conv + max_conviction_gap:
                block_reason = f"Replacement Guard blocked: {removed_ticker} conviction {removed_conv} > Mega {cand_conv} + {max_conviction_gap}"
            elif str(removed_sector).startswith("Semiconductors") and removed_conv >= cand_conv:
                block_reason = f"Replacement Guard blocked: would replace AI/Semis {removed_ticker} with equal/stronger conviction"
            if block_reason:
                _v58_mega_diag_add(Decision="Replacement Blocked", Reason=block_reason, Replaced_Ticker=removed_ticker, Replaced_Sector=removed_sector, Replaced_Conviction=removed_conv, Replaced_Daily_Rank=removed_daily_rank, **common)
                selected = selected.drop(columns=["_v58_rank_value", "_v58_daily_rank", "_v58_conviction"], errors="ignore")
                selected["V58 Mega Cap Guard"] = block_reason
                return selected.head(max_stocks).reset_index(drop=True)

        candidate_df = pd.DataFrame([candidate])
        for c in selected.columns:
            if c not in candidate_df.columns:
                candidate_df[c] = np.nan
        candidate_df = candidate_df[selected.columns]
        candidate_df.loc[:, "V58 Mega Cap Guard"] = (
            f"V58.3 {guard_style}: Mega Avg Conviction {avg_conv:.1f} >= {threshold}; best Mega rank {cand_rank} <= {max_rank}. "
            f"Replaced {removed_ticker} after replacement guard"
        )
        selected.loc[:, "V58 Mega Cap Guard"] = selected.get("V58 Mega Cap Guard", "No override")
        selected = selected.drop(index=replace_idx)
        selected = pd.concat([selected, candidate_df], ignore_index=True, sort=False)
        selected = selected.drop(columns=["_v58_rank_value", "_v58_daily_rank", "_v58_conviction"], errors="ignore")
        selected_after = ", ".join(selected.get("Ticker", pd.Series(dtype=str)).astype(str).str.upper().head(max_stocks).tolist())
        _v58_mega_diag_add(
            Decision="SOFT_BIAS_APPLIED",
            Reason=f"Mega Guard applied as {guard_style}",
            Replaced_Ticker=removed_ticker,
            Replaced_Sector=removed_sector,
            Replaced_Rank_Value=removed_score,
            Selected_After=selected_after,
            **common,
        )
        return selected.head(max_stocks).reset_index(drop=True)
    except Exception as e:
        _v58_mega_diag_add(Decision="Error", Reason=str(e))
        try:
            selected_df = selected_df.copy()
            selected_df["V58 Mega Cap Guard"] = f"Guard skipped: {e}"
        except Exception:
            pass
        return selected_df



# =========================
# V61.1 hardening helpers: canonical taxonomy + constrained in-picker selection
# =========================

def _v611_canonical_sector_group(value):
    """Normalize taxonomy labels so caps work even when an imported Excel uses slightly different names."""
    x = str(value or "").strip()
    xl = x.lower().replace("_", " ").replace("-", " ").replace("/", " ")
    xl = " ".join(xl.split())
    if any(k in xl for k in ["defense", "aerospace", "בטחון", "ביטחון"]):
        return "Defense/Aerospace"
    if any(k in xl for k in ["semi", "semiconductor", "semiconductors", "chip", "ai sem", "ai / sem", "שבבים"]):
        return "Semiconductors/AI"
    if any(k in xl for k in ["cloud high beta", "cloud software", "high beta cloud"]):
        return "Cloud Software / High Beta"
    if any(k in xl for k in ["benchmark etf", "benchmark", "qqq participation", "etf"]):
        return "Benchmark ETF"
    if any(k in xl for k in ["mega cap quality", "mega cap core", "mega core"]):
        return "Mega Cap Quality"
    if any(k in xl for k in ["opportunistic", "mega growth", "growth platform", "cyber", "high growth"]):
        return "Opportunistic/Growth"
    if not x or x.lower() == "nan":
        return "Core/Balanced"
    return x


def _v611_canonicalize_selection_df(df):
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return df
    out = df.copy()
    if "Sector Group" not in out.columns:
        out["Sector Group"] = "Core/Balanced"
    out["Sector Group"] = out["Sector Group"].apply(_v611_canonical_sector_group)
    if "Primary Category" not in out.columns:
        out["Primary Category"] = out["Sector Group"]
    # More robust Mega eligibility: only the true core megas, not NFLX/TSLA/SHOP.
    if "Ticker" in out.columns:
        mega_core = {"AAPL", "MSFT", "GOOGL", "META", "AMZN"}
        if "Mega Eligible" not in out.columns:
            out["Mega Eligible"] = False
        out["Mega Eligible"] = out.apply(lambda r: bool(r.get("Mega Eligible", False)) or str(r.get("Ticker", "")).upper() in mega_core, axis=1)
    return out


def _v611_get_caps():
    caps = _v60_get_category_caps()
    # Canonical and intentionally strict defaults for an 8-stock portfolio.
    defaults = {
        "Defense/Aerospace": 3,
        "Semiconductors/AI": 3,
        "Cloud Software / High Beta": 1,
        "Opportunistic/Growth": 2,
        "Mega Cap Quality": 2,
        "Benchmark ETF": 1,
        "Core/Balanced": 5,
    }
    canonical = defaults.copy()
    for k, v in (caps or {}).items():
        try:
            canonical[_v611_canonical_sector_group(k)] = int(v)
        except Exception:
            pass
    try:
        ctx = _v61_get_context()
        if bool(ctx.get("Nasdaq Participation Mode")) or bool(ctx.get("QQQ Leadership Signal")) or bool(ctx.get("QQQ Thrust ReEntry Signal")):
            canonical["Mega Cap Quality"] = max(int(canonical.get("Mega Cap Quality", 2)), 3)
            canonical["Semiconductors/AI"] = max(int(canonical.get("Semiconductors/AI", 3)), 4)
            canonical["Benchmark ETF"] = max(int(canonical.get("Benchmark ETF", 1)), 1)
    except Exception:
        pass
    return canonical


def _v611_quality_sort_df(df, rank_col):
    if df is None or df.empty:
        return pd.DataFrame()
    out = df.copy()
    rankv = _v60_rank_value_col(out, rank_col)
    def _series_or_default(col, default):
        if col in out.columns:
            return out[col]
        return pd.Series(default, index=out.index)

    out["_v611_rank_value"] = pd.to_numeric(_series_or_default(rankv, 0), errors="coerce").fillna(0)
    out["_v611_conviction"] = out.apply(_v58_simple_conviction_for_guard, axis=1)
    tech = pd.to_numeric(_series_or_default("Technical Health Score", 50), errors="coerce").fillna(50)
    bench = pd.to_numeric(_series_or_default("Benchmark Participation Score", 0), errors="coerce").fillna(0)
    protected = out.get("Protected Winner", pd.Series(False, index=out.index)).fillna(False).astype(bool)
    ctx = _v61_get_context()
    benchmark_weight = 0.11 if bool(ctx.get("Nasdaq Participation Mode")) or bool(ctx.get("QQQ Thrust ReEntry Signal")) else 0.035
    # Quality = main rank score + conviction + some live leadership signals. This remains soft; caps are hard.
    out["_v611_quality"] = (
        out["_v611_rank_value"]
        + 0.20 * out["_v611_conviction"]
        + 0.05 * pd.to_numeric(_series_or_default("Momentum Score", 0), errors="coerce").fillna(0)
        + 0.06 * (tech - 50)
        + benchmark_weight * bench
        + np.where(protected, 8.0, 0.0)
    )
    return out.sort_values(["_v611_quality", "_v611_rank_value", "Score" if "Score" in out.columns else "_v611_rank_value"], ascending=[False, False, False])


def _v611_add_if_allowed(selected_rows, row, caps, max_stocks, force=False):
    """Add a row only if category cap allows it. force=True still respects hard category caps."""
    if row is None or len(selected_rows) >= max_stocks:
        return False
    t = str(row.get("Ticker", "")).upper()
    if not t or any(str(r.get("Ticker", "")).upper() == t for r in selected_rows):
        return False
    g = _v611_canonical_sector_group(row.get("Sector Group", "Core/Balanced"))
    cnt = sum(1 for r in selected_rows if _v611_canonical_sector_group(r.get("Sector Group", "Core/Balanced")) == g)
    if cnt >= int(caps.get(g, 99)):
        return False
    r = row.copy()
    r["Sector Group"] = g
    selected_rows.append(r)
    return True


V6487_QQQ_LEADER_WEIGHTS = {
    "QQQM": 100, "QQQ": 100,
    "NVDA": 96, "MSFT": 92, "AAPL": 88, "AMZN": 86, "AVGO": 84,
    "META": 80, "GOOGL": 78, "GOOG": 78, "TSLA": 70, "AMD": 66,
    "COST": 55, "NFLX": 52, "ADBE": 45, "AMAT": 44, "KLAC": 42,
    "LRCX": 40, "QCOM": 38, "PANW": 36, "CRWD": 34, "MU": 32,
    "INTC": 28, "CSCO": 26, "SNOW": 12, "DDOG": 10, "NET": 10, "MDB": 10,
}
V6487_TRANSACTION_COST_BPS = 5.0


def _v6487_benchmark_participation_score(row):
    """Estimate how much this holding can realistically participate when QQQ is the opportunity set."""
    try:
        ticker = str(row.get("Ticker", "")).upper().strip()
        sector = _v611_canonical_sector_group(row.get("Sector Group", ""))
        base = float(V6487_QQQ_LEADER_WEIGHTS.get(ticker, 0))
        if base <= 0:
            if bool(row.get("Mega Eligible", False)) or sector == "Mega Cap Quality":
                base = 58
            elif sector == "Semiconductors/AI":
                base = 42
            elif sector == "Cloud Software / High Beta":
                base = 14
            elif sector == "Benchmark ETF":
                base = 100
            else:
                base = 5
        tech = safe_number(row.get("Technical Health Score"), 50)
        rs_qqq_20 = safe_number(row.get("Relative Strength vs QQQ 20D %"), 0)
        rs_qqq_10 = safe_number(row.get("Relative Strength vs QQQ 10D %"), 0)
        adjustment = (tech - 55) * 0.10 + max(min(rs_qqq_20, 12), -12) * 0.45 + max(min(rs_qqq_10, 8), -8) * 0.30
        return float(np.clip(base + adjustment, 0, 100))
    except Exception:
        return 0.0


def _v6487_is_qqq_style_leader(row):
    try:
        ticker = str(row.get("Ticker", "")).upper()
        score = safe_number(row.get("Benchmark Participation Score"), None)
        if score is None:
            score = _v6487_benchmark_participation_score(row)
        return bool(ticker in ["QQQM", "QQQ"] or score >= 38 or ticker in ["NVDA", "MSFT", "AAPL", "AMZN", "AVGO", "META", "GOOGL", "GOOG", "TSLA", "AMD"])
    except Exception:
        return False


def _v611_build_constrained_selection(scores, persisted_rows, max_stocks, rank_col):
    """Build the selected list under hard category caps from the beginning, rather than selecting then trying to repair.
    This is the key V61.1 fix: a portfolio like 7 Defense names cannot be produced.
    """
    scores2 = _v611_canonicalize_selection_df(_v59_apply_taxonomy_to_scores(scores.copy()))
    if scores2 is None or scores2.empty:
        return pd.DataFrame()
    caps = _v611_get_caps()
    selected_rows = []

    # 1) Keep persisted holdings, but only the strongest names and only within category caps.
    persisted_df = pd.DataFrame(persisted_rows) if persisted_rows else pd.DataFrame()
    if not persisted_df.empty:
        persisted_df = _v611_canonicalize_selection_df(_v59_apply_taxonomy_to_scores(persisted_df))
        persisted_df = _v611_quality_sort_df(persisted_df, rank_col)
        for _, row in persisted_df.iterrows():
            _v611_add_if_allowed(selected_rows, row, caps, max_stocks)

    used = {str(r.get("Ticker", "")).upper() for r in selected_rows}
    ranked = _v611_quality_sort_df(scores2[~scores2["Ticker"].astype(str).str.upper().isin(used)].copy(), rank_col)

    # 2) In Recovery/Risk-On, first secure one Mega Core and one AI/Semi when qualified.
    recovery = _v61_is_recovery_or_risk_on()
    max_rank = int(globals().get("V60_LEADERSHIP_MAX_RANK", 15))
    min_conv = float(globals().get("V60_LEADERSHIP_MIN_CONVICTION", 68))
    if recovery:
        tmp = ranked.reset_index(drop=True).copy()
        tmp["Daily Rank V61.1"] = range(1, len(tmp)+1)
        tmp["_v611_conviction"] = tmp.apply(_v58_simple_conviction_for_guard, axis=1)
        for label, mask_col, reason in [
            ("Mega Cap Quality", "Mega Eligible", "V61.1 Recovery Leadership: mandatory qualified Mega Core"),
            ("Semiconductors/AI", None, "V61.1 Recovery Leadership: mandatory qualified AI/Semi")
        ]:
            has = any((_v611_canonical_sector_group(r.get("Sector Group")) == label) or (label == "Mega Cap Quality" and bool(r.get("Mega Eligible", False))) for r in selected_rows)
            if has:
                continue
            if label == "Mega Cap Quality":
                cand_df = tmp[tmp.get("Mega Eligible", False).astype(bool)].copy() if "Mega Eligible" in tmp.columns else pd.DataFrame()
            else:
                cand_df = tmp[tmp["Sector Group"].astype(str).eq("Semiconductors/AI")].copy()
            cand_df = cand_df[(cand_df["Daily Rank V61.1"] <= max_rank) & (pd.to_numeric(cand_df["_v611_conviction"], errors="coerce") >= min_conv)]
            if not cand_df.empty:
                cand = cand_df.iloc[0].copy()
                if _v611_add_if_allowed(selected_rows, cand, caps, max_stocks, force=True):
                    _v60_diag_add(Decision="V61.1 Recovery Leadership Preselect", Added=str(cand.get("Ticker", "")), Category=label, Reason=reason)

    # 3) Fill remaining slots by quality while respecting hard category caps.
    used = {str(r.get("Ticker", "")).upper() for r in selected_rows}
    ranked = _v611_quality_sort_df(scores2[~scores2["Ticker"].astype(str).str.upper().isin(used)].copy(), rank_col)
    for _, row in ranked.iterrows():
        if len(selected_rows) >= max_stocks:
            break
        before = len(selected_rows)
        _v611_add_if_allowed(selected_rows, row, caps, max_stocks)
        if len(selected_rows) == before:
            _v60_diag_add(Decision="V61.1 Candidate Skipped By Cap", Ticker=str(row.get("Ticker", "")), Category=_v611_canonical_sector_group(row.get("Sector Group")), Reason="Hard category cap already full")

    # V64.8.7: make the Nasdaq leader floor active in the V61.1 constrained builder.
    # V64.8.5 added the concept, but this is the actual path used by the selection engine.
    ctx = _v61_get_context()
    if bool(ctx.get("Nasdaq Participation Mode")) and len(selected_rows) >= max_stocks:
        target_leaders = int(globals().get("V6485_NASDAQ_LEADER_FLOOR", 3))
        target_leaders = max(2, min(target_leaders, max_stocks))
        selected_tmp = pd.DataFrame(selected_rows)
        leader_count = int(selected_tmp.apply(_v6487_is_qqq_style_leader, axis=1).sum()) if not selected_tmp.empty else 0
        if leader_count < target_leaders:
            used = {str(r.get("Ticker", "")).upper() for r in selected_rows}
            pool = scores2[~scores2["Ticker"].astype(str).str.upper().isin(used)].copy()
            if not pool.empty:
                pool = _v611_quality_sort_df(pool, rank_col).reset_index(drop=True)
                pool["Daily Rank V64.8.7"] = range(1, len(pool) + 1)
                ptech = pd.to_numeric(pool.get("Technical Health Score", 50), errors="coerce").fillna(50)
                pexit = pool.get("Technical Exit Risk", pd.Series([""] * len(pool), index=pool.index)).astype(str)
                pconv = pool.apply(_v58_simple_conviction_for_guard, axis=1)
                qqq_pool = pool[
                    pool.apply(_v6487_is_qqq_style_leader, axis=1)
                    & (pool["Daily Rank V64.8.7"] <= max(max_rank, 40))
                    & (ptech >= 52)
                    & (~pexit.isin(["High"]))
                    & (pd.to_numeric(pconv, errors="coerce").fillna(0) >= min(min_conv, 58))
                ].copy()
                for _, cand in qqq_pool.iterrows():
                    if leader_count >= target_leaders:
                        break
                    selected_tmp = pd.DataFrame(selected_rows).reset_index(drop=True)
                    non_leaders = selected_tmp[~selected_tmp.apply(_v6487_is_qqq_style_leader, axis=1)].copy()
                    if non_leaders.empty:
                        break
                    non_leaders = _v611_quality_sort_df(non_leaders, rank_col).sort_values("_v611_quality", ascending=True)
                    replaced = False
                    for remove_idx in non_leaders.index:
                        removed = selected_tmp.loc[remove_idx].copy()
                        if _v61_candidate_quality(removed, rank_col) > _v61_candidate_quality(cand, rank_col) + 15:
                            continue
                        trial = [r for i, r in enumerate(selected_rows) if i != remove_idx]
                        if _v611_add_if_allowed(trial, cand, caps, max_stocks, force=True):
                            selected_rows = trial
                            leader_count += 1
                            replaced = True
                            _v60_diag_add(
                                Decision="V64.8.7 Nasdaq Leader Floor",
                                Added=str(cand.get("Ticker", "")),
                                Removed=str(removed.get("Ticker", "")),
                                Category=_v611_canonical_sector_group(cand.get("Sector Group", "")),
                                Reason="QQQ leadership active: enforce at least 2-3 technically viable Nasdaq/Mega/Semi leaders",
                            )
                            break
                    if not replaced:
                        _v60_diag_add(Decision="V64.8.7 Nasdaq Leader Floor Blocked", Added=str(cand.get("Ticker", "")), Reason="No replaceable non-leader without violating caps/quality guard")

    # V64.8.7: if QQQ is the stronger benchmark and the stock basket is not participating,
    # reserve one slot for QQQM. This fixes the May/July failure mode where defensive winners
    # looked better in trailing rank while the benchmark rebound was the cleaner trade.
    ctx = _v61_get_context()
    preferred_qqq = str(ctx.get("Preferred Benchmark", "")).upper() == "QQQ"
    qqq_context = bool(ctx.get("Nasdaq Participation Mode")) or bool(ctx.get("QQQ Leadership Signal")) or bool(ctx.get("QQQ Thrust ReEntry Signal"))
    if preferred_qqq and len(selected_rows) >= max_stocks:
        selected_tmp = pd.DataFrame(selected_rows).reset_index(drop=True)
        has_etf = bool(selected_tmp.get("Ticker", pd.Series(dtype=str)).astype(str).str.upper().isin(BENCHMARK_ETFS).any())
        selected_bench = selected_tmp.apply(_v6487_benchmark_participation_score, axis=1) if not selected_tmp.empty else pd.Series(dtype=float)
        low_participation_basket = bool(selected_bench.mean() < (42 if qqq_context else 30)) if len(selected_bench) else True
        if not has_etf and low_participation_basket:
            used = {str(r.get("Ticker", "")).upper() for r in selected_rows}
            etf_pool = scores2[
                scores2["Ticker"].astype(str).str.upper().isin(BENCHMARK_ETFS)
                & (~scores2["Ticker"].astype(str).str.upper().isin(used))
            ].copy()
            if not etf_pool.empty:
                etf_pool = _v611_quality_sort_df(etf_pool, rank_col).reset_index(drop=True)
                etf_pool["Daily Rank V64.8.7"] = range(1, len(etf_pool) + 1)
                etf = etf_pool.iloc[0].copy()
                etf_tech = safe_number(etf.get("Technical Health Score"), 50)
                etf_score = safe_number(etf.get("Score"), 0)
                etf_mom = safe_number(etf.get("Momentum Score"), 0)
                if etf_tech >= 40 and etf_score >= 55 and etf_mom >= -8:
                    removable = selected_tmp.copy()
                    removable["Benchmark Participation Score"] = removable.apply(_v6487_benchmark_participation_score, axis=1)
                    removable = removable[
                        ~removable["Ticker"].astype(str).str.upper().isin(BENCHMARK_ETFS)
                        & (pd.to_numeric(removable["Benchmark Participation Score"], errors="coerce").fillna(0) < 35)
                    ].copy()
                    if not removable.empty:
                        removable = _v611_quality_sort_df(removable, rank_col).sort_values(
                            ["Benchmark Participation Score", "_v611_quality"], ascending=[True, True]
                        )
                        for remove_idx in removable.index:
                            removed = selected_tmp.loc[remove_idx].copy()
                            trial = [r for i, r in enumerate(selected_rows) if i != remove_idx]
                            if _v611_add_if_allowed(trial, etf, caps, max_stocks, force=True):
                                selected_rows = trial
                                _v60_diag_add(
                                    Decision="V64.8.7 QQQM Benchmark Sleeve",
                                    Added=str(etf.get("Ticker", "")),
                                    Removed=str(removed.get("Ticker", "")),
                                    Reason="Preferred benchmark is QQQ and selected basket has weak benchmark participation",
                                )
                                break

    out = pd.DataFrame(selected_rows)
    if out.empty:
        return scores2.head(max_stocks)
    out = out.head(max_stocks).reset_index(drop=True)
    out["V61.1 Structure Rule"] = "Constrained selection: hard category caps enforced before final portfolio is built"
    counts = out["Sector Group"].astype(str).value_counts().to_dict() if "Sector Group" in out.columns else {}
    _v60_diag_add(Decision="V61.1 Final Category Mix", Reason=str(counts), Selected_Tickers=", ".join(out.get("Ticker", pd.Series(dtype=str)).astype(str).tolist()))
    return out


def _v611_relative_strength_review(selected_df):
    """Flag, not automatically sell, holdings that lag market leadership despite not hitting price stop."""
    if selected_df is None or selected_df.empty:
        return selected_df
    out = selected_df.copy()
    rs = pd.to_numeric(out.get("Relative Strength vs SPY %", 0), errors="coerce").fillna(0)
    mom = pd.to_numeric(out.get("Momentum Score", 0), errors="coerce").fillna(0)
    out["V61.1 RS Review"] = np.where((rs < -8) & (mom < 0), "SELL REVIEW: lagging SPY/QQQ before price stop", "OK")
    return out

def _select_walk_forward_rows_v19_ml(scores, max_stocks, current_weights=None, active_mask=None,
                                      smart_score=65, smart_rs=-10, smart_momentum=-2,
                                      smart_max_persist_pct=85, smart_max_rank=50,
                                      entry_prices=None, current_prices=None, winner_protection=True):
    """V61.1 Smart Selection.

    Key change: the portfolio is built under category caps from the first selection step.
    This prevents the bug where a portfolio could contain 6-8 Defense/Aerospace names and only later try to repair it.
    """
    if scores is None or scores.empty:
        return pd.DataFrame(), 0
    scores = _v611_canonicalize_selection_df(_v59_apply_taxonomy_to_scores(scores.copy().reset_index(drop=True)))
    scores["Rank"] = np.arange(1, len(scores) + 1)
    rank_col = "v24 Final Score" if "v24 Final Score" in scores.columns else ("ML Adjusted Weight" if "ML Adjusted Weight" in scores.columns else "Hybrid Weight")
    scores["Protected Winner"] = False
    scores["Position Return %"] = np.nan
    scores["Protection Reason"] = ""

    persisted = []
    max_persist = int(np.floor(max_stocks * smart_max_persist_pct / 100))
    if current_weights is not None and len(current_weights) and max_persist > 0:
        held = set(current_weights.index)
        for t in held:
            if active_mask is not None and not active_mask.get(t, True):
                continue
            match = scores[scores["Ticker"].astype(str).str.upper() == str(t).upper()]
            if match.empty:
                continue
            row = match.iloc[0].copy()
            rs = safe_number(row.get("Relative Strength vs SPY %"), 0)
            mom = safe_number(row.get("Momentum Score"), 0)
            score = safe_number(row.get("Score"), 0)
            rank = safe_number(row.get("Rank"), 999)
            ml_prob = safe_number(row.get("ML Prob"), 0.5)
            pos_ret = None
            try:
                if entry_prices is not None and current_prices is not None and t in entry_prices and t in current_prices.index:
                    ep = safe_number(entry_prices.get(t), None)
                    cp = safe_number(current_prices.get(t), None)
                    if ep and cp:
                        pos_ret = (cp / ep - 1) * 100
            except Exception:
                pos_ret = None

            # Winner protection plus V61.1 Mega/AI persistence.
            protected_winner = bool(
                winner_protection
                and pos_ret is not None
                and pos_ret >= 12
                and (mom >= 5 or rs >= 8)
                and score >= max(58, smart_score - 7)
            )
            mega_or_ai_persistence = bool(
                _v61_is_recovery_or_risk_on()
                and (bool(row.get("Mega Eligible", False)) or _v611_canonical_sector_group(row.get("Sector Group")) == "Semiconductors/AI")
                and rank <= max(12, min(smart_max_rank, 65))
                and score >= max(58, smart_score - 8)
                and (mom >= -2 or rs >= -6)
            )
            ctx = _v61_get_context()
            ticker_u = str(row.get("Ticker", t)).upper()
            qqq_style = bool(_v6487_is_qqq_style_leader(row))
            tech_health = safe_number(row.get("Technical Health Score"), 50)
            exit_risk = str(row.get("Technical Exit Risk", "Normal"))
            rs_qqq_10 = safe_number(row.get("Relative Strength vs QQQ 10D %"), 0)
            rs_qqq_20 = safe_number(row.get("Relative Strength vs QQQ 20D %"), 0)
            benchmark_participation = safe_number(row.get("Benchmark Participation Score"), _v6487_benchmark_participation_score(row))
            relative_lag_exit = bool(
                (bool(ctx.get("Nasdaq Participation Mode")) or bool(ctx.get("QQQ Leadership Signal")) or bool(ctx.get("QQQ Thrust ReEntry Signal")))
                and ticker_u not in BENCHMARK_ETFS
                and benchmark_participation < 28
                and rs_qqq_10 <= -3.0
                and rs_qqq_20 <= -5.0
                and (pos_ret is None or pos_ret < 8)
            )
            nasdaq_grace = bool(
                qqq_style
                and (bool(ctx.get("Nasdaq Participation Mode")) or bool(ctx.get("QQQ Leadership Signal")) or bool(ctx.get("QQQ Thrust ReEntry Signal")) or bool(ctx.get("Micro Warning Signal")))
                and rank <= max(smart_max_rank, 80)
                and score >= max(52, smart_score - 13)
                and tech_health >= 50
                and exit_risk != "High"
                and (pos_ret is None or pos_ret > -8)
                and (mom >= -8 or rs >= -10)
            )
            if relative_lag_exit:
                row["V64.8.7 Relative Lag Risk"] = True
                row["Protection Reason"] = "V64.8.7 relative lag exit: holding trails QQQ and is not a true benchmark driver"
            if protected_winner or mega_or_ai_persistence or nasdaq_grace:
                row["Protected Winner"] = True
                if pos_ret is not None:
                    row["Position Return %"] = round(pos_ret, 2)
                row["Protection Reason"] = "V64.8.5 Nasdaq Grace" if nasdaq_grace else "Winner/Mega-AI Persistence: keep qualified leader during Recovery/Risk-On"

            keep_normal = score >= smart_score and rs >= smart_rs and mom >= smart_momentum and rank <= smart_max_rank and (ml_prob >= 0.25 or mom >= 8 or rs >= 12) and not relative_lag_exit
            keep_protected = bool(row.get("Protected Winner", False)) and rank <= max(smart_max_rank, 65) and not relative_lag_exit
            if keep_normal or keep_protected:
                persisted.append(row)
        if len(persisted) > max_persist:
            persisted = list(_v611_quality_sort_df(pd.DataFrame(persisted), rank_col).head(max_persist).to_dict("records"))

    selected_df = _v611_build_constrained_selection(scores, persisted, max_stocks, rank_col)

    # Keep the existing Mega soft-bias guard, but it now operates after hard caps and taxonomy canonicalization.
    selected_df = _v58_apply_mega_cap_quality_guard(scores, selected_df, max_stocks, rank_col)
    selected_df = _v611_canonicalize_selection_df(selected_df)
    # Final safety pass: repair any imported taxonomy/candidate issue, then flag RS laggards.
    selected_df = _v61_true_category_cap(scores, selected_df, max_stocks, rank_col)
    selected_df = _v611_relative_strength_review(selected_df)
    return selected_df.head(max_stocks).reset_index(drop=True), len(persisted)


def compute_exposure_engine(prices, as_of_date):
    """v34.1 Precision on v33 Engine.
    Goal: keep v17/v27.1 stock-selection edge, but add measured portfolio-level exposure control.
    Unlike v27.2/v27.5, this engine does NOT overreact to every dip:
    - Normal / Recovery / Risk-On: 100% exposure, 8 positions.
    - Early warning: 85% exposure, 8 positions.
    - Confirmed crash: 65% or 45% exposure depending on severity.
    - Fast recovery overrides risk-off and returns to 100% quickly.
    Debug fields explain every exposure decision.
    """
    profile = {
        "Market Strength": 50, "Exposure Regime": "Neutral", "Rotation Regime": "Neutral",
        "Target Exposure": 1.00, "Target Positions": 8,
        "Exposure Reason": "Neutral: stay invested; use stock-selection edge",
        "SPY Above 200MA": False, "QQQ Above 200MA": False,
        "SPY 3M %": None, "QQQ 3M %": None, "SPY 6M %": None, "QQQ 6M %": None,
        "SPY Drawdown %": None, "QQQ Drawdown %": None, "VIX": None,
        "VIX 5D Change %": None, "VIX 20D Change %": None,
        "SPY 5D %": None, "QQQ 5D %": None, "SPY 10D %": None, "QQQ 10D %": None,
        "Preferred Benchmark": "SPY", "Benchmark Leadership Signal": False,
        "Early Crash Signal": False, "Crash Slope Signal": False, "Severe Crash Signal": False,
        "Recovery Signal": False, "Strong Recovery Signal": False, "Risk Off Signal": False,
        "Market Cash %": 0,
        "Breadth Above MA50 %": None, "Breadth Negative 5D %": None, "Pre-Crash Breadth Signal": False,
        "Micro Warning Signal": False, "Acceleration Signal": False, "SPY 1D %": None, "QQQ 1D %": None,
        "QQQ Leadership Signal": False, "QQQ Thrust ReEntry Signal": False, "Nasdaq Participation Mode": False,
        "QQQ vs SPY 3M Spread %": None, "QQQ vs SPY 6M Spread %": None,
        "Nasdaq Participation Reason": "",
    }
    try:
        data = prices.copy(); data = data[data.index <= as_of_date]
        if data.empty:
            return profile

        def _stats(symbol):
            if symbol not in data.columns:
                return None
            s = data[symbol].dropna()
            if len(s) < 210:
                return None
            ma20 = s.rolling(20).mean().iloc[-1]
            ma50 = s.rolling(50).mean().iloc[-1]
            ma200 = s.rolling(200).mean().iloc[-1]
            def ret(n):
                return (s.iloc[-1] / s.iloc[-(n + 1)] - 1) * 100 if len(s) >= n + 1 and s.iloc[-(n + 1)] != 0 else 0
            peak = s.tail(252).cummax().iloc[-1] if len(s) >= 252 else s.cummax().iloc[-1]
            return {
                "above20": bool(s.iloc[-1] >= ma20),
                "above50": bool(s.iloc[-1] >= ma50),
                "above200": bool(s.iloc[-1] >= ma200),
                "ma50_above_200": bool(ma50 >= ma200),
                "r1d": float(ret(1)), "r3d": float(ret(3)), "r5": float(ret(5)), "r10": float(ret(10)), "r1": float(ret(21)),
                "r3": float(ret(63)), "r6": float(ret(126)),
                "dd": float((s.iloc[-1] / peak - 1) * 100 if peak else 0),
            }

        spy = _stats("SPY") or {"above20": False, "above50": False, "above200": False, "ma50_above_200": False, "r1d": 0, "r3d": 0, "r5": 0, "r10": 0, "r1": 0, "r3": 0, "r6": 0, "dd": -10}
        qqq = _stats("QQQ") or {"above20": False, "above50": False, "above200": False, "ma50_above_200": False, "r1d": 0, "r3d": 0, "r5": 0, "r10": 0, "r1": 0, "r3": 0, "r6": 0, "dd": -10}

        vix = None; vix5 = 0; vix20 = 0
        if "^VIX" in data.columns:
            v = data["^VIX"].dropna()
            if len(v) >= 22:
                vix = float(v.iloc[-1])
                vix5 = float((v.iloc[-1] / v.iloc[-6] - 1) * 100)
                vix20 = float((v.iloc[-1] / v.iloc[-21] - 1) * 100)

        # v34.1 Breadth + Micro Engine: early warning from internal market deterioration.
        breadth_above50 = None
        breadth_neg5 = None
        try:
            breadth_cols = [c for c in UNIVERSE if c in data.columns]
            vals_above = []
            vals_neg = []
            for c in breadth_cols:
                ss = data[c].dropna()
                if len(ss) >= 55 and ss.iloc[-6] != 0:
                    vals_above.append(bool(ss.iloc[-1] >= ss.rolling(50).mean().iloc[-1]))
                    vals_neg.append(bool((ss.iloc[-1] / ss.iloc[-6] - 1) * 100 < -2.0))
            if vals_above:
                breadth_above50 = float(np.mean(vals_above) * 100)
            if vals_neg:
                breadth_neg5 = float(np.mean(vals_neg) * 100)
        except Exception:
            breadth_above50 = None
            breadth_neg5 = None

        breadth_signal = bool((breadth_above50 is not None and breadth_above50 < 42) or (breadth_neg5 is not None and breadth_neg5 > 58))

        strength = 50
        strength += 12 if spy["above200"] else -10
        strength += 14 if qqq["above200"] else -10
        strength += 6 if spy["above50"] else -4
        strength += 8 if qqq["above50"] else -4
        strength += max(min(spy["r1"], 8), -8) * 0.7 + max(min(qqq["r1"], 10), -10) * 0.9
        strength += max(min(spy["r3"], 15), -15) * 0.55 + max(min(qqq["r3"], 18), -18) * 0.75
        if vix is not None:
            if vix >= 35: strength -= 18
            elif vix >= 28: strength -= 12
            elif vix >= 22: strength -= 6
            elif vix < 17: strength += 5
            if vix5 >= 25: strength -= 10
            elif vix5 <= -12: strength += 10
            if vix20 <= -18: strength += 8
        strength = int(max(0, min(100, round(strength))))
        qqq_spy_3m_spread = float(qqq["r3"] - spy["r3"])
        qqq_spy_6m_spread = float(qqq["r6"] - spy["r6"])
        qqq_leadership = bool(
            qqq["above50"] and qqq["above200"]
            and (
                (qqq["r3"] > 6 and qqq_spy_3m_spread >= 2.5)
                or (qqq["r6"] > 14 and qqq_spy_6m_spread >= 4)
                or (qqq["r1"] > 4 and qqq["r3"] > spy["r3"])
            )
            and not (breadth_signal and qqq["r5"] < 0)
            and not (vix is not None and vix >= 26)
        )

        # v34.1 Precision Layer: a small 90% brake BEFORE the full v33 early warning.
        # It is intentionally mild: it should reduce the first bite of a selloff without killing trend performance.
        micro_warning = bool(
            ((spy["r3d"] <= -2.0) or (qqq["r3d"] <= -2.6) or (spy["r1d"] <= -1.6) or (qqq["r1d"] <= -2.0))
            and ((vix is not None and vix >= 18) or vix5 >= 6 or (breadth_neg5 is not None and breadth_neg5 > 48))
            and not (spy["r5"] > 2 and qqq["r5"] > 2)
        )
        acceleration_signal = bool(
            ((spy["r1d"] <= -2.0) or (qqq["r1d"] <= -2.5))
            and ((spy["r3d"] <= -3.0) or (qqq["r3d"] <= -3.8) or vix5 >= 12)
        )

        # v34.1: v33 confirmed signals + micro/acceleration precision. It uses faster 3D/5D drops + VIX impulse + breadth deterioration.
        pre_early = bool(((spy["r3d"] <= -2.7) or (qqq["r3d"] <= -3.3) or (spy["r5"] <= -3.5) or (qqq["r5"] <= -4.2))
                         and (((vix is not None and vix >= 20) or vix5 >= 10) or breadth_signal))
        early = bool(pre_early or (((spy["r5"] <= -4) or (qqq["r5"] <= -5)) and ((vix is not None and vix >= 22) or vix5 >= 15 or breadth_signal)))
        crash = bool(((spy["r10"] <= -5) or (qqq["r10"] <= -7)) and ((vix is not None and vix >= 25) or vix5 >= 20 or breadth_signal) and (not spy["above20"] or not qqq["above20"]))
        severe = bool(((spy["r10"] <= -9) or (qqq["r10"] <= -11)) and ((vix is not None and vix >= 32) or vix5 >= 35 or (breadth_neg5 is not None and breadth_neg5 > 70)))
        risk_off = bool((vix is not None and vix >= 30) and (not spy["above50"] and not qqq["above50"])) or crash

        # Fast recovery must override crash/early-warning to avoid the v27.2/v27.5 problem: exiting well but returning too late.
        rec = bool(((vix5 <= -12) or (vix20 <= -18)) and ((spy["r5"] > 1) or (qqq["r5"] > 1) or (spy["above20"] and qqq["above20"])))
        strong_rec = bool(((vix5 <= -15) or (vix20 <= -25)) and ((spy["r1"] > 0) or (qqq["r1"] > 0)) and (spy["r5"] > 0 or qqq["r5"] > 0))
        qqq_thrust_reentry = bool(
            not severe
            and not crash
            and (
                (qqq["r1d"] >= 2.6 and qqq["r3d"] >= 3.5)
                or (qqq["r5"] >= 5.0 and qqq["r5"] >= spy["r5"] + 1.2)
                or ((vix5 <= -12 or vix20 <= -18) and qqq["r5"] >= 2.0 and qqq["r5"] > spy["r5"])
            )
            and not (vix is not None and vix >= 28)
        )
        preferred_benchmark = "QQQ" if (qqq["r1"] > spy["r1"] or qqq["r3"] > spy["r3"] or qqq["r5"] > spy["r5"] + 1.0) else "SPY"
        benchmark_leadership = bool((preferred_benchmark == "QQQ" and (qqq_leadership or qqq_thrust_reentry)) or (preferred_benchmark == "SPY" and spy["above50"] and spy["above200"]))

        exposure = 1.0
        positions = 8
        if strong_rec or qqq_thrust_reentry:
            regime, rot = "Strong Recovery", "Recovery"
            exposure, positions = 1.0, 8
            reason = "V64.8.7 recovery/thrust: restore full exposure and allow QQQ/leader sleeve before 3M trend fully confirms"
        elif qqq_leadership and strength >= 58:
            regime, rot = "QQQ Leadership", "Growth"
            exposure, positions = 1.0, 8
            reason = "V64.8.4 Nasdaq participation: QQQ leads SPY with constructive trend; tilt selection toward Mega/AI/Semis"
        elif rec:
            regime, rot = "Recovery", "Recovery"
            exposure, positions = 0.95, 8
            reason = "Fast recovery: restore 95% exposure quickly; avoid missing rebound"
        elif severe:
            regime, rot = "Severe Crash", "Risk-Off"
            exposure, positions = 0.20, 8
            reason = "v34.1 Panic: hard exposure cut to 20%; cash buffer forced until recovery trigger"
        elif crash:
            regime, rot = "Crash", "Risk-Off"
            exposure, positions = 0.45, 8
            reason = "v34.1 Crash: hard exposure cut to 45%; event-based de-risking active"
        elif early or acceleration_signal:
            regime, rot = "Early Warning", "Risk-Off"
            exposure, positions = 0.80, 8
            reason = "v34.1 Early/Acceleration: trim to 80% before MA50 lag"
        elif micro_warning:
            regime, rot = "Micro Warning", "Risk-Off"
            exposure, positions = 0.90, 8
            reason = "v34.1 Micro warning: mild 90% exposure brake before full early-crash confirmation"
        elif strength >= 70:
            regime, rot = "Risk-On Trend", "Risk-On"
            exposure, positions = 1.0, 8
            reason = "Strong trend: full exposure; stock selection and winner protection dominate"
        elif strength >= 50:
            regime, rot = "Constructive / Neutral", "Neutral"
            exposure, positions = 1.0, 8
            reason = "Constructive market: full exposure with balanced sector selection"
        else:
            regime, rot = "Weak Market", "Risk-Off"
            exposure, positions = 0.85, 8
            reason = "Weak but not crash: small cash buffer; avoid over-defensive behavior"

        profile.update({
            "Market Strength": strength, "Exposure Regime": regime, "Rotation Regime": rot,
            "Target Exposure": round(exposure, 3), "Target Positions": positions,
            "Exposure Reason": reason,
            "SPY Above 200MA": bool(spy["above200"]), "QQQ Above 200MA": bool(qqq["above200"]),
            "Preferred Benchmark": preferred_benchmark,
            "Benchmark Leadership Signal": benchmark_leadership,
            "SPY 1D %": round(spy["r1d"], 2), "QQQ 1D %": round(qqq["r1d"], 2),
            "SPY 5D %": round(spy["r5"], 2), "QQQ 5D %": round(qqq["r5"], 2),
            "SPY 3D %": round(spy["r3d"], 2), "QQQ 3D %": round(qqq["r3d"], 2),
            "SPY 10D %": round(spy["r10"], 2), "QQQ 10D %": round(qqq["r10"], 2),
            "SPY 3M %": round(spy["r3"], 2), "QQQ 3M %": round(qqq["r3"], 2),
            "SPY 6M %": round(spy["r6"], 2), "QQQ 6M %": round(qqq["r6"], 2),
            "SPY Drawdown %": round(spy["dd"], 2), "QQQ Drawdown %": round(qqq["dd"], 2),
            "VIX": round(vix, 2) if vix is not None else None,
            "VIX 5D Change %": round(vix5, 2), "VIX 20D Change %": round(vix20, 2),
            "Early Crash Signal": early, "Crash Slope Signal": crash, "Severe Crash Signal": severe,
            "Recovery Signal": rec or strong_rec, "Strong Recovery Signal": strong_rec,
            "Risk Off Signal": risk_off,
            "Market Cash %": round((1 - exposure) * 100, 1),
            "Breadth Above MA50 %": round(breadth_above50, 1) if breadth_above50 is not None else None,
            "Breadth Negative 5D %": round(breadth_neg5, 1) if breadth_neg5 is not None else None,
            "Pre-Crash Breadth Signal": breadth_signal,
            "Micro Warning Signal": micro_warning, "Acceleration Signal": acceleration_signal,
            "QQQ Leadership Signal": qqq_leadership,
            "QQQ Thrust ReEntry Signal": qqq_thrust_reentry,
            "Nasdaq Participation Mode": bool((qqq_leadership or qqq_thrust_reentry) and not (crash or severe)),
            "QQQ vs SPY 3M Spread %": round(qqq_spy_3m_spread, 2),
            "QQQ vs SPY 6M Spread %": round(qqq_spy_6m_spread, 2),
            "Nasdaq Participation Reason": "QQQ leadership/thrust supports true benchmark drivers or QQQM sleeve" if (qqq_leadership or qqq_thrust_reentry) else "",
        })
        return profile
    except Exception:
        return profile


def _v6484_apply_nasdaq_participation_overlay(scores, exposure_profile=None):
    """V64.8.4: reduce QQQ underparticipation in strong Nasdaq-led markets.

    This is a ranking overlay, not a hard buy rule. It nudges Mega/AI/Semis higher
    and pushes weak Defense lower only when QQQ leadership is confirmed by the
    market engine.
    """
    if scores is None or scores.empty:
        return scores
    out = scores.copy()
    profile = exposure_profile or {}
    nasdaq_mode = bool(profile.get("Nasdaq Participation Mode")) or str(profile.get("Rotation Regime", "")).lower() == "growth"
    out["V64.8.4 Nasdaq Mode"] = bool(nasdaq_mode)
    out["V64.8.4 Nasdaq Boost"] = 0.0
    out["V64.8.4 Defense Penalty"] = 0.0
    out["V64.8.4 Participation Note"] = ""
    if not nasdaq_mode:
        return out

    sector = out.get("Sector Group", pd.Series([""] * len(out), index=out.index)).astype(str)
    ticker = out.get("Ticker", pd.Series([""] * len(out), index=out.index)).astype(str).str.upper()
    mom = pd.to_numeric(out.get("Momentum Score", 0), errors="coerce").fillna(0)
    rs = pd.to_numeric(out.get("Relative Strength vs SPY %", 0), errors="coerce").fillna(0)
    score = pd.to_numeric(out.get("Score", 0), errors="coerce").fillna(0)

    mega = sector.eq("Mega Cap Quality") | out.get("Mega Eligible", pd.Series(False, index=out.index)).fillna(False).astype(bool)
    semi = sector.eq("Semiconductors/AI")
    qqq_growth = ticker.isin(["NVDA", "AMD", "AVGO", "MSFT", "META", "GOOGL", "AMZN", "AAPL", "TSLA", "NFLX", "CRWD", "ARM", "SMCI"])
    leadership_quality = (mom >= 5) | (rs >= 8) | (score >= 75)
    boost_mask = (mega | semi | qqq_growth) & leadership_quality
    out.loc[boost_mask, "V64.8.4 Nasdaq Boost"] = np.clip(5.0 + mom.loc[boost_mask].clip(lower=0, upper=30) * 0.16 + rs.loc[boost_mask].clip(lower=0, upper=30) * 0.12, 5.0, 12.0)

    defense = sector.eq("Defense/Aerospace") | ticker.isin(DEFENSE_AEROSPACE)
    weak_defense = defense & (rs < 6) & (mom < 6)
    out.loc[weak_defense, "V64.8.4 Defense Penalty"] = np.clip(3.0 + (6 - rs.loc[weak_defense]).clip(lower=0, upper=12) * 0.28, 3.0, 7.0)

    out["V64.8.4 Participation Note"] = np.where(
        boost_mask,
        "Nasdaq leadership: boosted Mega/AI/Semi participation candidate",
        np.where(weak_defense, "Nasdaq leadership: Defense de-prioritized unless RS/momentum improves", ""),
    )
    for col in ["ML Adjusted Weight", "v24 Final Score", "Hybrid Weight"]:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0) + out["V64.8.4 Nasdaq Boost"] - out["V64.8.4 Defense Penalty"]
    return out


def _v6485_apply_technical_overlay(scores, exposure_profile=None):
    """V64.8.5 technical overlay for cleaner entries, exits and recovery rotation."""
    if scores is None or scores.empty:
        return scores
    out = scores.copy()
    profile = exposure_profile or {}
    nasdaq_mode = bool(profile.get("Nasdaq Participation Mode")) or bool(profile.get("QQQ Leadership Signal"))
    weak_market = str(profile.get("Exposure Regime", "")).lower() in ["weak market", "early warning", "micro warning"] or bool(profile.get("Micro Warning Signal"))
    out["V64.8.5 Technical Boost"] = 0.0
    out["V64.8.5 Technical Penalty"] = 0.0
    out["V64.8.5 Nasdaq Tech Boost"] = 0.0
    out["V64.8.5 Technical Note"] = ""

    tech = pd.to_numeric(out.get("Technical Health Score", 50), errors="coerce").fillna(50)
    rs = pd.to_numeric(out.get("Relative Strength vs SPY %", 0), errors="coerce").fillna(0)
    mom = pd.to_numeric(out.get("Momentum Score", 0), errors="coerce").fillna(0)
    sector = out.get("Sector Group", pd.Series([""] * len(out), index=out.index)).astype(str)
    ticker = out.get("Ticker", pd.Series([""] * len(out), index=out.index)).astype(str).str.upper()
    qqq_like = (
        sector.isin(["Semiconductors/AI", "Mega Cap Quality", "Cloud Software / High Beta"])
        | ticker.isin(["NVDA", "AMD", "AVGO", "MSFT", "META", "GOOGL", "AMZN", "AAPL", "TSLA", "NFLX", "CRWD", "ARM", "SMCI", "KLAC", "AMAT", "LRCX"])
        | out.get("Mega Eligible", pd.Series(False, index=out.index)).fillna(False).astype(bool)
    )
    healthy = tech >= 72
    caution = out.get("Technical Entry Gate", pd.Series([""] * len(out), index=out.index)).astype(str).eq("Caution")
    blocked = out.get("Technical Entry Gate", pd.Series([""] * len(out), index=out.index)).astype(str).eq("Blocked")
    exit_risk = out.get("Technical Exit Risk", pd.Series([""] * len(out), index=out.index)).astype(str).isin(["Reduce Review", "High"])
    extended = out.get("Entry Extended", pd.Series(False, index=out.index)).fillna(False).astype(bool)

    out.loc[healthy, "V64.8.5 Technical Boost"] = np.clip((tech.loc[healthy] - 68) * 0.18, 1.0, 5.0)
    out.loc[caution, "V64.8.5 Technical Penalty"] = np.maximum(out.loc[caution, "V64.8.5 Technical Penalty"], 2.0)
    out.loc[blocked, "V64.8.5 Technical Penalty"] = np.maximum(out.loc[blocked, "V64.8.5 Technical Penalty"], 6.0)
    out.loc[exit_risk, "V64.8.5 Technical Penalty"] = np.maximum(out.loc[exit_risk, "V64.8.5 Technical Penalty"], 5.0 if not weak_market else 8.0)
    out.loc[extended, "V64.8.5 Technical Penalty"] = np.maximum(out.loc[extended, "V64.8.5 Technical Penalty"], 2.5)

    nasdaq_tech = nasdaq_mode & qqq_like & (tech >= 62) & ((rs >= 3) | (mom >= 4))
    out.loc[nasdaq_tech, "V64.8.5 Nasdaq Tech Boost"] = np.clip(2.0 + (tech.loc[nasdaq_tech] - 62) * 0.10 + rs.loc[nasdaq_tech].clip(lower=0, upper=20) * 0.06, 2.0, 6.0)

    out["V64.8.5 Technical Note"] = np.where(
        nasdaq_tech,
        "Nasdaq/technical participation: healthy QQQ-style setup",
        np.where(
            blocked | exit_risk,
            "Technical risk: MA/MACD/RS damage requires lower priority or exit review",
            np.where(extended, "Entry risk: RSI/MA50 extension, avoid chasing", np.where(healthy, "Healthy technical trend", "")),
        ),
    )
    adj = out["V64.8.5 Technical Boost"] + out["V64.8.5 Nasdaq Tech Boost"] - out["V64.8.5 Technical Penalty"]
    for col in ["ML Adjusted Weight", "v24 Final Score", "Hybrid Weight"]:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0) + adj
    return out


def _v6487_apply_benchmark_profit_overlay(scores, exposure_profile=None):
    """V64.8.7: treat QQQ participation as an investable opportunity, not only a benchmark to beat."""
    if scores is None or scores.empty:
        return scores
    out = _v611_canonicalize_selection_df(_v59_apply_taxonomy_to_scores(scores.copy()))
    profile = exposure_profile or {}
    nasdaq_mode = bool(profile.get("Nasdaq Participation Mode")) or bool(profile.get("QQQ Thrust ReEntry Signal")) or bool(profile.get("QQQ Leadership Signal"))
    preferred = str(profile.get("Preferred Benchmark", "SPY") or "SPY").upper()
    out["Preferred Benchmark"] = preferred
    out["Benchmark Participation Score"] = out.apply(_v6487_benchmark_participation_score, axis=1)
    out["V64.8.7 Benchmark Boost"] = 0.0
    out["V64.8.7 Relative Lag Penalty"] = 0.0
    out["V64.8.7 ETF Sleeve Candidate"] = False
    out["V64.8.7 Benchmark Note"] = ""

    ticker = out.get("Ticker", pd.Series([""] * len(out), index=out.index)).astype(str).str.upper()
    tech = pd.to_numeric(out.get("Technical Health Score", 50), errors="coerce").fillna(50)
    mom = pd.to_numeric(out.get("Momentum Score", 0), errors="coerce").fillna(0)
    rs_spy = pd.to_numeric(out.get("Relative Strength vs SPY %", 0), errors="coerce").fillna(0)
    rs_qqq_10 = pd.to_numeric(out.get("Relative Strength vs QQQ 10D %", 0), errors="coerce").fillna(0)
    rs_qqq_20 = pd.to_numeric(out.get("Relative Strength vs QQQ 20D %", 0), errors="coerce").fillna(0)
    bench_score = pd.to_numeric(out["Benchmark Participation Score"], errors="coerce").fillna(0)
    exit_high = out.get("Technical Exit Risk", pd.Series([""] * len(out), index=out.index)).astype(str).eq("High")

    if nasdaq_mode or preferred == "QQQ":
        true_leader = (bench_score >= 38) & (tech >= 50) & (~exit_high)
        out.loc[true_leader, "V64.8.7 Benchmark Boost"] = np.clip(
            3.0 + (bench_score.loc[true_leader] - 35) * 0.12 + mom.loc[true_leader].clip(lower=0, upper=30) * 0.08 + rs_qqq_20.loc[true_leader].clip(lower=0, upper=12) * 0.18,
            3.0, 16.0
        )
        etf_mask = ticker.isin(BENCHMARK_ETFS) & (tech >= 50) & (mom >= -4)
        out.loc[etf_mask, "V64.8.7 ETF Sleeve Candidate"] = True
        out.loc[etf_mask, "V64.8.7 Benchmark Boost"] = np.maximum(out.loc[etf_mask, "V64.8.7 Benchmark Boost"], 12.0)

        low_participation = (bench_score < 22) & (rs_qqq_10 <= -2.5) & (rs_qqq_20 <= -4.0)
        out.loc[low_participation, "V64.8.7 Relative Lag Penalty"] = np.clip(
            2.0 + (-rs_qqq_20.loc[low_participation]).clip(lower=0, upper=15) * 0.45,
            2.0, 9.0
        )
        out["V64.8.7 Benchmark Note"] = np.where(
            etf_mask,
            "QQQ/QQQM sleeve allowed: benchmark itself is attractive versus available stock picks",
            np.where(true_leader, "True QQQ participation candidate", np.where(low_participation, "Relative lag vs QQQ: lower priority / exit review", "")),
        )

    adj = out["V64.8.7 Benchmark Boost"] - out["V64.8.7 Relative Lag Penalty"]
    for col in ["ML Adjusted Weight", "v24 Final Score", "Hybrid Weight"]:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0) + adj
    return out


def _v6487_score_floor_with_benchmark_etf(scores, score_floor, exposure_profile=None):
    if scores is None or scores.empty:
        return scores
    return scores[pd.to_numeric(scores.get("Score", 0), errors="coerce").fillna(0) >= float(score_floor)].copy()


def compute_sector_momentum_score_from_prices(prices, ticker_list, as_of_date):
    """v27.5 helper: sector/bucket momentum proxy from available tickers.
    Returns 0-100 based on 3M/6M average return, RS vs SPY and % above MA50.
    Kept intentionally soft to avoid hard sector blacklists.
    """
    try:
        data = prices[prices.index <= as_of_date].copy()
        if data.empty or "SPY" not in data.columns:
            return 50
        spy = data["SPY"].dropna()
        if len(spy) < 64:
            return 50
        spy_3m = (spy.iloc[-1] / spy.iloc[-64] - 1) * 100
        vals=[]; above=0; count=0
        for t in ticker_list:
            if t not in data.columns: continue
            s=data[t].dropna()
            if len(s)<127: continue
            r3=(s.iloc[-1]/s.iloc[-64]-1)*100
            r6=(s.iloc[-1]/s.iloc[-127]-1)*100
            ma50=s.rolling(50).mean().iloc[-1]
            above += 1 if s.iloc[-1] >= ma50 else 0
            count += 1
            vals.append(0.45*r3 + 0.35*r6 + 0.20*(r3-spy_3m))
        if not vals:
            return 50
        breadth = above / max(count,1) * 100
        raw = 50 + np.nanmean(vals)*0.8 + (breadth-50)*0.25
        return int(max(0, min(100, round(raw))))
    except Exception:
        return 50

def walk_forward_v19_ml_selection(initial_amount=50000, period="3y", rebalance="M", min_stocks=8, max_stocks=10,
                                  max_sector_weight=35, satellite_weight=10, selection_mode="v34.1 Precision on v33",
                                  stop_loss_threshold=0.14, ml_threshold=0.45, min_train_samples=35,
                                  use_sklearn=True, smart_score=65, smart_rs=-10, smart_momentum=-2,
                                  smart_max_persist_pct=85, smart_max_rank=50, train_window_days=420,
                                  success_threshold=4.0, failure_threshold=-4.0,
                                  transaction_discipline=False, monthly_action_limit=None):
    """v19 = v17 Turnover Control + a small walk-forward ML probability layer."""
    if monthly_action_limit is None:
        monthly_action_limit = int(globals().get("V6489_MONTHLY_ACTION_LIMIT", 10))
    prices = download_prices(UNIVERSE + ["SPY", "QQQ", "^VIX"], period=period)
    if prices.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    stock_prices = prices[[c for c in UNIVERSE if c in prices.columns]].dropna(how="all")
    dates = stock_prices.index
    if len(dates) < 300:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), {}, {}

    rebalance_dates = pd.date_range(dates.min() + pd.Timedelta(days=365), dates.max(), freq=('ME' if rebalance == 'M' else rebalance))
    rebalance_dates = [dates[dates <= d][-1] for d in rebalance_dates if len(dates[dates <= d]) > 0]
    rebalance_dates = sorted(list(dict.fromkeys(rebalance_dates)))

    value = initial_amount
    portfolio_values, rebalance_rows, stop_rows, vix_rows = [], [], [], []
    ml_train_rows, ml_candidate_rows = [], []
    pending_features = []
    pending_date = None

    current_weights = None
    current_selection_rows = pd.DataFrame()
    prev_tickers = set()
    entry_prices = {}
    active_mask = {}
    current_exposure_target = 1.0
    current_exposure_profile = {}
    last_forced_rebalance_date = None
    pending_transaction_cost = 0.0
    total_transaction_cost = 0.0
    monthly_action_counts = {}

    for date in dates:
        vix_adapt_day = compute_vix_adaptive_from_prices(prices, date)
        if vix_adapt_day.get("VIX Warning") or vix_adapt_day.get("Recovery Signal"):
            vix_rows.append({"Period": period, "Mode": selection_mode, "Date": date, **vix_adapt_day})

        # v33: event-based early crash execution. Do not wait for the monthly rebalance when the market breaks.
        event_profile = compute_exposure_engine(prices, date) if ("v33" in str(selection_mode).lower() or "v34" in str(selection_mode).lower()) else {}
        event_signal = False
        if ("v33" in str(selection_mode).lower() or "v34" in str(selection_mode).lower()) and current_weights is not None:
            event_signal = bool(event_profile.get("Micro Warning Signal") or event_profile.get("Acceleration Signal") or event_profile.get("Early Crash Signal") or event_profile.get("Crash Slope Signal") or event_profile.get("Severe Crash Signal") or event_profile.get("Strong Recovery Signal") or event_profile.get("QQQ Thrust ReEntry Signal"))
            # avoid daily churn: allow forced rebalance only once every 7 trading days
            if last_forced_rebalance_date is not None:
                try:
                    recent_days = len(dates[(dates > last_forced_rebalance_date) & (dates <= date)])
                    if recent_days < 7:
                        event_signal = False
                except Exception:
                    pass

        if date in rebalance_dates or current_weights is None or event_signal:
            if event_signal:
                last_forced_rebalance_date = date
            # Complete labels for the previous rebalance selections: return from pending_date to current date.
            if pending_features and pending_date is not None:
                for fr in pending_features:
                    t = fr.get("Ticker")
                    if t in stock_prices.columns and pending_date in stock_prices.index and date in stock_prices.index:
                        start_px = stock_prices.loc[pending_date, t]
                        end_px = stock_prices.loc[date, t]
                        if pd.notna(start_px) and pd.notna(end_px) and start_px != 0:
                            fwd_ret = (end_px / start_px - 1) * 100
                            rr = fr.copy()
                            rr["Exit Date"] = date
                            rr["Forward Return %"] = round(float(fwd_ret), 2)
                            rr["Label Type"] = "Neutral / ignored"
                            if fwd_ret >= success_threshold:
                                rr["Label"] = 1
                                rr["Label Type"] = "Success"
                                ml_train_rows.append(rr)
                            elif fwd_ret <= failure_threshold:
                                rr["Label"] = 0
                                rr["Label Type"] = "Failure"
                                ml_train_rows.append(rr)
                            # Neutral trades are intentionally ignored to reduce noise.

            adj_sat = max(0, min(20, satellite_weight * safe_number(vix_adapt_day.get("Satellite Multiplier"), 1.0)))
            exposure_profile = compute_exposure_engine(prices, date)
            globals()["CURRENT_ROTATION_PROFILE"] = exposure_profile
            if any(tag in str(selection_mode).lower() for tag in ["v27.2", "v27.3", "v27.4", "v27.5", "v28", "v31", "v32", "v33", "v34"]):
                dynamic_max_stocks = int(min(max_stocks, max(2, exposure_profile.get("Target Positions", max_stocks))))
                dynamic_min_stocks = int(min(min_stocks, dynamic_max_stocks))
                current_exposure_target = float(exposure_profile.get("Target Exposure", 1.0))
                current_exposure_profile = exposure_profile.copy()
            else:
                dynamic_max_stocks = max_stocks
                dynamic_min_stocks = min_stocks
                current_exposure_target = 1.0
                current_exposure_profile = {}
            scores = compute_walk_forward_scores(prices, date)
            candidates_raw = len(scores)
            candidates_after_score = 0
            candidates_after_rs = 0
            model_status = "No model"

            if not scores.empty:
                threshold_adjustment = safe_number(vix_adapt_day.get("Threshold Adjustment"), 0)
                effective_score_floor = int(round(55 + safe_number(vix_adapt_day.get("Score Bump"), 0) + threshold_adjustment))
                effective_rs_floor = -15 + int(round(safe_number(vix_adapt_day.get("RS Floor Bump"), 0) + threshold_adjustment))

                scores = scores[scores["Score"] >= effective_score_floor].copy()
                candidates_after_score = len(scores)
                if "Relative Strength vs SPY %" in scores.columns:
                    scores = scores[(scores["Relative Strength vs SPY %"].isna()) | (scores["Relative Strength vs SPY %"] >= effective_rs_floor)]
                candidates_after_rs = len(scores)

                if vix_adapt_day.get("VIX Warning") and not scores.empty:
                    scores["Hybrid Weight"] = scores["Hybrid Weight"] - (scores["Volatility %"].fillna(30) - 25).clip(lower=0) * 0.10
                if vix_adapt_day.get("Recovery Signal") and not scores.empty:
                    scores["Hybrid Weight"] = scores["Hybrid Weight"] + scores["Momentum Score"].fillna(0).clip(lower=0, upper=30) * 0.08
                    scores["Hybrid Weight"] = scores["Hybrid Weight"] + scores["Relative Strength vs SPY %"].fillna(0).clip(lower=0, upper=25) * 0.05

                scores = scores.sort_values(["Score", "Hybrid Weight", "Momentum Score"], ascending=[False, False, False]).head(50)
                scores, model_status, train_df_now = _v19_apply_ml_layer(
                    scores, ml_train_rows, ml_threshold=ml_threshold, min_train_samples=min_train_samples, use_sklearn=use_sklearn,
                    current_date=date, train_window_days=train_window_days, vix_context=vix_adapt_day
                )
                if ("v24" in str(selection_mode).lower()) or ("v28" in str(selection_mode).lower()) or ("v31" in str(selection_mode).lower()) or ("v33" in str(selection_mode).lower()):
                    scores = _v24_apply_sector_intelligence(scores)
                    rank_col_for_sort = "v24 Final Score"
                    scores = _v6484_apply_nasdaq_participation_overlay(scores, current_exposure_profile)
                    scores = _v6485_apply_technical_overlay(scores, current_exposure_profile)
                    scores = _v6487_apply_benchmark_profit_overlay(scores, current_exposure_profile)
                    model_status = str(model_status) + " | v34.1 Precision Layer on v33 + VIX Debug active | V64.8.4 Nasdaq Participation Overlay active | V64.8.5 Technical Health active | V64.8.7 Benchmark Profit/QQQM sleeve active"
                else:
                    rank_col_for_sort = "ML Adjusted Weight"
                    scores = _v6484_apply_nasdaq_participation_overlay(scores, current_exposure_profile)
                    scores = _v6485_apply_technical_overlay(scores, current_exposure_profile)
                    scores = _v6487_apply_benchmark_profit_overlay(scores, current_exposure_profile)
                scores = scores.sort_values([rank_col_for_sort, "Score", "Momentum Score"], ascending=[False, False, False]).head(45)

                # Candidate diagnostics for later display. In v24 these are written after selection so every row says selected/rejected.
                diag_cols = ["Ticker", "Stock Type", "Sector Group", "Rotation Regime", "Score", "Momentum Score", "5D Return %", "10D Return %", "20D Return %", "Relative Strength vs SPY %", "Relative Strength vs QQQ 5D %", "Relative Strength vs QQQ 10D %", "Relative Strength vs QQQ 20D %", "Benchmark Participation Score", "Preferred Benchmark", "V64.8.7 Benchmark Boost", "V64.8.7 Relative Lag Penalty", "V64.8.7 ETF Sleeve Candidate", "V64.8.7 Benchmark Note", "Volatility %", "Max Drawdown %", "Technical Health Score", "Technical Entry Gate", "Technical Exit Risk", "Price vs MA50 %", "Price vs MA150 %", "MA50 Slope 20D %", "RSI", "MACD Histogram", "MACD Rising", "Entry Extended", "Technical Notes", "V64.8.5 Technical Boost", "V64.8.5 Technical Penalty", "V64.8.5 Nasdaq Tech Boost", "V64.8.5 Technical Note", "Hybrid Weight", "ML Prob", "ML Adjusted Weight", "v24 Final Score", "v24 Decision Pressure", "Sector Intelligence Bonus", "Sector Intelligence Penalty", "Sector Decision Notes", "V64.8.4 Nasdaq Mode", "V64.8.4 Nasdaq Boost", "V64.8.4 Defense Penalty", "V64.8.4 Participation Note", "ML Decision", "Penalty Reason", "Heuristic Prob", "RF Prob", "Heuristic Logit", "Quality Component", "Momentum Component", "Risk Component", "Bucket Component", "History Component", "VIX Component", "Hist_Trades", "Hist_Win_Rate", "Hist_Avg_Return", "Loser Penalty", "Soft ML Penalty", "Momentum Override", "Momentum Bonus", "Sector Aware Bonus", "VIX", "VIX 5D Change %", "VIX 20D Change %", "VIX Warning", "Recovery Signal", "Protected Winner", "Position Return %", "Protection Reason"]
                if ("v24" not in str(selection_mode).lower()) and ("v28" not in str(selection_mode).lower()) and ("v31" not in str(selection_mode).lower()) and ("v32" not in str(selection_mode).lower()) and ("v33" not in str(selection_mode).lower()) and ("v34" not in str(selection_mode).lower()):
                    for _, cr in scores.head(45).iterrows():
                        d = {c: cr.get(c) for c in diag_cols if c in scores.columns}
                        d.update({"Period": period, "Mode": selection_mode, "Date": date, "Model Status": model_status})
                        ml_candidate_rows.append(d)

                globals()["V58_CURRENT_REBALANCE_DATE"] = date
                globals()["V58_CURRENT_SELECTION_MODE"] = selection_mode
                globals()["V61_CURRENT_VIX_CONTEXT"] = {
                    "VIX": vix_adapt_day.get("VIX"),
                    "VIX Warning": bool(vix_adapt_day.get("VIX Warning")),
                    "Recovery Signal": bool(vix_adapt_day.get("Recovery Signal")),
                    "Exposure Regime": current_exposure_profile.get("Exposure Regime"),
                    "Rotation Regime": current_exposure_profile.get("Rotation Regime"),
                    "Market Strength": current_exposure_profile.get("Market Strength"),
                    "Nasdaq Participation Mode": bool(current_exposure_profile.get("Nasdaq Participation Mode")),
                    "QQQ Leadership Signal": bool(current_exposure_profile.get("QQQ Leadership Signal")),
                    "QQQ Thrust ReEntry Signal": bool(current_exposure_profile.get("QQQ Thrust ReEntry Signal")),
                    "Preferred Benchmark": current_exposure_profile.get("Preferred Benchmark"),
                    "QQQ 1D %": current_exposure_profile.get("QQQ 1D %"),
                    "SPY 1D %": current_exposure_profile.get("SPY 1D %"),
                }
                sel, persisted_count = _select_walk_forward_rows_v19_ml(
                    scores, dynamic_max_stocks, current_weights=current_weights, active_mask=active_mask,
                    smart_score=smart_score, smart_rs=smart_rs, smart_momentum=smart_momentum,
                    smart_max_persist_pct=smart_max_persist_pct, smart_max_rank=smart_max_rank,
                    entry_prices=entry_prices, current_prices=stock_prices.loc[date] if date in stock_prices.index else None,
                    winner_protection=("v27" in str(selection_mode).lower())
                )
                discipline_info = {
                    "Transaction Discipline Active": False,
                    "Turnover Before Discipline": None,
                    "Turnover After Discipline": None,
                    "Month Actions Before": 0,
                    "Month Actions After": 0,
                    "Deferred Added Tickers": "",
                    "Preserved Tickers": "",
                    "Budget Exempt": current_weights is None,
                }
                if transaction_discipline and sel is not None and not sel.empty:
                    sel, discipline_info = _v6489_apply_research_turnover_discipline(
                        sel, scores, prev_tickers, date, monthly_action_counts,
                        monthly_action_limit=monthly_action_limit,
                        initial_build=(current_weights is None or not prev_tickers),
                        previous_selection=current_selection_rows,
                    )

                if not sel.empty:
                    audit_mode = any(tag in str(selection_mode).lower() for tag in ["v24", "v28", "v31", "v32", "v33", "v34"])
                    if audit_mode:
                        selected_set_dbg = set(sel["Ticker"].astype(str).str.upper().tolist())
                        for rank_i, (_, cr) in enumerate(scores.head(45).iterrows(), start=1):
                            d = {c: cr.get(c) for c in diag_cols if c in scores.columns}
                            is_selected_dbg = str(cr.get("Ticker")).upper() in selected_set_dbg
                            d.update({
                                "Period": period,
                                "Mode": selection_mode,
                                "Date": date,
                                "Candidate Rank": rank_i,
                                "Selected": bool(is_selected_dbg),
                                "Decision Status": "Selected" if is_selected_dbg else "Rejected",
                                "Decision Explanation": _v24_decision_explanation(cr, selected=is_selected_dbg),
                                "Model Status": model_status,
                            })
                            ml_candidate_rows.append(d)
                    sel["Sleeve"] = sel["Stock Type"].apply(lambda x: "Satellite" if x in ["Defense", "Opportunistic"] else "Core")
                    sat_mask = sel["Sleeve"] == "Satellite"
                    core_mask = ~sat_mask
                    weight_col = "v24 Final Score" if "v24 Final Score" in sel.columns else ("ML Adjusted Weight" if "ML Adjusted Weight" in sel.columns else "Hybrid Weight")
                    sel["Weight"] = 0.0
                    if core_mask.sum() > 0:
                        sel.loc[core_mask, "Weight"] = sel.loc[core_mask, weight_col] / sel.loc[core_mask, weight_col].sum() * (100 - adj_sat)
                    if sat_mask.sum() > 0:
                        sel.loc[sat_mask, "Weight"] = sel.loc[sat_mask, weight_col] / sel.loc[sat_mask, weight_col].sum() * adj_sat
                    sel["Weight"] = sel["Weight"].clip(lower=3, upper=16)
                    sel["Weight"] = sel["Weight"] / sel["Weight"].sum()
                    etf_weight_mask = sel["Ticker"].astype(str).str.upper().isin(BENCHMARK_ETFS)
                    if etf_weight_mask.any() and str(current_exposure_profile.get("Preferred Benchmark", "")).upper() == "QQQ":
                        target_etf_weight = 0.26 if (current_exposure_profile.get("QQQ Thrust ReEntry Signal") or current_exposure_profile.get("Nasdaq Participation Mode")) else 0.22
                        target_etf_weight = float(np.clip(target_etf_weight, 0.16, 0.28))
                        rest_mask = ~etf_weight_mask
                        rest_sum = float(sel.loc[rest_mask, "Weight"].sum())
                        sel.loc[etf_weight_mask, "Weight"] = target_etf_weight / max(int(etf_weight_mask.sum()), 1)
                        if rest_sum > 0:
                            sel.loc[rest_mask, "Weight"] = sel.loc[rest_mask, "Weight"] / rest_sum * (1 - target_etf_weight)
                        sel["Weight"] = sel["Weight"] / sel["Weight"].sum()

                    new_tickers = set(sel["Ticker"].tolist())
                    added = sorted(list(new_tickers - prev_tickers))
                    removed = sorted(list(prev_tickers - new_tickers))
                    turnover = len(added) + len(removed)
                    if transaction_discipline and not bool(discipline_info.get("Budget Exempt", False)):
                        month_key = pd.to_datetime(date).strftime("%Y-%m")
                        monthly_action_counts[month_key] = int(monthly_action_counts.get(month_key, 0)) + int(turnover)

                    prev_weights_for_cost = current_weights.copy() if current_weights is not None and len(current_weights) else pd.Series(dtype=float)
                    new_weights_for_cost = sel.set_index("Ticker")["Weight"]
                    union_weights = prev_weights_for_cost.index.union(new_weights_for_cost.index)
                    traded_fraction = float(
                        (new_weights_for_cost.reindex(union_weights, fill_value=0.0) - prev_weights_for_cost.reindex(union_weights, fill_value=0.0)).abs().sum()
                    )
                    transaction_cost_bps = float(globals().get("V6487_TRANSACTION_COST_BPS", 5.0))
                    transaction_cost = float(value * traded_fraction * transaction_cost_bps / 10000.0)
                    pending_transaction_cost += transaction_cost
                    total_transaction_cost += transaction_cost

                    current_weights = new_weights_for_cost
                    current_selection_rows = sel.copy()
                    new_entry_prices = {}
                    for t in current_weights.index:
                        if t in entry_prices and t in prev_tickers and active_mask.get(t, True):
                            new_entry_prices[t] = entry_prices[t]
                        elif t in stock_prices.columns and pd.notna(stock_prices.loc[date, t]):
                            new_entry_prices[t] = stock_prices.loc[date, t]
                    entry_prices = new_entry_prices
                    active_mask = {t: True for t in current_weights.index}

                    rebalance_rows.append({
                        "Period": period,
                        "Mode": selection_mode,
                        "Date": date,
                        "Tickers": ", ".join(current_weights.index.tolist()),
                        "Selected Count": len(current_weights),
                        "Persisted Count": persisted_count,
                        "Added Count": len(added),
                        "Removed Count": len(removed),
                        "Turnover Count": turnover,
                        **discipline_info,
                        "Monthly Action Limit": int(monthly_action_limit) if transaction_discipline else None,
                        "Estimated Trade Fraction": round(traded_fraction, 4),
                        "Transaction Cost Bps": round(transaction_cost_bps, 2),
                        "Estimated Transaction Cost $": round(transaction_cost, 2),
                        "Added Tickers": ", ".join(added),
                        "Removed Tickers": ", ".join(removed),
                        "Candidates Raw": candidates_raw,
                        "Candidates After Score": candidates_after_score,
                        "Candidates After RS": candidates_after_rs,
                        "Effective Score Floor": effective_score_floor,
                        "Effective RS Floor": effective_rs_floor,
                        "VIX": vix_adapt_day.get("VIX"),
                        "VIX Mode": vix_adapt_day.get("VIX Mode"),
                        "VIX State": vix_adapt_day.get("VIX State"),
                        "VIX 5D Change %": vix_adapt_day.get("VIX 5D Change %"),
                        "VIX 20D Change %": vix_adapt_day.get("VIX 20D Change %"),
                        "VIX Warning": bool(vix_adapt_day.get("VIX Warning")),
                        "Recovery Signal": bool(vix_adapt_day.get("Recovery Signal")),
                        "Exposure Multiplier": vix_adapt_day.get("Exposure Multiplier"),
                        "Satellite Target %": round(adj_sat, 2),
                        "Market Strength": current_exposure_profile.get("Market Strength"),
                        "Exposure Regime": current_exposure_profile.get("Exposure Regime"),
                        "Nasdaq Participation Mode": current_exposure_profile.get("Nasdaq Participation Mode"),
                        "QQQ Leadership Signal": current_exposure_profile.get("QQQ Leadership Signal"),
                        "QQQ Thrust ReEntry Signal": current_exposure_profile.get("QQQ Thrust ReEntry Signal"),
                        "Preferred Benchmark": current_exposure_profile.get("Preferred Benchmark"),
                        "Benchmark Leadership Signal": current_exposure_profile.get("Benchmark Leadership Signal"),
                        "QQQ vs SPY 3M Spread %": current_exposure_profile.get("QQQ vs SPY 3M Spread %"),
                        "Avg Nasdaq Boost Selected": round(sel["V64.8.4 Nasdaq Boost"].mean(), 2) if "V64.8.4 Nasdaq Boost" in sel.columns else 0,
                        "Avg Defense Penalty Selected": round(sel["V64.8.4 Defense Penalty"].mean(), 2) if "V64.8.4 Defense Penalty" in sel.columns else 0,
                        "Avg Benchmark Participation Selected": round(sel["Benchmark Participation Score"].mean(), 2) if "Benchmark Participation Score" in sel.columns else None,
                        "Avg Benchmark Boost Selected": round(sel["V64.8.7 Benchmark Boost"].mean(), 2) if "V64.8.7 Benchmark Boost" in sel.columns else 0,
                        "Avg Relative Lag Penalty Selected": round(sel["V64.8.7 Relative Lag Penalty"].mean(), 2) if "V64.8.7 Relative Lag Penalty" in sel.columns else 0,
                        "QQQM Sleeve Selected": bool(sel["Ticker"].astype(str).str.upper().isin(BENCHMARK_ETFS).any()),
                        "Avg Technical Health Selected": round(sel["Technical Health Score"].mean(), 2) if "Technical Health Score" in sel.columns else None,
                        "Avg Technical Boost Selected": round(sel["V64.8.5 Technical Boost"].mean(), 2) if "V64.8.5 Technical Boost" in sel.columns else 0,
                        "Avg Technical Penalty Selected": round(sel["V64.8.5 Technical Penalty"].mean(), 2) if "V64.8.5 Technical Penalty" in sel.columns else 0,
                        "Avg Nasdaq Tech Boost Selected": round(sel["V64.8.5 Nasdaq Tech Boost"].mean(), 2) if "V64.8.5 Nasdaq Tech Boost" in sel.columns else 0,
                        "Target Exposure": current_exposure_profile.get("Target Exposure", 1.0),
                        "Market Cash %": current_exposure_profile.get("Market Cash %", 0),
                        "Target Positions": current_exposure_profile.get("Target Positions", dynamic_max_stocks),
                        "Exposure Reason": current_exposure_profile.get("Exposure Reason", ""),
                        "Micro Warning Signal": current_exposure_profile.get("Micro Warning Signal"),
                        "Acceleration Signal": current_exposure_profile.get("Acceleration Signal"),
                        "SPY 1D %": current_exposure_profile.get("SPY 1D %"),
                        "QQQ 1D %": current_exposure_profile.get("QQQ 1D %"),
                        "Breadth Negative 5D %": current_exposure_profile.get("Breadth Negative 5D %"),
                        "Forced Event Rebalance": bool(event_signal) if "event_signal" in locals() else False,
                        "Daily Crash Execution": ("v33" in str(selection_mode).lower() or "v34" in str(selection_mode).lower()),
                        "SPY Above 200MA": current_exposure_profile.get("SPY Above 200MA"),
                        "QQQ Above 200MA": current_exposure_profile.get("QQQ Above 200MA"),
                        "SPY 3M %": current_exposure_profile.get("SPY 3M %"),
                        "QQQ 3M %": current_exposure_profile.get("QQQ 3M %"),
                        "Avg ML Prob Selected": round(sel["ML Prob"].mean(), 3) if "ML Prob" in sel.columns else None,
                        "Low ML Picks": int((sel["ML Prob"] < ml_threshold).sum()) if "ML Prob" in sel.columns else 0,
                        "Protected Winners": int(sel["Protected Winner"].fillna(False).sum()) if "Protected Winner" in sel.columns else 0,
                        "Model Status": model_status,
                    })

                    pending_features = []
                    for _, r in sel.iterrows():
                        fr = _v19_feature_row(r, date=date, period=period, mode=selection_mode)
                        fr.update({
                            "VIX": vix_adapt_day.get("VIX"),
                            "VIX 5D Change %": vix_adapt_day.get("VIX 5D Change %"),
                            "VIX 20D Change %": vix_adapt_day.get("VIX 20D Change %"),
                            "VIX Warning": bool(vix_adapt_day.get("VIX Warning")),
                            "Recovery Signal": bool(vix_adapt_day.get("Recovery Signal")),
                        })
                        pending_features.append(fr)
                    pending_date = date
                    prev_tickers = new_tickers

        if current_weights is not None:
            available = [t for t in current_weights.index if t in stock_prices.columns and not pd.isna(stock_prices.loc[date, t])]
            if available:
                if len(portfolio_values) == 0:
                    value = initial_amount
                else:
                    prev_date = portfolio_values[-1]["Date"]
                    daily_rets = []
                    for t in available:
                        if not active_mask.get(t, True):
                            continue
                        if t in entry_prices and entry_prices[t] and stock_prices.loc[date, t] / entry_prices[t] - 1 <= -stop_loss_threshold:
                            active_mask[t] = False
                            hit_pct = (stock_prices.loc[date, t] / entry_prices[t] - 1) * 100
                            # Close the ML training label on the actual stop date.
                            # Otherwise stopped positions can be mislabeled at the next rebalance.
                            remaining_pending = []
                            for fr in pending_features:
                                if str(fr.get("Ticker", "")).upper() == str(t).upper():
                                    rr = fr.copy()
                                    rr["Exit Date"] = date
                                    rr["Forward Return %"] = round(float(hit_pct), 2)
                                    rr["Label"] = 0
                                    rr["Label Type"] = "Failure"
                                    ml_train_rows.append(rr)
                                else:
                                    remaining_pending.append(fr)
                            pending_features = remaining_pending
                            stop_rows.append({
                                "Period": period,
                                "Mode": selection_mode,
                                "Date": date,
                                "Ticker": t,
                                "Entry Price": round(entry_prices[t], 2),
                                "Stop Price": round(stock_prices.loc[date, t], 2),
                                "Loss From Entry %": round(hit_pct, 2),
                            })
                            continue
                        if prev_date in stock_prices.index and pd.notna(stock_prices.loc[prev_date, t]) and stock_prices.loc[prev_date, t] != 0:
                            daily_rets.append(current_weights[t] * (stock_prices.loc[date, t] / stock_prices.loc[prev_date, t] - 1))
                    if daily_rets:
                        raw_ret = np.sum(daily_rets)
                        current_regime_day = compute_market_regime_from_prices(prices, date)
                        regime_name = current_regime_day.get("Regime", "Medium")
                        exposure = 1.0
                        if regime_name == "High":
                            exposure = 0.90
                        elif regime_name == "Panic":
                            exposure = 0.78
                        vix_exp = safe_number(vix_adapt_day.get("Exposure Multiplier"), 1.0)
                        if any(tag in str(selection_mode).lower() for tag in ["v27.2", "v27.3", "v27.4", "v27.5", "v28", "v31", "v32", "v33", "v34"]):
                            # v32: exposure is evaluated daily, not only on monthly rebalance.
                            if ("v33" in str(selection_mode).lower() or "v34" in str(selection_mode).lower()):
                                daily_profile = compute_exposure_engine(prices, date)
                                exposure = float(daily_profile.get("Target Exposure", current_exposure_target))
                            else:
                                exposure = float(current_exposure_target)
                        else:
                            exposure *= vix_exp
                            if vix_adapt_day.get("Recovery Signal"):
                                exposure = max(exposure, 1.03)
                        value *= (1 + raw_ret * exposure)
                if pending_transaction_cost:
                    value = max(value - pending_transaction_cost, 0)
                    pending_transaction_cost = 0.0
                portfolio_values.append({"Date": date, selection_mode: value})

    result = pd.DataFrame(portfolio_values).set_index("Date") if portfolio_values else pd.DataFrame()
    for bench in ["SPY", "QQQ"]:
        if bench in prices.columns and not result.empty:
            bench_series = prices[bench].dropna()
            bench_series = bench_series[bench_series.index >= result.index.min()]
            result[bench] = (bench_series / bench_series.iloc[0] * initial_amount).reindex(result.index).ffill()
    if "^VIX" in prices.columns and not result.empty:
        result["VIX"] = prices["^VIX"].reindex(result.index).ffill()

    rebalance_df = pd.DataFrame(rebalance_rows)
    stops_df = pd.DataFrame(stop_rows)
    vix_df = pd.DataFrame(vix_rows).drop_duplicates(subset=["Date"]) if vix_rows else pd.DataFrame()
    train_df = pd.DataFrame(ml_train_rows)
    candidates_df = pd.DataFrame(ml_candidate_rows)
    # Clean debug tables: no blank logical fields. 0.5 = neutral model probability.
    for df_clean in [rebalance_df, candidates_df, vix_df, train_df]:
        if df_clean is not None and not df_clean.empty:
            bool_cols = [c for c in df_clean.columns if c in ["VIX Warning", "Recovery Signal", "Protected Winner"] or c.endswith("Signal")]
            for c in bool_cols:
                df_clean[c] = df_clean[c].fillna(False).astype(bool)
            for c in ["ML Prob", "Heuristic Prob", "RF Prob", "Avg ML Prob Selected"]:
                if c in df_clean.columns:
                    df_clean[c] = df_clean[c].fillna(0.5)
            for c in ["Low ML Picks", "Hist_Trades", "Loser Penalty"]:
                if c in df_clean.columns:
                    df_clean[c] = df_clean[c].fillna(0)
            for c in ["ML Decision", "Penalty Reason", "Model Status", "VIX Mode", "VIX State"]:
                if c in df_clean.columns:
                    df_clean[c] = df_clean[c].fillna("N/A")
    metrics = performance_metrics(result)
    summary = {
        "Period": period,
        "Mode": selection_mode,
        "Rebalance Count": len(rebalance_df),
        "Stop Loss Hits": len(stops_df),
        "ML Training Rows": len(train_df),
        "Avg ML Prob Selected": round(rebalance_df["Avg ML Prob Selected"].mean(), 3) if not rebalance_df.empty and "Avg ML Prob Selected" in rebalance_df.columns else None,
        "Low ML Picks": int(rebalance_df["Low ML Picks"].sum()) if not rebalance_df.empty and "Low ML Picks" in rebalance_df.columns else 0,
        "Total Turnover Count": int(rebalance_df["Turnover Count"].sum()) if not rebalance_df.empty else 0,
        "Total Estimated Transaction Cost $": round(float(total_transaction_cost), 2),
        "Avg Trade Fraction/Rebalance": round(rebalance_df["Estimated Trade Fraction"].mean(), 3) if not rebalance_df.empty and "Estimated Trade Fraction" in rebalance_df.columns else None,
        "Total Buys": int(rebalance_df["Added Count"].sum()) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else 0,
        "Total Sells": int(rebalance_df["Removed Count"].sum()) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else 0,
        "Years Covered": round(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 2) if not rebalance_df.empty and "Date" in rebalance_df.columns else None,
        "Annual Buys": round((rebalance_df["Added Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Added Count" in rebalance_df.columns else None,
        "Annual Sells": round((rebalance_df["Removed Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty and "Removed Count" in rebalance_df.columns else None,
        "Annual Actions": round((rebalance_df["Turnover Count"].sum() / max(((rebalance_df["Date"].max() - rebalance_df["Date"].min()).days / 365.25), 0.01)), 2) if not rebalance_df.empty else None,
        "Avg Target Exposure": round(rebalance_df["Target Exposure"].mean(), 3) if not rebalance_df.empty and "Target Exposure" in rebalance_df.columns else None,
        "Avg Market Cash %": round(rebalance_df["Market Cash %"].mean(), 2) if not rebalance_df.empty and "Market Cash %" in rebalance_df.columns else None,
        "Avg Target Positions": round(rebalance_df["Target Positions"].mean(), 2) if not rebalance_df.empty and "Target Positions" in rebalance_df.columns else None,
        "Protected Winners Avg": round(rebalance_df["Protected Winners"].mean(), 2) if not rebalance_df.empty and "Protected Winners" in rebalance_df.columns else 0,
        "Avg Turnover/Rebalance": round(rebalance_df["Turnover Count"].mean(), 2) if not rebalance_df.empty else None,
        "Avg Persisted/Rebalance": round(rebalance_df["Persisted Count"].mean(), 2) if not rebalance_df.empty else 0,
        "Model Status Last": rebalance_df["Model Status"].iloc[-1] if not rebalance_df.empty and "Model Status" in rebalance_df.columns else None,
    }
    if metrics and selection_mode in metrics:
        summary.update(metrics[selection_mode])
    return result, rebalance_df, stops_df, vix_df, train_df, candidates_df, metrics, summary


def performance_metrics(result):
    metrics = {}
    if result is None or result.empty:
        return metrics
    for col in [c for c in result.columns if c != "VIX"]:
        series = result[col].dropna()
        if len(series) < 2:
            continue
        daily_rets = series.pct_change().dropna()
        total_return = (series.iloc[-1] / series.iloc[0] - 1) * 100
        vol = daily_rets.std() * np.sqrt(252) * 100
        peak = series.cummax()
        dd = (series / peak - 1).min() * 100
        sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() != 0 else np.nan
        metrics[col] = {
            "Total Return %": round(total_return, 2),
            "Volatility %": round(vol, 2),
            "Max Drawdown %": round(dd, 2),
            "Sharpe": round(sharpe, 2) if pd.notna(sharpe) else None,
            "Final Value": round(series.iloc[-1], 2),
        }
    return metrics


def _v643_memory_positions_map():
    """Read local portfolio memory for Stock Dashboard dropdown and overlays."""
    try:
        mem = _v37_load_memory()
        if mem is None or mem.empty or "Ticker" not in mem.columns:
            return {}, []
        mem = mem.copy()
        mem["Ticker"] = mem["Ticker"].astype(str).str.upper().str.strip()
        rows = {str(r.get("Ticker")).upper().strip(): r.to_dict() for _, r in mem.iterrows()}
        return rows, list(rows.keys())
    except Exception:
        return {}, []


def technical_chart(hist, ticker, chart_type, show_mas=True, show_volume=True, position_info=None):
    rsi, _ = calc_rsi(hist)
    macd, signal, mhist, _ = calc_macd(hist)
    rows = 4 if show_volume and "Volume" in hist.columns else 3
    row_heights = [0.52, 0.16, 0.16, 0.16] if rows == 4 else [0.58, 0.20, 0.22]
    titles = ("Price", "Volume", "RSI", "MACD") if rows == 4 else ("Price", "RSI", "MACD")
    fig = make_subplots(rows=rows, cols=1, shared_xaxes=True, vertical_spacing=0.035,
                        row_heights=row_heights, subplot_titles=titles)

    if chart_type == "Candlestick" and all(c in hist.columns for c in ["Open", "High", "Low", "Close"]):
        fig.add_trace(go.Candlestick(x=hist.index, open=hist["Open"], high=hist["High"], low=hist["Low"], close=hist["Close"], name=ticker), row=1, col=1)
    else:
        fig.add_trace(go.Scatter(x=hist.index, y=hist["Close"], mode="lines", name=ticker), row=1, col=1)

    if show_mas and "Close" in hist.columns:
        for win in [20, 50, 200]:
            if len(hist) >= max(5, win // 2):
                fig.add_trace(go.Scatter(x=hist.index, y=hist["Close"].rolling(win).mean(), mode="lines", name=f"MA{win}"), row=1, col=1)

    # Position overlays: entry, stop and highest price since buy.
    if position_info:
        overlay_map = [
            ("Entry Price", "Entry"),
            ("Stop Price", "Stop"),
            ("Highest Price", "Highest"),
        ]
        for key, label in overlay_map:
            val = safe_number(position_info.get(key), None)
            if val is not None and pd.notna(val):
                fig.add_hline(y=val, row=1, col=1, line_dash="dash", annotation_text=label, annotation_position="top left")

    if rows == 4:
        fig.add_trace(go.Bar(x=hist.index, y=hist["Volume"], name="Volume"), row=2, col=1)
        rsi_row, macd_row = 3, 4
    else:
        rsi_row, macd_row = 2, 3

    if rsi is not None:
        fig.add_trace(go.Scatter(x=rsi.index, y=rsi, mode="lines", name="RSI"), row=rsi_row, col=1)
        fig.add_hline(y=70, row=rsi_row, col=1, line_dash="dash")
        fig.add_hline(y=30, row=rsi_row, col=1, line_dash="dash")
    if macd is not None:
        fig.add_trace(go.Scatter(x=macd.index, y=macd, mode="lines", name="MACD"), row=macd_row, col=1)
        fig.add_trace(go.Scatter(x=signal.index, y=signal, mode="lines", name="Signal"), row=macd_row, col=1)
        fig.add_trace(go.Bar(x=mhist.index, y=mhist, name="Histogram"), row=macd_row, col=1)
    fig.update_layout(height=880 if rows == 4 else 820, xaxis_rangeslider_visible=False, legend_orientation="h")
    st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")



def _v647_download_close_for_chart(tickers, period="6mo", interval="1d"):
    """Download close prices for stock dashboard benchmark overlay."""
    try:
        tickers = [str(t).upper().strip() for t in tickers if str(t).strip()]
        if not tickers:
            return pd.DataFrame()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            raw = yf.download(tickers, period=period, interval=interval, auto_adjust=True, progress=False, threads=False)
        if raw is None or raw.empty:
            return pd.DataFrame()
        if isinstance(raw.columns, pd.MultiIndex):
            if "Close" in raw.columns.get_level_values(0):
                close = raw["Close"]
            elif "Adj Close" in raw.columns.get_level_values(0):
                close = raw["Adj Close"]
            else:
                return pd.DataFrame()
        else:
            close = raw["Close"] if "Close" in raw.columns else raw
        if isinstance(close, pd.Series):
            close = close.to_frame(tickers[0])
        close.columns = [str(c).upper() for c in close.columns]
        return close.dropna(how="all")
    except Exception:
        return pd.DataFrame()


def _v647_return_from_series(s, days=None):
    try:
        s = pd.Series(s).dropna()
        if days is not None:
            s = s.tail(int(days))
        if len(s) < 2 or s.iloc[0] == 0:
            return None
        return float((s.iloc[-1] / s.iloc[0] - 1) * 100)
    except Exception:
        return None


def _v647_relative_performance_table(close_df, ticker):
    """Return compact relative performance table for the selected stock vs SPY/QQQ."""
    if close_df is None or close_df.empty or ticker not in close_df.columns:
        return pd.DataFrame()
    rows = []
    windows = [("5D", 5), ("20D", 20), ("60D", 60), ("126D", 126), ("Full chart", None)]
    for label, days in windows:
        stock_ret = _v647_return_from_series(close_df[ticker], days)
        spy_ret = _v647_return_from_series(close_df["SPY"], days) if "SPY" in close_df.columns else None
        qqq_ret = _v647_return_from_series(close_df["QQQ"], days) if "QQQ" in close_df.columns else None
        rows.append({
            "Window": label,
            f"{ticker} Return %": round(stock_ret, 2) if stock_ret is not None else None,
            "SPY Return %": round(spy_ret, 2) if spy_ret is not None else None,
            "QQQ Return %": round(qqq_ret, 2) if qqq_ret is not None else None,
            "Vs SPY %": round(stock_ret - spy_ret, 2) if stock_ret is not None and spy_ret is not None else None,
            "Vs QQQ %": round(stock_ret - qqq_ret, 2) if stock_ret is not None and qqq_ret is not None else None,
        })
    out = pd.DataFrame(rows)
    def read(row):
        vals = [safe_number(row.get("Vs SPY %"), None), safe_number(row.get("Vs QQQ %"), None)]
        vals = [v for v in vals if v is not None and not pd.isna(v)]
        if not vals:
            return "N/A"
        avg = sum(vals)/len(vals)
        if avg >= 2:
            return "Strong relative strength"
        if avg >= 0.25:
            return "Slight outperform"
        if avg <= -2:
            return "Material lag"
        if avg <= -0.25:
            return "Slight lag"
        return "In line"
    if not out.empty:
        out["Read"] = out.apply(read, axis=1)
    return out


def _v647_plot_benchmark_overlay(ticker, period, interval, show_spy=True, show_qqq=True, normalize=True):
    syms = [ticker]
    if show_spy:
        syms.append("SPY")
    if show_qqq:
        syms.append("QQQ")
    close = _v647_download_close_for_chart(list(dict.fromkeys(syms)), period=period, interval=interval)
    if close is None or close.empty or ticker not in close.columns:
        st.info("לא נמצאו נתוני Benchmark להשוואה.")
        return pd.DataFrame()
    fig = go.Figure()
    for col in [c for c in [ticker, "SPY", "QQQ"] if c in close.columns]:
        series = close[col].dropna()
        if series.empty:
            continue
        y = series / series.iloc[0] * 100 if normalize and series.iloc[0] != 0 else series
        fig.add_trace(go.Scatter(x=series.index, y=y, mode="lines", name=(f"{col} normalized" if normalize else col)))
    fig.update_layout(height=420, title=("Benchmark Overlay — normalized to 100" if normalize else "Benchmark Overlay — price"), legend_orientation="h")
    st.plotly_chart(fig, width='stretch', key=f"benchmark_overlay_v647_{ticker}_{period}_{interval}_{show_spy}_{show_qqq}_{normalize}")
    return _v647_relative_performance_table(close, ticker)



def _v648_component_score(value, center=0, scale=1.0):
    """Map a raw signal into a 0-100 component score around a neutral center."""
    v = safe_number(value, 0)
    return max(0, min(100, 50 + (v - center) * scale))


def _v648_stock_category(row):
    sg = str(row.get("Sector Group", row.get("Primary Category", ""))).lower()
    st = str(row.get("Stock Type", row.get("Risk Type", ""))).lower()
    ticker = str(row.get("Ticker", "")).upper()
    if any(x in sg for x in ["semiconductor", "ai", "cloud", "growth"]) or ticker in ["NVDA", "AMD", "AVGO", "ADI", "QCOM", "MRVL", "AMAT", "LRCX", "KLAC", "ARM", "SMCI", "CSCO", "MSFT", "GOOGL", "META"]:
        return "AI/Growth/Tech"
    if any(x in sg for x in ["defense", "energy", "healthcare", "utilities", "defensive"]) or ticker in ["CVX", "XOM", "WMT", "KO", "PEP", "PG", "MRK", "LLY", "UNH", "RTX", "HWM", "LMT", "NOC", "GD"]:
        return "Defensive/Energy/Healthcare"
    return "Core/Balanced"


def _v648_entry_gate(row):
    """V64.8 strict gate for NEW entries. Existing holdings can fail this and still remain HOLD/Watch."""
    cat = str(row.get("Entry Category", row.get("Stock Category Gate", "Core/Balanced")))
    score = safe_number(row.get("Quality Score", row.get("Score")), 0)
    conv = safe_number(row.get("Entry Score"), 0)
    rs_spy20 = safe_number(row.get("20D vs SPY %"), -999)
    rs_qqq20 = safe_number(row.get("20D vs QQQ %"), -999)
    rs_spy60 = safe_number(row.get("60D vs SPY %"), -999)
    reasons = []
    if "AI/Growth" in cat:
        if score < 72: reasons.append("Score<72")
        if conv < 74: reasons.append("EntryScore<74")
        if rs_spy20 < 0: reasons.append("20D vs SPY<0")
        if rs_qqq20 < -3: reasons.append("20D vs QQQ<-3")
    elif "Defensive" in cat:
        if score < 76: reasons.append("Score<76")
        if conv < 70: reasons.append("EntryScore<70")
        if rs_spy20 < -4: reasons.append("20D vs SPY<-4")
        if rs_qqq20 < -12: reasons.append("20D vs QQQ<-12")
        if rs_spy60 < -8: reasons.append("60D vs SPY<-8")
    else:
        if score < 74: reasons.append("Score<74")
        if conv < 72: reasons.append("EntryScore<72")
        if rs_spy20 < -2: reasons.append("20D vs SPY<-2")
        if rs_qqq20 < -5: reasons.append("20D vs QQQ<-5")
        if rs_spy60 < -5: reasons.append("60D vs SPY<-5")
    # Hard block for material benchmark lag, regardless of category.
    if rs_spy20 < -8 or rs_qqq20 < -15 or rs_spy60 < -10:
        if "Material benchmark lag" not in reasons:
            reasons.append("Material benchmark lag")
    if not reasons:
        return "Approved", "Passes strict new-entry quality gate"
    if any("Material" in r for r in reasons) or len(reasons) >= 3:
        return "Blocked for New Entry", "; ".join(reasons)
    return "Watch Only", "; ".join(reasons)


def _v648_hold_decision(row):
    """Patient hold logic: benchmark lag creates Watch/Review, not immediate sell, unless risk is high."""
    dist_stop = safe_number(row.get("Distance to Stop %"), 99)
    rs_spy20 = safe_number(row.get("20D vs SPY %"), 0)
    rs_spy60 = safe_number(row.get("60D vs SPY %"), 0)
    rs_qqq20 = safe_number(row.get("20D vs QQQ %"), 0)
    hold_score = safe_number(row.get("Hold Score"), 50)
    if dist_stop < 3:
        return "Risk Review", "Close to stop"
    if rs_spy20 < -8 and rs_spy60 < -8:
        return "Review / Possible Reduce", "Persistent lag vs SPY on 20D and 60D"
    if rs_spy20 < -3 or rs_qqq20 < -10:
        return "Protected Watch", "Short-term benchmark lag; no stop/risk trigger"
    if hold_score >= 72:
        return "Strong Hold", "Quality/risk profile supports holding"
    return "Hold / Monitor", "No urgent exit trigger"


def _v647_selected_portfolio_deep_validation(memory_df, benchmark_period="1y"):
    """V64.8 robustness check for actual holdings.

    Adds separate Entry Score and Hold Score:
    - Entry Score is stricter and benchmark/momentum heavy: hard to enter.
    - Hold Score is more patient and quality/risk heavy: not easy to force out.
    """
    if memory_df is None or not isinstance(memory_df, pd.DataFrame) or memory_df.empty or "Ticker" not in memory_df.columns:
        return pd.DataFrame()
    mem = memory_df.copy()
    mem["Ticker"] = mem["Ticker"].astype(str).str.upper().str.strip()
    tickers = mem["Ticker"].dropna().unique().tolist()
    close = _v647_download_close_for_chart(tickers + ["SPY", "QQQ"], period=benchmark_period, interval="1d")
    rows = []
    spy20 = _v647_return_from_series(close["SPY"], 20) if close is not None and "SPY" in close.columns else None
    qqq20 = _v647_return_from_series(close["QQQ"], 20) if close is not None and "QQQ" in close.columns else None
    spy60 = _v647_return_from_series(close["SPY"], 60) if close is not None and "SPY" in close.columns else None
    qqq60 = _v647_return_from_series(close["QQQ"], 60) if close is not None and "QQQ" in close.columns else None
    for _, r in mem.iterrows():
        t = str(r.get("Ticker", "")).upper().strip()
        if not t:
            continue
        s = close[t].dropna() if close is not None and not close.empty and t in close.columns else pd.Series(dtype=float)
        ret20 = _v647_return_from_series(s, 20)
        ret60 = _v647_return_from_series(s, 60)
        ret126 = _v647_return_from_series(s, 126)
        vol20 = None
        try:
            rets = s.tail(21).pct_change().dropna()
            if len(rets) >= 5:
                vol20 = float(rets.std() * np.sqrt(252) * 100)
        except Exception:
            pass
        current = safe_number(r.get("Current Price"), None)
        entry = safe_number(r.get("Entry Price"), None)
        stop = safe_number(r.get("Stop Price"), None)
        high = safe_number(r.get("Highest Price"), current)
        shares = safe_number(r.get("Shares"), 0) or 0
        contribution = safe_number(r.get("Change Since Memory $", r.get("Net P/L $", None)), None)
        dist_stop = ((current / stop - 1) * 100) if current and stop else None
        dd_high = ((current / high - 1) * 100) if current and high else None
        rs_spy20 = ret20 - spy20 if ret20 is not None and spy20 is not None else None
        rs_qqq20 = ret20 - qqq20 if ret20 is not None and qqq20 is not None else None
        rs_spy60 = ret60 - spy60 if ret60 is not None and spy60 is not None else None
        rs_qqq60 = ret60 - qqq60 if ret60 is not None and qqq60 is not None else None
        # Memory rows do not always include model score. Use neutral fallback if unavailable.
        quality_score = safe_number(r.get("Score", r.get("Quality Score", 74)), 74)
        final_score = safe_number(r.get("v24 Final Score", r.get("Final Model Score", quality_score)), quality_score)
        category = _v648_stock_category(r)
        momentum_component = _v648_component_score((safe_number(ret20, 0) * 0.50 + safe_number(ret60, 0) * 0.35 + safe_number(ret126, 0) * 0.15), 0, 1.7)
        rel_component = _v648_component_score((safe_number(rs_spy20, 0) * 0.45 + safe_number(rs_qqq20, 0) * 0.35 + safe_number(rs_spy60, 0) * 0.20), 0, 1.6)
        risk_component = max(0, min(100, 100 - max(safe_number(vol20, 25) - 18, 0) * 1.3 - max(abs(safe_number(dd_high, 0)) - 5, 0) * 1.2 - max(5 - safe_number(dist_stop, 99), 0) * 8))
        quality_component = max(0, min(100, quality_score))
        final_component = max(0, min(100, final_score))
        entry_score = 0.22*quality_component + 0.24*momentum_component + 0.26*rel_component + 0.14*risk_component + 0.14*final_component
        hold_score = 0.28*quality_component + 0.15*momentum_component + 0.15*rel_component + 0.24*risk_component + 0.18*final_component
        row = {
            "Ticker": t,
            "Entry Category": category,
            "Current Price": round(current, 2) if current is not None else None,
            "Entry Price": round(entry, 2) if entry is not None else None,
            "Shares": int(shares) if shares else 0,
            "Quality Score": round(quality_score, 1) if quality_score is not None else None,
            "Entry Score": round(entry_score, 1),
            "Hold Score": round(hold_score, 1),
            "20D Return %": round(ret20, 2) if ret20 is not None else None,
            "60D Return %": round(ret60, 2) if ret60 is not None else None,
            "126D Return %": round(ret126, 2) if ret126 is not None else None,
            "20D vs SPY %": round(rs_spy20, 2) if rs_spy20 is not None else None,
            "20D vs QQQ %": round(rs_qqq20, 2) if rs_qqq20 is not None else None,
            "60D vs SPY %": round(rs_spy60, 2) if rs_spy60 is not None else None,
            "60D vs QQQ %": round(rs_qqq60, 2) if rs_qqq60 is not None else None,
            "20D Volatility %": round(vol20, 2) if vol20 is not None else None,
            "Distance to Stop %": round(dist_stop, 2) if dist_stop is not None else None,
            "Drawdown from Highest %": round(dd_high, 2) if dd_high is not None else None,
            "Contribution / P&L $": round(contribution, 2) if contribution is not None else None,
            "Momentum Component": round(momentum_component, 1),
            "Relative Strength Component": round(rel_component, 1),
            "Risk Component": round(risk_component, 1),
        }
        entry_decision, entry_reason = _v648_entry_gate(row)
        hold_decision, hold_reason = _v648_hold_decision(row)
        row["Entry Decision"] = entry_decision
        row["Entry Block Reason"] = entry_reason
        row["Hold Decision"] = hold_decision
        row["Hold Reason"] = hold_reason
        if entry_decision.startswith("Blocked") and hold_decision.startswith("Protected"):
            row["Validation Read"] = "Do not buy now; keep as protected watch"
        elif hold_decision == "Strong Hold":
            row["Validation Read"] = "Strong hold"
        elif "Review" in hold_decision:
            row["Validation Read"] = "Review risk / trend"
        else:
            row["Validation Read"] = "Hold / monitor"
        rows.append(row)
    out = pd.DataFrame(rows)
    return out

def render_stock_dashboard(ticker, period, interval, chart_type):
    st.header("📊 Stock Dashboard Pro — V64.8.10")
    st.caption("בחירת מניה קלה מתוך מניות היום / Watchlist / Universe או הקלדה ידנית, עם גרף בסגנון TradingView בסיסי: נרות, ממוצעים, Volume, RSI, MACD, Entry/Stop.")

    mem_map, portfolio_tickers = _v643_memory_positions_map()
    source = st.selectbox("מקור בחירת מניה", ["Today Portfolio / מניות היום", "Watchlist from last run", "Full Universe", "Manual ticker"], index=0 if portfolio_tickers else 3, key="v645_stock_source")
    selected_ticker = ticker
    if source == "Today Portfolio / מניות היום" and portfolio_tickers:
        selected_ticker = st.selectbox("בחר מניה ממניות היום", portfolio_tickers, index=portfolio_tickers.index(ticker) if ticker in portfolio_tickers else 0, key="v645_today_portfolio_ticker")
        manual_override = st.text_input("או הקלד טיקר ידנית / Manual override", "", key="v645_manual_override").strip().upper()
        if manual_override:
            selected_ticker = manual_override
    elif source == "Watchlist from last run":
        wl = globals().get("V57_FULL_DAILY_UNIVERSE", pd.DataFrame())
        wl_tickers = []
        try:
            if wl is not None and not wl.empty and "Ticker" in wl.columns:
                status_col = "Universe Status" if "Universe Status" in wl.columns else None
                if status_col:
                    wl_tickers = wl[wl[status_col].astype(str).str.contains("Watch", case=False, na=False)]["Ticker"].astype(str).str.upper().dropna().unique().tolist()
        except Exception:
            wl_tickers = []
        if wl_tickers:
            selected_ticker = st.selectbox("בחר מניה מה-Watchlist", wl_tickers)
        else:
            st.info("אין Watchlist בזיכרון הריצה הנוכחית. עבור קודם ל-Live Trading Center או הקלד טיקר ידנית.")
            selected_ticker = st.text_input("Manual ticker", ticker).strip().upper()
    elif source == "Full Universe":
        uni = sorted(list(set(UNIVERSE + portfolio_tickers)))
        selected_ticker = st.selectbox("בחר מניה מה-Universe", uni, index=uni.index(ticker) if ticker in uni else 0)
    else:
        selected_ticker = st.text_input("Manual ticker", ticker).strip().upper()

    ctf1, ctf2, ctf3, ctf4 = st.columns(4)
    period_options = ["1d", "5d", "1wk", "1mo", "3mo", "6mo", "ytd", "1y", "2y", "5y"]
    default_period = period if period in period_options else "6mo"
    interval_label_from_sidebar = {"1d": "Daily", "1wk": "Weekly", "1mo": "Monthly"}.get(interval, "Daily")
    interval_options = ["Daily", "Weekly", "Monthly"]
    chart_options = ["Candlestick", "Line"]
    period_local = ctf1.selectbox("טווח גרף", period_options, index=period_options.index(default_period), key="v644_stock_period")
    interval_label_local = ctf2.selectbox("נרות / טיימפריים", interval_options, index=interval_options.index(interval_label_from_sidebar), key="v644_stock_interval")
    interval_local = {"Daily":"1d", "Weekly":"1wk", "Monthly":"1mo"}[interval_label_local]
    chart_type_local = ctf3.selectbox("סוג גרף", chart_options, index=chart_options.index(chart_type) if chart_type in chart_options else 0, key="v644_stock_chart_type")
    show_mas = ctf4.checkbox("MA20/50/200 + Volume", value=True, key="v644_stock_show_mas")
    b1, b2, b3 = st.columns(3)
    show_spy = b1.checkbox("Show SPY / S&P", value=True, key="v647_show_spy")
    show_qqq = b2.checkbox("Show QQQ / Nasdaq", value=True, key="v647_show_qqq")
    normalize_bench = b3.checkbox("Normalize to 100", value=True, key="v647_normalize_benchmark")
    st.caption("טיפ: שינוי טווח/טיימפריים מרענן את הגרף אוטומטית. סימון SPY/QQQ מאפשר לבדוק אם המניה חזקה באמת ביחס למדדים.")

    info, hist, news = get_stock_data(selected_ticker, period_local, interval_local)
    if hist is None or hist.empty:
        st.error("לא נמצאו נתונים. בדוק טיקר או חיבור אינטרנט.")
        return
    score, reasons = score_stock(info, hist)
    ret = calc_return(hist, 252)
    vol = calc_volatility(hist)
    _, rsi = calc_rsi(hist)
    _, _, _, macd = calc_macd(hist)
    price = info.get("currentPrice") or hist["Close"].iloc[-1]
    name = info.get("longName") or selected_ticker
    pos = mem_map.get(selected_ticker, {})

    st.subheader(f"{name} ({selected_ticker})")
    c1,c2,c3,c4,c5,c6,c7,c8 = st.columns(8)
    c1.metric("מחיר", f"{price:.2f}")
    c2.metric("Score", f"{score}/100", rating_label(score))
    c3.metric("תשואה שנה", f"{ret:.2f}%" if ret is not None else "N/A")
    c4.metric("Volatility", f"{vol:.2f}%" if vol is not None else "N/A")
    c5.metric("RSI", f"{rsi:.2f}" if rsi is not None else "N/A")
    c6.metric("MACD", macd or "N/A")
    c7.metric("Shares", pos.get("Shares", "—") if pos else "—")
    c8.metric("Stop", pos.get("Stop Price", "—") if pos else "—")

    if pos:
        entry = safe_number(pos.get("Entry Price"), None)
        stop = safe_number(pos.get("Stop Price"), None)
        distance_stop = round((price / stop - 1) * 100, 2) if stop else None
        pnl = round((price / entry - 1) * 100, 2) if entry else None
        st.info(f"Position view: Entry {entry if entry else 'N/A'} | Stop {stop if stop else 'N/A'} | Distance from Stop {distance_stop if distance_stop is not None else 'N/A'}% | P/L from Entry {pnl if pnl is not None else 'N/A'}%")

    technical_chart(hist, selected_ticker, chart_type_local, show_mas=show_mas, show_volume=show_mas, position_info=pos)

    if show_spy or show_qqq:
        st.subheader("📈 Benchmark Overlay / השוואה מול מדדים")
        rel_table = _v647_plot_benchmark_overlay(selected_ticker, period_local, interval_local, show_spy=show_spy, show_qqq=show_qqq, normalize=normalize_bench)
        if rel_table is not None and not rel_table.empty:
            safe_dataframe(rel_table, width='stretch', hide_index=True)

    with st.expander("Decision Box / הסבר מודל"):
        st.write(" | ".join(reasons[:8]) if reasons else "אין מספיק סיבות להצגה.")
        st.write("הערה: הדשבורד הוא כלי מחקר ומעקב בלבד, לא הוראת מסחר.")


# =========================
# v38 Live Simulation Dashboard
# =========================

V35_DEFAULT_PORTFOLIO_AMOUNT = 50000
V35_TARGET_STOCKS = 8
V35_STOP_LOSS_PCT = 0.14
V35_MAX_POSITION_WEIGHT = 16.0
V35_MAX_OPPORTUNISTIC_WEIGHT = 12.0

# v38 broker-style commission model.
# Current live workflow trades US stocks/ETFs. Options/futures constants are kept
# explicit for future simulation extensions.
V36_COMMISSION_PER_SHARE = 0.01
V36_MIN_COMMISSION = 2.5
V36_OPTION_COMMISSION_PER_CONTRACT = 2.0
V36_FUTURE_COMMISSION_PER_CONTRACT = 3.0
V6489_MONTHLY_ACTION_LIMIT = 10
V6489_WEEKLY_ACTION_LIMIT = 3
V6489_MIN_HOLD_DAYS = 10
V6489_REBALANCE_MIN_DOLLARS = 1500.0
V6489_REBALANCE_MIN_PORTFOLIO_PCT = 0.04
V6489_REBALANCE_MIN_POSITION_PCT = 0.25


def _v36_trade_commission(shares, per_share=V36_COMMISSION_PER_SHARE, minimum=V36_MIN_COMMISSION, instrument="stock"):
    """Broker commission: stocks max($2.5 minimum, $0.01/share); options/futures per contract."""
    try:
        qty = abs(float(shares))
        if qty <= 0:
            return 0.0
        inst = str(instrument or "stock").lower()
        if inst in ["option", "options"]:
            return round(qty * V36_OPTION_COMMISSION_PER_CONTRACT, 2)
        if inst in ["future", "futures"]:
            return round(qty * V36_FUTURE_COMMISSION_PER_CONTRACT, 2)
        return round(max(float(minimum), qty * float(per_share)), 2)
    except Exception:
        return 0.0


def _v35_regime_label(profile):
    """Translate internal exposure profile into a clean daily dashboard label."""
    if not profile:
        return "Normal"
    exposure = safe_number(profile.get("Target Exposure"), 1.0)
    rotation = str(profile.get("Rotation Regime", "Neutral"))
    if profile.get("Severe Crash Signal") or exposure <= 0.55:
        return "Crash"
    if profile.get("Risk Off Signal") or profile.get("Early Crash Signal") or exposure < 0.85:
        return "Warning"
    if profile.get("Recovery Signal") or profile.get("Strong Recovery Signal") or rotation == "Recovery":
        return "Recovery"
    return "Normal"


def _v35_status_from_row(row, profile):
    """Simple live action layer for a fresh paper portfolio."""
    score = safe_number(row.get("Score"), 0)
    mom = safe_number(row.get("Momentum Score"), 0)
    rs = safe_number(row.get("Relative Strength vs SPY %"), 0)
    vol = safe_number(row.get("Volatility %"), 0)
    regime = _v35_regime_label(profile)
    if regime == "Crash":
        return "WATCH", "שוק במצב Crash — לא פותחים פוזיציות חדשות בלי אישור ידני"
    if regime == "Warning" and (score < 70 or rs < 0):
        return "WATCH", "שוק באזהרה והמניה אינה חזקה מספיק ביחס לשוק"
    if score >= 65 and (mom >= -2 or rs >= -5) and vol <= 70:
        return "BUY", "פתיחת פוזיציה לסימולציה: איכות/מומנטום/סיכון עומדים בסף"
    return "WATCH", "מעניינת, אבל דורשת אישור נוסף לפני כניסה"


def _v35_apply_position_caps(df, weight_col="Target Weight %", max_position=V35_MAX_POSITION_WEIGHT, max_opp=V35_MAX_OPPORTUNISTIC_WEIGHT):
    """Cap single-stock weights and redistribute excess to uncapped names.

    The cap is applied on the equity slice before market cash. This prevents a
    fresh paper portfolio from becoming too concentrated in one or two tickers.
    """
    if df is None or df.empty or weight_col not in df.columns:
        return df
    out = df.copy()
    out[weight_col] = pd.to_numeric(out[weight_col], errors="coerce").fillna(0.0)
    total = float(out[weight_col].sum())
    if total <= 0:
        return out
    out[weight_col] = out[weight_col] / total * 100.0

    def _cap_for_row(r):
        stype = str(r.get("Stock Type", ""))
        sleeve = str(r.get("Sleeve", ""))
        if stype == "Opportunistic":
            return float(max_opp)
        if sleeve == "Satellite":
            return min(float(max_position), 16.0)
        return float(max_position)

    out["Position Cap %"] = out.apply(_cap_for_row, axis=1)
    score_col = "v24 Final Score" if "v24 Final Score" in out.columns else ("Hybrid Weight" if "Hybrid Weight" in out.columns else "Score")

    for _ in range(12):
        over = out[weight_col] > out["Position Cap %"] + 1e-9
        if not over.any():
            break
        excess = float((out.loc[over, weight_col] - out.loc[over, "Position Cap %"]).sum())
        out.loc[over, weight_col] = out.loc[over, "Position Cap %"]
        room_mask = out[weight_col] < out["Position Cap %"] - 1e-9
        if not room_mask.any() or excess <= 0:
            break
        room = (out.loc[room_mask, "Position Cap %"] - out.loc[room_mask, weight_col]).clip(lower=0)
        pref = pd.to_numeric(out.loc[room_mask, score_col], errors="coerce").fillna(1).clip(lower=1)
        alloc_base = pref * room
        if float(alloc_base.sum()) <= 0:
            alloc_base = room
        add = alloc_base / alloc_base.sum() * excess
        add = np.minimum(add, room)
        out.loc[room_mask, weight_col] += add

    # Final tiny normalization while respecting caps as much as possible.
    total = float(out[weight_col].sum())
    if total > 0:
        out[weight_col] = out[weight_col] / total * 100.0
        out[weight_col] = np.minimum(out[weight_col], out["Position Cap %"])
        total2 = float(out[weight_col].sum())
        if total2 > 0 and total2 < 99.9:
            room_mask = out[weight_col] < out["Position Cap %"] - 1e-9
            room = (out.loc[room_mask, "Position Cap %"] - out.loc[room_mask, weight_col]).clip(lower=0)
            if room_mask.any() and float(room.sum()) > 0:
                out.loc[room_mask, weight_col] += room / room.sum() * (100.0 - total2)
                out[weight_col] = np.minimum(out[weight_col], out["Position Cap %"])
    return out


def _v35_build_ibi_tracker(live_df, initial_amount):
    """Create an IBI-style paper portfolio tracker sheet.

    It simulates a broker portfolio: buy value, shares, current value, stop-sell,
    unrealized profit/loss and overall portfolio value including cash.
    """
    if live_df is None or live_df.empty:
        return pd.DataFrame(), pd.DataFrame()
    df = live_df.copy()
    for col in ["Current Price", "Entry Price", "Approx Shares", "Estimated Cost", "Stop Price", "Actual Portfolio Weight %"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    tracker = pd.DataFrame()
    tracker["As Of"] = df.get("As Of")
    tracker["Ticker"] = df["Ticker"]
    tracker["Action"] = df.get("Status", "BUY")
    tracker["Entry Price"] = df["Entry Price"].round(2)
    tracker["Current Price"] = df["Current Price"].round(2)
    tracker["Shares"] = df["Approx Shares"].astype(int)
    tracker["Buy Value $"] = (tracker["Entry Price"] * tracker["Shares"]).round(2)
    tracker["Buy Commission $"] = tracker["Shares"].apply(_v36_trade_commission)
    tracker["Net Buy Cost $"] = (tracker["Buy Value $"] + tracker["Buy Commission $"]).round(2)
    tracker["Current Value $"] = (tracker["Current Price"] * tracker["Shares"]).round(2)
    tracker["Estimated Sell Commission $"] = tracker["Shares"].apply(_v36_trade_commission)
    tracker["Estimated Net Sell Value $"] = (tracker["Current Value $"] - tracker["Estimated Sell Commission $"]).round(2)
    tracker["Stop Sell Price"] = df["Stop Price"].round(2)
    tracker["Stop Risk $"] = ((tracker["Entry Price"] - tracker["Stop Sell Price"]) * tracker["Shares"]).round(2)
    tracker["Gross P/L $"] = (tracker["Current Value $"] - tracker["Buy Value $"]).round(2)
    tracker["Net P/L $"] = (tracker["Estimated Net Sell Value $"] - tracker["Net Buy Cost $"]).round(2)
    tracker["Unrealized P/L $"] = tracker["Net P/L $"]
    tracker["Unrealized P/L %"] = np.where(tracker["Net Buy Cost $"] > 0, tracker["Net P/L $"] / tracker["Net Buy Cost $"] * 100, 0).round(2)
    tracker["Portfolio Weight %"] = df["Actual Portfolio Weight %"].round(2)
    tracker["Status"] = df.get("Status", "BUY")
    tracker["Reason"] = df.get("Action Reason", "")

    invested = float(tracker["Estimated Net Sell Value $"].sum())
    target_invested = float(df.get("Investment Amount", pd.Series(dtype=float)).sum()) if "Investment Amount" in df.columns else invested
    cash = max(float(initial_amount) - invested, 0.0)
    summary = pd.DataFrame([{
        "Initial Cash $": round(float(initial_amount), 2),
        "Invested / Market Value $": round(invested, 2),
        "Cash Balance $": round(cash, 2),
        "Total Portfolio Value $": round(invested + cash, 2),
        "Gross P/L $": round(float(tracker["Gross P/L $"].sum()), 2),
        "Net P/L $": round(float(tracker["Net P/L $"].sum()), 2),
        "Buy Commissions $": round(float(tracker["Buy Commission $"].sum()), 2),
        "Estimated Sell Commissions $": round(float(tracker["Estimated Sell Commission $"].sum()), 2),
        "Unrealized P/L $": round(float(tracker["Net P/L $"].sum()), 2),
        "Unrealized P/L %": round((float(tracker["Net P/L $"].sum()) / max(target_invested, 1)) * 100, 2),
        "Total Stop Risk $": round(float(tracker["Stop Risk $"].sum()), 2),
        "Positions": int(len(tracker)),
    }])
    return tracker, summary


def _v35_make_excel(live_df, actions_df, watchlist_df, summary_df, daily_report_text, ibi_tracker_df=None, ibi_summary_df=None,
                    memory_df=None, transparency_df=None, evolution_df=None, trade_journal_df=None, execution_plan_df=None, health_summary_df=None, health_components_df=None):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        summary_df.to_excel(writer, sheet_name="Daily Summary", index=False)
        live_df.to_excel(writer, sheet_name="Portfolio Simulation", index=False)
        actions_df.to_excel(writer, sheet_name="Today Actions", index=False)
        if ibi_tracker_df is not None and not ibi_tracker_df.empty:
            ibi_tracker_df.to_excel(writer, sheet_name="IBI Portfolio Tracker", index=False)
        if ibi_summary_df is not None and not ibi_summary_df.empty:
            ibi_summary_df.to_excel(writer, sheet_name="IBI Summary", index=False)
        if memory_df is not None and not memory_df.empty:
            memory_df.to_excel(writer, sheet_name="Portfolio Memory", index=False)
        if transparency_df is not None and not transparency_df.empty:
            transparency_df.to_excel(writer, sheet_name="Selection Transparency", index=False)
        if evolution_df is not None and not evolution_df.empty:
            evolution_df.to_excel(writer, sheet_name="Daily Evolution", index=False)
        if trade_journal_df is not None and not trade_journal_df.empty:
            trade_journal_df.to_excel(writer, sheet_name="Trade Journal", index=False)
        if execution_plan_df is not None and not execution_plan_df.empty:
            execution_plan_df.to_excel(writer, sheet_name="Execution Plan", index=False)
        if health_summary_df is not None and not health_summary_df.empty:
            health_summary_df.to_excel(writer, sheet_name="Portfolio Health", index=False)
        if health_components_df is not None and not health_components_df.empty:
            health_components_df.to_excel(writer, sheet_name="Health Components", index=False)
        watchlist_df.to_excel(writer, sheet_name="Watchlist", index=False)
        pd.DataFrame({"Daily Report Hebrew": daily_report_text.split("\n")}).to_excel(writer, sheet_name="Daily Report", index=False)

        try:
            for ws in writer.book.worksheets:
                ws.freeze_panes = "A2"
                for cell in ws[1]:
                    from copy import copy
                    cell.font = copy(cell.font)
                    cell.font = copy(cell.font)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 34)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    output.seek(0)
    return output.getvalue()


# =========================
# v38 Persistent Portfolio Memory + Transparency
# =========================

def _v37_state_path():
    data_dir = Path(__file__).parent.parent / "data"
    data_dir.mkdir(exist_ok=True)
    return data_dir / "v38_portfolio_memory.csv"

def _v37_load_memory():
    path = _v37_state_path()
    if path.exists():
        try:
            return pd.read_csv(path)
        except Exception:
            return pd.DataFrame()
    return pd.DataFrame()

def _v37_build_memory_preview(live_df, old_memory=None, trailing_stop_pct=0.14, as_of_date=None):
    old_memory = old_memory if old_memory is not None else pd.DataFrame()
    rows = []
    today_dt = pd.to_datetime(as_of_date).to_pydatetime() if as_of_date is not None else datetime.now()
    today = today_dt.strftime("%Y-%m-%d")
    old_by_ticker = {}
    if old_memory is not None and not old_memory.empty and "Ticker" in old_memory.columns:
        old_by_ticker = {str(r.get("Ticker")): r for _, r in old_memory.iterrows()}

    for _, r in live_df.iterrows():
        t = str(r.get("Ticker"))
        prev = old_by_ticker.get(t)
        current = safe_number(r.get("Current Price"), 0)
        shares = int(safe_number(r.get("Approx Shares"), 0) or 0)
        if prev is not None:
            entry = safe_number(prev.get("Entry Price"), safe_number(r.get("Entry Price"), current))
            buy_date = str(prev.get("Buy Date", today))
            prev_high = safe_number(prev.get("Highest Price"), entry)
            prev_stop = safe_number(prev.get("Stop Price"), entry * (1 - trailing_stop_pct))
            old_shares = int(safe_number(prev.get("Shares"), shares) or shares)
            shares = old_shares if old_shares > 0 else shares
            highest = max(prev_high or 0, current or 0)
            stop = max(prev_stop or 0, highest * (1 - trailing_stop_pct)) if highest else safe_number(r.get("Stop Price"), 0)
            status = "Existing / Hold"
        else:
            entry = safe_number(r.get("Entry Price"), current)
            buy_date = today
            highest = current
            stop = safe_number(r.get("Stop Price"), entry * (1 - trailing_stop_pct))
            status = "New Position"
        try:
            days_held = max((today_dt - pd.to_datetime(buy_date).to_pydatetime()).days, 0)
        except Exception:
            days_held = 0
        buy_comm = _v36_trade_commission(shares)
        sell_comm = _v36_trade_commission(shares)
        buy_cost = entry * shares + buy_comm
        net_value = current * shares - sell_comm
        pnl = net_value - buy_cost
        pnl_pct = pnl / buy_cost * 100 if buy_cost else 0
        rows.append({
            "Ticker": t, "Status": status, "Buy Date": buy_date, "Days Held": days_held,
            "Entry Price": round(entry,2), "Current Price": round(current,2), "Highest Price": round(highest,2),
            "Shares": shares, "Stop Price": round(stop,2), "Stop Type": "Trailing 14%",
            "Buy Commission $": buy_comm, "Estimated Sell Commission $": sell_comm,
            "Net Buy Cost $": round(buy_cost,2), "Estimated Net Value $": round(net_value,2),
            "Net P/L $": round(pnl,2), "Net P/L %": round(pnl_pct,2),
            "Model Status": r.get("Status", ""), "Reason": r.get("Action Reason", ""),
            "Last Updated": today
        })
    return pd.DataFrame(rows)

def _v37_build_daily_evolution(live_df, old_memory=None):
    old = set()
    if old_memory is not None and not old_memory.empty and "Ticker" in old_memory.columns:
        old = set(old_memory["Ticker"].astype(str))
    new = set(live_df["Ticker"].astype(str)) if live_df is not None and not live_df.empty else set()
    rows = []
    for t in sorted(new - old): rows.append({"Ticker": t, "Evolution": "New Position", "Meaning": "נכנסת היום לתיק הסימולציה"})
    for t in sorted(old & new): rows.append({"Ticker": t, "Evolution": "Still Held", "Meaning": "נשארת בתיק — בודקים סטופ, רווח/הפסד ומשך החזקה"})
    for t in sorted(old - new): rows.append({"Ticker": t, "Evolution": "Removed / Candidate Sell", "Meaning": "הייתה בזיכרון אבל אינה ב־8 המומלצות היום"})
    return pd.DataFrame(rows)

def _v37_build_selection_transparency(live_df, watchlist_df):
    rows=[]
    if live_df is not None and not live_df.empty:
        rank_col = "v24 Final Score" if "v24 Final Score" in live_df.columns else "Score"
        temp = live_df.copy().sort_values(rank_col, ascending=False).reset_index(drop=True)
        for i,r in temp.iterrows():
            rows.append({
                "Ticker": r.get("Ticker"), "Selected": True, "Final Rank": i+1, "Decision": r.get("Status"),
                "Quality Score": r.get("Score"), "Momentum Score": r.get("Momentum Score"),
                "Relative Strength vs SPY %": r.get("Relative Strength vs SPY %"),
                "Volatility %": r.get("Volatility %"), "Max Drawdown %": r.get("Max Drawdown %"),
                "Sector Group": r.get("Sector Group"), "Target Weight %": r.get("Target Weight %"),
                "Position Cap %": r.get("Position Cap %"), "Final Model Score": r.get(rank_col),
                "Explanation": r.get("Action Reason", "נבחרה כחלק מתיק 8 מניות תוך פיזור סקטוריאלי ותקרות משקל")
            })
    if watchlist_df is not None and not watchlist_df.empty:
        rank_col = "v24 Final Score" if "v24 Final Score" in watchlist_df.columns else "Score"
        temp = watchlist_df.copy().sort_values(rank_col, ascending=False).reset_index(drop=True)
        for i,r in temp.iterrows():
            rows.append({
                "Ticker": r.get("Ticker"), "Selected": False, "Final Rank": i+1+len(live_df), "Decision": "Rejected / Watch",
                "Quality Score": r.get("Score"), "Momentum Score": r.get("Momentum Score"),
                "Relative Strength vs SPY %": r.get("Relative Strength vs SPY %"),
                "Volatility %": r.get("Volatility %"), "Max Drawdown %": r.get("Max Drawdown %"),
                "Sector Group": r.get("Sector Group"), "Target Weight %": None, "Position Cap %": None,
                "Final Model Score": r.get(rank_col),
                "Explanation": r.get("Watch Reason", "לא נבחרה בגלל מגבלת 8 מניות, תמהיל סקטוריאלי, תנודתיות/מומנטום או דירוג יחסי")
            })
    return pd.DataFrame(rows)

def _v37_build_trade_journal(actions_df, memory_df):
    if actions_df is None or actions_df.empty:
        return pd.DataFrame()
    out = actions_df.copy()
    out.insert(0, "Date", datetime.now().strftime("%Y-%m-%d"))
    out["Journal Type"] = "Paper Trading Recommendation"
    out["Execution"] = "Manual approval required"
    return out


def _v37_save_memory(memory_df):
    try:
        df = memory_df.copy() if isinstance(memory_df, pd.DataFrame) else pd.DataFrame(memory_df)
        now_stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        # V64.5.1: keep a visible save timestamp inside the memory table, not only on the file metadata.
        df["Memory Last Saved At"] = now_stamp
        if "Last Updated" in df.columns:
            df["Last Updated"] = now_stamp
        df.to_csv(_v37_state_path(), index=False)
        return True, f"{_v37_state_path()} | Last saved {now_stamp}"
    except Exception as e:
        return False, str(e)


def _v644_display_memory_df(memory_df):
    """V64.5.1: make Portfolio Memory easier to read and include a visible timestamp."""
    if memory_df is None or not isinstance(memory_df, pd.DataFrame) or memory_df.empty:
        return memory_df
    df = memory_df.copy()
    # If old memory does not yet have a save timestamp, show a readable fallback from the local file metadata.
    if "Memory Last Saved At" not in df.columns:
        try:
            path = _v37_state_path()
            if path.exists():
                df["Memory Last Saved At"] = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            else:
                df["Memory Last Saved At"] = ""
        except Exception:
            df["Memory Last Saved At"] = ""
    preferred = [
        "Ticker", "Status", "Buy Date", "Days Held", "Entry Price", "Current Price",
        "Highest Price", "Shares", "Stop Price", "Portfolio Weight %",
        "Net P/L $", "Net P/L %", "Model Status", "Reason", "Last Updated", "Memory Last Saved At"
    ]
    cols = [c for c in preferred if c in df.columns] + [c for c in df.columns if c not in preferred]
    return df[cols]


def _v644_display_ibi_tracker_df(ibi_tracker_df):
    """V64.5.1: separate original entry status from today's operational action in the IBI view."""
    if ibi_tracker_df is None or not isinstance(ibi_tracker_df, pd.DataFrame) or ibi_tracker_df.empty:
        return ibi_tracker_df
    df = ibi_tracker_df.copy()
    if "Status" in df.columns:
        # This Status reflects the original simulated opening/position status, not necessarily today's action.
        if "Original Entry / Model Status" not in df.columns:
            df["Original Entry / Model Status"] = df["Status"]
        df["Today Actual Action"] = "HOLD / Monitor"
    preferred = [
        "Ticker", "Today Actual Action", "Original Entry / Model Status", "Current Price", "Shares",
        "Portfolio Weight %", "Unrealized P/L $", "Unrealized P/L %", "Net P/L $", "Reason"
    ]
    cols = [c for c in preferred if c in df.columns] + [c for c in df.columns if c not in preferred]
    return df[cols]


def _v56_restore_memory_from_excel(uploaded_file):
    """Restore persistent live portfolio memory from an exported Excel file.
    Looks for Portfolio Memory / Memory-like sheets and writes v38_portfolio_memory.csv.
    """
    try:
        xls = pd.ExcelFile(uploaded_file)
        preferred = [
            "Portfolio Memory", "Persistent Portfolio Memory", "Memory",
            "v38 Portfolio Memory", "V55 Portfolio Memory", "V54 Portfolio Memory"
        ]
        sheet = None
        for name in preferred:
            if name in xls.sheet_names:
                sheet = name
                break
        if sheet is None:
            for name in xls.sheet_names:
                low = str(name).lower()
                if "memory" in low or "portfolio" in low:
                    sheet = name
                    break
        if sheet is None:
            return False, "לא נמצא גיליון Memory / Portfolio Memory בקובץ האקסל."
        df = pd.read_excel(uploaded_file, sheet_name=sheet)
        if df is None or df.empty:
            return False, f"הגיליון {sheet} ריק."
        if "Ticker" not in df.columns:
            return False, f"הגיליון {sheet} אינו כולל עמודת Ticker."
        # Normalize only the columns used by the memory engine; keep extra columns for tracking.
        for col in ["Entry Price", "Current Price", "Highest Price", "Shares", "Stop Price", "Buy Date"]:
            if col not in df.columns:
                if col == "Buy Date":
                    df[col] = datetime.now().strftime("%Y-%m-%d")
                else:
                    df[col] = np.nan
        df.to_csv(_v37_state_path(), index=False)
        return True, f"שוחזר זיכרון מתוך הגיליון '{sheet}' אל {_v37_state_path()}"
    except Exception as e:
        return False, str(e)



def _v56_safe_read_sheet(xls, sheet_name):
    """Read one Excel sheet defensively."""
    try:
        return pd.read_excel(xls, sheet_name=sheet_name)
    except Exception:
        return pd.DataFrame()


def _v56_first_existing_sheet(sheet_names, candidates):
    for s in candidates:
        if s in sheet_names:
            return s
    low_map = {str(s).lower(): s for s in sheet_names}
    for c in candidates:
        cl = str(c).lower()
        if cl in low_map:
            return low_map[cl]
    return None


def _v56_extract_previous_run_from_excel(uploaded_file):
    """Interpret an imported Excel file as the previous trading run.

    Supports:
    - V53/V56 Live exports: Today Snapshot, Portfolio Simulation, Portfolio Memory, Daily Summary.
    - Research exports: All Rebalances / Rebalance Log, using the latest rebalance row.
    Returns: ok, message, previous_portfolio_df, previous_summary_df, meta_dict.
    """
    try:
        if hasattr(uploaded_file, "seek"):
            uploaded_file.seek(0)
        xls = pd.ExcelFile(uploaded_file)
        sheets = list(xls.sheet_names)
        meta = {"File Type": "Unknown", "Source Sheet": None, "Sheets Found": ", ".join(sheets[:12])}

        summary_sheet = _v56_first_existing_sheet(sheets, ["Daily Summary", "Summary", "V52 Summary", "V53 Summary"])
        summary_df = _v56_safe_read_sheet(xls, summary_sheet) if summary_sheet else pd.DataFrame()

        # Preferred live snapshot sheets.
        snapshot_sheet = _v56_first_existing_sheet(sheets, ["Today Snapshot", "Portfolio Simulation", "Portfolio Memory", "IBI Portfolio Tracker"])
        if snapshot_sheet:
            df = _v56_safe_read_sheet(xls, snapshot_sheet)
            if df is not None and not df.empty and "Ticker" in df.columns:
                df = df.copy()
                meta["File Type"] = "Live Memory / Daily Snapshot"
                meta["Source Sheet"] = snapshot_sheet
                meta["Detected Holdings"] = int(df["Ticker"].dropna().astype(str).nunique())
                # Normalize useful columns so comparison works across V53/V56 exports.
                if "Actual Portfolio Weight %" not in df.columns:
                    for alt in ["Portfolio Weight %", "Target Weight %", "Weight %"]:
                        if alt in df.columns:
                            df["Actual Portfolio Weight %"] = df[alt]
                            break
                if "Current Price" not in df.columns:
                    for alt in ["Price", "Entry Price"]:
                        if alt in df.columns:
                            df["Current Price"] = df[alt]
                            break
                if "Status" not in df.columns:
                    df["Status"] = df.get("Model Status", "Previous")
                if "Action Reason" not in df.columns:
                    df["Action Reason"] = df.get("Reason", "Imported previous position")
                # Try to get snapshot date.
                prev_date = None
                for c in ["Snapshot Date", "As Of", "Last Updated", "Buy Date"]:
                    if c in df.columns and df[c].notna().any():
                        prev_date = str(df[c].dropna().iloc[0])[:10]
                        break
                if prev_date is None and summary_df is not None and not summary_df.empty:
                    for c in ["As Of", "Date", "Snapshot Date"]:
                        if c in summary_df.columns and summary_df[c].notna().any():
                            prev_date = str(summary_df[c].dropna().iloc[0])[:10]
                            break
                meta["Previous Date"] = prev_date or "Unknown"
                return True, f"זוהה קובץ Live מתוך הגיליון '{snapshot_sheet}'", df, summary_df, meta

        # Research exports — reconstruct latest portfolio from All Rebalances / Rebalance Log.
        rb_sheet = _v56_first_existing_sheet(sheets, ["All Rebalances", "Rebalance Log", "Rebalances", "All Rebalance"])
        if rb_sheet:
            rb = _v56_safe_read_sheet(xls, rb_sheet)
            if rb is not None and not rb.empty and "Tickers" in rb.columns:
                rb = rb.copy()
                if "Date" in rb.columns:
                    rb["Date"] = pd.to_datetime(rb["Date"], errors="coerce")
                    rb = rb.sort_values("Date")
                last = rb.dropna(subset=["Tickers"]).iloc[-1]
                tickers = [t.strip().upper() for t in str(last.get("Tickers", "")).split(",") if t.strip()]
                df = pd.DataFrame({
                    "Ticker": tickers,
                    "Status": "Previous Research Holding",
                    "Action Reason": "Imported from latest rebalance row",
                    "Actual Portfolio Weight %": round(100 / max(len(tickers), 1), 2),
                })
                meta["File Type"] = "Research Backtest Export"
                meta["Source Sheet"] = rb_sheet
                meta["Previous Date"] = str(last.get("Date", "Unknown"))[:10]
                meta["Detected Holdings"] = len(tickers)
                meta["Research Mode"] = last.get("Mode", "")
                meta["VIX"] = last.get("VIX", None)
                meta["Exposure"] = last.get("Target Exposure", last.get("Exposure Multiplier", None))
                return True, f"זוהה קובץ Research מתוך הגיליון '{rb_sheet}' — נשלף ה-Rebalance האחרון", df, summary_df, meta

        return False, "לא הצלחתי לזהות תיק קודם בקובץ. חפש גיליון Today Snapshot / Portfolio Simulation / Portfolio Memory / All Rebalances.", pd.DataFrame(), summary_df, meta
    except Exception as e:
        return False, f"שגיאה בקריאת קובץ האקסל: {e}", pd.DataFrame(), pd.DataFrame(), {"File Type": "Error"}


def _v56_metric_from_summary(summary_df, snapshot_df, candidates, default=None):
    if summary_df is not None and not summary_df.empty:
        for c in candidates:
            if c in summary_df.columns and summary_df[c].notna().any():
                return summary_df[c].dropna().iloc[0]
    if snapshot_df is not None and not snapshot_df.empty:
        for c in candidates:
            if c in snapshot_df.columns and snapshot_df[c].notna().any():
                return snapshot_df[c].dropna().iloc[0]
    return default


def _v56_build_previous_vs_today(prev_df, prev_summary_df, today_df, today_summary_df, watchlist_df=None):
    """Build metric and stock-level comparison between imported previous run and today's live selection."""
    prev_df = prev_df.copy() if prev_df is not None else pd.DataFrame()
    today_df = today_df.copy() if today_df is not None else pd.DataFrame()
    watchlist_df = watchlist_df.copy() if watchlist_df is not None else pd.DataFrame()
    if prev_df.empty or "Ticker" not in prev_df.columns or today_df.empty or "Ticker" not in today_df.columns:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    prev_df["Ticker"] = prev_df["Ticker"].astype(str).str.upper().str.strip()
    today_df["Ticker"] = today_df["Ticker"].astype(str).str.upper().str.strip()
    if not watchlist_df.empty and "Ticker" in watchlist_df.columns:
        watchlist_df["Ticker"] = watchlist_df["Ticker"].astype(str).str.upper().str.strip()

    prev_map = {r.get("Ticker"): r for _, r in prev_df.dropna(subset=["Ticker"]).iterrows()}
    today_map = {r.get("Ticker"): r for _, r in today_df.dropna(subset=["Ticker"]).iterrows()}
    watch_map = {r.get("Ticker"): r for _, r in watchlist_df.dropna(subset=["Ticker"]).iterrows()} if not watchlist_df.empty and "Ticker" in watchlist_df.columns else {}
    all_tickers = sorted(set(prev_map) | set(today_map))
    rows = []
    for t in all_tickers:
        p = prev_map.get(t)
        c = today_map.get(t)
        w = watch_map.get(t)
        if p is not None and c is not None:
            action = "KEEP / HOLD"
            meaning = "נשארה בתיק גם היום"
            reason = str(c.get("Action Reason", c.get("Selection Explanation", "נשארה כי עדיין מדורגת מספיק גבוה ומתאימה למבנה התיק")))
        elif p is None and c is not None:
            action = "ADD / BUY CANDIDATE"
            meaning = "נוספה היום לעומת הריצה הקודמת"
            reason = str(c.get("Action Reason", c.get("Selection Explanation", "נכנסה בגלל דירוג יחסי גבוה יותר היום")))
        else:
            action = "SELL / REMOVED"
            meaning = "הייתה אתמול ואינה ב-8 המומלצות היום"
            if w is not None:
                reason = "ירדה ל-Watchlist: " + str(w.get("Watch Reason", "עדיין קרובה, אבל לא נכנסה לשמינייה"))
            else:
                reason = "יצאה מהרשימה היום — כנראה ירידת Rank, החלפה במניה חזקה יותר, או שינוי תמהיל/סקטור/סיכון"
        prev_weight = safe_number(p.get("Actual Portfolio Weight %", p.get("Portfolio Weight %", p.get("Target Weight %", None)))) if p is not None else None
        today_weight = safe_number(c.get("Actual Portfolio Weight %", c.get("Target Weight %", None))) if c is not None else None
        prev_price = safe_number(p.get("Current Price", p.get("Entry Price", None))) if p is not None else None
        today_price = safe_number(c.get("Current Price", c.get("Entry Price", None))) if c is not None else None
        rows.append({
            "Ticker": t,
            "Change": action,
            "Meaning": meaning,
            "Previous Status": p.get("Status") if p is not None else None,
            "Today Status": c.get("Status") if c is not None else None,
            "Previous Weight %": round(prev_weight, 2) if prev_weight is not None else None,
            "Today Weight %": round(today_weight, 2) if today_weight is not None else None,
            "Weight Change %": round((today_weight or 0) - (prev_weight or 0), 2) if (prev_weight is not None or today_weight is not None) else None,
            "Previous Price": round(prev_price, 2) if prev_price is not None else None,
            "Today Price": round(today_price, 2) if today_price is not None else None,
            "Price Change %": round((today_price / prev_price - 1) * 100, 2) if prev_price and today_price else None,
            "Today Score": c.get("Score") if c is not None else None,
            "Today Momentum": c.get("Momentum Score") if c is not None else None,
            "Today RS vs SPY %": c.get("Relative Strength vs SPY %") if c is not None else None,
            "Today Sector Group": c.get("Sector Group") if c is not None else (p.get("Sector Group") if p is not None else None),
            "Explanation / Why": reason,
        })
    diff_df = pd.DataFrame(rows)

    prev_tickers = set(prev_map.keys())
    today_tickers = set(today_map.keys())
    metric_rows = []
    def add_metric(name, prev_val, today_val):
        try:
            change = None
            if isinstance(prev_val, (int, float, np.number)) and isinstance(today_val, (int, float, np.number)):
                change = round(float(today_val) - float(prev_val), 2)
        except Exception:
            change = None
        metric_rows.append({"Metric": name, "Previous": prev_val, "Today": today_val, "Change": change})

    add_metric("Holdings", len(prev_tickers), len(today_tickers))
    add_metric("Kept", len(prev_tickers & today_tickers), None)
    add_metric("Added", len(today_tickers - prev_tickers), None)
    add_metric("Removed", len(prev_tickers - today_tickers), None)
    prev_exp = _v56_metric_from_summary(prev_summary_df, prev_df, ["Target Exposure %", "Exposure", "Target Exposure"], None)
    today_exp = _v56_metric_from_summary(today_summary_df, today_df, ["Target Exposure %", "Exposure", "Target Exposure"], None)
    add_metric("Target Exposure %", prev_exp, today_exp)
    prev_cash = _v56_metric_from_summary(prev_summary_df, prev_df, ["Cash Buffer %", "Cash Exposure %", "Market Cash %"], None)
    today_cash = _v56_metric_from_summary(today_summary_df, today_df, ["Cash Buffer %", "Cash Exposure %", "Market Cash %"], None)
    add_metric("Cash Buffer %", prev_cash, today_cash)
    prev_vix = _v56_metric_from_summary(prev_summary_df, prev_df, ["VIX"], None)
    today_vix = _v56_metric_from_summary(today_summary_df, today_df, ["VIX"], None)
    add_metric("VIX", prev_vix, today_vix)
    add_metric("Regime", _v56_metric_from_summary(prev_summary_df, prev_df, ["V35 Regime", "Market Regime"], None), _v56_metric_from_summary(today_summary_df, today_df, ["V35 Regime", "Market Regime"], None))
    add_metric("Rotation Regime", _v56_metric_from_summary(prev_summary_df, prev_df, ["Rotation Regime"], None), _v56_metric_from_summary(today_summary_df, today_df, ["Rotation Regime"], None))
    metric_df = pd.DataFrame(metric_rows)

    journal = diff_df.copy()
    journal.insert(0, "Date", datetime.now().strftime("%Y-%m-%d"))
    journal["Journal Note"] = journal["Change"].map({
        "KEEP / HOLD": "אין שינוי בתיק — המשך מעקב אחרי סטופ/משקל",
        "ADD / BUY CANDIDATE": "מועמדת חדשה לפתיחה לאחר אישור ידני",
        "SELL / REMOVED": "לבדיקת מכירה/אי-פתיחה; לא לבצע אוטומטית",
    }).fillna("בדיקה ידנית")
    return metric_df, diff_df, journal


def _v56_memory_csv_from_imported_previous(prev_df):
    """Convert an imported live snapshot into the local v38 memory CSV format."""
    if prev_df is None or prev_df.empty or "Ticker" not in prev_df.columns:
        return False, "אין תיק קודם תקין לשחזור."
    df = prev_df.copy()
    today = datetime.now().strftime("%Y-%m-%d")
    rename_map = {
        "Approx Shares": "Shares",
        "Actual Portfolio Weight %": "Portfolio Weight %",
    }
    df = df.rename(columns=rename_map)
    for col in ["Ticker", "Entry Price", "Current Price", "Highest Price", "Shares", "Stop Price", "Buy Date"]:
        if col not in df.columns:
            if col == "Buy Date":
                df[col] = df.get("As Of", today)
            elif col == "Highest Price":
                df[col] = df.get("Current Price", np.nan)
            elif col == "Shares":
                df[col] = df.get("Approx Shares", 0)
            else:
                df[col] = np.nan
    if "Status" not in df.columns:
        df["Status"] = "Imported Previous"
    if "Reason" not in df.columns:
        df["Reason"] = df.get("Action Reason", "Imported from previous Excel")
    df.to_csv(_v37_state_path(), index=False)
    return True, f"נשמר כזיכרון מקומי: {_v37_state_path()}"


def _v38_market_segment(row):
    ticker = str(row.get("Ticker", "")).upper(); sector = str(row.get("Sector", "")); sg = str(row.get("Sector Group", "")); stype = str(row.get("Stock Type", ""))
    if "Defense" in sg or ticker in DEFENSE_AEROSPACE: return "Defense / Aerospace"
    if "Semiconductors" in sg or ticker in ["NVDA","AMD","AVGO","SMCI","MU","ARM","QCOM","LRCX","KLAC","AMAT","MRVL","ADI"]: return "AI / Semiconductors"
    if "Cloud" in sg or ticker in ["SNOW","DDOG","MDB","NET","CRM","NOW","CRWD"]: return "Cloud / High-Beta Software"
    if "Mega" in sg or ticker in ["GOOGL","META","MSFT","AAPL","NFLX","AMZN"]: return "Mega Cap Quality"
    if sector == "Financial Services": return "Financials"
    if sector == "Energy": return "Energy"
    if sector in ["Utilities", "Consumer Defensive", "Healthcare"] or stype == "Defensive": return "Defensive / Stability"
    if stype == "Opportunistic": return "Opportunistic Growth"
    return sg if sg and sg != "nan" else "Core / Balanced"


def _v38_selection_explanation(row):
    parts=[]; score=safe_number(row.get("Score"),0); mom=safe_number(row.get("Momentum Score"),0); rs=safe_number(row.get("Relative Strength vs SPY %"),0); vol=safe_number(row.get("Volatility %"),0); dd=safe_number(row.get("Max Drawdown %"),0); mlp=safe_number(row.get("ML Prob"),None); final=safe_number(row.get("v24 Final Score"),None)
    parts.append(f"פלח שוק: {row.get('Market Segment', _v38_market_segment(row))}")
    parts.append("איכות/ציון גבוה מאוד" if score>=90 else ("איכות בסיסית טובה" if score>=75 else "ציון סביר אך נבחרה בגלל שילוב תיק/סקטור"))
    parts.append("מומנטום חזק" if mom>=12 else ("מומנטום חיובי/מתון" if mom>=0 else "מומנטום חלש אך לא פוסל"))
    parts.append("Relative Strength חזק מול SPY" if rs>=10 else ("Relative Strength סביר" if rs>=-5 else "Relative Strength חלש יחסית — נדרש מעקב"))
    parts.append("תנודתיות נשלטת" if vol<=30 else ("תנודתיות בינונית" if vol<=45 else "תנודתיות גבוהה — גודל פוזיציה מוגבל"))
    if dd<=-35: parts.append("Drawdown עמוק — סטופ/משקל מוגבל")
    elif dd>=-20: parts.append("Drawdown מתון יחסית")
    if mlp is not None: parts.append(f"ML Prob {mlp:.2f}")
    if final is not None: parts.append(f"Final Score {final:.1f}")
    notes=str(row.get("Sector Decision Notes","")).strip()
    if notes: parts.append(notes[:220])
    return " | ".join(parts)


def _v38_build_execution_plan(actions_df, max_buy_slippage_pct=1.5, max_sell_slippage_pct=1.5):
    if actions_df is None or actions_df.empty: return pd.DataFrame()
    df=actions_df.copy(); status=df.get("Status", pd.Series([""]*len(df)))
    df["Signal Price"]=pd.to_numeric(df.get("Current Price"), errors="coerce").fillna(0).round(2)
    df["Suggested Limit Price"]=np.where(status.isin(["BUY"]),(df["Signal Price"]*(1+max_buy_slippage_pct/100)).round(2),np.where(status.isin(["SELL","REDUCE"]),(df["Signal Price"]*(1-max_sell_slippage_pct/100)).round(2),df["Signal Price"]))
    df["Execution Range"]=np.where(status.isin(["BUY"]),f"Buy only up to +{max_buy_slippage_pct:.1f}% above signal",np.where(status.isin(["SELL","REDUCE"]),f"Sell only if not worse than -{max_sell_slippage_pct:.1f}% from signal","No execution needed"))
    df["Cancel Condition"]=np.where(status.isin(["BUY"]),"If price is above limit — rerun dashboard / wait",np.where(status.isin(["SELL","REDUCE"]),"If price gaps below limit — rerun dashboard before acting","No trade"))
    df["Valid Until"]="Next market session / until prices materially change"; df["Manual Approval"]="Required"
    cols=["Action","Ticker","Status","Signal Price","Suggested Limit Price","Execution Range","Approx Shares","Estimated Cost","Stop Price","Urgency","Cancel Condition","Valid Until","Manual Approval","Action Reason"]
    return df[[c for c in cols if c in df.columns]].copy()


def _v38_build_portfolio_health(live_df, exposure_profile=None, target_cash_pct=None):
    if live_df is None or live_df.empty: return pd.DataFrame(), pd.DataFrame(), "No portfolio data"
    df=live_df.copy(); weights=pd.to_numeric(df.get("Actual Portfolio Weight %"), errors="coerce").fillna(0); eq=float(weights.sum()); target_cash=safe_number(target_cash_pct, None)
    if target_cash is None: target_cash=safe_number(df.get("Cash Buffer %", pd.Series([0])).iloc[0] if "Cash Buffer %" in df.columns and len(df) else 0, 0)
    actual_cash=max(0.0,100.0-eq); n=len(df); largest=float(weights.max()) if n else 0; top2=float(weights.sort_values(ascending=False).head(2).sum()) if n else 0
    sector_source="Sector Group" if "Sector Group" in df.columns else ("Sector" if "Sector" in df.columns else None); max_sector=0.0
    if sector_source: max_sector=float(df.groupby(sector_source)["Actual Portfolio Weight %"].sum().max())
    vol=pd.to_numeric(df.get("Volatility %"), errors="coerce").fillna(30); dd=pd.to_numeric(df.get("Max Drawdown %"), errors="coerce").fillna(-20); w=weights/max(eq,1)
    wvol=float((vol*w).sum()) if n else 0; wdd=float((dd*w).sum()) if n else 0
    div=max(0,min(100,100-(max(0,8-n)*8)-max(0,largest-16)*3-max(0,top2-32)*1.8))
    sec=max(0,min(100,100-(max(0,max_sector-35)*2.5 if max_sector>35 else max(0,max_sector-28)*1.0)))
    risk=max(0,min(100,100-max(0,wvol-30)*2.2+(5 if wvol<22 else 0)))
    dds=max(0,min(100,100-(max(0,abs(wdd)-22)*2.0 if wdd<-22 else 0)+(5 if wdd>-15 else 0)))
    cash=max(0,min(100,100-abs(actual_cash-target_cash)*4))
    over_cap=0.0; ps=100
    if "Position Cap %" in df.columns:
        caps=pd.to_numeric(df.get("Position Cap %"), errors="coerce").fillna(16); over_cap=float((weights-caps).clip(lower=0).sum()); ps-=over_cap*5
    ps=max(0,min(100,ps-max(0,largest-18)*3))
    total=div*.20+sec*.20+risk*.20+dds*.20+cash*.10+ps*.10
    status="Healthy" if total>=80 else ("Watch" if total>=65 else "Risky")
    note="התיק נראה בריא: פיזור וסיכון בשליטה." if status=="Healthy" else ("התיק סביר אך דורש מעקב: ייתכן ריכוז סקטוריאלי, תנודתיות או פער מזומן." if status=="Watch" else "התיק מסוכן יחסית: מומלץ לבדוק ריכוזיות, סטופים, מזומן ותנודתיות לפני פעולה.")
    components=pd.DataFrame([
        {"Component":"Diversification","Weight in Score":"20%","Score":round(div,1),"What it checks":f"{n} positions, largest {largest:.1f}%, top 2 {top2:.1f}%"},
        {"Component":"Sector Balance","Weight in Score":"20%","Score":round(sec,1),"What it checks":f"Largest sector/group {max_sector:.1f}%"},
        {"Component":"Risk / Volatility","Weight in Score":"20%","Score":round(risk,1),"What it checks":f"Weighted volatility {wvol:.1f}%"},
        {"Component":"Drawdown","Weight in Score":"20%","Score":round(dds,1),"What it checks":f"Weighted historical max drawdown {wdd:.1f}%"},
        {"Component":"Cash Exposure","Weight in Score":"10%","Score":round(cash,1),"What it checks":f"Actual cash {actual_cash:.1f}% vs target {target_cash:.1f}%"},
        {"Component":"Position Sizing","Weight in Score":"10%","Score":round(ps,1),"What it checks":f"Cap breaches {over_cap:.1f}%, largest position {largest:.1f}%"},])
    summary=pd.DataFrame([{"Portfolio Health Score":round(total,1),"Status":status,"Note":note,"Positions":n,"Equity Exposure %":round(eq,2),"Cash Exposure %":round(actual_cash,2),"Largest Position %":round(largest,2),"Top 2 Positions %":round(top2,2),"Largest Sector/Group %":round(max_sector,2),"Weighted Volatility %":round(wvol,2),"Weighted Drawdown %":round(wdd,2)}])
    return summary, components, note


@st.cache_data(ttl=900)
def build_v35_live_simulation(initial_amount=V35_DEFAULT_PORTFOLIO_AMOUNT, target_stocks=V35_TARGET_STOCKS,
                              max_sector_weight=35, base_satellite_weight=10, stop_loss_pct=V35_STOP_LOSS_PCT,
                              mega_cap_guard_active=False, mega_cap_guard_threshold=75.0, mega_cap_guard_max_rank=12,
                              as_of_date_override=None, price_period="3y"):
    """Build today's paper-trading portfolio from an empty portfolio.

    v35 does not execute trades. It creates a suggested first paper portfolio,
    daily actions table, watchlist, risk profile and Excel export data.
    """
    globals()["V58_MEGA_CAP_GUARD_ACTIVE"] = bool(mega_cap_guard_active)
    globals()["V58_MEGA_CAP_GUARD_THRESHOLD"] = float(mega_cap_guard_threshold)
    globals()["V58_MEGA_CAP_GUARD_MAX_RANK"] = int(mega_cap_guard_max_rank)

    prices = download_prices(UNIVERSE + ["SPY", "QQQ", "^VIX"], period=price_period)
    if prices is None or prices.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), "לא נמצאו נתונים", {}, None, pd.DataFrame(), pd.DataFrame()

    price_dates = prices.dropna(how="all").index
    if as_of_date_override is not None:
        req_date = pd.to_datetime(as_of_date_override)
        available_dates = price_dates[price_dates <= req_date]
        if len(available_dates) == 0:
            return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), "אין נתונים לפני תאריך הסימולציה שנבחר", {}, None, pd.DataFrame(), pd.DataFrame()
        as_of_date = available_dates.max()
    else:
        as_of_date = price_dates.max()
    exposure_profile = compute_exposure_engine(prices, as_of_date)
    globals()["CURRENT_ROTATION_PROFILE"] = exposure_profile
    vix_adapt = compute_vix_adaptive_from_prices(prices, as_of_date)

    target_exposure = float(safe_number(exposure_profile.get("Target Exposure"), 1.0))
    target_exposure = max(0.0, min(1.0, target_exposure))
    market_cash_pct = round((1 - target_exposure) * 100, 2)
    satellite_mult = safe_number(vix_adapt.get("Satellite Multiplier"), 1.0)
    satellite_target = max(0, min(20, base_satellite_weight * satellite_mult))

    scores = compute_walk_forward_scores(prices, as_of_date)
    if scores is None or scores.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), "אין מספיק נתונים לבחירה", exposure_profile, as_of_date, pd.DataFrame(), pd.DataFrame()

    scores = scores.copy()
    scores = _v6487_score_floor_with_benchmark_etf(scores, 55, exposure_profile)
    if "Relative Strength vs SPY %" in scores.columns:
        scores = scores[(scores["Relative Strength vs SPY %"].isna()) | (scores["Relative Strength vs SPY %"] >= -15)]

    for k, v in vix_adapt.items():
        if k not in scores.columns:
            scores[k] = v

    try:
        scores, model_status, _ = _v19_apply_ml_layer(
            scores, train_rows=[], ml_threshold=0.50, use_sklearn=True,
            current_date=as_of_date, vix_context=vix_adapt
        )
    except Exception as e:
        model_status = f"ML layer skipped: {e}"
        scores["ML Prob"] = 0.50
        scores["ML Adjusted Weight"] = scores.get("Hybrid Weight", 10)

    scores = _v24_apply_sector_intelligence(scores)
    rank_col = "v24 Final Score" if "v24 Final Score" in scores.columns else "Hybrid Weight"
    scores = _v6484_apply_nasdaq_participation_overlay(scores, exposure_profile)
    scores = _v6485_apply_technical_overlay(scores, exposure_profile)
    scores = _v6487_apply_benchmark_profit_overlay(scores, exposure_profile)
    scores = scores.sort_values([rank_col, "Score", "Momentum Score"], ascending=[False, False, False]).head(80)
    # V57: keep the full daily candidate universe for the Universe Scores tab / Excel export.
    globals()["V57_FULL_DAILY_UNIVERSE"] = scores.copy()
    globals()["V61_CURRENT_VIX_CONTEXT"] = {
        "VIX": vix_adapt.get("VIX"),
        "VIX Warning": bool(vix_adapt.get("VIX Warning")),
        "Recovery Signal": bool(vix_adapt.get("Recovery Signal")),
        "Exposure Regime": exposure_profile.get("Exposure Regime"),
        "Rotation Regime": exposure_profile.get("Rotation Regime"),
        "Market Strength": exposure_profile.get("Market Strength"),
        "Nasdaq Participation Mode": bool(exposure_profile.get("Nasdaq Participation Mode")),
        "QQQ Leadership Signal": bool(exposure_profile.get("QQQ Leadership Signal")),
        "QQQ Thrust ReEntry Signal": bool(exposure_profile.get("QQQ Thrust ReEntry Signal")),
        "Preferred Benchmark": exposure_profile.get("Preferred Benchmark"),
        "QQQ 1D %": exposure_profile.get("QQQ 1D %"),
        "SPY 1D %": exposure_profile.get("SPY 1D %"),
        "Micro Warning Signal": bool(exposure_profile.get("Micro Warning Signal")),
    }

    selected, persisted_count = _select_walk_forward_rows_v19_ml(
        scores, max_stocks=int(target_stocks), current_weights=None, active_mask=None,
        smart_score=65, smart_rs=-10, smart_momentum=-2,
        smart_max_persist_pct=0, smart_max_rank=50,
        winner_protection=False
    )
    if selected is None or selected.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), "לא נבחרו מניות", exposure_profile, as_of_date, pd.DataFrame(), pd.DataFrame()

    selected = selected.head(int(target_stocks)).copy()
    selected["Sleeve"] = selected["Stock Type"].apply(lambda x: "Satellite" if x in ["Defense", "Opportunistic"] else "Core")
    def _price_asof(ticker):
        try:
            if ticker not in prices.columns:
                return np.nan
            s = prices[ticker].dropna()
            s = s[s.index <= as_of_date]
            return round(float(s.iloc[-1]), 2) if not s.empty else np.nan
        except Exception:
            return np.nan
    selected["Current Price"] = selected["Ticker"].apply(_price_asof)
    selected["Entry Price"] = selected["Current Price"]
    selected["Stop Price"] = (selected["Entry Price"] * (1 - stop_loss_pct)).round(2)

    weight_col = rank_col
    selected[weight_col] = pd.to_numeric(selected[weight_col], errors="coerce").fillna(10)
    selected["Target Weight %"] = 0.0
    sat_mask = selected["Sleeve"].eq("Satellite")
    core_mask = ~sat_mask
    if core_mask.any():
        selected.loc[core_mask, "Target Weight %"] = selected.loc[core_mask, weight_col] / selected.loc[core_mask, weight_col].sum() * (100 - satellite_target)
    if sat_mask.any():
        selected.loc[sat_mask, "Target Weight %"] = selected.loc[sat_mask, weight_col] / selected.loc[sat_mask, weight_col].sum() * satellite_target

    # sector cap on target equity allocation
    if "Sector" not in selected.columns:
        selected["Sector"] = selected.get("Sector Group", "Unknown")
    try:
        temp = selected.rename(columns={"Target Weight %": "Weight %"}).copy()
        temp = enforce_sector_cap(temp, max_sector_weight)
        selected["Target Weight %"] = temp["Weight %"].values
    except Exception:
        selected["Target Weight %"] = selected["Target Weight %"] / selected["Target Weight %"].sum() * 100

    # v35.1: single-position cap before applying market exposure.
    selected = _v35_apply_position_caps(selected, "Target Weight %")

    selected["Actual Portfolio Weight %"] = (selected["Target Weight %"] * target_exposure).round(2)
    selected["Cash Buffer %"] = market_cash_pct
    selected["Investment Amount"] = (initial_amount * selected["Actual Portfolio Weight %"] / 100).round(2)
    selected["Approx Shares"] = selected.apply(lambda r: int(r["Investment Amount"] // r["Current Price"]) if pd.notna(r["Current Price"]) and r["Current Price"] > 0 else 0, axis=1)
    selected["Estimated Cost"] = (selected["Approx Shares"] * selected["Current Price"]).round(2)
    selected["P/L %"] = 0.0
    selected["P/L $"] = 0.0
    selected["Status"], selected["Action Reason"] = zip(*selected.apply(lambda r: _v35_status_from_row(r, exposure_profile), axis=1))
    selected["Manual Approval"] = "Required"
    selected["As Of"] = pd.to_datetime(as_of_date).strftime("%Y-%m-%d")
    selected["Market Segment"] = selected.apply(_v38_market_segment, axis=1)
    selected["Selection Explanation"] = selected.apply(_v38_selection_explanation, axis=1)

    portfolio_cols = [
        "As Of", "Ticker", "Market Segment", "Stock Type", "Sector Group", "Sleeve", "Selection Explanation", "Current Price", "Entry Price", "Approx Shares",
        "Estimated Cost", "Target Weight %", "Position Cap %", "Actual Portfolio Weight %", "Cash Buffer %", "P/L %", "P/L $",
        "Stop Price", "Score", "Momentum Score", "Relative Strength vs SPY %", "Technical Health Score", "Technical Entry Gate", "Technical Exit Risk",
        "Price vs MA50 %", "Price vs MA150 %", "MA50 Slope 20D %", "RSI", "MACD Histogram", "V64.8.5 Technical Note",
        "Volatility %", "Max Drawdown %",
        "ML Prob", "v24 Final Score", "V58.1 Mega Cap Guard", "Status", "Action Reason", "Manual Approval"
    ]
    portfolio_cols = [c for c in portfolio_cols if c in selected.columns]
    live_df = selected[portfolio_cols].copy()

    actions_df = live_df[[c for c in ["Ticker", "Status", "Action Reason", "Current Price", "Approx Shares", "Estimated Cost", "Stop Price", "Actual Portfolio Weight %", "Manual Approval"] if c in live_df.columns]].copy()
    actions_df.insert(0, "Action", actions_df["Status"].map({"BUY": "Open Paper Position", "WATCH": "Watch / No Buy", "HOLD": "Hold", "SELL": "Sell", "REDUCE": "Reduce"}).fillna("Review"))
    actions_df["Urgency"] = actions_df["Status"].map({"BUY": "Medium", "WATCH": "Low"}).fillna("Medium")

    selected_tickers = set(selected["Ticker"].tolist())
    watch = scores[~scores["Ticker"].isin(selected_tickers)].head(20).copy()
    watch["Current Price"] = watch["Ticker"].apply(lambda t: round(float(prices[t].dropna().iloc[-1]), 2) if t in prices.columns and not prices[t].dropna().empty else np.nan)
    watch["Watch Reason"] = watch.apply(lambda r: _v24_decision_explanation(r, selected=False), axis=1)
    watchlist_cols = ["Ticker", "Stock Type", "Sector Group", "Current Price", "Score", "Momentum Score", "Relative Strength vs SPY %", "Technical Health Score", "Technical Entry Gate", "Technical Exit Risk", "RSI", "MACD Histogram", "Volatility %", "Max Drawdown %", "ML Prob", "v24 Final Score", "v24 Decision Pressure", "V64.8.5 Technical Note", "Watch Reason"]
    watchlist_cols = [c for c in watchlist_cols if c in watch.columns]
    watchlist_df = watch[watchlist_cols].copy()

    regime_label = _v35_regime_label(exposure_profile)
    buys = int((live_df["Status"] == "BUY").sum()) if "Status" in live_df.columns else 0
    watches = int((live_df["Status"] == "WATCH").sum()) if "Status" in live_df.columns else 0
    summary = {
        "As Of": pd.to_datetime(as_of_date).strftime("%Y-%m-%d"),
        "V35 Regime": regime_label,
        "Rotation Regime": exposure_profile.get("Rotation Regime"),
        "Target Exposure %": round(target_exposure * 100, 2),
        "Cash Buffer %": market_cash_pct,
        "Target Stocks": int(target_stocks),
        "Selected Stocks": len(live_df),
        "Buy Signals": buys,
        "Watch Signals": watches,
        "Avg Technical Health": round(selected["Technical Health Score"].mean(), 2) if "Technical Health Score" in selected.columns else None,
        "VIX": vix_adapt.get("VIX"),
        "VIX Mode": vix_adapt.get("VIX Mode"),
        "Market Strength": exposure_profile.get("Market Strength"),
        "Model Status": model_status,
    }
    summary_df = pd.DataFrame([summary])

    tickers_text = ", ".join(live_df["Ticker"].tolist())
    daily_report = (
        f"דוח V35 יומי — {summary['As Of']}\n"
        f"מצב שוק: {regime_label} | Rotation: {summary['Rotation Regime']} | VIX: {summary['VIX']}\n"
        f"חשיפה מומלצת: {summary['Target Exposure %']}% מניות / {summary['Cash Buffer %']}% מזומן.\n"
        f"תיק פתיחה מומלץ לסימולציה: {tickers_text}.\n"
        f"פעולות היום: {buys} קניות סימולציה, {watches} למעקב בלבד.\n"
        f"הערה: כל פעולה דורשת אישור ידני. זהו Paper Trading ולא ייעוץ השקעות."
    )

    ibi_tracker_df, ibi_summary_df = _v35_build_ibi_tracker(live_df, initial_amount)
    return live_df, actions_df, watchlist_df, summary_df, daily_report, exposure_profile, as_of_date, ibi_tracker_df, ibi_summary_df



# =========================
# V57 Daily Trading Workflow Helpers
# =========================

def _v57_journal_path():
    build_dir = Path(__file__).parent.parent / "build"
    build_dir.mkdir(exist_ok=True)
    return build_dir / "v57_daily_trading_journal.csv"


def _v57_load_historical_journal():
    path = _v57_journal_path()
    if path.exists():
        try:
            return pd.read_csv(path)
        except Exception:
            return pd.DataFrame()
    return pd.DataFrame()


def _v57_append_historical_journal(journal_df):
    try:
        if journal_df is None or journal_df.empty:
            return False, "אין רשומות לשמירה."
        path = _v57_journal_path()
        old = _v57_load_historical_journal()
        out = pd.concat([old, journal_df], ignore_index=True) if old is not None and not old.empty else journal_df.copy()
        # Prevent exact duplicate rows from repeated clicks on the same day.
        subset = [c for c in ["Date", "Ticker", "Action", "Today Status", "Score", "Rank"] if c in out.columns]
        if subset:
            out = out.drop_duplicates(subset=subset, keep="last")
        out.to_csv(path, index=False)
        return True, f"נשמר יומן היסטורי: {path}"
    except Exception as e:
        return False, str(e)


def _v57_action_severity(action, row=None, summary_df=None):
    """0-5 severity scale. SELL is not automatically urgent unless risk/regime/score justify it."""
    action = str(action or "").upper()
    row = row if row is not None else {}
    score = safe_number(row.get("Today Score", row.get("Score", np.nan)), np.nan)
    rs = safe_number(row.get("Today RS vs SPY %", row.get("Relative Strength vs SPY %", np.nan)), np.nan)
    mom = safe_number(row.get("Today Momentum", row.get("Momentum Score", np.nan)), np.nan)
    if "SELL" in action or "REMOVED" in action:
        sev = 3
        if (pd.notna(score) and score < 60) or (pd.notna(rs) and rs < -10) or (pd.notna(mom) and mom < -5):
            sev = 4
        return sev
    if "ADD" in action or "BUY" in action:
        if pd.notna(score) and score >= 82:
            return 4
        return 3
    if "KEEP" in action or "HOLD" in action:
        return 1
    return 2


def _v57_urgency_from_severity(sev):
    try:
        sev = int(sev)
    except Exception:
        sev = 2
    if sev >= 5:
        return "High / Risk Action"
    if sev == 4:
        return "High Review"
    if sev == 3:
        return "Medium"
    if sev == 2:
        return "Low Review"
    return "Low / Monitor"


def _v57_conviction_score(row):
    """Transparent daily conviction score, 0-100, using whatever columns are available."""
    score = safe_number(row.get("Score"), 65)
    mom = safe_number(row.get("Momentum Score"), 0)
    rs = safe_number(row.get("Relative Strength vs SPY %"), 0)
    vol = safe_number(row.get("Volatility %"), 30)
    dd = abs(safe_number(row.get("Max Drawdown %"), 20))
    tech = safe_number(row.get("Technical Health Score"), 50)
    final = safe_number(row.get("v24 Final Score", row.get("Final Model Score", score)), score)
    # Normalize components gently. This is intentionally explainable, not ML magic.
    q = max(0, min(100, score)) * 0.23
    m = max(0, min(100, 50 + mom * 2.0)) * 0.20
    r = max(0, min(100, 50 + rs * 2.0)) * 0.18
    risk = max(0, min(100, 100 - vol * 1.1 - dd * 0.4)) * 0.15
    f = max(0, min(100, final)) * 0.16
    t = max(0, min(100, tech)) * 0.08
    return round(q + m + r + risk + f + t, 1)


def _v57_short_stock_explanation(row, selected=False):
    t = row.get("Ticker", "")
    sector = row.get("Sector Group", row.get("Sector", "Unknown"))
    score = safe_number(row.get("Score"), np.nan)
    rs = safe_number(row.get("Relative Strength vs SPY %"), np.nan)
    mom = safe_number(row.get("Momentum Score"), np.nan)
    vol = safe_number(row.get("Volatility %"), np.nan)
    parts = []
    if pd.notna(score):
        parts.append(f"Score {round(score,1)}")
    if pd.notna(rs):
        parts.append("RS חיובי" if rs >= 0 else "RS חלש")
    if pd.notna(mom):
        parts.append("מומנטום חיובי" if mom >= 0 else "מומנטום שלילי")
    if pd.notna(vol):
        parts.append("תנודתיות נמוכה/סבירה" if vol <= 35 else "תנודתיות גבוהה")
    prefix = "נבחרה" if selected else "לא נבחרה / Watch"
    return f"{prefix}: {t} | {sector} | " + " | ".join(parts)




def _v58_why_not_selected(row, cutoff_score=None, selected_sector_counts=None, selected_tickers=None, mega_context=None):
    """Human-readable selection audit for every non-selected stock."""
    selected_tickers = selected_tickers or set()
    selected_sector_counts = selected_sector_counts or {}
    mega_context = mega_context or {}
    t = str(row.get("Ticker", "")).upper()
    status = str(row.get("Universe Status", ""))
    sg = str(row.get("Sector Group", "Unknown"))
    rank = safe_number(row.get("Daily Rank"), np.nan)
    final = safe_number(row.get("v24 Final Score", row.get("Score", np.nan)), np.nan)
    conv = safe_number(row.get("Conviction Score", np.nan), np.nan)
    score = safe_number(row.get("Score", np.nan), np.nan)
    mom = safe_number(row.get("Momentum Score", np.nan), np.nan)
    rs = safe_number(row.get("Relative Strength vs SPY %", np.nan), np.nan)
    vol = safe_number(row.get("Volatility %", np.nan), np.nan)
    dd = safe_number(row.get("Max Drawdown %", np.nan), np.nan)
    if t in selected_tickers or status == "Selected":
        return "נבחרה: עברה את סף הדירוג והתאימה לתמהיל התיק היומי."
    reasons=[]
    if status.lower().startswith("watch") or "Watch" in status:
        reasons.append("Watchlist: קרובה לכניסה אך לא בתוך סל הבחירה הסופי")
    if cutoff_score is not None and pd.notna(final):
        gap = float(cutoff_score) - float(final)
        if gap > 0:
            reasons.append(f"Below cutoff: Final Score נמוך מסף Top Selection בכ-{gap:.1f} נקודות")
        else:
            reasons.append("Score מספיק גבוה, אך נבלמה בגלל מגבלת פיזור/סקטור/מספר מניות")
    if pd.notna(rank) and rank > 12:
        reasons.append(f"Rank {int(rank)}: מחוץ לטופ 12 ולכן פחות דחופה לפעולה")
    if pd.notna(mom) and mom < 0:
        reasons.append("Momentum חלש/שלילי")
    if pd.notna(rs) and rs < 0:
        reasons.append("Relative Strength חלש מול SPY")
    if pd.notna(vol) and vol > 45:
        reasons.append("תנודתיות גבוהה")
    if pd.notna(dd) and dd < -35:
        reasons.append("Drawdown היסטורי עמוק")
    if selected_sector_counts.get(sg,0) >= 2 and sg in ["Semiconductors/AI", "Core/Balanced", "Defense/Aerospace"]:
        reasons.append(f"Sector exposure: כבר קיימת חשיפה משמעותית ל-{sg}")
    if sg == "Mega Cap Quality":
        avg_mega = mega_context.get("Avg Mega Conviction")
        selected_mega = mega_context.get("Selected Mega Count", 0)
        if avg_mega is not None and avg_mega >= 75 and selected_mega == 0 and pd.notna(rank) and rank <= 12:
            reasons.append("Mega Guard Candidate: איכות גבוהה, אין Mega בתיק, והמניה בטופ 12 — כדאי לבדוק עם דגל V58")
        elif selected_mega == 0:
            reasons.append("Mega Cap איכותית אך לא נבחרה: נשארת למעקב אם אין יתרון יחסי מספיק מול Top 8")
    if not reasons:
        reasons.append("לא נבחרה בעיקר בגלל דירוג יחסי נמוך מול מועמדים חזקים יותר או מגבלת מספר מניות")
    return " | ".join(reasons)


def _v58_risk_layer_guide():
    return pd.DataFrame([
        {"Layer":"Volatility", "What it measures":"כמה המניה תנודתית יחסית", "How it affects selection":"תנודתיות גבוהה מקטינה Conviction/Health ולעיתים משאירה מניה ל-Watch במקום בחירה", "Typical interpretation":"נמוכה/בינונית = יציב יותר; גבוהה = דורש מומנטום חזק כדי להצדיק כניסה"},
        {"Layer":"Max Drawdown", "What it measures":"הירידה ההיסטורית המקסימלית מהשיא", "How it affects selection":"Drawdown עמוק הוא קנס סיכון, במיוחד במניות High Beta", "Typical interpretation":"Drawdown עמוק אומר שהמניה יודעת להכאיב גם אם הסיפור העסקי טוב"},
        {"Layer":"VIX", "What it measures":"מדד הפחד בשוק האופציות על S&P 500", "How it affects selection":"משפיע בעיקר על חשיפה/מזומן ועל העדפה למניות יציבות יותר", "Typical interpretation":"VIX נמוך = Risk-On נוח יותר; VIX גבוה = להיזהר ממניות תנודתיות"},
        {"Layer":"Fear Regime", "What it measures":"שילוב VIX, שינויי VIX, רוחב שוק וירידות קצרות", "How it affects selection":"לא בוחר מניות לבד; הוא משנה את מידת הגז/ברקס של המערכת", "Typical interpretation":"Normal / Warning / Risk-Off / Recovery"},
        {"Layer":"Market Regime", "What it measures":"מגמת SPY/QQQ, מעל/מתחת ממוצעים, מומנטום ורוחב שוק", "How it affects selection":"קובע האם להעדיף AI/Momentum, Quality, Defense או מזומן", "Typical interpretation":"Risk-On = אפשר לתת למומנטום לרוץ; Risk-Off = איכות/יציבות"},
    ])

def _v57_build_universe_scores(live_df, watchlist_df, as_of_date=None):
    """Build the daily stock universe table.

    Priority: use the full V57 candidate universe captured during the live scoring run.
    Fallback: selected + watchlist only. This keeps the tab useful even if an older code path is used.
    """
    selected_set=set()
    watch_set=set()
    if live_df is not None and not live_df.empty and "Ticker" in live_df.columns:
        selected_set=set(live_df["Ticker"].astype(str).str.upper().str.strip())
    if watchlist_df is not None and not watchlist_df.empty and "Ticker" in watchlist_df.columns:
        watch_set=set(watchlist_df["Ticker"].astype(str).str.upper().str.strip())

    base = globals().get("V57_FULL_DAILY_UNIVERSE", pd.DataFrame())
    if base is not None and isinstance(base, pd.DataFrame) and not base.empty and "Ticker" in base.columns:
        uni = base.copy()
        uni["Ticker"] = uni["Ticker"].astype(str).str.upper().str.strip()
        uni["Universe Status"] = uni["Ticker"].apply(lambda t: "Selected" if t in selected_set else ("Watchlist" if t in watch_set else "Scored / Rejected"))
    else:
        frames=[]
        if live_df is not None and not live_df.empty:
            d=live_df.copy(); d["Universe Status"]="Selected"; frames.append(d)
        if watchlist_df is not None and not watchlist_df.empty:
            d=watchlist_df.copy(); d["Universe Status"]="Watchlist / Rejected"; frames.append(d)
        if not frames:
            return pd.DataFrame(), pd.DataFrame()
        uni=pd.concat(frames, ignore_index=True, sort=False)
        uni["Ticker"] = uni["Ticker"].astype(str).str.upper().str.strip()

    # Add selected/live fields such as weights and current prices when available.
    if live_df is not None and not live_df.empty and "Ticker" in live_df.columns:
        merge_cols=[c for c in ["Ticker","Current Price","Actual Portfolio Weight %","Target Weight %","Selection Explanation","Action Reason","Status","Market Segment"] if c in live_df.columns]
        if len(merge_cols)>1:
            live_small=live_df[merge_cols].copy()
            live_small["Ticker"]=live_small["Ticker"].astype(str).str.upper().str.strip()
            uni=uni.merge(live_small, on="Ticker", how="left", suffixes=("", "_Selected"))
            for c in ["Current Price","Actual Portfolio Weight %","Target Weight %","Market Segment"]:
                alt=f"{c}_Selected"
                if alt in uni.columns:
                    if c not in uni.columns:
                        uni[c]=uni[alt]
                    else:
                        uni[c]=uni[c].where(uni[c].notna(), uni[alt])
    if watchlist_df is not None and not watchlist_df.empty and "Ticker" in watchlist_df.columns:
        merge_cols=[c for c in ["Ticker","Current Price","Watch Reason"] if c in watchlist_df.columns]
        if len(merge_cols)>1:
            w=watchlist_df[merge_cols].copy(); w["Ticker"]=w["Ticker"].astype(str).str.upper().str.strip()
            uni=uni.merge(w,on="Ticker",how="left",suffixes=("","_Watch"))
            if "Current Price_Watch" in uni.columns:
                if "Current Price" not in uni.columns:
                    uni["Current Price"]=uni["Current Price_Watch"]
                else:
                    uni["Current Price"]=uni["Current Price"].where(uni["Current Price"].notna(),uni["Current Price_Watch"])

    uni["Date"] = pd.to_datetime(as_of_date).strftime("%Y-%m-%d") if as_of_date is not None else datetime.now().strftime("%Y-%m-%d")
    if "Sector Group" not in uni.columns:
        uni["Sector Group"] = uni.get("Sector", "Unknown")
    try:
        uni = _v59_apply_taxonomy_to_scores(uni)
    except Exception:
        pass
    uni["Conviction Score"] = uni.apply(_v57_conviction_score, axis=1)
    sort_cols=[c for c in ["Universe Status","Conviction Score","Score"] if c in uni.columns]
    uni = uni.sort_values(["Conviction Score", "Score"] if "Score" in uni.columns else ["Conviction Score"], ascending=False).reset_index(drop=True)
    uni["Daily Rank"] = np.arange(1, len(uni)+1)
    uni["Short Explanation"] = uni.apply(lambda r: _v57_short_stock_explanation(r, selected=str(r.get("Universe Status"))=="Selected"), axis=1)
    selected_mask = uni["Universe Status"].astype(str).eq("Selected")
    cutoff_score = None
    if selected_mask.any() and "v24 Final Score" in uni.columns:
        cutoff_score = pd.to_numeric(uni.loc[selected_mask, "v24 Final Score"], errors="coerce").min()
    elif selected_mask.any() and "Score" in uni.columns:
        cutoff_score = pd.to_numeric(uni.loc[selected_mask, "Score"], errors="coerce").min()
    selected_sector_counts = uni.loc[selected_mask].groupby("Sector Group").size().to_dict() if "Sector Group" in uni.columns else {}
    selected_tickers = set(uni.loc[selected_mask, "Ticker"].astype(str).str.upper()) if "Ticker" in uni.columns else set()
    mega_mask = uni["Sector Group"].astype(str).eq("Mega Cap Quality") if "Sector Group" in uni.columns else pd.Series(False, index=uni.index)
    mega_context = {
        "Avg Mega Conviction": float(pd.to_numeric(uni.loc[mega_mask, "Conviction Score"], errors="coerce").mean()) if mega_mask.any() else None,
        "Selected Mega Count": int((mega_mask & selected_mask).sum()) if mega_mask.any() else 0,
    }
    uni["Top Selection Cutoff"] = round(float(cutoff_score), 2) if cutoff_score is not None and pd.notna(cutoff_score) else np.nan
    uni["Why Not Selected / Selection Audit"] = uni.apply(lambda r: _v58_why_not_selected(r, cutoff_score, selected_sector_counts, selected_tickers, mega_context), axis=1)
    uni["V58.3 Guard Candidate"] = uni["Why Not Selected / Selection Audit"].astype(str).str.contains("Mega Guard Candidate", na=False)
    show_cols=["Date","Daily Rank","Ticker","Universe Status","Primary Category","Sector Group","Style Tag","Portfolio Role","Risk Type","Mega Eligible","High Beta","Stock Type","Market Segment","Conviction Score","Score","v24 Final Score","Top Selection Cutoff","V58.3 Guard Candidate","Momentum Score","Relative Strength vs SPY %","Technical Health Score","Technical Entry Gate","Technical Exit Risk","Price vs MA50 %","Price vs MA150 %","MA50 Slope 20D %","RSI","MACD Histogram","V64.8.5 Technical Note","Volatility %","Max Drawdown %","Current Price","Actual Portfolio Weight %","Target Weight %","Short Explanation","Why Not Selected / Selection Audit"]
    show_cols=[c for c in show_cols if c in uni.columns]
    universe_df=uni[show_cols].copy()
    sector_summary = universe_df.groupby("Sector Group", dropna=False).agg(
        Candidates=("Ticker","count"),
        Selected=("Universe Status", lambda s: int((s=="Selected").sum())),
        Watchlist=("Universe Status", lambda s: int(s.astype(str).str.contains("Watch", case=False, na=False).sum())),
        Avg_Conviction=("Conviction Score","mean"),
        Avg_Score=("Score","mean") if "Score" in universe_df.columns else ("Conviction Score","mean"),
    ).reset_index()
    sector_summary["Avg_Conviction"] = sector_summary["Avg_Conviction"].round(1)
    if "Avg_Score" in sector_summary.columns:
        sector_summary["Avg_Score"] = sector_summary["Avg_Score"].round(1)
    sector_summary["Comment"] = sector_summary.apply(lambda r: "סקטור פעיל בתיק" if r.get("Selected",0)>0 else ("סקטור במעקב" if r.get("Watchlist",0)>0 else "נבדק אך לא נבחר"), axis=1)
    try:
        mega_rows = sector_summary[sector_summary["Sector Group"].astype(str).eq("Mega Cap Quality")]
        if not mega_rows.empty:
            idx = mega_rows.index[0]
            if float(sector_summary.loc[idx,"Avg_Conviction"]) >= 75 and int(sector_summary.loc[idx,"Selected"]) == 0:
                sector_summary.loc[idx,"Comment"] = "Mega איכותי אך לא נבחר — בדוק V58.1 Guard / Top 12"
    except Exception:
        pass
    return universe_df, sector_summary

def _v57_build_daily_journal(live_df, old_memory_df, summary_df, watchlist_df=None, imported_stock_diff_df=None, as_of_date=None):
    date = pd.to_datetime(as_of_date).strftime("%Y-%m-%d") if as_of_date is not None else datetime.now().strftime("%Y-%m-%d")
    regime = summary_df.iloc[0].get("V35 Regime", "") if summary_df is not None and not summary_df.empty else ""
    exposure = summary_df.iloc[0].get("Target Exposure %", None) if summary_df is not None and not summary_df.empty else None
    vix = summary_df.iloc[0].get("VIX", None) if summary_df is not None and not summary_df.empty else None

    if imported_stock_diff_df is not None and not imported_stock_diff_df.empty:
        rows=[]
        for _,r in imported_stock_diff_df.iterrows():
            action = str(r.get("Change", ""))
            if "KEEP" in action:
                action_clean="HOLD"
            elif "ADD" in action or "BUY" in action:
                action_clean="BUY"
            elif "SELL" in action or "REMOVED" in action or "REMOVE" in action:
                action_clean="SELL"
            else:
                action_clean="REVIEW"
            sev=_v57_action_severity(action, r, summary_df)
            rows.append({
                "Date": date,
                "Ticker": r.get("Ticker"),
                "Action": action_clean,
                "Change Type": action,
                "Yesterday Status": r.get("Previous Status"),
                "Today Status": r.get("Today Status"),
                "Reason": r.get("Explanation / Why"),
                "Score": r.get("Today Score"),
                "Momentum": r.get("Today Momentum"),
                "RS vs SPY %": r.get("Today RS vs SPY %"),
                "Sector": r.get("Today Sector Group"),
                "Previous Weight %": r.get("Previous Weight %"),
                "Today Weight %": r.get("Today Weight %"),
                "Weight Change %": r.get("Weight Change %"),
                "Severity": sev,
                "Urgency": _v57_urgency_from_severity(sev),
                "Regime": regime,
                "Exposure %": exposure,
                "VIX": vix,
                "Manual Approval": "Not Required / No Action" if action_clean == "HOLD" else "Required",
            })
        return pd.DataFrame(rows)

    # Fallback if no imported previous file: compare to local memory.
    old=set()
    old_weight_map={}
    if old_memory_df is not None and not old_memory_df.empty and "Ticker" in old_memory_df.columns:
        old_memory_norm = old_memory_df.copy()
        old_memory_norm["Ticker"] = old_memory_norm["Ticker"].astype(str).str.upper().str.strip()
        old=set(old_memory_norm["Ticker"])
        try:
            prev_pos = _v641_previous_positions_from_memory(old_memory_norm, V35_DEFAULT_PORTFOLIO_AMOUNT)
            if prev_pos is not None and not prev_pos.empty:
                old_weight_map = dict(zip(prev_pos["Ticker"].astype(str).str.upper(), pd.to_numeric(prev_pos["Actual Portfolio Weight %"], errors="coerce")))
        except Exception:
            old_weight_map = {}
    rows=[]
    for _,r in live_df.iterrows():
        t=str(r.get("Ticker","")).upper().strip()
        action="HOLD" if t in old else "BUY"
        sev=1 if action=="HOLD" else 3
        prev_w = safe_number(old_weight_map.get(t), None) if t in old else None
        today_w = safe_number(r.get("Actual Portfolio Weight %"), None)
        rows.append({
            "Date": date,"Ticker": t,"Action": action,"Change Type": action,
            "Yesterday Status": "In Memory" if t in old else "Not in Memory",
            "Today Status": r.get("Status"),"Reason": r.get("Action Reason", r.get("Selection Explanation")),
            "Score": r.get("Score"),"Momentum": r.get("Momentum Score"),"RS vs SPY %": r.get("Relative Strength vs SPY %"),"Sector": r.get("Sector Group"),
            "Previous Weight %": round(prev_w, 2) if prev_w is not None else None,"Today Weight %": today_w,"Weight Change %": round((today_w or 0) - (prev_w or 0), 2) if prev_w is not None and today_w is not None else None,
            "Severity": sev,"Urgency": _v57_urgency_from_severity(sev),"Regime": regime,"Exposure %": exposure,"VIX": vix,"Manual Approval":"Not Required / No Action" if action=="HOLD" else "Required"
        })
    for t in sorted(old - set(live_df["Ticker"].astype(str).str.upper().str.strip())):
        rows.append({"Date": date,"Ticker": t,"Action": "SELL","Change Type": "SELL / REMOVED","Yesterday Status":"In Memory","Today Status":"Not Selected","Reason":"הייתה בזיכרון ואינה נבחרת היום — בדיקת מכירה ידנית","Severity":3,"Urgency":"Medium","Regime":regime,"Exposure %":exposure,"VIX":vix,"Manual Approval":"Required"})
    return pd.DataFrame(rows)


def _v57_build_trade_tickets(daily_journal_df, live_df, previous_df=None, portfolio_amount=50000):
    if daily_journal_df is None or daily_journal_df.empty:
        return pd.DataFrame()
    live_map={}
    if live_df is not None and not live_df.empty and "Ticker" in live_df.columns:
        live_map={str(r.get("Ticker")).upper().strip(): r for _,r in live_df.iterrows()}
    prev_map={}
    if previous_df is not None and not previous_df.empty and "Ticker" in previous_df.columns:
        prev_map={str(r.get("Ticker")).upper().strip(): r for _,r in previous_df.iterrows()}
    rows=[]
    for _,j in daily_journal_df.iterrows():
        t=str(j.get("Ticker","")).upper().strip()
        execute_flag = str(j.get("Execute?", "")).strip().lower()
        live_policy_action = str(j.get("Live Policy Action", "")).upper().strip()
        # V64.6 hard rule: Trade Tickets are created only from rows that the live policy marks for manual execution.
        if "Execute?" in daily_journal_df.columns and "manual" not in execute_flag:
            continue
        raw_action = str(j.get("Action","REVIEW")).upper().strip()
        if "SELL" in live_policy_action:
            action = "SELL"
        elif "BUY" in live_policy_action:
            action = "BUY"
        elif "REDUCE" in live_policy_action:
            action = "REDUCE"
        else:
            action = raw_action
        lr=live_map.get(t, {})
        pr=prev_map.get(t, {})
        target_w=safe_number(j.get("Today Weight %", lr.get("Actual Portfolio Weight %", 0)), 0)
        prev_w=safe_number(j.get("Previous Weight %", pr.get("Actual Portfolio Weight %", pr.get("Portfolio Weight %", 0))), 0)
        price=safe_number(lr.get("Current Price", pr.get("Current Price", pr.get("Entry Price", np.nan))), np.nan)
        if action=="BUY":
            dollar=max(0, portfolio_amount*target_w/100)
        elif action in ["SELL", "SELL REVIEW"]:
            dollar=max(0, portfolio_amount*prev_w/100)
        elif action=="HOLD":
            dollar=0
        else:
            dollar=abs(portfolio_amount*(target_w-prev_w)/100)
        shares=int(dollar//price) if pd.notna(price) and price>0 else 0
        manual_approval = "Not required / monitoring only" if action=="HOLD" else "Required before real trade"
        rows.append({
            "Date": j.get("Date"),"Action": action,"Ticker": t,"Previous Weight %": round(prev_w,2),"Target Weight %": round(target_w,2),
            "Estimated Dollar Amount": round(dollar,2),"Reference Price": round(price,2) if pd.notna(price) else None,"Estimated Shares": shares,
            "Estimated Commission $": _v36_trade_commission(shares),"Urgency": j.get("Urgency"),"Severity": j.get("Severity"),
            "Reason": j.get("Reason"),"Manual Approval": manual_approval,
        })
    return pd.DataFrame(rows)




def _v646_price_source_map(*dfs):
    """Build a robust ticker -> current price map from live/model/universe/watchlist tables."""
    price = {}
    meta = {}
    for df in dfs:
        if df is None or not isinstance(df, pd.DataFrame) or df.empty or "Ticker" not in df.columns:
            continue
        for _, r in df.iterrows():
            t = str(r.get("Ticker", "")).upper().strip()
            if not t:
                continue
            cur = safe_number(r.get("Current Price", r.get("Price", np.nan)), np.nan)
            if pd.notna(cur) and cur > 0:
                price[t] = float(cur)
            if t not in meta:
                meta[t] = r.to_dict()
            else:
                # Prefer richer rows but keep existing metadata.
                m = meta[t]
                for k, v in r.to_dict().items():
                    if k not in m or pd.isna(m.get(k)):
                        m[k] = v
                meta[t] = m
    return price, meta


def _v646_build_actual_memory_preview(old_memory_df, live_df=None, watchlist_df=None, universe_df=None, trailing_stop_pct=0.14, as_of_date=None):
    """V64.6 actual portfolio memory.

    If a local Portfolio Memory exists, this table keeps the ACTUAL holdings from memory
    and only refreshes current prices/P&L. It does not replace CVX with CSCO just because
    the model's suggested top-8 changed. New model candidates remain in Watch/Model tables
    until an approved trade is executed and the user intentionally saves a new memory.
    """
    if old_memory_df is None or not isinstance(old_memory_df, pd.DataFrame) or old_memory_df.empty or "Ticker" not in old_memory_df.columns:
        return _v37_build_memory_preview(live_df if live_df is not None else pd.DataFrame(), old_memory_df, trailing_stop_pct, as_of_date=as_of_date)
    old = old_memory_df.copy()
    old["Ticker"] = old["Ticker"].astype(str).str.upper().str.strip()
    price_map, meta_map = _v646_price_source_map(live_df, watchlist_df, universe_df)
    today_dt = pd.to_datetime(as_of_date).to_pydatetime() if as_of_date is not None else datetime.now()
    today = today_dt.strftime("%Y-%m-%d")
    rows = []
    for _, prev in old.iterrows():
        t = str(prev.get("Ticker", "")).upper().strip()
        if not t:
            continue
        m = meta_map.get(t, {})
        entry = safe_number(prev.get("Entry Price", prev.get("Current Price", m.get("Current Price", np.nan))), np.nan)
        prev_current = safe_number(prev.get("Current Price", entry), entry)
        current = safe_number(price_map.get(t, np.nan), prev_current)
        shares = int(safe_number(prev.get("Shares", prev.get("Approx Shares", 0)), 0) or 0)
        buy_date = str(prev.get("Buy Date", today))
        prev_high = safe_number(prev.get("Highest Price", max(entry if pd.notna(entry) else 0, prev_current if pd.notna(prev_current) else 0)), 0)
        highest = max(prev_high or 0, current or 0)
        prev_stop = safe_number(prev.get("Stop Price", (highest or entry or 0) * (1 - trailing_stop_pct)), 0)
        stop = max(prev_stop or 0, highest * (1 - trailing_stop_pct)) if highest else prev_stop
        try:
            days_held = max((today_dt - pd.to_datetime(buy_date).to_pydatetime()).days, 0)
        except Exception:
            days_held = 0
        buy_comm = safe_number(prev.get("Buy Commission $", _v36_trade_commission(shares)), _v36_trade_commission(shares))
        sell_comm = _v36_trade_commission(shares)
        buy_value = (entry or 0) * shares
        prev_market_value = (prev_current or 0) * shares
        current_value = (current or 0) * shares
        net_buy_cost = buy_value + buy_comm
        est_net_value = current_value - sell_comm
        prev_net_value = safe_number(prev.get("Estimated Net Value $", prev_market_value - sell_comm), prev_market_value - sell_comm)
        gross_pnl = current_value - buy_value
        net_pnl = est_net_value - net_buy_cost
        pnl_pct = net_pnl / net_buy_cost * 100 if net_buy_cost else 0
        since_memory = est_net_value - prev_net_value
        since_memory_pct = since_memory / max(prev_net_value, 1) * 100 if prev_net_value else 0
        model_status = "Actual Holding"
        if t in price_map and m:
            model_status = m.get("Status", m.get("Universe Status", "Actual Holding"))
        rows.append({
            "Ticker": t,
            "Status": "Existing / Hold",
            "Buy Date": buy_date,
            "Days Held": days_held,
            "Entry Price": round(entry, 2) if pd.notna(entry) else None,
            "Previous Snapshot Price": round(prev_current, 2) if pd.notna(prev_current) else None,
            "Current Price": round(current, 2) if pd.notna(current) else None,
            "Price Change Since Memory %": round(((current / prev_current - 1) * 100), 2) if prev_current and current else None,
            "Highest Price": round(highest, 2) if highest else None,
            "Shares": shares,
            "Stop Price": round(stop, 2) if stop else None,
            "Stop Type": prev.get("Stop Type", "Trailing 14%"),
            "Buy Commission $": round(buy_comm, 2),
            "Estimated Sell Commission $": round(sell_comm, 2),
            "Buy Value $": round(buy_value, 2),
            "Net Buy Cost $": round(net_buy_cost, 2),
            "Previous Snapshot Net Value $": round(prev_net_value, 2),
            "Current Value $": round(current_value, 2),
            "Estimated Net Value $": round(est_net_value, 2),
            "Gross P/L $": round(gross_pnl, 2),
            "Net P/L $": round(net_pnl, 2),
            "Net P/L %": round(pnl_pct, 2),
            "Change Since Memory $": round(since_memory, 2),
            "Change Since Memory %": round(since_memory_pct, 2),
            "Model Status": model_status,
            "Reason": prev.get("Reason", m.get("Action Reason", "Actual portfolio position retained from memory")),
            "Last Updated": today,
            "Memory Last Saved At": prev.get("Memory Last Saved At", ""),
        })
    out = pd.DataFrame(rows)
    if not out.empty and "Estimated Net Value $" in out.columns:
        total = pd.to_numeric(out["Estimated Net Value $"], errors="coerce").fillna(0).sum()
        out["Portfolio Weight %"] = (pd.to_numeric(out["Estimated Net Value $"], errors="coerce").fillna(0) / max(total, 1) * 100).round(2)
    return out


def _v646_ibi_tracker_from_actual_memory(actual_memory_df, initial_amount=50000):
    """Build IBI tracker from actual portfolio memory, not from the model suggested top-8."""
    if actual_memory_df is None or not isinstance(actual_memory_df, pd.DataFrame) or actual_memory_df.empty:
        return pd.DataFrame(), pd.DataFrame()
    df = actual_memory_df.copy()
    for c in ["Entry Price", "Previous Snapshot Price", "Current Price", "Shares", "Buy Commission $", "Estimated Sell Commission $", "Buy Value $", "Net Buy Cost $", "Previous Snapshot Net Value $", "Current Value $", "Estimated Net Value $", "Gross P/L $", "Net P/L $", "Net P/L %", "Portfolio Weight %"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    def _num_col(name, default=0):
        if name in df.columns:
            return pd.to_numeric(df[name], errors="coerce").fillna(default)
        return pd.Series(default, index=df.index, dtype="float64")
    def _text_col(name, default=""):
        if name in df.columns:
            return df[name].fillna(default).astype(str)
        return pd.Series(default, index=df.index, dtype="object")
    tracker = pd.DataFrame()
    tracker["As Of"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    tracker["Ticker"] = df["Ticker"]
    tracker["Position Status"] = "Actual Holding / HOLD"
    tracker["Entry Price"] = _num_col("Entry Price").round(2)
    tracker["Previous Snapshot Price"] = _num_col("Previous Snapshot Price", np.nan).fillna(tracker["Entry Price"]).round(2)
    tracker["Current Price"] = _num_col("Current Price").round(2)
    tracker["Shares"] = _num_col("Shares").astype(int)
    tracker["Buy Value $"] = _num_col("Buy Value $", np.nan).fillna(tracker["Entry Price"] * tracker["Shares"]).round(2)
    tracker["Buy Commission $"] = _num_col("Buy Commission $", np.nan).fillna(tracker["Shares"].apply(_v36_trade_commission)).round(2)
    tracker["Net Buy Cost $"] = _num_col("Net Buy Cost $", np.nan).fillna(tracker["Buy Value $"] + tracker["Buy Commission $"]).round(2)
    tracker["Previous Snapshot Net Value $"] = _num_col("Previous Snapshot Net Value $").round(2)
    tracker["Current Value $"] = _num_col("Current Value $", np.nan).fillna(tracker["Current Price"] * tracker["Shares"]).round(2)
    tracker["Estimated Sell Commission $"] = _num_col("Estimated Sell Commission $", np.nan).fillna(tracker["Shares"].apply(_v36_trade_commission)).round(2)
    tracker["Estimated Net Sell Value $"] = _num_col("Estimated Net Value $", np.nan).fillna(tracker["Current Value $"] - tracker["Estimated Sell Commission $"]).round(2)
    tracker["Gross P/L $"] = (tracker["Current Value $"] - tracker["Buy Value $"]).round(2)
    tracker["Net P/L $"] = (tracker["Estimated Net Sell Value $"] - tracker["Net Buy Cost $"]).round(2)
    tracker["Net P/L %"] = np.where(tracker["Net Buy Cost $"] > 0, tracker["Net P/L $"] / tracker["Net Buy Cost $"] * 100, 0).round(2)
    tracker["Change Since Memory $"] = (tracker["Estimated Net Sell Value $"] - tracker["Previous Snapshot Net Value $"]).round(2)
    tracker["Change Since Memory %"] = np.where(tracker["Previous Snapshot Net Value $"] > 0, tracker["Change Since Memory $"] / tracker["Previous Snapshot Net Value $"] * 100, 0).round(2)
    tracker["Stop Price"] = _num_col("Stop Price").round(2)
    tracker["Distance To Stop %"] = np.where(tracker["Stop Price"] > 0, (tracker["Current Price"] / tracker["Stop Price"] - 1) * 100, 0).round(2)
    tracker["Portfolio Weight %"] = _num_col("Portfolio Weight %").round(2)
    tracker["Model Status"] = _text_col("Model Status")
    tracker["Reason"] = _text_col("Reason")

    original_invested = float(tracker["Net Buy Cost $"].sum())
    prev_value = float(tracker["Previous Snapshot Net Value $"].sum())
    current_value = float(tracker["Estimated Net Sell Value $"].sum())
    cash = max(float(initial_amount) - original_invested, 0.0)
    total_value = current_value + cash
    prev_total_value = prev_value + cash
    summary = pd.DataFrame([{
        "Initial Cash $": round(float(initial_amount), 2),
        "Original Invested Cost $": round(original_invested, 2),
        "Previous Snapshot Net Value $": round(prev_value, 2),
        "Current Market Net Value $": round(current_value, 2),
        "Cash Balance $": round(cash, 2),
        "Total Portfolio Value $": round(total_value, 2),
        "Previous Total Value $": round(prev_total_value, 2),
        "Change Since Memory $": round(total_value - prev_total_value, 2),
        "Change Since Memory %": round((total_value / prev_total_value - 1) * 100, 2) if prev_total_value else 0,
        "Gross P/L $": round(float(tracker["Gross P/L $"].sum()), 2),
        "Net P/L $": round(float(tracker["Net P/L $"].sum()), 2),
        "Net P/L %": round(float(tracker["Net P/L $"].sum()) / max(original_invested, 1) * 100, 2),
        "Buy Commissions $": round(float(tracker["Buy Commission $"].sum()), 2),
        "Estimated Sell Commissions $": round(float(tracker["Estimated Sell Commission $"].sum()), 2),
        "Positions": int(len(tracker)),
    }])
    return tracker, summary


def _v646_benchmark_comparison(ibi_summary_df, as_of_date=None):
    """Compare actual portfolio movement since memory with SPY/QQQ daily moves."""
    port_pct = None
    port_value = None
    if ibi_summary_df is not None and isinstance(ibi_summary_df, pd.DataFrame) and not ibi_summary_df.empty:
        row = ibi_summary_df.iloc[0]
        port_pct = safe_number(row.get("Change Since Memory %"), None)
        port_value = safe_number(row.get("Change Since Memory $"), None)
    bench_rows = []
    try:
        prices = download_prices(["SPY", "QQQ"], period="5d")
        for sym in ["SPY", "QQQ"]:
            pct = None; last = None; prev = None
            if prices is not None and not prices.empty and sym in prices.columns:
                s = prices[sym].dropna()
                if len(s) >= 2:
                    prev = float(s.iloc[-2]); last = float(s.iloc[-1]); pct = (last / prev - 1) * 100
            bench_rows.append({"Benchmark": sym, "Previous Close": round(prev, 2) if prev else None, "Latest": round(last, 2) if last else None, "Benchmark Daily %": round(pct, 2) if pct is not None else None})
    except Exception:
        bench_rows = [{"Benchmark": "SPY", "Benchmark Daily %": None}, {"Benchmark": "QQQ", "Benchmark Daily %": None}]
    df = pd.DataFrame(bench_rows)
    if not df.empty:
        df["Portfolio Change $"] = round(port_value, 2) if port_value is not None else None
        df["Portfolio Change %"] = round(port_pct, 2) if port_pct is not None else None
        df["Vs Benchmark %"] = df["Portfolio Change %"] - pd.to_numeric(df["Benchmark Daily %"], errors="coerce")
        df["Vs Benchmark %"] = df["Vs Benchmark %"].round(2)
        def read(r):
            v = safe_number(r.get("Vs Benchmark %"), None)
            if v is None or pd.isna(v): return "N/A"
            if v > 0.25: return "Outperforming"
            if v < -0.25: return "Lagging"
            return "In line"
        df["Read"] = df.apply(read, axis=1)
    return df

def _v6484_missed_opportunity_report(universe_df=None, live_df=None, top_n=12):
    """Daily report of strong non-selected candidates, especially Nasdaq leaders.

    This does not recommend immediate trades; it creates a learning list for future
    review: which high-conviction QQQ-style names were skipped, and why.
    """
    if universe_df is None or not isinstance(universe_df, pd.DataFrame) or universe_df.empty or "Ticker" not in universe_df.columns:
        return pd.DataFrame()
    df = universe_df.copy()
    df["Ticker"] = df["Ticker"].astype(str).str.upper().str.strip()
    selected = set()
    if live_df is not None and isinstance(live_df, pd.DataFrame) and not live_df.empty and "Ticker" in live_df.columns:
        selected = set(live_df["Ticker"].astype(str).str.upper().str.strip())
    status_series = df.get("Universe Status", pd.Series([""] * len(df), index=df.index)).astype(str)
    df["Selected Today"] = df["Ticker"].isin(selected) | status_series.eq("Selected")
    for c in ["Conviction Score", "Score", "v24 Final Score", "Momentum Score", "Relative Strength vs SPY %", "Technical Health Score", "Volatility %", "Max Drawdown %", "Daily Rank"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    sector = df.get("Sector Group", pd.Series([""] * len(df), index=df.index)).astype(str)
    ticker = df["Ticker"]
    qqq_like = sector.isin(["Semiconductors/AI", "Mega Cap Quality", "Cloud Software / High Beta"]) | ticker.isin(["NVDA", "AMD", "AVGO", "MSFT", "META", "GOOGL", "AMZN", "AAPL", "TSLA", "NFLX", "CRWD", "ARM", "SMCI"])
    conviction = df.get("Conviction Score", pd.Series(0, index=df.index)).fillna(0)
    momentum = df.get("Momentum Score", pd.Series(0, index=df.index)).fillna(0)
    rs = df.get("Relative Strength vs SPY %", pd.Series(0, index=df.index)).fillna(0)
    tech = df.get("Technical Health Score", pd.Series(50, index=df.index)).fillna(50)
    rank = df.get("Daily Rank", pd.Series(999, index=df.index)).fillna(999)
    candidates = df[(~df["Selected Today"]) & qqq_like & ((conviction >= 68) | (momentum >= 8) | (rs >= 8) | (tech >= 72) | (rank <= 15))].copy()
    if candidates.empty:
        return pd.DataFrame()
    candidates["Missed Opportunity Score"] = (
        conviction.fillna(0) * 0.45
        + momentum.clip(lower=-10, upper=30).fillna(0) * 0.75
        + rs.clip(lower=-15, upper=30).fillna(0) * 0.55
        + (tech - 50).clip(lower=-20, upper=35).fillna(0) * 0.18
        - candidates.get("Volatility %", pd.Series(30, index=candidates.index)).fillna(30).clip(lower=30).sub(30) * 0.12
    ).round(2)
    cand_rs = candidates.get("Relative Strength vs SPY %", pd.Series(0, index=candidates.index)).fillna(0)
    candidates["Review Reason"] = np.where(
        cand_rs >= 8,
        "Strong RS vs SPY/QQQ-style candidate not selected",
        "High-conviction Nasdaq-style candidate not selected",
    )
    cols = [c for c in ["Ticker", "Daily Rank", "Universe Status", "Primary Category", "Sector Group", "Conviction Score", "Score", "v24 Final Score", "Momentum Score", "Relative Strength vs SPY %", "Technical Health Score", "Technical Entry Gate", "Technical Exit Risk", "RSI", "MACD Histogram", "Volatility %", "Max Drawdown %", "Missed Opportunity Score", "Review Reason", "Why Not Selected / Selection Audit"] if c in candidates.columns]
    return candidates.sort_values("Missed Opportunity Score", ascending=False)[cols].head(int(top_n)).reset_index(drop=True)

def _v57_make_excel(live_df, actions_df, watchlist_df, summary_df, daily_report_text, ibi_tracker_df=None, ibi_summary_df=None,
                    memory_df=None, transparency_df=None, evolution_df=None, trade_journal_df=None, execution_plan_df=None,
                    health_summary_df=None, health_components_df=None, daily_journal_df=None, historical_journal_df=None,
                    universe_df=None, sector_summary_df=None, stock_category_reference_df=None, trade_tickets_df=None, previous_vs_today_df=None,
                    stock_changes_df=None, benchmark_df=None, deep_validation_df=None, missed_opportunity_df=None):
    output = io.BytesIO()
    sheets = {
        "Daily Summary": summary_df,
        "Portfolio Simulation": live_df,
        "Today Actions": actions_df,
        "Daily Trading Journal": daily_journal_df,
        "Historical Journal": historical_journal_df,
        "Trade Tickets": trade_tickets_df,
        "Universe Daily Scores": universe_df,
        "Sector Summary": sector_summary_df,
        "Stock Categories": stock_category_reference_df,
        "V59 Taxonomy": _v59_load_taxonomy(),
        "Previous vs Today": previous_vs_today_df,
        "Stock Changes": stock_changes_df,
        "Benchmark Comparison": benchmark_df,
        "Deep Validation": deep_validation_df,
        "Missed Opportunities": missed_opportunity_df,
        "IBI Portfolio Tracker": ibi_tracker_df,
        "IBI Summary": ibi_summary_df,
        "Portfolio Memory": memory_df,
        "Selection Transparency": transparency_df,
        "Daily Evolution": evolution_df,
        "Trade Journal Legacy": trade_journal_df,
        "Execution Plan": execution_plan_df,
        "Portfolio Health": health_summary_df,
        "Health Components": health_components_df,
        "Watchlist": watchlist_df,
        "Daily Report": pd.DataFrame({"Daily Report Hebrew": str(daily_report_text).split("\n")}),
    }
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for name, df in sheets.items():
            if df is not None and isinstance(df, pd.DataFrame) and not df.empty:
                safe_name = str(name)[:31].replace("/", "-").replace("\\", "-").replace("?", "")
                df.to_excel(writer, sheet_name=safe_name, index=False)
        try:
            for ws in writer.book.worksheets:
                ws.freeze_panes = "A2"
                for cell in ws[1]:
                    from copy import copy
                    cell.font = copy(cell.font)
                    cell.font = copy(cell.font)
                    cell.font = copy(cell.font)
                    cell.font = copy(cell.font)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 42)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    output.seek(0)
    return output.getvalue()


# =========================
# V64.8.10 Historical Daily Replay + research transaction discipline
# =========================

def _v6487_empty_replay_state(initial_amount, start_date):
    return {
        "initial_amount": float(initial_amount),
        "cash": float(initial_amount),
        "date": pd.to_datetime(start_date).strftime("%Y-%m-%d"),
        "positions": pd.DataFrame(),
        "trades": pd.DataFrame(),
        "daily": pd.DataFrame(),
    }


def _v6487_price_on_or_before(prices, ticker, as_of_date):
    try:
        if prices is None or prices.empty or ticker not in prices.columns:
            return np.nan
        s = prices[ticker].dropna()
        s = s[s.index <= pd.to_datetime(as_of_date)]
        return float(s.iloc[-1]) if not s.empty else np.nan
    except Exception:
        return np.nan


def _v6487_update_replay_positions(positions_df, prices, as_of_date, stop_loss_pct=V35_STOP_LOSS_PCT):
    if positions_df is None or not isinstance(positions_df, pd.DataFrame) or positions_df.empty:
        return pd.DataFrame()
    out = positions_df.copy()
    out["Ticker"] = out["Ticker"].astype(str).str.upper().str.strip()
    for c in ["Shares", "Entry Price", "Current Price", "Highest Price", "Stop Price", "Buy Commission $", "Buy Value $", "Net Buy Cost $"]:
        if c in out.columns:
            out[c] = pd.to_numeric(out[c], errors="coerce").fillna(0)
    for idx, row in out.iterrows():
        t = str(row.get("Ticker", "")).upper()
        px = _v6487_price_on_or_before(prices, t, as_of_date)
        if pd.isna(px) or px <= 0:
            px = safe_number(row.get("Current Price"), np.nan)
        prev_high = safe_number(row.get("Highest Price"), safe_number(row.get("Entry Price"), px))
        highest = max(prev_high or 0, px or 0)
        prev_stop = safe_number(row.get("Stop Price"), 0)
        trailing_stop = highest * (1 - float(stop_loss_pct)) if highest else prev_stop
        out.at[idx, "Current Price"] = round(px, 2) if pd.notna(px) else np.nan
        out.at[idx, "Highest Price"] = round(highest, 2) if highest else np.nan
        out.at[idx, "Stop Price"] = round(max(prev_stop or 0, trailing_stop or 0), 2) if highest else prev_stop
        out.at[idx, "Last Updated"] = pd.to_datetime(as_of_date).strftime("%Y-%m-%d")
    shares = pd.to_numeric(out.get("Shares", 0), errors="coerce").fillna(0)
    current = pd.to_numeric(out.get("Current Price", 0), errors="coerce").fillna(0)
    out["Current Value $"] = (shares * current).round(2)
    out["Estimated Sell Commission $"] = shares.apply(_v36_trade_commission)
    out["Estimated Net Value $"] = (out["Current Value $"] - out["Estimated Sell Commission $"]).round(2)
    out["Net P/L $"] = (out["Estimated Net Value $"] - pd.to_numeric(out.get("Net Buy Cost $", 0), errors="coerce").fillna(0)).round(2)
    out["Net P/L %"] = np.where(pd.to_numeric(out.get("Net Buy Cost $", 0), errors="coerce").fillna(0) > 0, out["Net P/L $"] / pd.to_numeric(out.get("Net Buy Cost $", 0), errors="coerce").fillna(0) * 100, 0).round(2)
    return out


def _v6487_replay_ibi_tables(positions_df, cash, initial_amount, as_of_date):
    positions = positions_df.copy() if positions_df is not None and not positions_df.empty else pd.DataFrame()
    if positions.empty:
        summary = pd.DataFrame([{
            "As Of": pd.to_datetime(as_of_date).strftime("%Y-%m-%d"),
            "Initial Cash $": round(float(initial_amount), 2),
            "Current Market Net Value $": 0.0,
            "Cash Balance $": round(float(cash), 2),
            "Total Portfolio Value $": round(float(cash), 2),
            "Positions": 0,
        }])
        return positions, summary
    tracker = positions.copy()
    tracker.insert(0, "As Of", pd.to_datetime(as_of_date).strftime("%Y-%m-%d"))
    market_value = float(pd.to_numeric(tracker.get("Estimated Net Value $", 0), errors="coerce").fillna(0).sum())
    total_value = market_value + float(cash)
    buy_comm = float(pd.to_numeric(tracker.get("Buy Commission $", 0), errors="coerce").fillna(0).sum())
    sell_comm = float(pd.to_numeric(tracker.get("Estimated Sell Commission $", 0), errors="coerce").fillna(0).sum())
    net_pl = float(pd.to_numeric(tracker.get("Net P/L $", 0), errors="coerce").fillna(0).sum())
    summary = pd.DataFrame([{
        "As Of": pd.to_datetime(as_of_date).strftime("%Y-%m-%d"),
        "Initial Cash $": round(float(initial_amount), 2),
        "Current Market Net Value $": round(market_value, 2),
        "Cash Balance $": round(float(cash), 2),
        "Total Portfolio Value $": round(total_value, 2),
        "Total Return $": round(total_value - float(initial_amount), 2),
        "Total Return %": round((total_value / max(float(initial_amount), 1) - 1) * 100, 2),
        "Net P/L $": round(net_pl, 2),
        "Buy Commissions $": round(buy_comm, 2),
        "Estimated Sell Commissions $": round(sell_comm, 2),
        "Positions": int(len(tracker)),
    }])
    return tracker, summary


def _v6489_trade_budget(prior_trades_df, as_of_date, monthly_limit=V6489_MONTHLY_ACTION_LIMIT, weekly_limit=V6489_WEEKLY_ACTION_LIMIT):
    trades = prior_trades_df.copy() if prior_trades_df is not None and isinstance(prior_trades_df, pd.DataFrame) and not prior_trades_df.empty else pd.DataFrame()
    if trades.empty or "Date" not in trades.columns:
        return {
            "month_used": 0, "week_used": 0,
            "month_remaining": int(monthly_limit), "week_remaining": int(weekly_limit),
        }
    d = pd.to_datetime(trades["Date"], errors="coerce")
    action = trades.get("Action", pd.Series("", index=trades.index)).astype(str).str.upper()
    budget_exempt = trades.get("Budget Exempt", pd.Series(False, index=trades.index)).fillna(False).astype(bool)
    actionable = action.isin(["BUY", "BUY MORE", "SELL", "REDUCE"]) & (~budget_exempt)
    month_key = pd.to_datetime(as_of_date).strftime("%Y-%m")
    asof_iso = pd.to_datetime(as_of_date).isocalendar()
    trade_iso = d.dt.isocalendar()
    month_used = int(((d.dt.strftime("%Y-%m") == month_key) & actionable).sum())
    week_used = int(((trade_iso["year"] == asof_iso.year) & (trade_iso["week"] == asof_iso.week) & actionable).sum())
    return {
        "month_used": month_used,
        "week_used": week_used,
        "month_remaining": max(int(monthly_limit) - month_used, 0),
        "week_remaining": max(int(weekly_limit) - week_used, 0),
    }


def _v6489_days_held(position_row, as_of_date):
    try:
        buy_date = pd.to_datetime(position_row.get("Buy Date", as_of_date))
        return max((pd.to_datetime(as_of_date) - buy_date).days, 0)
    except Exception:
        return 0


def _v6489_is_emergency_exit(position_row, price):
    try:
        stop = safe_number(position_row.get("Stop Price"), np.nan)
        if pd.notna(stop) and pd.notna(price) and float(price) <= float(stop):
            return True
        pnl = safe_number(position_row.get("Net P/L %"), 0)
        if pnl is not None and pnl <= -12:
            return True
    except Exception:
        pass
    return False


def _v6489_apply_research_turnover_discipline(sel, scores, prev_tickers, date, monthly_action_counts,
                                               monthly_action_limit=V6489_MONTHLY_ACTION_LIMIT,
                                               initial_build=False, previous_selection=None):
    """Limit research/backtest turnover by preserving current holdings when monthly action budget is tight."""
    if sel is None or not isinstance(sel, pd.DataFrame) or sel.empty:
        return sel, {
            "Transaction Discipline Active": bool(not initial_build),
            "Turnover Before Discipline": 0,
            "Turnover After Discipline": 0,
            "Month Actions Before": 0,
            "Month Actions After": 0,
            "Deferred Added Tickers": "",
            "Preserved Tickers": "",
            "Budget Exempt": bool(initial_build),
        }
    prev = set(str(t).upper().strip() for t in (prev_tickers or set()) if str(t).strip())
    if initial_build or not prev:
        new_set = set(sel["Ticker"].astype(str).str.upper())
        return sel, {
            "Transaction Discipline Active": False,
            "Turnover Before Discipline": len(new_set),
            "Turnover After Discipline": len(new_set),
            "Month Actions Before": 0,
            "Month Actions After": 0,
            "Deferred Added Tickers": "",
            "Preserved Tickers": "",
            "Budget Exempt": True,
        }

    out = sel.copy()
    out["Ticker"] = out["Ticker"].astype(str).str.upper().str.strip()
    target_count = int(len(out))
    desired_order = out["Ticker"].tolist()
    desired = set(desired_order)
    added_before = [t for t in desired_order if t not in prev]
    removed_before = sorted(list(prev - desired))
    turnover_before = len(added_before) + len(removed_before)
    month_key = pd.to_datetime(date).strftime("%Y-%m")
    month_used_before = int(monthly_action_counts.get(month_key, 0))
    remaining = max(int(monthly_action_limit) - month_used_before, 0)

    if turnover_before <= remaining:
        return out, {
            "Transaction Discipline Active": True,
            "Turnover Before Discipline": turnover_before,
            "Turnover After Discipline": turnover_before,
            "Month Actions Before": month_used_before,
            "Month Actions After": month_used_before + turnover_before,
            "Deferred Added Tickers": "",
            "Preserved Tickers": "",
            "Budget Exempt": False,
        }

    allowed_replacements = max(remaining // 2, 0)
    selected_tickers = [t for t in desired_order if t in prev]
    allowed_added = added_before[:allowed_replacements]
    selected_tickers.extend([t for t in allowed_added if t not in selected_tickers])

    score_pool = scores.copy() if scores is not None and isinstance(scores, pd.DataFrame) and not scores.empty else out.copy()
    if "Ticker" in score_pool.columns:
        score_pool["Ticker"] = score_pool["Ticker"].astype(str).str.upper().str.strip()
    previous_pool = previous_selection.copy() if previous_selection is not None and isinstance(previous_selection, pd.DataFrame) and not previous_selection.empty else pd.DataFrame()
    if "Ticker" in previous_pool.columns:
        previous_pool["Ticker"] = previous_pool["Ticker"].astype(str).str.upper().str.strip()

    row_by_ticker = {}
    for pool in [previous_pool, score_pool, out]:
        if pool is not None and isinstance(pool, pd.DataFrame) and not pool.empty and "Ticker" in pool.columns:
            for _, r in pool.iterrows():
                row_by_ticker[str(r.get("Ticker")).upper()] = r

    preserve_candidates = [t for t in removed_before if t in row_by_ticker]
    for t in preserve_candidates:
        if len(selected_tickers) >= target_count:
            break
        if t not in selected_tickers:
            selected_tickers.append(t)

    if remaining >= 2:
        for t in desired_order:
            if len(selected_tickers) >= target_count:
                break
            if t not in selected_tickers and len([x for x in selected_tickers if x not in prev]) < allowed_replacements:
                selected_tickers.append(t)

    for t in sorted(prev):
        if len(selected_tickers) >= target_count:
            break
        if t not in selected_tickers and t in row_by_ticker:
            selected_tickers.append(t)

    selected_tickers = selected_tickers[:target_count]
    selected_set = set(selected_tickers)
    rows = []
    for t in selected_tickers:
        if t in desired:
            rows.append(out[out["Ticker"].eq(t)].iloc[0].to_dict())
        elif t in row_by_ticker:
            rows.append(row_by_ticker[t].to_dict())
    final = pd.DataFrame(rows)
    if final.empty:
        final = out
        selected_set = set(final["Ticker"].astype(str).str.upper())
    added_after = sorted(list(selected_set - prev))
    removed_after = sorted(list(prev - selected_set))
    turnover_after = len(added_after) + len(removed_after)

    while turnover_after > remaining:
        extras = [t for t in selected_tickers if t not in prev]
        missing_prev = [t for t in sorted(prev) if t not in selected_tickers and t in row_by_ticker]
        if not extras or not missing_prev:
            break
        selected_tickers.remove(extras[-1])
        selected_tickers.append(missing_prev[0])
        selected_set = set(selected_tickers)
        added_after = sorted(list(selected_set - prev))
        removed_after = sorted(list(prev - selected_set))
        turnover_after = len(added_after) + len(removed_after)

    if turnover_after > remaining:
        selected_tickers = [t for t in sorted(prev) if t in row_by_ticker][:target_count]
        selected_set = set(selected_tickers)
        added_after = sorted(list(selected_set - prev))
        removed_after = sorted(list(prev - selected_set))
        turnover_after = len(added_after) + len(removed_after)
    rows = []
    for t in selected_tickers:
        if t in desired:
            rows.append(out[out["Ticker"].eq(t)].iloc[0].to_dict())
        elif t in row_by_ticker:
            rows.append(row_by_ticker[t].to_dict())
    final = pd.DataFrame(rows) if rows else final

    deferred = [t for t in added_before if t not in selected_set]
    preserved = [t for t in removed_before if t in selected_set]
    return final, {
        "Transaction Discipline Active": True,
        "Turnover Before Discipline": turnover_before,
        "Turnover After Discipline": turnover_after,
        "Month Actions Before": month_used_before,
        "Month Actions After": month_used_before + turnover_after,
        "Deferred Added Tickers": ", ".join(deferred),
        "Preserved Tickers": ", ".join(preserved),
        "Budget Exempt": False,
    }


def _v6487_build_replay_trade_plan(live_df, positions_df, cash, initial_amount, as_of_date,
                                   prior_trades_df=None, monthly_action_limit=V6489_MONTHLY_ACTION_LIMIT,
                                   weekly_action_limit=V6489_WEEKLY_ACTION_LIMIT,
                                   min_hold_days=V6489_MIN_HOLD_DAYS,
                                   rebalance_min_dollars=V6489_REBALANCE_MIN_DOLLARS,
                                   rebalance_min_portfolio_pct=V6489_REBALANCE_MIN_PORTFOLIO_PCT,
                                   rebalance_min_position_pct=V6489_REBALANCE_MIN_POSITION_PCT):
    positions = positions_df.copy() if positions_df is not None and isinstance(positions_df, pd.DataFrame) and not positions_df.empty else pd.DataFrame()
    if not positions.empty:
        positions["Ticker"] = positions["Ticker"].astype(str).str.upper().str.strip()
    held = {str(r.get("Ticker", "")).upper(): r for _, r in positions.iterrows()} if not positions.empty else {}
    current_net = float(pd.to_numeric(positions.get("Estimated Net Value $", pd.Series(dtype=float)), errors="coerce").fillna(0).sum()) if not positions.empty else 0.0
    portfolio_value = float(cash) + current_net
    if portfolio_value <= 0:
        portfolio_value = float(initial_amount)

    budget = _v6489_trade_budget(prior_trades_df, as_of_date, monthly_action_limit, weekly_action_limit)
    month_remaining = int(budget["month_remaining"])
    week_remaining = int(budget["week_remaining"])
    prior_trades = prior_trades_df if prior_trades_df is not None and isinstance(prior_trades_df, pd.DataFrame) else pd.DataFrame()
    initial_build = positions.empty and prior_trades.empty
    approved_non_emergency_actions = 0

    def _can_spend_action(emergency=False, initial=False):
        if emergency or initial:
            return True
        return approved_non_emergency_actions < min(month_remaining, week_remaining)

    def _reserve_action(emergency=False, initial=False):
        nonlocal approved_non_emergency_actions
        if not emergency and not initial:
            approved_non_emergency_actions += 1

    rows = []
    target = live_df.copy() if live_df is not None and not live_df.empty else pd.DataFrame()
    if not target.empty:
        target["Ticker"] = target["Ticker"].astype(str).str.upper().str.strip()
        target_count = int(len(target))
        held_count = int(len(held))
        open_slots = max(target_count - held_count, 0)
        for _, r in target.iterrows():
            t = str(r.get("Ticker", "")).upper()
            px = safe_number(r.get("Current Price"), np.nan)
            target_w = safe_number(r.get("Actual Portfolio Weight %", r.get("Target Weight %", 0)), 0) / 100.0
            target_value = portfolio_value * target_w
            target_shares = int(target_value // px) if pd.notna(px) and px > 0 else 0
            current_shares = int(safe_number(held.get(t, {}).get("Shares", 0), 0) or 0)
            diff = int(target_shares - current_shares)
            current_value = current_shares * px if pd.notna(px) and px > 0 else 0
            min_trade_value = max(float(rebalance_min_dollars), portfolio_value * float(rebalance_min_portfolio_pct), current_value * float(rebalance_min_position_pct))
            discipline = "Hold / no trade"
            approve = False
            initial = False
            if current_shares == 0 and target_shares > 0:
                action = "BUY"
                shares = target_shares
                initial = bool(initial_build)
                if not initial and open_slots <= 0:
                    discipline = "Deferred buy: portfolio is full; replacement requires an approved sell first"
                elif _can_spend_action(initial=initial):
                    approve = True
                    _reserve_action(initial=initial)
                    if not initial:
                        open_slots = max(open_slots - 1, 0)
                    discipline = "Initial portfolio build" if initial else "Within monthly/weekly action budget"
                else:
                    discipline = "Deferred: monthly/weekly action budget used"
            elif diff > 0 and diff * px >= min_trade_value:
                action = "BUY MORE"
                shares = diff
                if _can_spend_action():
                    approve = True
                    _reserve_action()
                    discipline = "Rebalance exceeds threshold and budget is available"
                else:
                    discipline = "Deferred rebalance: monthly/weekly action budget used"
            elif diff < 0 and abs(diff) * px >= min_trade_value:
                action = "REDUCE"
                shares = abs(diff)
                if _can_spend_action():
                    approve = True
                    _reserve_action()
                    discipline = "Rebalance exceeds threshold and budget is available"
                else:
                    discipline = "Deferred rebalance: monthly/weekly action budget used"
            else:
                action = "HOLD"
                shares = 0
                discipline = f"No trade: below rebalance threshold ${min_trade_value:,.0f}"
            commission = _v36_trade_commission(shares)
            gross = shares * px if pd.notna(px) else 0
            rows.append({
                "Date": pd.to_datetime(as_of_date).strftime("%Y-%m-%d"),
                "Approve": bool(approve),
                "Action": action,
                "Ticker": t,
                "Shares": shares,
                "Price": round(px, 2) if pd.notna(px) else None,
                "Gross Trade Value $": round(gross, 2),
                "Estimated Commission $": commission,
                "Estimated Cash Impact $": round(-(gross + commission) if action in ["BUY", "BUY MORE"] else (gross - commission), 2),
                "Current Shares": current_shares,
                "Target Shares": target_shares,
                "Target Weight %": round(target_w * 100, 2),
                "Discipline Status": discipline,
                "Month Actions Used": int(budget["month_used"]),
                "Month Actions Remaining": max(month_remaining - approved_non_emergency_actions, 0),
                "Week Actions Used": int(budget["week_used"]),
                "Week Actions Remaining": max(week_remaining - approved_non_emergency_actions, 0),
                "Trade Threshold $": round(min_trade_value, 2),
                "Budget Exempt": bool(initial),
                "Reason": r.get("Selection Explanation", r.get("Action Reason", "")),
            })

    target_tickers = set(target["Ticker"].astype(str).str.upper()) if not target.empty and "Ticker" in target.columns else set()
    for t, r in held.items():
        if t not in target_tickers:
            shares = int(safe_number(r.get("Shares", 0), 0) or 0)
            px = safe_number(r.get("Current Price"), np.nan)
            days_held = _v6489_days_held(r, as_of_date)
            emergency = _v6489_is_emergency_exit(r, px)
            approve = False
            if emergency:
                approve = True
                discipline = "Emergency exit: stop/risk bypasses action budget"
            elif days_held < int(min_hold_days):
                discipline = f"Deferred sell: held {days_held} days < minimum {int(min_hold_days)}"
            elif _can_spend_action():
                approve = True
                _reserve_action()
                discipline = "Exit candidate within monthly/weekly action budget"
            else:
                discipline = "Deferred sell: monthly/weekly action budget used"
            commission = _v36_trade_commission(shares)
            gross = shares * px if pd.notna(px) else 0
            rows.append({
                "Date": pd.to_datetime(as_of_date).strftime("%Y-%m-%d"),
                "Approve": bool(approve),
                "Action": "SELL",
                "Ticker": t,
                "Shares": shares,
                "Price": round(px, 2) if pd.notna(px) else None,
                "Gross Trade Value $": round(gross, 2),
                "Estimated Commission $": commission,
                "Estimated Cash Impact $": round(gross - commission, 2),
                "Current Shares": shares,
                "Target Shares": 0,
                "Target Weight %": 0.0,
                "Days Held": days_held,
                "Emergency Exit": bool(emergency),
                "Discipline Status": discipline,
                "Month Actions Used": int(budget["month_used"]),
                "Month Actions Remaining": max(month_remaining - approved_non_emergency_actions, 0),
                "Week Actions Used": int(budget["week_used"]),
                "Week Actions Remaining": max(week_remaining - approved_non_emergency_actions, 0),
                "Budget Exempt": False,
                "Reason": "No longer in model target portfolio for replay date",
            })
    return pd.DataFrame(rows)


def _v6487_execute_replay_trades(positions_df, cash, trade_plan_df, as_of_date):
    positions = positions_df.copy() if positions_df is not None and isinstance(positions_df, pd.DataFrame) and not positions_df.empty else pd.DataFrame()
    if not positions.empty:
        positions["Ticker"] = positions["Ticker"].astype(str).str.upper().str.strip()
    trades = []
    cash = float(cash)
    plan = trade_plan_df.copy() if trade_plan_df is not None and not trade_plan_df.empty else pd.DataFrame()
    if plan.empty:
        return positions, cash, pd.DataFrame()
    if "Approve" in plan.columns:
        approved = plan[plan["Approve"].fillna(False).astype(bool)].copy()
    else:
        approved = plan.copy()
    for _, tr in approved.iterrows():
        action = str(tr.get("Action", "")).upper()
        t = str(tr.get("Ticker", "")).upper().strip()
        px = safe_number(tr.get("Price"), np.nan)
        shares = int(safe_number(tr.get("Shares"), 0) or 0)
        if not t or pd.isna(px) or px <= 0 or shares <= 0 or action == "HOLD":
            continue
        if action in ["BUY", "BUY MORE"]:
            max_shares = int(max((cash - V36_MIN_COMMISSION), 0) // px)
            shares = min(shares, max_shares)
            if shares <= 0:
                continue
            commission = _v36_trade_commission(shares)
            gross = shares * px
            cash -= (gross + commission)
            if positions.empty or t not in set(positions["Ticker"]):
                new_row = {
                    "Ticker": t, "Shares": shares, "Buy Date": pd.to_datetime(as_of_date).strftime("%Y-%m-%d"),
                    "Entry Price": round(px, 2), "Current Price": round(px, 2), "Highest Price": round(px, 2),
                    "Stop Price": round(px * (1 - V35_STOP_LOSS_PCT), 2), "Buy Value $": round(gross, 2),
                    "Buy Commission $": commission, "Net Buy Cost $": round(gross + commission, 2),
                    "Last Updated": pd.to_datetime(as_of_date).strftime("%Y-%m-%d"),
                }
                positions = pd.concat([positions, pd.DataFrame([new_row])], ignore_index=True)
            else:
                idx = positions.index[positions["Ticker"].eq(t)][0]
                old_shares = int(safe_number(positions.at[idx, "Shares"], 0) or 0)
                old_buy_value = safe_number(positions.at[idx, "Buy Value $"], 0)
                old_comm = safe_number(positions.at[idx, "Buy Commission $"], 0)
                new_shares = old_shares + shares
                new_buy_value = old_buy_value + gross
                positions.at[idx, "Shares"] = new_shares
                positions.at[idx, "Buy Value $"] = round(new_buy_value, 2)
                positions.at[idx, "Buy Commission $"] = round(old_comm + commission, 2)
                positions.at[idx, "Net Buy Cost $"] = round(new_buy_value + old_comm + commission, 2)
                positions.at[idx, "Entry Price"] = round(new_buy_value / max(new_shares, 1), 2)
                positions.at[idx, "Current Price"] = round(px, 2)
                positions.at[idx, "Highest Price"] = round(max(safe_number(positions.at[idx, "Highest Price"], px), px), 2)
                positions.at[idx, "Stop Price"] = round(max(safe_number(positions.at[idx, "Stop Price"], 0), positions.at[idx, "Highest Price"] * (1 - V35_STOP_LOSS_PCT)), 2)
            net_cash = -(gross + commission)
        elif action in ["SELL", "REDUCE"]:
            if positions.empty or t not in set(positions["Ticker"]):
                continue
            idx = positions.index[positions["Ticker"].eq(t)][0]
            held_shares = int(safe_number(positions.at[idx, "Shares"], 0) or 0)
            shares = min(shares, held_shares)
            if shares <= 0:
                continue
            commission = _v36_trade_commission(shares)
            gross = shares * px
            cash += (gross - commission)
            if shares >= held_shares:
                positions = positions.drop(index=idx).reset_index(drop=True)
            else:
                ratio = (held_shares - shares) / max(held_shares, 1)
                for c in ["Buy Value $", "Buy Commission $", "Net Buy Cost $"]:
                    if c in positions.columns:
                        positions.at[idx, c] = round(safe_number(positions.at[idx, c], 0) * ratio, 2)
                positions.at[idx, "Shares"] = held_shares - shares
                positions.at[idx, "Current Price"] = round(px, 2)
            net_cash = gross - commission
        else:
            continue
        trades.append({
            "Date": pd.to_datetime(as_of_date).strftime("%Y-%m-%d"),
            "Action": action,
            "Ticker": t,
            "Shares": shares,
            "Price": round(px, 2),
            "Gross Trade Value $": round(gross, 2),
            "Commission $": commission,
            "Net Cash Impact $": round(net_cash, 2),
            "Cash After Trade $": round(cash, 2),
            "Budget Exempt": bool(tr.get("Budget Exempt", False)),
            "Discipline Status": tr.get("Discipline Status", ""),
        })
    return positions.reset_index(drop=True), max(cash, 0.0), pd.DataFrame(trades)


def _v6487_replay_append_daily(daily_df, as_of_date, positions_df, cash, initial_amount, spy_value=None, qqq_value=None):
    tracker, summary = _v6487_replay_ibi_tables(positions_df, cash, initial_amount, as_of_date)
    row = summary.iloc[0].to_dict() if summary is not None and not summary.empty else {}
    row.update({
        "Date": pd.to_datetime(as_of_date).strftime("%Y-%m-%d"),
        "SPY Value": spy_value,
        "QQQ Value": qqq_value,
    })
    out = pd.concat([daily_df if isinstance(daily_df, pd.DataFrame) else pd.DataFrame(), pd.DataFrame([row])], ignore_index=True)
    return out.drop_duplicates(subset=["Date"], keep="last")


def _v6487_replay_excel(state, recommendation_df=None, trade_plan_df=None):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for name, df in {
            "Replay Daily Values": state.get("daily", pd.DataFrame()),
            "Replay Positions": state.get("positions", pd.DataFrame()),
            "Replay Trades": state.get("trades", pd.DataFrame()),
            "Today Recommendation": recommendation_df,
            "Today Trade Plan": trade_plan_df,
        }.items():
            if df is not None and isinstance(df, pd.DataFrame) and not df.empty:
                df.to_excel(writer, sheet_name=name[:31], index=False)
        try:
            for ws in writer.book.worksheets:
                ws.freeze_panes = "A2"
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 42)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    output.seek(0)
    return output.getvalue()


def _v6488_set_workflow_date_next_run(as_of_date, historical_mode=True):
    """Queue a workflow-date change before Streamlit recreates date widgets."""
    st.session_state["v6488_pending_workflow_date"] = pd.to_datetime(as_of_date).date()
    st.session_state["v6488_pending_historical_mode"] = bool(historical_mode)


def _v6488_replay_positions_as_memory(state):
    if not isinstance(state, dict):
        return pd.DataFrame()
    positions = state.get("positions", pd.DataFrame())
    if positions is None or not isinstance(positions, pd.DataFrame) or positions.empty:
        return pd.DataFrame()
    return positions.copy()


def _v64_live_action_policy(daily_journal_df, universe_df=None, max_daily_actions=3, protect_top_rank=12, sell_conviction_threshold=65):
    """Create a conservative live decision layer on top of the model output.

    V64.3 keeps the stock-selection engine unchanged and only translates raw
    BUY/SELL/HOLD changes into an operational workflow. HOLD + Execute=No is
    explicitly marked as Not Required / No Action so the user does not confuse
    monitoring rows with trade approvals.
    """
    if daily_journal_df is None or daily_journal_df.empty:
        return pd.DataFrame(), pd.DataFrame([{"Severity": 0, "Urgency": "Low", "Action Required": 0, "Note": "No journal rows"}])
    df = daily_journal_df.copy()
    if "Ticker" not in df.columns:
        return df, pd.DataFrame()

    # Optional rank/conviction enrichment from universe table.
    rank_map, conv_map = {}, {}
    if universe_df is not None and isinstance(universe_df, pd.DataFrame) and not universe_df.empty and "Ticker" in universe_df.columns:
        u = universe_df.copy()
        u["Ticker"] = u["Ticker"].astype(str).str.upper().str.strip()
        if "Rank" in u.columns:
            rank_map = dict(zip(u["Ticker"], pd.to_numeric(u["Rank"], errors="coerce")))
        if "Conviction Score" in u.columns:
            conv_map = dict(zip(u["Ticker"], pd.to_numeric(u["Conviction Score"], errors="coerce")))
        elif "Conviction" in u.columns:
            conv_map = dict(zip(u["Ticker"], pd.to_numeric(u["Conviction"], errors="coerce")))

    decisions=[]
    for _, r in df.iterrows():
        t = str(r.get("Ticker", "")).upper().strip()
        raw_action = str(r.get("Action", "REVIEW")).upper().strip()
        sev = int(safe_number(r.get("Severity", 1), 1)) if str(r.get("Severity", "")).strip() != "" else 1
        rank = safe_number(r.get("Rank", rank_map.get(t, np.nan)), np.nan)
        conviction = safe_number(r.get("Conviction", conv_map.get(t, r.get("Score", np.nan))), np.nan)
        reason = str(r.get("Reason", ""))
        policy = "HOLD"
        urgency = "Low"
        execute = "No"

        if raw_action == "SELL":
            # Conservative: sell is review unless it also fails rank/conviction or risk rule.
            rank_bad = pd.notna(rank) and rank > protect_top_rank
            conv_bad = pd.notna(conviction) and conviction < sell_conviction_threshold
            stop_or_risk = any(x in reason.lower() for x in ["stop", "risk", "drawdown", "sell review", "not selected"])
            if (rank_bad and conv_bad) or stop_or_risk or sev >= 4:
                policy = "SELL REVIEW"
                urgency = "Medium" if sev < 4 else "High"
                execute = "Manual approval"
            else:
                policy = "WATCH / PROTECTED HOLD"
                urgency = "Low"
                execute = "No"
        elif raw_action == "BUY":
            if sev >= 4:
                policy = "BUY CANDIDATE"
                urgency = "Medium"
                execute = "Manual approval"
            else:
                policy = "WATCH NEW CANDIDATE"
                urgency = "Low"
                execute = "No"
        elif raw_action == "HOLD":
            policy = "HOLD"
            urgency = "Low"
            execute = "No"
        else:
            policy = "REVIEW"
            urgency = _v57_urgency_from_severity(sev)
            execute = "Manual approval" if sev >= 3 else "No"

        manual_approval = "Required" if str(execute).lower().startswith("manual") else "Not Required / No Action"
        decisions.append({
            **r.to_dict(),
            "Live Policy Action": policy,
            "Policy Urgency": urgency,
            "Execute?": execute,
            "Manual Approval": manual_approval,
            "Rank Used": rank if pd.notna(rank) else None,
            "Conviction Used": conviction if pd.notna(conviction) else None,
            "Policy Rule": f"Sell only if rank>{protect_top_rank} and conviction<{sell_conviction_threshold}, or Stop/Risk/Severity>=4. Max actions/day={max_daily_actions}.",
        })

    dec = pd.DataFrame(decisions)
    actionable = dec[dec["Execute?"].astype(str).str.contains("Manual", case=False, na=False)].copy()
    if not actionable.empty:
        actionable["_sev"] = pd.to_numeric(actionable.get("Severity", 0), errors="coerce").fillna(0)
        actionable = actionable.sort_values(["_sev", "Policy Urgency"], ascending=[False, True]).head(int(max_daily_actions)).drop(columns=["_sev"], errors="ignore")
    summary = pd.DataFrame([{
        "Workflow": "V64 Live Simulation",
        "Rows": len(dec),
        "Manual Actions Suggested": len(actionable),
        "Max Daily Actions": int(max_daily_actions),
        "Sell Review Rule": f"Exit Top {protect_top_rank} + conviction < {sell_conviction_threshold}, unless Stop/Risk/Severity>=4",
        "Default": "Check often, trade only if significant",
    }])
    return dec, summary



# =========================
# V64.2 Live Simulation UI cleanup helpers
# =========================

def _v641_memory_source_info():
    """Return a compact description of the portfolio-memory source used for today's comparison."""
    path = _v37_state_path()
    if path.exists():
        try:
            df = pd.read_csv(path)
            rows = len(df) if df is not None else 0
            tickers = []
            if df is not None and not df.empty and "Ticker" in df.columns:
                tickers = df["Ticker"].astype(str).str.upper().head(12).tolist()
            mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            return {
                "Memory Source": "Local saved memory",
                "Path": str(path),
                "Rows": rows,
                "Last Saved": mtime,
                "Tickers Preview": ", ".join(tickers),
                "Verified?": "Needs user confirmation" if rows else "Empty",
            }
        except Exception as e:
            return {"Memory Source": "Local saved memory — read error", "Path": str(path), "Rows": 0, "Last Saved": "", "Tickers Preview": "", "Verified?": str(e)}
    return {"Memory Source": "Fresh baseline / no saved memory", "Path": str(path), "Rows": 0, "Last Saved": "", "Tickers Preview": "", "Verified?": "No previous memory found"}


def _v641_reset_memory_file():
    path = _v37_state_path()
    try:
        if path.exists():
            path.unlink()
            return True, f"Memory reset: {path} deleted. Refresh the app and press Save Today as Portfolio Memory to create Day 0."
        return True, "No saved memory file existed. You are already on a fresh baseline."
    except Exception as e:
        return False, str(e)


def _v641_previous_positions_from_memory(old_memory_df, portfolio_amount=50000):
    """Convert saved memory into a previous-position dataframe with weights for trade tickets."""
    if old_memory_df is None or old_memory_df.empty or "Ticker" not in old_memory_df.columns:
        return pd.DataFrame()
    df = old_memory_df.copy()
    # Use current value if available; otherwise entry * shares.
    shares = pd.to_numeric(df.get("Shares", 0), errors="coerce").fillna(0)
    cur_price = pd.to_numeric(df.get("Current Price", df.get("Entry Price", 0)), errors="coerce").fillna(0)
    est_value = pd.to_numeric(df.get("Estimated Net Value $", np.nan), errors="coerce")
    value = est_value.where(est_value.notna(), shares * cur_price)
    total = float(value.sum()) if float(value.sum()) > 0 else float(portfolio_amount)
    out = pd.DataFrame({
        "Ticker": df["Ticker"].astype(str).str.upper().str.strip(),
        "Portfolio Weight %": (value / max(total, 1) * 100).round(4),
        "Actual Portfolio Weight %": (value / max(total, 1) * 100).round(4),
        "Current Price": cur_price,
        "Entry Price": pd.to_numeric(df.get("Entry Price", cur_price), errors="coerce").fillna(cur_price),
        "Shares": shares,
        "Estimated Net Value $": value.round(2),
    })
    return out


def _v641_action_by_ticker(policy_df):
    if policy_df is None or policy_df.empty or "Ticker" not in policy_df.columns:
        return {}
    return {str(r.get("Ticker")).upper().strip(): r.to_dict() for _, r in policy_df.iterrows()}




def _v6482_enrich_policy_with_deep_validation(policy_df, deep_validation_df=None, memory_df=None):
    """Fill diagnostics for holdings that are in memory but not selected today.

    Example: CVX can be a WATCH / PROTECTED HOLD row. It may not appear in the
    model's selected top-8 table, so Score/Momentum/RS columns can be blank.
    This function pulls diagnostics from the actual portfolio deep-validation
    table so potential exits show WHY they are only monitored and not executed.
    """
    if policy_df is None or not isinstance(policy_df, pd.DataFrame) or policy_df.empty or "Ticker" not in policy_df.columns:
        return policy_df
    out = policy_df.copy()
    out["Ticker"] = out["Ticker"].astype(str).str.upper().str.strip()

    dv_map = {}
    if deep_validation_df is not None and isinstance(deep_validation_df, pd.DataFrame) and not deep_validation_df.empty and "Ticker" in deep_validation_df.columns:
        dv = deep_validation_df.copy()
        dv["Ticker"] = dv["Ticker"].astype(str).str.upper().str.strip()
        dv_map = {str(r.get("Ticker")).upper().strip(): r.to_dict() for _, r in dv.iterrows()}

    mem_map = {}
    if memory_df is not None and isinstance(memory_df, pd.DataFrame) and not memory_df.empty and "Ticker" in memory_df.columns:
        mem = memory_df.copy()
        mem["Ticker"] = mem["Ticker"].astype(str).str.upper().str.strip()
        mem_map = {str(r.get("Ticker")).upper().strip(): r.to_dict() for _, r in mem.iterrows()}

    # Create columns so they are visible even when only exit/watch rows need them.
    extra_cols = [
        "Quality Score", "Entry Score", "Hold Score", "Entry Decision", "Entry Block Reason",
        "Hold Decision", "Hold Reason", "20D Return %", "60D Return %", "126D Return %",
        "20D vs SPY %", "20D vs QQQ %", "60D vs SPY %", "60D vs QQQ %",
        "20D Volatility %", "Distance to Stop %", "Drawdown from Highest %",
        "Contribution / P&L $", "Why Not Execute?"
    ]
    text_extra_cols = {
        "Entry Decision", "Entry Block Reason", "Hold Decision", "Hold Reason", "Why Not Execute?"
    }
    for c in extra_cols:
        if c not in out.columns:
            out[c] = pd.Series([None] * len(out), index=out.index, dtype="object") if c in text_extra_cols else np.nan
        elif c in text_extra_cols:
            out[c] = out[c].astype("object")

    def _is_blank(v):
        try:
            return pd.isna(v) or str(v).strip().lower() in ["", "none", "nan", "nat"]
        except Exception:
            return True

    def _set_cell_safe(frame, row_idx, col, value):
        if isinstance(value, str) and col in frame.columns:
            try:
                frame[col] = frame[col].astype("object")
            except Exception:
                pass
        frame.at[row_idx, col] = value

    for idx, row in out.iterrows():
        t = str(row.get("Ticker", "")).upper().strip()
        dv = dv_map.get(t, {})
        mem = mem_map.get(t, {})
        if not dv and not mem:
            continue

        # Fill the operational columns that were blank for removed-from-model rows.
        if "Score" in out.columns and _is_blank(out.at[idx, "Score"]):
            out.at[idx, "Score"] = dv.get("Quality Score", mem.get("Score", mem.get("Quality Score", None)))
        if "Momentum" in out.columns and _is_blank(out.at[idx, "Momentum"]):
            out.at[idx, "Momentum"] = dv.get("20D Return %", None)
        if "RS vs SPY %" in out.columns and _is_blank(out.at[idx, "RS vs SPY %"]):
            out.at[idx, "RS vs SPY %"] = dv.get("20D vs SPY %", None)
        if "Sector" in out.columns and _is_blank(out.at[idx, "Sector"]):
            out.at[idx, "Sector"] = dv.get("Entry Category", mem.get("Sector Group", mem.get("Primary Category", None)))
        if "Previous Weight %" in out.columns and _is_blank(out.at[idx, "Previous Weight %"]):
            out.at[idx, "Previous Weight %"] = mem.get("Portfolio Weight %", mem.get("Actual Portfolio Weight %", None))

        for c in extra_cols:
            if c in dv and _is_blank(out.at[idx, c]):
                _set_cell_safe(out, idx, c, dv.get(c))

        live_action = str(row.get("Live Policy Action", row.get("Action", ""))).upper()
        execute = str(row.get("Execute?", "No"))
        if _is_blank(out.at[idx, "Why Not Execute?"]):
            if "PROTECTED" in live_action or "WATCH" in live_action:
                hold_reason = dv.get("Hold Reason", "Protected existing holding; no approved execution trigger")
                _set_cell_safe(out, idx, "Why Not Execute?", f"No trade: {hold_reason}")
            elif "manual" not in execute.lower():
                _set_cell_safe(out, idx, "Why Not Execute?", "No trade: monitoring row only")
    return out

def _v641_prepare_live_display(live_df, policy_df=None):
    """Make the live table speak workflow language, not raw model signal language."""
    if live_df is None or live_df.empty:
        return pd.DataFrame()
    df = live_df.copy()
    pol = _v641_action_by_ticker(policy_df)
    if "Status" in df.columns:
        df["Today Selection"] = df["Status"].astype(str).replace({"BUY": "Selected", "HOLD": "Selected", "SELL": "Not Selected"})
        df = df.drop(columns=["Status"], errors="ignore")
    else:
        df["Today Selection"] = "Selected"
    actual_actions=[]; urgency=[]; severity=[]
    for _, r in df.iterrows():
        d=pol.get(str(r.get("Ticker")).upper().strip(), {})
        actual_actions.append(d.get("Live Policy Action", d.get("Action", "HOLD")))
        urgency.append(d.get("Urgency", d.get("Policy Urgency", "Low / Monitor")))
        severity.append(d.get("Severity", 1))
    df["Actual Action"] = actual_actions
    df["Action Urgency"] = urgency
    df["Action Severity"] = severity
    # Put operational columns first.
    first = [c for c in ["Ticker", "Company", "Sector Group", "Primary Category", "Today Selection", "Actual Action", "Action Urgency", "Action Severity"] if c in df.columns]
    rest = [c for c in df.columns if c not in first]
    return df[first + rest]


def _v641_prepare_decision_display(policy_df):
    if policy_df is None or policy_df.empty:
        return pd.DataFrame()
    df = policy_df.copy()
    if "Today Status" in df.columns:
        df["Today Selection"] = df["Today Status"].astype(str).replace({"BUY": "Selected", "Not Selected": "Not Selected"})
        df = df.drop(columns=["Today Status"], errors="ignore")
    if "Action" in df.columns:
        df = df.rename(columns={"Action": "Model Raw Action"})
    # V64.7 policy-first display: show what the live policy says to do, not the raw model swap.
    if "Live Policy Action" in df.columns:
        df.insert(2, "Display Action", df["Live Policy Action"].astype(str))
    elif "Model Raw Action" in df.columns:
        df.insert(2, "Display Action", df["Model Raw Action"].astype(str))
    if "Execute?" in df.columns:
        df["Execution Status"] = df["Execute?"].astype(str).map(lambda x: "Executable / Manual Approval" if "manual" in x.lower() else "No Trade / Monitor")
    priority = ["Date", "Ticker", "Display Action", "Execution Status", "Model Raw Action", "Change Type", "Yesterday Status", "Live Policy Action", "Execute?", "Reason"]
    cols = [c for c in priority if c in df.columns] + [c for c in df.columns if c not in priority]
    return df[cols]




def _v643_filter_trade_tickets_for_execution(trade_tickets_df):
    """V64.5.1: show only real execution tickets in the Trade Tickets tab.

    HOLD rows remain available in Daily Journal / Changes & Decisions. The Trade
    Tickets screen should behave like an order blotter: BUY/ADD/REDUCE/SELL only.
    """
    if trade_tickets_df is None or trade_tickets_df.empty:
        return pd.DataFrame([{"Trade Tickets": "No manual trade required", "Meaning": "No rows were generated."}])
    df = trade_tickets_df.copy()
    actions = df.get("Action", pd.Series([""] * len(df))).astype(str).str.upper().str.strip()
    amount = pd.to_numeric(df.get("Estimated Dollar Amount", 0), errors="coerce").fillna(0).abs()
    shares = pd.to_numeric(df.get("Estimated Shares", 0), errors="coerce").fillna(0).abs()
    actionable_actions = actions.isin(["BUY", "ADD", "REDUCE", "SELL", "SELL REVIEW", "SELL / REMOVED", "REVIEW"])
    actionable_value = (amount > 0) | (shares > 0)
    out = df[actionable_actions & actionable_value].copy()
    if out.empty:
        return pd.DataFrame([{
            "Trade Tickets": "No manual trade required",
            "Meaning": "All current positions are HOLD / monitor only.",
            "BUY": 0, "ADD": 0, "REDUCE": 0, "SELL": 0, "HOLD": int((actions == "HOLD").sum()),
        }])
    return out.reset_index(drop=True)

def _v641_build_execution_plan_from_tickets(trade_tickets_df, live_df=None, max_buy_slippage_pct=1.5, max_sell_slippage_pct=1.5):
    """Build execution plan only for actionable BUY/SELL rows, not all selected holdings."""
    if trade_tickets_df is None or trade_tickets_df.empty:
        return pd.DataFrame()
    df = trade_tickets_df.copy()
    action = df.get("Action", pd.Series([""]*len(df))).astype(str).str.upper()
    df = df[action.isin(["BUY", "SELL", "SELL REVIEW", "SELL / REMOVED", "REDUCE"])].copy()
    if df.empty:
        return pd.DataFrame([{"Execution Plan": "No manual trade required", "Meaning": "All current rows are HOLD / monitor only."}])
    df["Signal Price"] = pd.to_numeric(df.get("Reference Price"), errors="coerce")
    df["Suggested Limit Price"] = np.where(
        df["Action"].astype(str).str.upper().eq("BUY"),
        (df["Signal Price"] * (1 + max_buy_slippage_pct/100)).round(2),
        (df["Signal Price"] * (1 - max_sell_slippage_pct/100)).round(2),
    )
    df["Execution Range"] = np.where(
        df["Action"].astype(str).str.upper().eq("BUY"),
        f"Buy only up to +{max_buy_slippage_pct:.1f}% above signal",
        f"Sell only if not worse than -{max_sell_slippage_pct:.1f}% from signal",
    )
    df["Cancel Condition"] = np.where(
        df["Action"].astype(str).str.upper().eq("BUY"),
        "If price is above limit — rerun dashboard / wait",
        "If price gaps below limit — rerun dashboard before acting",
    )
    df["Valid Until"] = "Next market session / until prices materially change"
    df["Manual Approval"] = "Required"
    df["Approx Shares"] = df.get("Estimated Shares")
    df["Estimated Cost"] = df.get("Estimated Dollar Amount")
    cols=["Action","Ticker","Signal Price","Suggested Limit Price","Execution Range","Approx Shares","Estimated Cost","Urgency","Severity","Cancel Condition","Valid Until","Manual Approval","Reason"]
    return df[[c for c in cols if c in df.columns]].copy()

def render_v35_live_simulation():
    st.header("🟢 V64.8.10 Live Simulation Workflow")
    st.caption("V64.8.10: מוסיפה Transaction Discipline מעל Historical Daily Replay ו-Research Validation: מגבלת פעולות חודשית/שבועית, מינימום החזקה, ספי איזון מחדש, והגנת יציאות חירום.")

    if "v6488_pending_workflow_date" in st.session_state:
        st.session_state["v6488_workflow_date_input"] = st.session_state.pop("v6488_pending_workflow_date")
    if "v6488_pending_historical_mode" in st.session_state:
        st.session_state["v6488_historical_mode_input"] = st.session_state.pop("v6488_pending_historical_mode")
    st.session_state.setdefault("v6488_historical_mode_input", False)
    st.session_state.setdefault("v6488_workflow_date_input", date(2026, 4, 1))

    w0, w1, w2, w3 = st.columns([1.1, 1.1, 0.9, 1.2])
    historical_workflow_mode = w0.checkbox("Historical workflow mode", key="v6488_historical_mode_input")
    workflow_date_input = w1.date_input("Workflow as-of date", key="v6488_workflow_date_input")
    workflow_price_period_options = ["3y", "5y", "10y"]
    if st.session_state.get("v6488_workflow_price_period") in workflow_price_period_options:
        workflow_price_period = w2.selectbox("Workflow price history", workflow_price_period_options, key="v6488_workflow_price_period")
    else:
        workflow_price_period = w2.selectbox("Workflow price history", workflow_price_period_options, index=1, key="v6488_workflow_price_period")
    workflow_asof_override = workflow_date_input if historical_workflow_mode else None
    workflow_replay_state = st.session_state.get("v6487_replay_state", {})
    workflow_memory_override_df = _v6488_replay_positions_as_memory(workflow_replay_state) if historical_workflow_mode else pd.DataFrame()
    if historical_workflow_mode:
        w3.info(f"All Live Workflow tabs are using historical date: {pd.to_datetime(workflow_date_input).strftime('%Y-%m-%d')}")
    else:
        w3.info("Live mode: all tabs use the latest available market date.")

    c0, c1, c2, c3 = st.columns(4)
    initial_amount = c0.number_input("סכום סימולציה ($)", min_value=1000, max_value=2_000_000, value=V35_DEFAULT_PORTFOLIO_AMOUNT, step=5000)
    target_stocks = c1.number_input("מספר מניות יעד", min_value=4, max_value=12, value=V35_TARGET_STOCKS, step=1)
    max_sector_weight = c2.slider("מקסימום סקטור %", 20, 50, 35)
    base_satellite_weight = c3.slider("Satellite בסיס %", 0, 20, 10)

    with st.expander("⚙️ V64 Workflow Controls", expanded=False):
        wc1, wc2, wc3, wc4 = st.columns(4)
        workflow_mode = wc1.selectbox("מצב בדיקה", ["Morning Full Check", "Intraday Light Check", "Evening Quick Summary"], index=0)
        max_daily_actions = wc2.slider("מקסימום פעולות ביום", 1, 6, 3)
        protect_top_rank = wc3.slider("לא למכור אם עדיין עד Top", 8, 20, 12)
        sell_conviction_threshold = wc4.slider("סף Conviction למכירה", 50, 80, 65)
        st.caption("Morning = דוח מלא; Intraday = בדיקה קלה ורק חריגים; Evening = סיכום קצר. ברירת המחדל שמרנית: מניה שיוצאת מה־Top 8 אך עדיין בטופ 12 עוברת ל-Watch, לא למכירה אוטומטית.")
        mode_notes = {
            "Morning Full Check": "דוח בוקר מלא לאחר סגירת המסחר הקודם: Memory, Changes, Watchlist ופעולות אם יש.",
            "Intraday Light Check": "בדיקת אמצע יום: מיועדת לאיתור חריגים בלבד. לא מומלץ לשמור Memory במצב זה אלא אם בוצעה פעולה ידנית.",
            "Evening Quick Summary": "סיכום ערב קצר: מצב תיק, שינוי יומי, והאם יש משהו לבדיקה מחר בבוקר.",
        }
        st.info(mode_notes.get(workflow_mode, ""))
        td1, td2, td3, td4 = st.columns(4)
        monthly_action_limit = td1.slider("Max actions / month", 4, 20, V6489_MONTHLY_ACTION_LIMIT, 1)
        weekly_action_limit = td2.slider("Max actions / week", 1, 8, V6489_WEEKLY_ACTION_LIMIT, 1)
        min_hold_days = td3.slider("Minimum hold days", 0, 30, V6489_MIN_HOLD_DAYS, 1)
        rebalance_min_pct = td4.slider("Rebalance threshold %", 1, 10, int(V6489_REBALANCE_MIN_PORTFOLIO_PCT * 100), 1) / 100.0
        st.caption("V64.8.10 Transaction Discipline: normal trades are throttled by monthly/weekly budget and minimum hold. Emergency stop/risk exits can bypass the limits.")

    with st.expander("🧪 Optional Strategy Flags — מומלץ פעיל כברירת מחדל", expanded=False):
        g1, g2, g3, g4 = st.columns(4)
        mega_cap_guard_active = g1.checkbox("Mega Cap Guard", value=True)
        mega_cap_guard_threshold = g2.slider("Mega Avg Conviction", 65, 90, 75, 1)
        mega_cap_guard_max_rank = g3.slider("Mega Max Rank", 8, 20, 12, 1)
        mega_replacement_guard = g4.checkbox("Replacement Guard", value=True)
        st.caption("Recommended default for V64.8.10: ON. שומר חשיפה למגה־קאפ איכותיות ומונע החלפה מיותרת של החזקות חזקות. ניתן לכבות ידנית לבדיקות.")

    globals()["V58_MEGA_CAP_GUARD_STYLE"] = "Soft Bias"
    globals()["V58_MEGA_CAP_REPLACEMENT_GUARD"] = bool(mega_replacement_guard)
    live_df, actions_df, watchlist_df, summary_df, daily_report, exposure_profile, as_of_date, ibi_tracker_df, ibi_summary_df = build_v35_live_simulation(
        initial_amount=initial_amount,
        target_stocks=target_stocks,
        max_sector_weight=max_sector_weight,
        base_satellite_weight=base_satellite_weight,
        mega_cap_guard_active=mega_cap_guard_active,
        mega_cap_guard_threshold=mega_cap_guard_threshold,
        mega_cap_guard_max_rank=mega_cap_guard_max_rank,
        as_of_date_override=workflow_asof_override,
        price_period=workflow_price_period,
    )

    if live_df.empty:
        st.error(daily_report)
        return

    old_memory_df = workflow_memory_override_df if historical_workflow_mode else _v37_load_memory()
    execution_plan_df = pd.DataFrame()  # V64.2 builds execution plan from actual trade tickets only
    health_summary_df, health_components_df, health_note = _v38_build_portfolio_health(live_df, exposure_profile, target_cash_pct=safe_number(summary_df.iloc[0].get("Cash Buffer %"), 0))
    universe_df, sector_summary_df = _v57_build_universe_scores(live_df, watchlist_df, as_of_date)
    stock_category_reference_df = _v583_stock_category_reference(universe_df)
    missed_opportunity_df = _v6484_missed_opportunity_report(universe_df, live_df)

    # V64.6: Actual Portfolio is kept from local memory. Model Suggested Portfolio remains separate.
    memory_df = _v646_build_actual_memory_preview(old_memory_df, live_df, watchlist_df, universe_df, trailing_stop_pct=V35_STOP_LOSS_PCT, as_of_date=as_of_date)
    if memory_df is not None and not memory_df.empty:
        ibi_tracker_df, ibi_summary_df = _v646_ibi_tracker_from_actual_memory(memory_df, initial_amount)
    benchmark_df = _v646_benchmark_comparison(ibi_summary_df, as_of_date)
    deep_validation_df = _v647_selected_portfolio_deep_validation(memory_df)

    evolution_df = _v37_build_daily_evolution(live_df, old_memory_df)
    transparency_df = _v37_build_selection_transparency(live_df, watchlist_df)
    trade_journal_df = _v37_build_trade_journal(actions_df, memory_df)
    daily_journal_df = _v57_build_daily_journal(live_df, old_memory_df, summary_df, watchlist_df, None, as_of_date)
    policy_df, policy_summary_df = _v64_live_action_policy(daily_journal_df, universe_df, max_daily_actions, protect_top_rank, sell_conviction_threshold)
    # V64.8.4: holdings that dropped from the model top-8 still get diagnostics (Score/Hold/Entry/RS/P&L).
    policy_df = _v6482_enrich_policy_with_deep_validation(policy_df, deep_validation_df, memory_df)
    historical_journal_df = _v57_load_historical_journal()
    previous_positions_df = _v641_previous_positions_from_memory(old_memory_df, initial_amount)
    trade_tickets_all_df = _v57_build_trade_tickets(policy_df if policy_df is not None and not policy_df.empty else daily_journal_df, live_df, previous_positions_df, initial_amount)
    trade_tickets_df = _v643_filter_trade_tickets_for_execution(trade_tickets_all_df)
    execution_plan_df = _v641_build_execution_plan_from_tickets(trade_tickets_df, live_df)
    live_display_df = _v641_prepare_live_display(live_df, policy_df)
    policy_display_df = _v641_prepare_decision_display(policy_df)
    memory_source_info = _v641_memory_source_info()
    previous_vs_today_export_df = pd.DataFrame()
    stock_changes_export_df = pd.DataFrame()

    s = summary_df.iloc[0].to_dict()
    actionable_count = int(policy_summary_df.iloc[0].get("Manual Actions Suggested", 0)) if policy_summary_df is not None and not policy_summary_df.empty else 0
    m1, m2, m3, m4, m5, m6 = st.columns(6)
    m1.metric("מצב שוק", s.get("V35 Regime"))
    m2.metric("חשיפה", f"{s.get('Target Exposure %')}%")
    m3.metric("מזומן", f"{s.get('Cash Buffer %')}%")
    m4.metric("VIX", s.get("VIX"))
    m5.metric("מניות", f"{s.get('Selected Stocks')}/{s.get('Target Stocks')}")
    m6.metric("פעולות ידניות", actionable_count)
    if 'benchmark_df' in locals() and benchmark_df is not None and not benchmark_df.empty:
        b_spy = benchmark_df[benchmark_df["Benchmark"].eq("SPY")]
        b_qqq = benchmark_df[benchmark_df["Benchmark"].eq("QQQ")]
        pchg = benchmark_df["Portfolio Change %"].dropna().iloc[0] if benchmark_df["Portfolio Change %"].notna().any() else None
        c7, c8, c9 = st.columns(3)
        c7.metric("תיק מול Memory", f"{pchg:.2f}%" if pchg is not None else "N/A")
        c8.metric("SPY יומי", f"{float(b_spy['Benchmark Daily %'].iloc[0]):.2f}%" if not b_spy.empty and pd.notna(b_spy['Benchmark Daily %'].iloc[0]) else "N/A")
        c9.metric("QQQ יומי", f"{float(b_qqq['Benchmark Daily %'].iloc[0]):.2f}%" if not b_qqq.empty and pd.notna(b_qqq['Benchmark Daily %'].iloc[0]) else "N/A")

    st.info(daily_report)

    # V64 compact tabs for actual paper-trading work.
    tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
        "🟢 Daily Command Center",
        "🔁 Changes & Decisions",
        "🎫 Trade Tickets",
        "📚 Universe & Watchlist",
        "💾 Memory / Import / Export",
        "🕰️ Historical Daily Replay",
    ])

    with tab1:
        st.subheader("🟢 Daily Command Center")
        st.caption("מרכז הבקרה לפי מצב הריצה שנבחר: בוקר מלא / אמצע יום קל / סיכום ערב קצר.")
        ms_df = pd.DataFrame([memory_source_info])
        st.write("Memory Source / מקור הזיכרון")
        safe_dataframe(ms_df, width='stretch', hide_index=True)
        cA, cB = st.columns([2, 1])
        with cA:
            st.write("תיק היום")
            display_cols = [c for c in ["Ticker", "Company", "Sector Group", "Primary Category", "Today Selection", "Actual Action", "Action Urgency", "Action Severity", "Score", "Conviction Score", "Actual Portfolio Weight %", "Current Price", "Stop Price", "Action Reason"] if c in live_display_df.columns]
            safe_dataframe(live_display_df[display_cols] if display_cols else live_display_df, width='stretch', hide_index=True)
        with cB:
            st.write("Portfolio Health")
            if not health_summary_df.empty:
                safe_dataframe(health_summary_df, width='stretch', hide_index=True)
                st.info(health_note)
            safe_dataframe(policy_summary_df, width='stretch', hide_index=True)
        st.write("Risk / Regime Snapshot")
        risk_row = pd.DataFrame([{
            "Workflow Mode": workflow_mode,
            "Market Regime": s.get("V35 Regime"),
            "Target Exposure %": s.get("Target Exposure %"),
            "Cash Buffer %": s.get("Cash Buffer %"),
            "VIX": s.get("VIX"),
            "Selected": s.get("Selected Stocks"),
            "Manual Actions": actionable_count,
            "Memory Source": memory_source_info.get("Memory Source"),
            "Workflow Note": "Intraday checks should not be saved as memory unless a manual decision was executed." if workflow_mode=="Intraday Light Check" else ("Evening quick summary — save memory only after review." if workflow_mode=="Evening Quick Summary" else "Morning full workflow"),
        }])
        safe_dataframe(risk_row, width='stretch', hide_index=True)
        if 'benchmark_df' in locals() and benchmark_df is not None and not benchmark_df.empty:
            st.write("Benchmark Comparison / השוואה למדדים")
            safe_dataframe(benchmark_df, width='stretch', hide_index=True)
        if 'deep_validation_df' in locals() and deep_validation_df is not None and not deep_validation_df.empty:
            st.write("Selected Portfolio Deep Validation / בדיקת עומק למניות בפועל")
            safe_dataframe(deep_validation_df, width='stretch', hide_index=True)
        if 'missed_opportunity_df' in locals() and missed_opportunity_df is not None and not missed_opportunity_df.empty:
            st.write("V64.8.7 Missed Nasdaq + Technical Opportunities / מועמדי Nasdaq חזקים טכנית שלא נבחרו")
            safe_dataframe(missed_opportunity_df, width='stretch', hide_index=True)

    with tab2:
        st.subheader("🔁 Changes & Decisions")
        st.caption("כאן רואים מה השתנה ומה המדיניות התפעולית: HOLD / WATCH / BUY CANDIDATE / SELL REVIEW. לא פועלים על שינוי קטן בלבד.")
        safe_dataframe(policy_display_df, width='stretch', hide_index=True)
        st.markdown("---")
        st.subheader("↔️ Import previous run — אתמול מול היום")
        prev_file = st.file_uploader("ייבוא קובץ מאתמול / מהריצה האחרונה", type=["xlsx"], key="v64_previous_run_import_compare")
        if prev_file is None:
            st.info("להשוואה אמיתית מול אתמול: העלה קובץ Excel שהמערכת יצרה אתמול. המערכת תייצר Stock Changes + Daily Journal + Trade Tickets.")
        else:
            ok, msg, prev_portfolio_df, prev_summary_df, meta = _v56_extract_previous_run_from_excel(prev_file)
            if not ok:
                st.error(msg)
                st.write(meta)
            else:
                st.success(msg)
                metric_diff_df, stock_diff_df, decision_journal_today_df = _v56_build_previous_vs_today(prev_portfolio_df, prev_summary_df, live_df, summary_df, watchlist_df)
                v64_import_journal_df = _v57_build_daily_journal(live_df, old_memory_df, summary_df, watchlist_df, stock_diff_df, as_of_date)
                v64_import_policy_df, v64_import_policy_summary_df = _v64_live_action_policy(v64_import_journal_df, universe_df, max_daily_actions, protect_top_rank, sell_conviction_threshold)
                v64_import_tickets_all_df = _v57_build_trade_tickets(v64_import_policy_df, live_df, prev_portfolio_df, initial_amount)
                v64_import_tickets_df = _v643_filter_trade_tickets_for_execution(v64_import_tickets_all_df)
                previous_vs_today_export_df = metric_diff_df
                stock_changes_export_df = stock_diff_df
                st.write("Previous vs Today")
                safe_dataframe(metric_diff_df, width='stretch', hide_index=True)
                st.write("Stock Changes")
                safe_dataframe(stock_diff_df, width='stretch', hide_index=True)
                st.write("V64 Policy Decisions from Import")
                safe_dataframe(v64_import_policy_df, width='stretch', hide_index=True)
                st.write("Trade Tickets from Import")
                safe_dataframe(v64_import_tickets_df, width='stretch', hide_index=True)
                cimp1, cimp2 = st.columns(2)
                if cimp1.button("💾 Restore imported previous portfolio as local memory", key="v64_restore_prev_as_memory"):
                    ok2, msg2 = _v56_memory_csv_from_imported_previous(prev_portfolio_df)
                    if ok2:
                        st.success(msg2 + " — רענן את האפליקציה כדי להשתמש בו כבסיס לזיכרון.")
                    else:
                        st.error(msg2)
                if cimp2.button("🧾 Append imported comparison to Historical Journal", key="v64_append_import_journal"):
                    ok3, msg3 = _v57_append_historical_journal(v64_import_policy_df)
                    if ok3:
                        st.success(msg3)
                    else:
                        st.error(msg3)

    with tab3:
        st.subheader("🎫 Trade Tickets")
        st.caption("V64.8.10: מוצגות כאן רק פעולות ביצוע שאושרו במדיניות Execute=Manual approval. WATCH/HOLD/PROTECTED HOLD נשארים ב-Changes & Decisions בלבד.")
        safe_dataframe(trade_tickets_df, width='stretch', hide_index=True)
        st.write("Execution Plan")
        safe_dataframe(execution_plan_df, width='stretch', hide_index=True)

    with tab4:
        st.subheader("📚 Universe & Watchlist")
        st.caption("כל המניות שנבדקו, למה נבחרו/לא נבחרו, סקטור, קטגוריה, Watchlist ו-Why Not Selected.")
        st.write("Sector Summary")
        safe_dataframe(sector_summary_df, width='stretch', hide_index=True)
        st.write("Watchlist")
        safe_dataframe(watchlist_df, width='stretch', hide_index=True)
        st.write("Universe Daily Scores / Audit")
        safe_dataframe(universe_df, width='stretch', hide_index=True)
        with st.expander("Stock Category Reference / Taxonomy"):
            safe_dataframe(stock_category_reference_df, width='stretch', hide_index=True)
            safe_dataframe(_v59_taxonomy_category_summary(_v59_load_taxonomy(), universe_df), width='stretch', hide_index=True)

    with tab5:
        st.subheader("💾 Memory / Import / Export")
        st.caption("זיכרון יומי, יומן היסטורי, Broker Cost Tracker, ושמירה/הורדה לאקסל.")
        st.write("Portfolio Memory")
        safe_dataframe(_v644_display_memory_df(memory_df), width='stretch', hide_index=True)
        st.caption("Save = קובע את תיק היום כבסיס ההשוואה הבא. Reset = מוחק זיכרון מקומי כדי להתחיל Day 0 נקי. V64.4 מציג גם שעת שמירה בטבלה עצמה.")
        if historical_workflow_mode:
            st.warning("Historical workflow mode is active. Real Portfolio Memory save/reset is disabled so the replay will not overwrite your live portfolio memory.")
        csave, creset = st.columns(2)
        if csave.button("💾 Save Today as Portfolio Memory", key="v64_save_memory", disabled=historical_workflow_mode):
            ok, msg = _v37_save_memory(memory_df)
            if ok:
                st.success(f"נשמר בהצלחה: {msg}")
            else:
                st.error(f"שמירה נכשלה: {msg}")
        if creset.button("🧹 Reset Memory / Start Fresh Baseline", key="v641_reset_memory", disabled=historical_workflow_mode):
            okr, msgr = _v641_reset_memory_file()
            if okr:
                st.success(msgr)
            else:
                st.error(msgr)
        uploaded_memory = st.file_uploader("ייבוא קובץ Excel עם Portfolio Memory", type=["xlsx"], key="v64_restore_memory_excel")
        if uploaded_memory is not None and st.button("♻️ Restore Portfolio Memory", key="v64_restore_memory_btn"):
            ok, msg = _v56_restore_memory_from_excel(uploaded_memory)
            if ok:
                st.success(msg + " — מומלץ לרענן את האפליקציה.")
            else:
                st.error(msg)

        st.markdown("---")
        st.write("Broker Cost Tracker — Actual Portfolio")
        if not ibi_summary_df.empty:
            safe_dataframe(ibi_summary_df, width='stretch', hide_index=True)
        if 'benchmark_df' in locals() and benchmark_df is not None and not benchmark_df.empty:
            st.write("Benchmark Comparison / SPY & QQQ")
            safe_dataframe(benchmark_df, width='stretch', hide_index=True)
        safe_dataframe(_v644_display_ibi_tracker_df(ibi_tracker_df), width='stretch', hide_index=True)
        st.markdown("---")
        st.write("Daily / Historical Journal")
        safe_dataframe(policy_display_df, width='stretch', hide_index=True)
        if st.button("🧾 Append today to Historical Journal", key="v64_append_daily_journal", disabled=historical_workflow_mode):
            okj, msgj = _v57_append_historical_journal(policy_df)
            if okj:
                st.success(msgj)
            else:
                st.error(msgj)
        if not historical_journal_df.empty:
            safe_dataframe(historical_journal_df.tail(200), width='stretch', hide_index=True)

        xlsx = _v57_make_excel(live_df, actions_df, watchlist_df, summary_df, daily_report, ibi_tracker_df, ibi_summary_df, memory_df, transparency_df, evolution_df, trade_journal_df, execution_plan_df, health_summary_df, health_components_df, policy_df, historical_journal_df, universe_df, sector_summary_df, stock_category_reference_df, trade_tickets_df, previous_vs_today_export_df, stock_changes_export_df, benchmark_df, deep_validation_df, missed_opportunity_df)
        file_date = pd.to_datetime(as_of_date).strftime("%Y_%m_%d") if as_of_date is not None else datetime.now().strftime("%Y_%m_%d")
        st.download_button(
            "⬇️ הורד V64 Live Simulation Excel",
            data=xlsx,
            file_name=f"v64_8_10_live_simulation_workflow_{file_date}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        st.code(daily_report)

    with tab6:
        st.subheader("🕰️ Historical Daily Replay")
        st.caption("סימולציה ידנית יום-אחרי-יום: מתחילים מתיק ריק בתאריך שבחרת, מקבלים המלצת מודל, מאשרים פעולות, מעדכנים מחירי סוף יום, ומתקדמים ליום המסחר הבא.")

        rc1, rc2, rc3, rc4 = st.columns(4)
        replay_start_default = pd.to_datetime(workflow_date_input).date() if historical_workflow_mode else date(2026, 4, 1)
        replay_start_date = rc1.date_input("Start simulation date", value=replay_start_default, key="v6487_replay_start_date")
        replay_initial_amount = rc2.number_input("Replay amount ($)", min_value=1000, max_value=2_000_000, value=int(initial_amount), step=5000, key="v6487_replay_amount")
        rc3.metric("Shared workflow history", workflow_price_period)
        rc4.write("")
        rc4.write("")
        if rc4.button("Start / Reset Replay", key="v6487_start_reset_replay"):
            st.session_state["v6487_replay_state"] = _v6487_empty_replay_state(replay_initial_amount, replay_start_date)
            _v6488_set_workflow_date_next_run(replay_start_date, historical_mode=True)
            st.success("Replay restarted from an empty portfolio.")
            st.rerun()

        state = st.session_state.get("v6487_replay_state")
        if state is None:
            st.info("בחר תאריך התחלה ולחץ Start / Reset Replay כדי להתחיל תיק ריק ולקבל את המלצת היום הראשון.")
        else:
            state["initial_amount"] = float(state.get("initial_amount", replay_initial_amount))
            state["cash"] = float(state.get("cash", state["initial_amount"]))
            state.setdefault("positions", pd.DataFrame())
            state.setdefault("trades", pd.DataFrame())
            state.setdefault("daily", pd.DataFrame())
            state.setdefault("start_date", replay_start_date)
            current_replay_date = pd.to_datetime(state.get("date", state.get("start_date", replay_start_date))).date()
            j1, j2, j3 = st.columns([1, 1, 2])
            j1.metric("Replay state date", current_replay_date.strftime("%Y-%m-%d"))
            replay_jump_date = j2.date_input("Jump replay date", value=current_replay_date, key="v6488_replay_jump_date")
            if j3.button("Jump shared workflow to replay date", key="v6488_jump_replay_date"):
                state["date"] = replay_jump_date
                st.session_state["v6487_replay_state"] = state
                _v6488_set_workflow_date_next_run(replay_jump_date, historical_mode=True)
                st.rerun()

            if not historical_workflow_mode or pd.to_datetime(workflow_date_input).date() != current_replay_date:
                st.warning("Replay is waiting to sync the shared Live Workflow date. Press Jump shared workflow to replay date, or restart replay.")

            replay_live_df, replay_actions_df, replay_watchlist_df, replay_summary_df, replay_report, replay_exposure_profile, replay_as_of_date = (
                live_df, actions_df, watchlist_df, summary_df, daily_report, exposure_profile, as_of_date
            )

            if replay_live_df.empty:
                st.error(replay_report)
            else:
                state["date"] = pd.to_datetime(replay_as_of_date).date()
                replay_prices = download_prices(UNIVERSE + ["SPY", "QQQ", "^VIX"], period=workflow_price_period)
                preview_positions = _v6487_update_replay_positions(state.get("positions"), replay_prices, replay_as_of_date)
                state["positions"] = preview_positions

                def _replay_benchmark_value(symbol):
                    start_px = _v6487_price_on_or_before(replay_prices, symbol, state.get("start_date", replay_as_of_date))
                    cur_px = _v6487_price_on_or_before(replay_prices, symbol, replay_as_of_date)
                    if pd.notna(start_px) and pd.notna(cur_px) and start_px > 0:
                        return round(float(state["initial_amount"]) * float(cur_px) / float(start_px), 2)
                    return None

                spy_replay_value = _replay_benchmark_value("SPY")
                qqq_replay_value = _replay_benchmark_value("QQQ")
                replay_tracker_df, replay_ibi_summary_df = _v6487_replay_ibi_tables(preview_positions, state["cash"], state["initial_amount"], replay_as_of_date)
                replay_trade_plan_df = _v6487_build_replay_trade_plan(
                    replay_live_df, preview_positions, state["cash"], state["initial_amount"], replay_as_of_date,
                    prior_trades_df=state.get("trades", pd.DataFrame()),
                    monthly_action_limit=monthly_action_limit,
                    weekly_action_limit=weekly_action_limit,
                    min_hold_days=min_hold_days,
                    rebalance_min_portfolio_pct=rebalance_min_pct,
                )
                replay_liq = safe_number(replay_ibi_summary_df.iloc[0].get("Estimated Net Liquidation $"), state["cash"]) if replay_ibi_summary_df is not None and not replay_ibi_summary_df.empty else state["cash"]

                mm1, mm2, mm3, mm4, mm5 = st.columns(5)
                mm1.metric("Replay date", pd.to_datetime(replay_as_of_date).strftime("%Y-%m-%d"))
                mm2.metric("Cash", f"${state['cash']:,.0f}")
                mm3.metric("Net liquidation", f"${replay_liq:,.0f}")
                mm4.metric("SPY from start", f"${spy_replay_value:,.0f}" if spy_replay_value is not None else "N/A")
                mm5.metric("QQQ from start", f"${qqq_replay_value:,.0f}" if qqq_replay_value is not None else "N/A")

                st.info("Broker cost model in this replay: US stocks/ETFs use $0.01 per share with a $2.50 minimum per buy/sell trade. The engine also stores option/future rates for future use ($2 per option contract, $3 per futures contract). It models commissions, buy cost, estimated sell commission and net liquidation; it still does not include spread/slippage, FX, tax, SEC/TAF or other broker/regulatory fees.")

                st.write("Model recommendation for replay date")
                recommendation_cols = [c for c in ["Ticker", "Company", "Sector Group", "Primary Category", "Actual Portfolio Weight %", "Current Price", "Score", "Momentum Score", "Relative Strength vs SPY %", "Relative Strength vs QQQ 20D %", "Technical Health Score", "Benchmark Participation Score", "Decision"] if c in replay_live_df.columns]
                safe_dataframe(replay_live_df[recommendation_cols] if recommendation_cols else replay_live_df, width='stretch', hide_index=True)

                st.write("Approve daily changes")
                if replay_trade_plan_df.empty:
                    edited_replay_plan_df = replay_trade_plan_df
                    st.success("No changes are required for this replay date.")
                else:
                    edited_replay_plan_df = st.data_editor(
                        replay_trade_plan_df,
                        width='stretch',
                        hide_index=True,
                        key=f"v6487_replay_trade_plan_{pd.to_datetime(replay_as_of_date).strftime('%Y_%m_%d')}",
                        column_config={"Approve": st.column_config.CheckboxColumn("Approve", help="Only checked rows will be executed in the replay.")},
                    )

                def _v6487_move_to_next_replay_day():
                    idx = pd.to_datetime(replay_prices.index)
                    try:
                        idx = idx.tz_localize(None)
                    except Exception:
                        pass
                    future_idx = idx[idx > pd.to_datetime(replay_as_of_date)]
                    if len(future_idx) == 0:
                        st.warning("No later trading day is available in the downloaded price history.")
                        return False
                    state["date"] = pd.to_datetime(future_idx[0]).date()
                    _v6488_set_workflow_date_next_run(state["date"], historical_mode=True)
                    return True

                def _v6487_commit_replay_day(apply_trades=False, move_next=False):
                    trades_done_df = pd.DataFrame()
                    if apply_trades and edited_replay_plan_df is not None and not edited_replay_plan_df.empty:
                        new_positions, new_cash, trades_done_df = _v6487_execute_replay_trades(state.get("positions"), state["cash"], edited_replay_plan_df, replay_as_of_date)
                        state["positions"] = _v6487_update_replay_positions(new_positions, replay_prices, replay_as_of_date)
                        state["cash"] = new_cash
                        if trades_done_df is not None and not trades_done_df.empty:
                            state["trades"] = pd.concat([state.get("trades", pd.DataFrame()), trades_done_df], ignore_index=True)
                    else:
                        state["positions"] = _v6487_update_replay_positions(state.get("positions"), replay_prices, replay_as_of_date)
                    state["daily"] = _v6487_replay_append_daily(state.get("daily", pd.DataFrame()), replay_as_of_date, state.get("positions"), state["cash"], state["initial_amount"], spy_replay_value, qqq_replay_value)
                    moved = _v6487_move_to_next_replay_day() if move_next else False
                    st.session_state["v6487_replay_state"] = state
                    action_note = f"{len(trades_done_df)} trades executed. " if trades_done_df is not None and not trades_done_df.empty else "Day updated. "
                    st.success(action_note + ("Moved to next trading day." if moved else ""))
                    st.rerun()

                ba, bb, bc = st.columns(3)
                if ba.button("Apply approved changes", key="v6487_apply_replay_trades"):
                    _v6487_commit_replay_day(apply_trades=True, move_next=False)
                if bb.button("Update prices / close day", key="v6487_update_replay_prices"):
                    _v6487_commit_replay_day(apply_trades=False, move_next=False)
                if bc.button("Apply + close day + next", key="v6487_apply_close_next"):
                    _v6487_commit_replay_day(apply_trades=True, move_next=True)

                bd, be = st.columns(2)
                if bd.button("Move to next trading day", key="v6487_next_replay_day"):
                    if _v6487_move_to_next_replay_day():
                        st.session_state["v6487_replay_state"] = state
                        st.rerun()
                replay_xlsx = _v6487_replay_excel(state, replay_live_df, edited_replay_plan_df)
                be.download_button(
                    "Download replay workbook",
                    data=replay_xlsx,
                    file_name=f"v64_8_10_historical_daily_replay_{pd.to_datetime(replay_as_of_date).strftime('%Y_%m_%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="v6487_download_replay_workbook",
                )

                st.write("Replay broker-cost summary")
                safe_dataframe(replay_ibi_summary_df, width='stretch', hide_index=True)
                st.write("Replay positions")
                safe_dataframe(_v644_display_ibi_tracker_df(replay_tracker_df), width='stretch', hide_index=True)
                st.write("Replay trade log")
                safe_dataframe(state.get("trades", pd.DataFrame()).tail(200), width='stretch', hide_index=True)
                st.write("Replay daily values")
                safe_dataframe(state.get("daily", pd.DataFrame()).tail(250), width='stretch', hide_index=True)
                
v65_overrides.apply_all()

# v65 diagnostic banner - visible at top of main page (remove after verification)
try:
    _v65_status = v65_overrides.get_status()
    _wmt_check = _v59_load_taxonomy()
    _wmt_row = _wmt_check[_wmt_check["Ticker"].astype(str).str.upper() == "WMT"]
    _wmt_cat = str(_wmt_row.iloc[0]["Primary Category"]) if not _wmt_row.empty else "MISSING"
    _v65_msg = f"Patches: {_v65_status['applied_patches']} | WMT: {_wmt_cat}"
    if "Consumer Staples" in _wmt_cat:
        st.success(f"v65 ACTIVE - {_v65_msg}")
    else:
        st.error(f"v65 PARTIAL - {_v65_msg}")
except Exception as _v65_e:
    st.error(f"v65 DIAGNOSTIC ERROR: {_v65_e}")

st.title("🟢 Smart Stock Dashboard Pro V64.8.10 — Live Simulation Workflow OS")
st.caption("V64.8.10: historical daily replay with transaction discipline, research monthly action cap, manual approval, QQQM sleeve, Technical Health overlay, Nasdaq grace, and broker-cost diagnostics")

_top_historical_mode = bool(st.session_state.get("v6488_historical_mode_input", False))
_top_as_of_date = pd.to_datetime(st.session_state.get("v6488_workflow_date_input")).date() if _top_historical_mode and st.session_state.get("v6488_workflow_date_input") is not None else None
_top_price_period = st.session_state.get("v6488_workflow_price_period", "5y" if _top_historical_mode else "3y")
if _top_historical_mode and _top_as_of_date is not None:
    st.info(f"Historical workflow context is active. Top metrics and Live Trading Center use market data as of {_top_as_of_date.strftime('%Y-%m-%d')}.")

vix_hist = get_vix_data(_top_price_period)
if _top_as_of_date is not None and vix_hist is not None and not vix_hist.empty:
    vix_hist = vix_hist[vix_hist.index <= pd.to_datetime(_top_as_of_date)]
current_vix = None
if vix_hist is not None and not vix_hist.empty:
    current_vix = float(vix_hist["Close"].dropna().iloc[-1])

try:
    market_prices_for_regime = download_prices(["SPY", "QQQ", "^VIX"], period=_top_price_period)
    current_regime = compute_market_regime_from_prices(market_prices_for_regime, as_of_date=_top_as_of_date)
except Exception:
    current_regime = {
        "Risk Score": 50,
        "Regime": "Medium",
        "VIX": current_vix,
        "VIX 5D Change %": None,
        "VIX 20D Change %": None,
        "SPY Trend": "N/A",
        "QQQ Trend": "N/A",
        "SPY Drawdown %": None,
        "QQQ Drawdown %": None,
        "Satellite Multiplier": 1.0,
        "Growth Multiplier": 1.0,
        "Defensive Bias": 1,
    }

v1, v2, v3, v4 = st.columns(4)
v1.metric("VIX", f"{current_regime.get('VIX'):.2f}" if current_regime.get("VIX") is not None else "N/A")
v2.metric("Market Regime", current_regime.get("Regime"))
v3.metric("Risk Score", current_regime.get("Risk Score"))
v4.metric("VIX 5D", f"{current_regime.get('VIX 5D Change %')}%" if current_regime.get("VIX 5D Change %") is not None else "N/A")

with st.expander("פירוט Market Regime"):
    st.json(current_regime)



# =========================
# v42 Live Environment Lab + Cost & Risk-On Accelerator
# =========================

V40_MARKET_WINDOWS = [
    {"Label": "2017 Bull Market", "Type": "Bull", "Period": "2016-01-01:2017-12-31", "Focus Start": "2017-01-01", "Focus End": "2017-12-31"},
    {"Label": "2019 Bull Market", "Type": "Bull", "Period": "2018-01-01:2019-12-31", "Focus Start": "2019-01-01", "Focus End": "2019-12-31"},
    {"Label": "2023 Bull / AI Recovery", "Type": "Bull", "Period": "2022-01-01:2023-12-31", "Focus Start": "2023-01-01", "Focus End": "2023-12-31"},
    {"Label": "2020 Crash + Recovery", "Type": "Crash/Recovery", "Period": "2019-01-01:2020-12-31", "Focus Start": "2020-01-01", "Focus End": "2020-12-31"},
    {"Label": "2022 Bear Market", "Type": "Bear", "Period": "2021-01-01:2022-12-31", "Focus Start": "2022-01-01", "Focus End": "2022-12-31"},
    {"Label": "2015 Sideways / Volatile", "Type": "Sideways", "Period": "2014-01-01:2015-12-31", "Focus Start": "2015-01-01", "Focus End": "2015-12-31"},
    {"Label": "2018 Sideways / Q4 Selloff", "Type": "Sideways", "Period": "2017-01-01:2018-12-31", "Focus Start": "2018-01-01", "Focus End": "2018-12-31"},
    {"Label": "Recent Live Environment 2025-2026", "Type": "Mixed/Live", "Period": "2024-05-01:2026-05-01", "Focus Start": "2025-05-01", "Focus End": "2026-05-01"},
    {"Label": "AI Momentum Phase 2023-2025", "Type": "AI/Momentum", "Period": "2022-01-01:2025-12-31", "Focus Start": "2023-01-01", "Focus End": "2025-12-31"},
    {"Label": "Full Modern Cycle 2019-2026", "Type": "Full Modern Cycle", "Period": "2018-01-01:2026-05-01", "Focus Start": "2019-01-01", "Focus End": "2026-05-01"},
]


def _v40_slice_focus(result_df, focus_start, focus_end):
    if result_df is None or result_df.empty:
        return pd.DataFrame()
    out = result_df.copy()
    try:
        out.index = pd.to_datetime(out.index)
        return out[(out.index >= pd.to_datetime(focus_start)) & (out.index <= pd.to_datetime(focus_end))].copy()
    except Exception:
        return out


def _v40_metric_row(label, market_type, asset, series):
    s = pd.Series(series).dropna()
    if s.empty or len(s) < 2:
        return {"Window": label, "Market Type": market_type, "Asset": asset, "Status": "No data"}
    returns = s.pct_change().dropna()
    total_return = (s.iloc[-1] / s.iloc[0] - 1) * 100 if s.iloc[0] else 0
    ann_factor = 252 / max(len(returns), 1)
    ann_return = ((s.iloc[-1] / s.iloc[0]) ** ann_factor - 1) * 100 if s.iloc[0] and len(returns) > 0 else 0
    vol = returns.std() * np.sqrt(252) * 100 if not returns.empty else 0
    peak = s.cummax()
    max_dd = ((s / peak - 1).min()) * 100 if not peak.empty else 0
    sharpe = (returns.mean() / returns.std() * np.sqrt(252)) if returns.std() and returns.std() > 0 else 0
    return {
        "Window": label,
        "Market Type": market_type,
        "Asset": asset,
        "Start Value": round(float(s.iloc[0]), 2),
        "End Value": round(float(s.iloc[-1]), 2),
        "Total Return %": round(float(total_return), 2),
        "Annualized Return %": round(float(ann_return), 2),
        "Volatility %": round(float(vol), 2),
        "Max Drawdown %": round(float(max_dd), 2),
        "Sharpe Approx": round(float(sharpe), 2),
        "Trading Days": int(len(s)),
        "Status": "OK",
    }


def _v40_build_comparison_rows(label, market_type, focus_df):
    rows = []
    if focus_df is None or focus_df.empty:
        return rows
    for asset in [c for c in focus_df.columns if c != "VIX"]:
        rows.append(_v40_metric_row(label, market_type, asset, focus_df[asset]))
    return rows



# =========================
# V58.3 Clean A/B Normalization helpers
# =========================

def _v583_normalize_focus_df(focus_df, initial_amount=50000):
    """Normalize every price/equity series in a focus window to the same initial value.

    Why this matters: the strategy needs warmup before the visible test window. Without
    normalization, the A/B table can show different Start Value numbers, even when the
    compared strategies are tested over the same visible period. This helper makes the
    comparison apples-to-apples while preserving each series' return path inside the
    focus window. VIX is intentionally left unscaled.
    """
    if focus_df is None or focus_df.empty:
        return pd.DataFrame()
    out = focus_df.copy()
    for c in out.columns:
        if str(c).upper() == "VIX":
            continue
        vals = pd.to_numeric(out[c], errors="coerce")
        first_valid = vals.dropna().iloc[0] if not vals.dropna().empty else None
        if first_valid is not None and first_valid != 0:
            out[c] = vals / float(first_valid) * float(initial_amount)
    return out


def _v583_build_normalized_comparison_rows(label, market_type, focus_df, initial_amount=50000):
    norm = _v583_normalize_focus_df(focus_df, initial_amount=initial_amount)
    return _v40_build_comparison_rows(label, market_type, norm)


def _v583_stock_category_reference(universe_df=None):
    """V59 taxonomy-aware reference table.

    Shows the persistent classification for all tickers, plus today's status if a universe table is provided.
    """
    tx = _v59_load_taxonomy().copy()
    if universe_df is not None and isinstance(universe_df, pd.DataFrame) and not universe_df.empty and "Ticker" in universe_df.columns:
        u = universe_df.copy()
        u["Ticker"] = u["Ticker"].astype(str).str.upper().str.strip()
        cols = [c for c in ["Ticker", "Universe Status", "Daily Rank", "Conviction Score", "Score", "v24 Final Score", "Why Not Selected / Selection Audit"] if c in u.columns]
        tx = tx.merge(u[cols], on="Ticker", how="left")
    def _comment(r):
        status = str(r.get("Universe Status", ""))
        if status == "Selected":
            return "נבחרה היום — עומדת בתמהיל ובדירוג"
        if "Watch" in status:
            return "במעקב — קרובה לכניסה או איכותית אך לא בטופ הנבחר"
        if bool(r.get("Mega Eligible", False)):
            return "Mega Core eligible — מועמדת ל-Mega Guard אם הדירוג מספיק גבוה"
        if bool(r.get("High Beta", False)):
            return "High Beta — דורשת מומנטום/RS חזקים יותר לפני כניסה"
        return str(r.get("Notes", "")) or "סיווג בסיסי תקין"
    tx["Taxonomy Comment"] = tx.apply(_comment, axis=1)
    sort_cols = [c for c in ["Primary Category", "Universe Status", "Conviction Score", "Ticker"] if c in tx.columns]
    if sort_cols:
        asc = [True] * len(sort_cols)
        if "Conviction Score" in sort_cols:
            asc[sort_cols.index("Conviction Score")] = False
        tx = tx.sort_values(sort_cols, ascending=asc)
    return tx.reset_index(drop=True)

def _v40_conclusion(summary_df):
    if summary_df is None or summary_df.empty:
        return pd.DataFrame()
    rows = []
    for window, g in summary_df.groupby("Window"):
        p = g[g["Asset"].astype(str).str.contains("v40|v34|Precision|Adaptive|Portfolio", case=False, regex=True, na=False)]
        if p.empty:
            p = g[~g["Asset"].isin(["SPY", "QQQ"])]
        spy = g[g["Asset"] == "SPY"]
        qqq = g[g["Asset"] == "QQQ"]
        if not p.empty:
            pr = p.iloc[0]
            spy_ret = float(spy["Total Return %"].iloc[0]) if not spy.empty and "Total Return %" in spy.columns else np.nan
            qqq_ret = float(qqq["Total Return %"].iloc[0]) if not qqq.empty and "Total Return %" in qqq.columns else np.nan
            best_bench = np.nanmax([spy_ret, qqq_ret]) if not (np.isnan(spy_ret) and np.isnan(qqq_ret)) else np.nan
            rows.append({
                "Window": window,
                "Model Return %": pr.get("Total Return %"),
                "Model Max DD %": pr.get("Max Drawdown %"),
                "SPY Return %": round(spy_ret,2) if not np.isnan(spy_ret) else None,
                "QQQ Return %": round(qqq_ret,2) if not np.isnan(qqq_ret) else None,
                "Vs Best Benchmark %": round(float(pr.get("Total Return %",0)) - float(best_bench), 2) if not np.isnan(best_bench) else None,
                "Initial Read": "Strong" if (float(pr.get("Total Return %",0)) >= (best_bench if not np.isnan(best_bench) else -999) and float(pr.get("Max Drawdown %",0)) > -25) else ("Watch" if float(pr.get("Max Drawdown %",0)) > -35 else "Risk Review"),
            })
    return pd.DataFrame(rows)




# =========================
# v41 Transaction Costs + Research Interpretation
# =========================

def _v41_trade_actions_from_rebalances(reb_df):
    """Return annual trade action counts from rebalance logs.
    The walk-forward log contains Added Count / Removed Count. For a real broker,
    each add and each remove is one order. Reweights are not counted unless a future
    version logs exact quantity changes.
    """
    if reb_df is None or reb_df.empty or "Date" not in reb_df.columns:
        return pd.DataFrame()
    df = reb_df.copy()
    df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
    df = df[df["Date"].notna()].copy()
    if df.empty:
        return pd.DataFrame()
    df["Year"] = df["Date"].dt.year
    for c in ["Added Count", "Removed Count", "Turnover Count"]:
        if c not in df.columns:
            df[c] = 0
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    out = df.groupby(["Period", "Mode", "Year"], dropna=False).agg(
        Buy_Actions=("Added Count", "sum"),
        Sell_Actions=("Removed Count", "sum"),
        Total_Actions=("Turnover Count", "sum"),
        Rebalances=("Date", "count"),
    ).reset_index()
    return out


def _v41_transaction_cost_summary(reb_df, initial_amount=50000, commission_per_share=V36_COMMISSION_PER_SHARE,
                                  min_commission=V36_MIN_COMMISSION, avg_trade_price=100.0,
                                  avg_position_pct=None, slippage_bps_list=(0, 10, 25)):
    """Build annual transaction-cost table.
    Commission formula follows broker-style US stock commission:
        max(min_commission, shares * commission_per_share)
    Because the rebalance log does not yet store exact order shares for every historical
    test, this table estimates shares from average position size and average trade price.
    The minimum commission will usually dominate for the current portfolio size, which is why this
    estimate is useful but intentionally labeled as estimated.
    """
    actions = _v41_trade_actions_from_rebalances(reb_df)
    if actions.empty:
        return pd.DataFrame()
    if avg_position_pct is None:
        avg_position_pct = 1 / 8
    est_trade_value = float(initial_amount) * float(avg_position_pct)
    est_shares = max(est_trade_value / max(float(avg_trade_price), 0.01), 0)
    est_commission = max(float(min_commission), est_shares * float(commission_per_share))

    rows = []
    for _, r in actions.iterrows():
        buy_actions = int(r.get("Buy_Actions", 0))
        sell_actions = int(r.get("Sell_Actions", 0))
        total_actions = int(r.get("Total_Actions", buy_actions + sell_actions))
        if total_actions == 0:
            total_actions = buy_actions + sell_actions
        buy_fees = buy_actions * est_commission
        sell_fees = sell_actions * est_commission
        total_fees = buy_fees + sell_fees
        base = {
            "Period": r.get("Period"),
            "Mode": r.get("Mode"),
            "Year": int(r.get("Year")),
            "Buy Actions": buy_actions,
            "Sell Actions": sell_actions,
            "Total Actions": total_actions,
            "Rebalances": int(r.get("Rebalances", 0)),
            "Estimated Avg Trade Value $": round(est_trade_value, 2),
            "Estimated Shares / Trade": round(est_shares, 2),
            "Commission / Trade $": round(est_commission, 2),
            "Buy Fees $": round(buy_fees, 2),
            "Sell Fees $": round(sell_fees, 2),
            "Total Fees $": round(total_fees, 2),
            "Fees % of Initial Portfolio": round(total_fees / max(float(initial_amount), 1) * 100, 3),
        }
        for bps in slippage_bps_list:
            slip = total_actions * est_trade_value * (float(bps) / 10000.0)
            base[f"Total Cost + {bps}bps Slippage $"] = round(total_fees + slip, 2)
            base[f"Cost + {bps}bps %"] = round((total_fees + slip) / max(float(initial_amount), 1) * 100, 3)
        rows.append(base)
    return pd.DataFrame(rows)


def _v41_model_confidence_table(conclusion_df, cost_df=None):
    """Compact confidence table by window: reward outperformance + controlled DD, penalize costs/turnover."""
    if conclusion_df is None or conclusion_df.empty:
        return pd.DataFrame()
    rows=[]
    for _, r in conclusion_df.iterrows():
        vs_best = safe_number(r.get("Vs Best Benchmark %"), 0)
        dd = safe_number(r.get("Model Max DD %"), -20)
        ret = safe_number(r.get("Model Return %"), 0)
        score = 65
        score += min(max(vs_best, -25), 35) * 0.7
        score += min(max(ret, -20), 40) * 0.25
        score += min(max(dd + 20, -20), 20) * 0.5
        label = str(r.get("Window"))
        if cost_df is not None and not cost_df.empty and "Period" in cost_df.columns:
            c = cost_df[cost_df["Period"].astype(str).str.contains(label[:4], na=False)]
            if not c.empty:
                score -= min(safe_number(c["Cost + 25bps %"].sum(), 0), 5) * 1.5
        score = int(max(0, min(100, round(score))))
        rows.append({
            "Window": r.get("Window"),
            "Model Confidence Score": score,
            "Confidence Read": "High" if score >= 80 else ("Medium" if score >= 65 else "Needs Review"),
            "Main Reason": "Strong risk-adjusted outperformance" if score >= 80 else ("Good, but monitor benchmark gap / costs" if score >= 65 else "Requires deeper review"),
        })
    return pd.DataFrame(rows)


def _safe_excel_sheet_name(name, fallback="Sheet"):
    """Excel sheet names cannot contain: : \ / ? * [ ] and must be <=31 chars."""
    import re
    text = str(name or fallback)
    text = re.sub(r'[:\\/\?\*\[\]]+', '-', text).strip()
    text = text.strip("'")
    return (text[:31] or fallback)



# =========================
# v46 VIX Precision Lab
# =========================

def _ret_pct(series, n):
    try:
        if series is None or len(series) <= n or series.iloc[-(n+1)] == 0:
            return np.nan
        return float((series.iloc[-1] / series.iloc[-(n+1)] - 1) * 100)
    except Exception:
        return np.nan


def _v46_fear_score_row(vix, vix_3d, vix_9d, vix_21d, vix_vs_ma20, vix_vs_ma50, spy_5d, qqq_5d, breadth_above50):
    """Data-driven-style VIX precision score, 0-100.
    The first version is transparent and explainable. It converts level, speed,
    acceleration and market context into a gradual fear score.
    """
    score = 10.0
    vix = safe_number(vix, 18)
    v3 = safe_number(vix_3d, 0)
    v9 = safe_number(vix_9d, 0)
    v21 = safe_number(vix_21d, 0)
    rel20 = safe_number(vix_vs_ma20, 0)
    rel50 = safe_number(vix_vs_ma50, 0)
    s5 = safe_number(spy_5d, 0)
    q5 = safe_number(qqq_5d, 0)
    breadth = safe_number(breadth_above50, 55)

    # Level: high VIX matters, but not alone.
    if vix >= 45: score += 34
    elif vix >= 35: score += 27
    elif vix >= 28: score += 20
    elif vix >= 23: score += 13
    elif vix >= 18: score += 7
    else: score += 1

    # Speed: 3D is shock, 9D is developing stress, 21D is regime shift.
    if v3 >= 35: score += 17
    elif v3 >= 20: score += 11
    elif v3 >= 10: score += 6
    elif v3 <= -18: score -= 10
    elif v3 <= -8: score -= 5

    if v9 >= 45: score += 18
    elif v9 >= 28: score += 12
    elif v9 >= 15: score += 7
    elif v9 <= -22: score -= 11
    elif v9 <= -10: score -= 5

    if v21 >= 55: score += 13
    elif v21 >= 30: score += 8
    elif v21 >= 15: score += 4
    elif v21 <= -28: score -= 10
    elif v21 <= -14: score -= 5

    # Context relative to VIX average.
    if rel20 >= 35: score += 10
    elif rel20 >= 18: score += 6
    elif rel20 <= -18: score -= 5

    if rel50 >= 35: score += 8
    elif rel50 >= 18: score += 4
    elif rel50 <= -18: score -= 4

    # Market confirmation: fear with price damage is more dangerous.
    if s5 <= -5: score += 10
    elif s5 <= -2.5: score += 5
    if q5 <= -7: score += 10
    elif q5 <= -3.5: score += 5

    # Breadth: weak internal participation turns fear into real risk.
    if breadth < 35: score += 9
    elif breadth < 45: score += 5
    elif breadth > 65 and vix < 25: score -= 4

    return int(max(0, min(100, round(score))))


def _v46_fear_category(score, vix_3d=None, vix_9d=None, vix_21d=None):
    s = safe_number(score, 0)
    v3 = safe_number(vix_3d, 0)
    v9 = safe_number(vix_9d, 0)
    v21 = safe_number(vix_21d, 0)
    if s < 18:
        return "Calm"
    if s < 35:
        return "Normal"
    if s < 50:
        return "Early Warning"
    if s < 65:
        return "Stress"
    if s < 78:
        return "Shock"
    if s < 90:
        return "Panic"
    return "Extreme Panic"


def _v46_exposure_map(category, score):
    """Recommended exposure mapping for later decision engines."""
    mapping = {
        "Calm": (1.05, 1.20, "Risk-on allowed; avoid overtrading"),
        "Normal": (1.00, 1.00, "Normal exposure"),
        "Early Warning": (0.95, 0.85, "Tighten new buys, do not panic sell"),
        "Stress": (0.85, 0.60, "Reduce AI/Satellite gradually"),
        "Shock": (0.70, 0.30, "Defensive mode; wait for cooling before adding risk"),
        "Panic": (0.55, 0.00, "Capital preservation; no AI sleeve"),
        "Extreme Panic": (0.40, 0.00, "Crash protocol; protect first"),
    }
    return mapping.get(category, (1.00, 1.00, "Normal exposure"))


def build_v46_vix_precision_dataset(period="2019-01-01:2026-05-01", include_breadth=True):
    """Build a daily VIX Intelligence Dataset.
    Includes VIX short/medium speed, moving-average context, SPY/QQQ damage,
    breadth approximation and forward returns. Designed for research before
    hard-wiring the VIX logic into the trading engine.
    """
    symbols = ["SPY", "QQQ", "^VIX"]
    if include_breadth:
        # Limit breadth universe for speed but keep enough cross-section.
        symbols += [t for t in UNIVERSE if t not in symbols]
    prices = download_prices(symbols, period=period)
    if prices is None or prices.empty or "^VIX" not in prices.columns or "SPY" not in prices.columns or "QQQ" not in prices.columns:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    data = prices.copy().sort_index()
    vix = data["^VIX"].dropna()
    rows = []
    for dt in data.index:
        d = data[data.index <= dt]
        if len(d) < 55 or pd.isna(d["^VIX"].iloc[-1]):
            continue
        vx = d["^VIX"].dropna()
        if len(vx) < 55:
            continue
        spy = d["SPY"].dropna(); qqq = d["QQQ"].dropna()
        if len(spy) < 55 or len(qqq) < 55:
            continue

        vix_level = float(vx.iloc[-1])
        v3 = _ret_pct(vx, 3)
        v9 = _ret_pct(vx, 9)
        v21 = _ret_pct(vx, 21)
        ma20 = vx.rolling(20).mean().iloc[-1]
        ma50 = vx.rolling(50).mean().iloc[-1]
        rel20 = (vix_level / ma20 - 1) * 100 if ma20 else np.nan
        rel50 = (vix_level / ma50 - 1) * 100 if ma50 else np.nan
        accel = safe_number(v3, 0) - (safe_number(v9, 0) / 3.0)
        spy_5 = _ret_pct(spy, 5); qqq_5 = _ret_pct(qqq, 5)
        spy_10 = _ret_pct(spy, 10); qqq_10 = _ret_pct(qqq, 10)

        breadth_above50 = np.nan
        breadth_neg5 = np.nan
        if include_breadth:
            vals_above = []
            vals_neg5 = []
            for c in [x for x in UNIVERSE if x in d.columns]:
                ss = d[c].dropna()
                if len(ss) >= 55:
                    ma = ss.rolling(50).mean().iloc[-1]
                    if pd.notna(ma) and ma != 0:
                        vals_above.append(bool(ss.iloc[-1] >= ma))
                    if len(ss) >= 6 and ss.iloc[-6] != 0:
                        vals_neg5.append(bool((ss.iloc[-1] / ss.iloc[-6] - 1) * 100 < -2.0))
            if vals_above:
                breadth_above50 = float(np.mean(vals_above) * 100)
            if vals_neg5:
                breadth_neg5 = float(np.mean(vals_neg5) * 100)

        fear_score = _v46_fear_score_row(vix_level, v3, v9, v21, rel20, rel50, spy_5, qqq_5, breadth_above50)
        category = _v46_fear_category(fear_score, v3, v9, v21)
        target_exposure, ai_mult, action_note = _v46_exposure_map(category, fear_score)

        # Future returns from the current date.
        future = data[data.index >= dt]
        def future_ret(symbol, n):
            try:
                s = future[symbol].dropna()
                if len(s) <= n or s.iloc[0] == 0:
                    return np.nan
                return float((s.iloc[n] / s.iloc[0] - 1) * 100)
            except Exception:
                return np.nan

        rows.append({
            "Date": dt,
            "VIX": round(vix_level, 2),
            "VIX 3D %": round(v3, 2) if pd.notna(v3) else np.nan,
            "VIX 9D %": round(v9, 2) if pd.notna(v9) else np.nan,
            "VIX 21D %": round(v21, 2) if pd.notna(v21) else np.nan,
            "VIX vs MA20 %": round(rel20, 2) if pd.notna(rel20) else np.nan,
            "VIX vs MA50 %": round(rel50, 2) if pd.notna(rel50) else np.nan,
            "VIX Acceleration": round(accel, 2),
            "SPY 5D %": round(spy_5, 2) if pd.notna(spy_5) else np.nan,
            "QQQ 5D %": round(qqq_5, 2) if pd.notna(qqq_5) else np.nan,
            "SPY 10D %": round(spy_10, 2) if pd.notna(spy_10) else np.nan,
            "QQQ 10D %": round(qqq_10, 2) if pd.notna(qqq_10) else np.nan,
            "Breadth Above MA50 %": round(breadth_above50, 2) if pd.notna(breadth_above50) else np.nan,
            "Breadth Negative 5D %": round(breadth_neg5, 2) if pd.notna(breadth_neg5) else np.nan,
            "Fear Score": fear_score,
            "Fear Regime": category,
            "Suggested Exposure": target_exposure,
            "AI Sleeve Multiplier": ai_mult,
            "Action Note": action_note,
            "SPY Future 5D %": round(future_ret("SPY", 5), 2),
            "SPY Future 20D %": round(future_ret("SPY", 20), 2),
            "QQQ Future 5D %": round(future_ret("QQQ", 5), 2),
            "QQQ Future 20D %": round(future_ret("QQQ", 20), 2),
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df, data.reset_index(), pd.DataFrame()

    regime_summary = df.groupby("Fear Regime", dropna=False).agg(
        Days=("Date", "count"),
        Avg_Fear_Score=("Fear Score", "mean"),
        Avg_VIX=("VIX", "mean"),
        SPY_Future_5D=("SPY Future 5D %", "mean"),
        SPY_Future_20D=("SPY Future 20D %", "mean"),
        QQQ_Future_5D=("QQQ Future 5D %", "mean"),
        QQQ_Future_20D=("QQQ Future 20D %", "mean"),
        Avg_Exposure=("Suggested Exposure", "mean"),
        Avg_AI_Mult=("AI Sleeve Multiplier", "mean"),
    ).reset_index()
    for c in regime_summary.columns:
        if c not in ["Fear Regime", "Days"]:
            regime_summary[c] = regime_summary[c].round(2)
    return df, data.reset_index(), regime_summary


def render_v46_vix_precision_lab():
    st.header("🧠 V46 VIX Precision Lab")
    st.write("מעבדת מחקר למדד הפחד: בניית בסיס נתונים יומי, Fear Score, קטגוריות פחד, וניתוח מה קרה אחרי כל מצב VIX. בשלב זה זה מחקר — עדיין לא מחליף את מנוע המסחר.")

    preset_periods = {
        "Full Modern Cycle 2019-2026": "2019-01-01:2026-05-01",
        "Recent Live Environment 2025-2026": "2025-05-01:2026-05-01",
        "AI Momentum Phase 2023-2025": "2023-01-01:2025-12-31",
        "COVID Crash + Recovery 2020": "2019-01-01:2020-12-31",
        "Bear Market 2022": "2021-01-01:2022-12-31",
        "Sideways 2018": "2017-01-01:2018-12-31",
        "Sideways 2015": "2014-01-01:2015-12-31",
    }
    c1, c2, c3 = st.columns(3)
    with c1:
        preset = st.selectbox("Preset", list(preset_periods.keys()), index=0, key="v46_preset")
    with c2:
        custom = st.text_input("טווח מותאם YYYY-MM-DD:YYYY-MM-DD", preset_periods[preset], key="v46_period")
    with c3:
        include_breadth = st.checkbox("כלול Breadth של Universe", value=True, key="v46_breadth")

    run = st.button("הרץ V46 VIX Dataset", type="primary")
    if not run:
        st.info("הפעל את המעבדה כדי לראות האם קפיצות VIX היסטוריות היו פחד זמני, לחץ אמיתי או הזדמנות Recovery.")
        return

    with st.spinner("בונה VIX Intelligence Dataset..."):
        vix_df, price_df, regime_summary = build_v46_vix_precision_dataset(custom, include_breadth=include_breadth)

    if vix_df.empty:
        st.error("לא התקבלו מספיק נתונים לניתוח VIX בתקופה שנבחרה.")
        return

    latest = vix_df.iloc[-1]
    st.subheader("📌 מצב VIX אחרון בתקופה")
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("VIX", latest.get("VIX"))
    k2.metric("Fear Score", latest.get("Fear Score"))
    k3.metric("Fear Regime", latest.get("Fear Regime"))
    k4.metric("Suggested Exposure", latest.get("Suggested Exposure"))
    k5.metric("AI Sleeve Multiplier", latest.get("AI Sleeve Multiplier"))
    st.caption(str(latest.get("Action Note", "")))

    st.subheader("📊 What Happened After This Fear Regime?")
    safe_dataframe(regime_summary, width='stretch', hide_index=True)

    st.subheader("📈 VIX + Fear Score")
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08, row_heights=[0.55, 0.45])
    fig.add_trace(go.Scatter(x=vix_df["Date"], y=vix_df["VIX"], mode="lines", name="VIX"), row=1, col=1)
    fig.add_trace(go.Scatter(x=vix_df["Date"], y=vix_df["Fear Score"], mode="lines", name="Fear Score"), row=2, col=1)
    fig.add_hline(y=50, line_dash="dot", row=2, col=1)
    fig.add_hline(y=75, line_dash="dot", row=2, col=1)
    fig.update_layout(height=620, title="V46 Fear Score Replay")
    fig.update_yaxes(title_text="VIX", row=1, col=1)
    fig.update_yaxes(title_text="Fear Score", row=2, col=1)
    st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

    st.subheader("🧬 VIX Intelligence Dataset")
    show_cols = ["Date","VIX","VIX 3D %","VIX 9D %","VIX 21D %","VIX vs MA20 %","VIX Acceleration","SPY 5D %","QQQ 5D %","Breadth Above MA50 %","Fear Score","Fear Regime","Suggested Exposure","AI Sleeve Multiplier","SPY Future 20D %","QQQ Future 20D %","Action Note"]
    safe_dataframe(vix_df[[c for c in show_cols if c in vix_df.columns]].tail(250), width='stretch', hide_index=True)

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        vix_df.to_excel(writer, index=False, sheet_name="VIX Dataset")
        regime_summary.to_excel(writer, index=False, sheet_name="Regime Summary")
        if price_df is not None and not price_df.empty:
            price_df.to_excel(writer, index=False, sheet_name="Price Data")
        pd.DataFrame([{
            "Version": "V46",
            "Purpose": "VIX Precision Dataset before trading decisions",
            "Period": custom,
            "Includes Breadth": include_breadth,
            "Decision Use": "Research first; later map Fear Score to exposure, AI sleeve and stop policy",
        }]).to_excel(writer, index=False, sheet_name="V46 Notes")
        try:
            from openpyxl.styles import Font
            for ws in writer.book.worksheets:
                for cell in ws[1]:
                    cell.font = Font(bold=True)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 42)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    out.seek(0)
    st.download_button("⬇️ הורד V46 VIX Precision Excel", out, "v46_vix_precision_dataset.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def render_v41_testing_lab():
    st.header("🧪 V45 Hybrid Core Lab")
    st.write("בדיקות ממוקדות לפי סוגי שוק: Bull, Bear, Crash, Recovery ו-Sideways. כל חלון כולל שנת lookback לפני תקופת המבחן כדי שהמודל לא יתחיל 'עיוור'.")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        amount = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v40_amount")
    with col2:
        min_stocks = st.slider("מינימום מניות", 5, 12, 8, key="v40_min")
    with col3:
        max_stocks = st.slider("מקסימום מניות", min_stocks, 12, 8, key="v40_max")
    with col4:
        sat_weight = st.slider("Satellite בסיסי %", 0, 20, 10, key="v40_sat")

    st.markdown("---")
    st.subheader("⚙️ V45 Research Settings")
    cfee1, cfee2, cfee3, cfee4 = st.columns(4)
    with cfee1:
        min_commission = st.number_input("מינימום עמלה לפעולה $", min_value=0.0, max_value=20.0, value=V36_MIN_COMMISSION, step=0.5, key="v41_min_commission")
    with cfee2:
        commission_per_share = st.number_input("עמלה למניה $", min_value=0.0, max_value=0.05, value=V36_COMMISSION_PER_SHARE, step=0.001, format="%.3f", key="v41_commission_share")
    with cfee3:
        avg_trade_price = st.number_input("מחיר ממוצע משוער למניה $", min_value=1.0, max_value=1000.0, value=100.0, step=5.0, key="v41_avg_price")
    with cfee4:
        risk_on_accelerator = st.checkbox("Risk-On Accelerator עדין", value=True, key="v45_risk_on")

    cs1, cs2, cs3 = st.columns(3)
    with cs1:
        ai_sleeve_enabled = st.checkbox("V45 AI/QQQ Momentum Sleeve", value=True, key="v45_ai_sleeve")
    with cs2:
        ai_sleeve_weight = st.slider("AI Sleeve יעד %", 0, 30, 20, key="v45_ai_weight")
    with cs3:
        ai_sleeve_strength = st.slider("AI Sleeve עוצמה", 0.0, 2.0, 1.0, 0.1, key="v45_ai_strength")

    globals()["V45_AI_SLEEVE_ACTIVE"] = bool(ai_sleeve_enabled)
    globals()["V45_AI_SLEEVE_WEIGHT"] = float(ai_sleeve_weight)
    globals()["V45_AI_SLEEVE_STRENGTH"] = float(ai_sleeve_strength)
    st.caption("V45 = V34.1 Core כמוח בחירה + כלי המחקר של V44 + AI/QQQ Momentum Sleeve מבוקר. כולל VIX graph נפרד ואקסל מלא.")

    st.markdown("---")
    default_labels = [w["Label"] for w in V40_MARKET_WINDOWS]
    selected_labels = st.multiselect("בחר תקופות בדיקה", default_labels, default=default_labels, key="v40_windows")
    selected_windows = [w for w in V40_MARKET_WINDOWS if w["Label"] in selected_labels]

    safe_dataframe(pd.DataFrame(selected_windows), width='stretch', hide_index=True)

    # v43 diagnostic: show which symbols are skipped before downloading data.
    excluded_preview = []
    for _w in selected_windows:
        _ex = get_excluded_tickers_for_period(_w["Period"], UNIVERSE)
        if not _ex.empty:
            _ex.insert(0, "Window", _w["Label"])
            excluded_preview.append(_ex)
    excluded_preview_df = pd.concat(excluded_preview, ignore_index=True) if excluded_preview else pd.DataFrame()
    if not excluded_preview_df.empty:
        st.caption("v43 Data Availability Filter: הטיקרים הבאים לא יורדו בחלונות שבהם הם עדיין לא נסחרו.")
        safe_dataframe(excluded_preview_df, width='stretch', hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        run_full = st.button("הרץ V40 על כל התקופות שנבחרו", type="primary")
    with c2:
        st.caption("הבדיקה עשויה לקחת כמה דקות כי היא מורידה דאטה לכל חלון שוק ומריצה Walk-Forward.")

    if not run_full:
        st.info("בחר תקופות ולחץ על הרצה. מומלץ להתחיל בכל התקופות כדי לקבל תמונת יציבות מלאה.")
        return

    all_summary = []
    all_conclusions = []
    values_sheets = {}
    rebalance_sheets = {}
    stops_sheets = {}
    vix_sheets = {}

    for w in selected_windows:
        label = w["Label"]
        with st.spinner(f"מריץ בדיקה: {label}..."):
            try:
                result, rebalance_df, stops_df, vix_df, metrics, summary = walk_forward_vix_adaptive_v17(
                    initial_amount=amount,
                    period=w["Period"],
                    rebalance="M",
                    min_stocks=min_stocks,
                    max_stocks=max_stocks,
                    max_sector_weight=35,
                    satellite_weight=sat_weight,
                    selection_mode="v45 V34.1 Core + AI/QQQ Sleeve",
                    # V45 keeps the v34.1 core defaults, then adds only a controlled AI/QQQ sleeve when risk-on conditions exist.
                    smart_score=(66 if (risk_on_accelerator and ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"]) else 70),
                    smart_rs=(-10 if (risk_on_accelerator and ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"]) else -5),
                    smart_momentum=(-2 if (risk_on_accelerator and ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"]) else 0),
                    smart_max_persist_pct=(70 if (risk_on_accelerator and ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"]) else 50),
                    smart_max_rank=(45 if (risk_on_accelerator and ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"]) else 25),
                    stop_loss_threshold=(0.16 if (risk_on_accelerator and ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"]) else 0.14),
                )
                focus = _v40_slice_focus(result, w["Focus Start"], w["Focus End"])
                rows = _v40_build_comparison_rows(label, w["Type"], focus)
                if rows:
                    all_summary.extend(rows)
                if result is not None and not result.empty:
                    values_sheets[label[:31]] = result.reset_index()
                if rebalance_df is not None and not rebalance_df.empty:
                    rebalance_sheets[label[:28] + " R"] = rebalance_df
                if stops_df is not None and not stops_df.empty:
                    stops_sheets[label[:28] + " S"] = stops_df
                if vix_df is not None and not vix_df.empty:
                    vix_sheets[label[:28] + " V"] = vix_df
            except Exception as e:
                all_summary.append({"Window": label, "Market Type": w["Type"], "Asset": "Model", "Status": f"Error: {e}"})

    try:
        progress_bar.progress(1.0, text="הריצה הסתיימה")
        status_box.success("Research validation הסתיימה — מציג תוצאות")
    except Exception:
        pass
    globals()["V61_FAST_MODE"] = False

    summary_df = pd.DataFrame(all_summary)
    conclusion_df = _v40_conclusion(summary_df)
    combined_reb = pd.concat(rebalance_sheets.values(), ignore_index=True) if rebalance_sheets else pd.DataFrame()
    combined_stops = pd.concat(stops_sheets.values(), ignore_index=True) if stops_sheets else pd.DataFrame()
    combined_vix = pd.concat(vix_sheets.values(), ignore_index=True) if vix_sheets else pd.DataFrame()
    excluded_all_parts = []
    for _w in selected_windows:
        _ex = get_excluded_tickers_for_period(_w["Period"], UNIVERSE)
        if not _ex.empty:
            _ex.insert(0, "Window", _w["Label"])
            excluded_all_parts.append(_ex)
    excluded_all_df = pd.concat(excluded_all_parts, ignore_index=True) if excluded_all_parts else pd.DataFrame()
    avg_position_pct = 1 / max(int(max_stocks), 1)
    transaction_cost_df = _v41_transaction_cost_summary(
        combined_reb, initial_amount=amount, commission_per_share=commission_per_share,
        min_commission=min_commission, avg_trade_price=avg_trade_price,
        avg_position_pct=avg_position_pct, slippage_bps_list=(0, 10, 25)
    )
    confidence_df = _v41_model_confidence_table(conclusion_df, transaction_cost_df)

    st.subheader("📊 סיכום ביצועים לפי תקופת שוק")
    safe_dataframe(summary_df, width='stretch', hide_index=True)

    st.subheader("🧠 קריאה ראשונית של המודל")
    if not conclusion_df.empty:
        safe_dataframe(conclusion_df, width='stretch', hide_index=True)
    else:
        st.warning("לא נוצרה טבלת מסקנות — ייתכן שחלק מהבדיקות לא החזירו נתונים.")

    st.subheader("💸 Transaction Cost Summary — עלויות שנתיות")
    if not transaction_cost_df.empty:
        safe_dataframe(transaction_cost_df, width='stretch', hide_index=True)
    else:
        st.info("אין מספיק לוג איזונים כדי לחשב עלויות.")

    st.subheader("🧹 Excluded Tickers — IPO / Data Availability")
    if not excluded_all_df.empty:
        safe_dataframe(excluded_all_df, width='stretch', hide_index=True)
    else:
        st.success("לא נמצאו טיקרים שצריך להחריג לפי תאריך זמינות דאטה.")

    st.subheader("🧭 Model Confidence Score")
    if not confidence_df.empty:
        safe_dataframe(confidence_df, width='stretch', hide_index=True)

    st.subheader("📈 גרף השוואה אחרון")
    if values_sheets:
        last_label, last_values = list(values_sheets.items())[-1]
        date_col = "Date" if "Date" in last_values.columns else last_values.columns[0]
        fig = go.Figure()
        for col in [c for c in last_values.columns if c not in [date_col, "VIX"]]:
            fig.add_trace(go.Scatter(x=last_values[date_col], y=last_values[col], mode="lines", name=str(col)))
        fig.update_layout(height=520, title=f"Last Test Window: {last_label}")
        st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")
        if "VIX" in last_values.columns:
            vix_fig = go.Figure()
            vix_fig.add_trace(go.Scatter(x=last_values[date_col], y=last_values["VIX"], mode="lines", name="VIX"))
            vix_fig.update_layout(height=260, title=f"VIX — {last_label}", yaxis_title="VIX")
            st.plotly_chart(vix_fig, width='stretch')

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="V45 Summary")
        if not conclusion_df.empty:
            conclusion_df.to_excel(writer, index=False, sheet_name="V45 Conclusions")
        pd.DataFrame(selected_windows).to_excel(writer, index=False, sheet_name="Test Windows")
        pd.DataFrame([{
            "Version": "V45",
            "Core Engine": "V34.1 Precision",
            "Research Tools": "V44/V43 Clean Data + Cost + Confidence",
            "AI Sleeve Enabled": bool(globals().get("V45_AI_SLEEVE_ACTIVE", True)),
            "AI Sleeve Target %": float(globals().get("V45_AI_SLEEVE_WEIGHT", 20.0)),
            "AI Sleeve Strength": float(globals().get("V45_AI_SLEEVE_STRENGTH", 1.0)),
            "VIX Graph": "Included in UI; VIX series included in value sheets"
        }]).to_excel(writer, index=False, sheet_name="V45 Settings")
        used_sheet_names = {"V45 Summary", "V45 Conclusions", "Test Windows", "V45 Settings"}
        for name, df in values_sheets.items():
            base_name = _safe_excel_sheet_name(name, "Values")
            sheet_name = base_name
            counter = 2
            while sheet_name in used_sheet_names:
                suffix = f"_{counter}"
                sheet_name = _safe_excel_sheet_name(base_name[:31-len(suffix)] + suffix, "Values")
                counter += 1
            used_sheet_names.add(sheet_name)
            df.to_excel(writer, index=False, sheet_name=sheet_name)
        if not transaction_cost_df.empty: transaction_cost_df.to_excel(writer, index=False, sheet_name="Transaction Costs")
        if not excluded_all_df.empty: excluded_all_df.to_excel(writer, index=False, sheet_name="Excluded Tickers")
        if not confidence_df.empty: confidence_df.to_excel(writer, index=False, sheet_name="Confidence Score")
        if not combined_reb.empty: combined_reb.to_excel(writer, index=False, sheet_name="All Rebalances")
        if not combined_stops.empty: combined_stops.to_excel(writer, index=False, sheet_name="All Stops")
        if not combined_vix.empty: combined_vix.to_excel(writer, index=False, sheet_name="All VIX Events")
        try:
            from openpyxl.styles import Font
            for ws in writer.book.worksheets:
                for cell in ws[1]:
                    cell.font = Font(bold=True)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 36)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    out.seek(0)
    st.download_button("⬇️ הורד V45 Hybrid Research Excel", out, "v45_hybrid_core_ai_sleeve.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# =========================
# v47 Fear Intelligence Lab
# =========================

def _v47_fear_type(row):
    """Classify the kind of fear, not just its intensity."""
    score = safe_number(row.get("Fear Score"), 0)
    vix = safe_number(row.get("VIX"), 0)
    v3 = safe_number(row.get("VIX 3D %"), 0)
    v9 = safe_number(row.get("VIX 9D %"), 0)
    v21 = safe_number(row.get("VIX 21D %"), 0)
    spy5 = safe_number(row.get("SPY 5D %"), 0)
    qqq5 = safe_number(row.get("QQQ 5D %"), 0)
    breadth = safe_number(row.get("Breadth Above MA50 %"), 50)
    future20 = safe_number(row.get("SPY Future 20D %"), None)

    if score >= 80 and breadth < 40 and (spy5 < -3 or qqq5 < -4):
        return "Crash Risk"
    if score >= 65 and (v3 > 20 or v9 > 25) and breadth < 48:
        return "Correction Risk"
    if score >= 55 and qqq5 < spy5 - 2 and breadth >= 45:
        return "Growth Rotation"
    if score >= 50 and breadth >= 50 and spy5 > -2:
        return "Temporary Fear"
    if vix >= 25 and v3 < -10 and v9 < 0:
        return "Cooling"
    if v21 < -15 and breadth >= 50:
        return "Recovery"
    if score < 25:
        return "Calm"
    return "Neutral / Monitor"


def _v47_event_flag(row):
    ft = row.get("Fear Type", "")
    score = safe_number(row.get("Fear Score"), 0)
    f20 = safe_number(row.get("SPY Future 20D %"), None)
    if ft in ["Crash Risk", "Correction Risk"]:
        return "Risk Event"
    if ft in ["Temporary Fear", "Cooling", "Recovery"] and f20 is not None and f20 > 0:
        return "Buy-the-Dip / False Panic"
    if score >= 75 and f20 is not None and f20 > 3:
        return "False Panic"
    return ""


def _v47_build_fear_dataset_for_values(values_df, period_label, include_breadth=True):
    """Build VIX precision dataset and align it to the portfolio value dates."""
    if values_df is None or values_df.empty:
        return pd.DataFrame()
    date_col = "Date" if "Date" in values_df.columns else values_df.columns[0]
    start = pd.to_datetime(values_df[date_col]).min()
    end = pd.to_datetime(values_df[date_col]).max()
    if pd.isna(start) or pd.isna(end):
        return pd.DataFrame()
    # Add a small lookback buffer for VIX moving averages.
    p = f"{(start - pd.Timedelta(days=90)).strftime('%Y-%m-%d')}:{end.strftime('%Y-%m-%d')}"
    vix_df, _, _ = build_v46_vix_precision_dataset(p, include_breadth=include_breadth)
    if vix_df is None or vix_df.empty:
        return pd.DataFrame()
    vix_df = vix_df.copy()
    vix_df["Date"] = pd.to_datetime(vix_df["Date"])
    vix_df = vix_df[(vix_df["Date"] >= start) & (vix_df["Date"] <= end)]
    if vix_df.empty:
        return vix_df
    vix_df["Fear Type"] = vix_df.apply(_v47_fear_type, axis=1)
    vix_df["Fear Event"] = vix_df.apply(_v47_event_flag, axis=1)
    vix_df["Window"] = period_label
    return vix_df


def _v47_future_return_heatmap(fear_df):
    if fear_df is None or fear_df.empty:
        return pd.DataFrame()
    df = fear_df.copy()
    bins = [-1, 20, 40, 60, 80, 101]
    labels = ["0-20", "20-40", "40-60", "60-80", "80-100"]
    df["Fear Bucket"] = pd.cut(pd.to_numeric(df["Fear Score"], errors="coerce"), bins=bins, labels=labels)
    agg_cols = [c for c in ["SPY Future 5D %", "SPY Future 20D %", "QQQ Future 5D %", "QQQ Future 20D %"] if c in df.columns]
    if not agg_cols:
        return pd.DataFrame()
    out = df.groupby(["Fear Bucket", "Fear Type"], dropna=False, observed=False)[agg_cols].mean().reset_index()
    out["Days"] = df.groupby(["Fear Bucket", "Fear Type"], dropna=False, observed=False).size().values
    for c in agg_cols:
        out[c] = out[c].round(2)
    return out.sort_values(["Fear Bucket", "Fear Type"])


def render_v47_fear_intelligence_lab():
    st.header("🧠 V47.1 Fear Intelligence Lab")
    st.write("V47 מחברת בין תיק המודל, VIX ו-Fear Score בשלושה גרפים מסונכרנים. המטרה: להבין איזה פחד מחייב הגנה, ואיזה פחד הוא רק רעש או הזדמנות.")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        amount = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v47_amount")
    with col2:
        min_stocks = st.slider("מינימום מניות", 5, 12, 8, key="v47_min")
    with col3:
        max_stocks = st.slider("מקסימום מניות", min_stocks, 12, 8, key="v47_max")
    with col4:
        sat_weight = st.slider("Satellite בסיסי %", 0, 25, 10, key="v47_sat")

    st.subheader("⚙️ V47 Settings")
    s1, s2, s3, s4 = st.columns(4)
    with s1:
        ai_sleeve_enabled = st.checkbox("AI / QQQ Sleeve", value=True, key="v47_ai_sleeve")
    with s2:
        ai_sleeve_weight = st.slider("AI Sleeve יעד %", 0, 40, 20, key="v47_ai_weight")
    with s3:
        ai_sleeve_strength = st.slider("AI Sleeve עוצמה", 0.0, 2.5, 1.0, 0.1, key="v47_ai_strength")
    with s4:
        include_breadth = st.checkbox("כלול Breadth בחישוב Fear", value=True, key="v47_breadth")

    globals()["V45_AI_SLEEVE_ACTIVE"] = bool(ai_sleeve_enabled)
    globals()["V45_AI_SLEEVE_WEIGHT"] = float(ai_sleeve_weight)
    globals()["V45_AI_SLEEVE_STRENGTH"] = float(ai_sleeve_strength)

    default_labels = [w["Label"] for w in V40_MARKET_WINDOWS]
    selected_labels = st.multiselect("בחר תקופות בדיקה", default_labels, default=[default_labels[-1]] if default_labels else [], key="v47_windows")
    selected_windows = [w for w in V40_MARKET_WINDOWS if w["Label"] in selected_labels]
    if selected_windows:
        safe_dataframe(pd.DataFrame(selected_windows), width='stretch', hide_index=True)

    if not st.button("הרץ V47 Fear Intelligence Replay", type="primary"):
        st.info("בחר תקופה והריץ. להצגת הקשר: למעלה תיק/מדדים, באמצע VIX, למטה Fear Score + Exposure.")
        return

    all_summary, all_conclusions = [], []
    values_sheets, fear_sheets, rebalance_sheets = {}, {}, {}
    stops_sheets = {}

    for w in selected_windows:
        label = w["Label"]
        with st.spinner(f"מריץ V47: {label}..."):
            try:
                result, rebalance_df, stops_df, vix_events, metrics, summary = walk_forward_vix_adaptive_v17(
                    initial_amount=amount,
                    period=w["Period"],
                    rebalance="M",
                    min_stocks=min_stocks,
                    max_stocks=max_stocks,
                    max_sector_weight=35,
                    satellite_weight=sat_weight,
                    selection_mode="v47 V34 Core + Fear Intelligence + AI Sleeve",
                    smart_score=66 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 70,
                    smart_rs=-10 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else -5,
                    smart_momentum=-2 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 0,
                    smart_max_persist_pct=70 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 50,
                    smart_max_rank=45 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 25,
                    stop_loss_threshold=0.16 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 0.14,
                )
                focus = _v40_slice_focus(result, w["Focus Start"], w["Focus End"])
                rows = _v40_build_comparison_rows(label, w["Type"], focus)
                if rows:
                    all_summary.extend(rows)
                values_df = result.reset_index() if result is not None and not result.empty else pd.DataFrame()
                if not values_df.empty:
                    values_sheets[label[:31]] = values_df
                    fear_df = _v47_build_fear_dataset_for_values(values_df, label, include_breadth=include_breadth)
                    if not fear_df.empty:
                        fear_sheets[label[:25] + " Fear"] = fear_df
                if rebalance_df is not None and not rebalance_df.empty:
                    rebalance_sheets[label[:28] + " R"] = rebalance_df
                if stops_df is not None and not stops_df.empty:
                    stops_sheets[label[:28] + " S"] = stops_df
            except Exception as e:
                all_summary.append({"Window": label, "Market Type": w["Type"], "Asset": "Model", "Status": f"Error: {e}"})

    summary_df = pd.DataFrame(all_summary)
    conclusion_df = _v40_conclusion(summary_df)
    all_fear_df = pd.concat(fear_sheets.values(), ignore_index=True) if fear_sheets else pd.DataFrame()
    heatmap_df = _v47_future_return_heatmap(all_fear_df)
    combined_reb = pd.concat(rebalance_sheets.values(), ignore_index=True) if rebalance_sheets else pd.DataFrame()
    combined_stops = pd.concat(stops_sheets.values(), ignore_index=True) if stops_sheets else pd.DataFrame()

    st.subheader("📊 סיכום ביצועים")
    safe_dataframe(summary_df, width='stretch', hide_index=True)
    st.subheader("🧠 קריאה ראשונית")
    safe_dataframe(conclusion_df, width='stretch', hide_index=True)

    st.subheader("📈 3-Layer Synced Replay")
    if values_sheets:
        label, values_df = list(values_sheets.items())[-1]
        date_col = "Date" if "Date" in values_df.columns else values_df.columns[0]
        fear_df = list(fear_sheets.values())[-1] if fear_sheets else pd.DataFrame()
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                            row_heights=[0.55, 0.22, 0.23],
                            subplot_titles=(f"Portfolio / SPY / QQQ — {label}", "VIX Intelligence", "Fear Score + Suggested Exposure"),
                            specs=[[{}], [{}], [{"secondary_y": True}]])
        for col in [c for c in values_df.columns if c not in [date_col, "VIX"]]:
            fig.add_trace(go.Scatter(x=values_df[date_col], y=values_df[col], mode="lines", name=str(col)), row=1, col=1)
        if not fear_df.empty:
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX"], mode="lines", name="VIX"), row=2, col=1)
            if "VIX MA20" in fear_df.columns:
                fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA20"], mode="lines", name="VIX MA20"), row=2, col=1)
            if "VIX MA50" in fear_df.columns:
                fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA50"], mode="lines", name="VIX MA50"), row=2, col=1)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Fear Score"], mode="lines", name="Fear Score"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Suggested Exposure"], mode="lines", name="Suggested Exposure"), row=3, col=1, secondary_y=True)
            events = fear_df[fear_df["Fear Event"].astype(str).str.len() > 0].copy()
            if not events.empty:
                fig.add_trace(go.Scatter(x=events["Date"], y=events["Fear Score"], mode="markers", name="Fear Events",
                                         text=events["Fear Event"] + " | " + events["Fear Type"], marker=dict(size=8)), row=3, col=1, secondary_y=False)
            # Fear threshold lines
            fig.add_hline(y=50, line_dash="dot", row=3, col=1)
            fig.add_hline(y=75, line_dash="dot", row=3, col=1)
        elif "VIX" in values_df.columns:
            fig.add_trace(go.Scatter(x=values_df[date_col], y=values_df["VIX"], mode="lines", name="VIX"), row=2, col=1)
        fig.update_layout(height=920, title="V47 Explainable Market Intelligence Replay", legend=dict(orientation="h"))
        fig.update_yaxes(title_text="Portfolio Value", row=1, col=1)
        fig.update_yaxes(title_text="VIX", row=2, col=1)
        fig.update_yaxes(title_text="Fear Score", row=3, col=1, secondary_y=False)
        fig.update_yaxes(title_text="Exposure", row=3, col=1, secondary_y=True)
        st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

    st.subheader("🧩 Fear Events Timeline")
    if not all_fear_df.empty:
        events_df = all_fear_df[all_fear_df["Fear Event"].astype(str).str.len() > 0].copy()
        show_cols = [c for c in ["Window","Date","VIX","Fear Score","Fear Type","Fear Event","Suggested Exposure","AI Sleeve Multiplier","SPY Future 20D %","QQQ Future 20D %"] if c in events_df.columns]
        safe_dataframe(events_df[show_cols].head(200), width='stretch', hide_index=True)
    else:
        st.info("לא נוצר Fear Dataset לתקופות שנבחרו.")

    st.subheader("🔥 Future Return Heatmap לפי Fear")
    if not heatmap_df.empty:
        safe_dataframe(heatmap_df, width='stretch', hide_index=True)

    st.subheader("📋 VIX Intelligence Dataset")
    if not all_fear_df.empty:
        cols = [c for c in ["Window","Date","VIX","VIX 3D %","VIX 9D %","VIX 21D %","VIX vs MA20 %","VIX Acceleration","SPY 5D %","QQQ 5D %","Breadth Above MA50 %","Fear Score","Fear Regime","Fear Type","Fear Event","Suggested Exposure","AI Sleeve Multiplier","SPY Future 20D %","QQQ Future 20D %","Action Note"] if c in all_fear_df.columns]
        safe_dataframe(all_fear_df[cols].tail(300), width='stretch', hide_index=True)

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="V47 Summary")
        conclusion_df.to_excel(writer, index=False, sheet_name="V47 Conclusions")
        pd.DataFrame(selected_windows).to_excel(writer, index=False, sheet_name="Test Windows")
        if not all_fear_df.empty: all_fear_df.to_excel(writer, index=False, sheet_name="Fear Dataset")
        if not heatmap_df.empty: heatmap_df.to_excel(writer, index=False, sheet_name="Future Return Heatmap")
        if not combined_reb.empty: combined_reb.to_excel(writer, index=False, sheet_name="All Rebalances")
        if not combined_stops.empty: combined_stops.to_excel(writer, index=False, sheet_name="All Stops")
        pd.DataFrame([{
            "Version": "V47",
            "Core Engine": "V34.1 Precision preserved; V61.2 enforced picker active",
            "New Layer": "Fear Classification + 3-Layer Synced Charts",
            "Purpose": "Explain whether VIX spikes are temporary fear, rotation, correction risk or crash risk",
            "AI Sleeve Enabled": bool(ai_sleeve_enabled),
            "AI Sleeve Weight": float(ai_sleeve_weight),
            "AI Sleeve Strength": float(ai_sleeve_strength),
            "V58.3 Mega Cap Guard Active": bool(research_mega_guard),
            "V58.1 Mega Cap Threshold": float(research_mega_threshold),
            "V58.1 Mega Cap Max Rank": int(research_mega_rank),
        }]).to_excel(writer, index=False, sheet_name="V47 Settings")
        try:
            from openpyxl.styles import Font
            for ws in writer.book.worksheets:
                for cell in ws[1]:
                    cell.font = Font(bold=True)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 40)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    out.seek(0)
    st.download_button("⬇️ הורד V47 Fear Intelligence Excel", out, "v47_fear_intelligence_lab.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")



# =========================
# v48 Regime Memory Intelligence Layer
# =========================

def _v48_consecutive_count(mask_series):
    vals = []
    count = 0
    for v in mask_series.fillna(False).astype(bool):
        count = count + 1 if v else 0
        vals.append(count)
    return vals


def _v48_add_regime_memory(fear_df):
    """Add memory/context to V47 Fear Dataset: persistence, recovery speed, AI leadership and smooth exposure."""
    if fear_df is None or fear_df.empty:
        return pd.DataFrame()
    df = fear_df.copy()
    df["Date"] = pd.to_datetime(df["Date"])
    for c in ["Fear Score","VIX","VIX 3D %","VIX 9D %","VIX 21D %","SPY 5D %","QQQ 5D %","Breadth Above MA50 %","Suggested Exposure"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    df["Fear Persistence Days"] = _v48_consecutive_count(df["Fear Score"].fillna(0) >= 50)
    df["Stress Persistence Days"] = _v48_consecutive_count(df["Fear Score"].fillna(0) >= 65)
    df["Cooling Days"] = _v48_consecutive_count((df["VIX 3D %"].fillna(0) < -8) | (df["VIX 9D %"].fillna(0) < -12))

    # Recovery speed: positive when fear cools and SPY/QQQ recover quickly.
    df["Recovery Strength"] = (
        (-df["VIX 9D %"].fillna(0)).clip(lower=0, upper=35) * 0.45
        + df["SPY 5D %"].fillna(0).clip(lower=0, upper=8) * 3.0
        + df["QQQ 5D %"].fillna(0).clip(lower=0, upper=10) * 2.2
        + (df["Breadth Above MA50 %"].fillna(50) - 50).clip(lower=0, upper=30) * 0.35
    ).round(2)

    # AI leadership proxy: QQQ strength over SPY + price action. If AI tickers are available, enrich it.
    df["AI Leadership Strength"] = (
        (df["QQQ 5D %"].fillna(0) - df["SPY 5D %"].fillna(0)).clip(lower=-5, upper=8) * 4.0
        + df["QQQ 5D %"].fillna(0).clip(lower=0, upper=10) * 3.0
        + (df["Breadth Above MA50 %"].fillna(50) - 45).clip(lower=0, upper=35) * 0.25
    ).clip(lower=0, upper=100).round(2)

    # Try to improve AI leadership with explicit AI/Semis tickers, without breaking if download fails.
    try:
        start = df["Date"].min() - pd.Timedelta(days=80)
        end = df["Date"].max() + pd.Timedelta(days=1)
        ai_tickers = ["NVDA", "AVGO", "AMD", "MSFT", "META", "QQQ", "SPY"]
        ai_prices = download_prices(ai_tickers, period=f"{start.strftime('%Y-%m-%d')}:{end.strftime('%Y-%m-%d')}")
        if ai_prices is not None and not ai_prices.empty:
            ai_scores = []
            for d in df["Date"]:
                data = ai_prices[ai_prices.index <= d]
                if len(data) < 25 or "SPY" not in data.columns:
                    ai_scores.append(None); continue
                spy = data["SPY"].dropna()
                spy20 = (spy.iloc[-1] / spy.iloc[-21] - 1) * 100 if len(spy) >= 21 and spy.iloc[-21] else 0
                vals = []
                for t in ["NVDA", "AVGO", "AMD", "MSFT", "META", "QQQ"]:
                    if t in data.columns:
                        s = data[t].dropna()
                        if len(s) >= 21 and s.iloc[-21] != 0:
                            vals.append((s.iloc[-1] / s.iloc[-21] - 1) * 100 - spy20)
                ai_scores.append(max(0, min(100, 50 + (sum(vals) / max(len(vals), 1)) * 2.5)) if vals else None)
            enriched = pd.Series(ai_scores, index=df.index)
            df["AI Leadership Strength"] = df["AI Leadership Strength"].where(enriched.isna(), (df["AI Leadership Strength"] * 0.45 + enriched * 0.55)).round(2)
    except Exception:
        pass

    # Continuous exposure curve: smoother than v47's step-like exposure.
    fear = df["Fear Score"].fillna(0)
    persistence = df["Fear Persistence Days"].fillna(0)
    stress_persistence = df["Stress Persistence Days"].fillna(0)
    recovery = df["Recovery Strength"].fillna(0)
    ai = df["AI Leadership Strength"].fillna(0)
    breadth = df["Breadth Above MA50 %"].fillna(50)

    base = 1.06 - (fear / 145.0)
    base -= (persistence.clip(0, 12) * 0.010)
    base -= (stress_persistence.clip(0, 8) * 0.018)
    base += (recovery.clip(0, 55) * 0.0045)
    base += (ai.clip(0, 100) * 0.0015)
    base += ((breadth - 50).clip(-25, 30) * 0.002)
    df["Smooth Suggested Exposure"] = base.clip(lower=0.35, upper=1.08).round(3)

    df["Regime Memory Score"] = (
        100
        - fear.fillna(0) * 0.55
        - stress_persistence.clip(0, 8) * 3.5
        + recovery.clip(0, 60) * 0.55
        + ai.clip(0, 100) * 0.25
        + (breadth - 50).clip(-30, 35) * 0.30
    ).clip(0, 100).round(1)

    def classify(r):
        fs = safe_number(r.get("Fear Score"), 0)
        fp = safe_number(r.get("Fear Persistence Days"), 0)
        sp = safe_number(r.get("Stress Persistence Days"), 0)
        rec = safe_number(r.get("Recovery Strength"), 0)
        ai_s = safe_number(r.get("AI Leadership Strength"), 0)
        br = safe_number(r.get("Breadth Above MA50 %"), 50)
        vix = safe_number(r.get("VIX"), 0)
        spy5 = safe_number(r.get("SPY 5D %"), 0)
        qqq5 = safe_number(r.get("QQQ 5D %"), 0)
        if fs >= 80 and sp >= 2 and br < 42:
            return "Panic / Crash Risk"
        if fs >= 65 and fp >= 3 and (spy5 < -3 or qqq5 < -5):
            return "Persistent Stress"
        if fs >= 50 and fp <= 2 and br >= 50 and ai_s >= 45:
            return "Healthy Pullback"
        if rec >= 35 and fs < 60 and br >= 48:
            return "Recovery Rally"
        if ai_s >= 60 and vix < 24 and qqq5 >= spy5:
            return "Momentum Bull"
        if fs < 25 and br >= 50:
            return "Calm Bull"
        if fs >= 45 and br >= 45:
            return "Fear Spike / Monitor"
        return "Neutral / Choppy"

    df["Market Regime Memory"] = df.apply(classify, axis=1)
    df["V48 Action Note"] = df.apply(lambda r: _v48_action_note(r), axis=1)
    return df


def _v48_action_note(row):
    reg = row.get("Market Regime Memory", "")
    exp = safe_number(row.get("Smooth Suggested Exposure"), 1.0)
    ai = safe_number(row.get("AI Leadership Strength"), 0)
    fp = safe_number(row.get("Fear Persistence Days"), 0)
    if reg == "Panic / Crash Risk":
        return "הגנה חזקה: להקטין Growth/AI, לשמור מזומן ולחכות ל-Recovery מאומת"
    if reg == "Persistent Stress":
        return "לחץ מתמשך: להוריד חשיפה בהדרגה, לא למכור מנצחות בלי שבירת מגמה"
    if reg == "Healthy Pullback":
        return "תיקון בריא: לא למהר למכור; לבדוק Buy-the-Dip במובילות"
    if reg == "Recovery Rally":
        return "Recovery: להחזיר חשיפה בהדרגה, בעיקר אם Breadth משתפר"
    if reg == "Momentum Bull":
        return "AI/Momentum מוביל: לתת למנצחות לרוץ, Sleeve פעיל יותר"
    if exp < 0.7:
        return "חשיפה נמוכה יחסית; בדוק האם פחד מתמשך או אזעקת שווא"
    if fp <= 1 and ai > 45:
        return "פחד קצר עם AI חזק: כנראה לא להיבהל"
    return "ניהול רגיל: Hold / rebalance עדין"


def _v48_event_flag(row):
    reg = row.get("Market Regime Memory", "")
    fs = safe_number(row.get("Fear Score"), 0)
    f20 = safe_number(row.get("SPY Future 20D %"), None)
    q20 = safe_number(row.get("QQQ Future 20D %"), None)
    if reg in ["Panic / Crash Risk", "Persistent Stress"]:
        return "Risk Control Event"
    if reg in ["Healthy Pullback", "Recovery Rally"]:
        return "Potential Re-Entry Event"
    if fs >= 75 and f20 is not None and f20 > 3:
        return "False Panic / Buy Dip"
    if reg == "Momentum Bull" and q20 is not None and q20 > 3:
        return "AI Momentum Continuation"
    return ""


def _v48_build_dataset_for_values(values_df, period_label, include_breadth=True):
    base = _v47_build_fear_dataset_for_values(values_df, period_label, include_breadth=include_breadth)
    if base is None or base.empty:
        return pd.DataFrame()
    df = _v48_add_regime_memory(base)
    df["V48 Event"] = df.apply(_v48_event_flag, axis=1)
    return df


def _v48_memory_heatmap(fear_df):
    if fear_df is None or fear_df.empty:
        return pd.DataFrame()
    df = fear_df.copy()
    agg_cols = [c for c in ["SPY Future 5D %", "SPY Future 20D %", "QQQ Future 5D %", "QQQ Future 20D %", "Smooth Suggested Exposure", "AI Leadership Strength", "Regime Memory Score"] if c in df.columns]
    if not agg_cols:
        return pd.DataFrame()
    out = df.groupby("Market Regime Memory", dropna=False)[agg_cols].mean().reset_index()
    out["Days"] = df.groupby("Market Regime Memory", dropna=False).size().values
    for c in agg_cols:
        out[c] = out[c].round(2)
    return out.sort_values("Days", ascending=False)


def render_v48_regime_memory_lab():
    st.header("🧠 V48 Regime Memory Intelligence Lab")
    st.write("V48 מוסיפה זיכרון שוק מעל V47: Fear Persistence, Recovery Strength, AI Leadership, וחשיפה רציפה במקום מדרגות חדות.")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        amount = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v48_amount")
    with col2:
        min_stocks = st.slider("מינימום מניות", 5, 12, 8, key="v48_min")
    with col3:
        max_stocks = st.slider("מקסימום מניות", min_stocks, 12, 8, key="v48_max")
    with col4:
        sat_weight = st.slider("Satellite בסיסי %", 0, 25, 10, key="v48_sat")

    st.subheader("⚙️ V48 Settings")
    s1, s2, s3, s4 = st.columns(4)
    with s1:
        ai_sleeve_enabled = st.checkbox("AI / QQQ Sleeve", value=True, key="v48_ai_sleeve")
    with s2:
        ai_sleeve_weight = st.slider("AI Sleeve יעד %", 0, 45, 22, key="v48_ai_weight")
    with s3:
        ai_sleeve_strength = st.slider("AI Sleeve עוצמה", 0.0, 3.0, 1.2, 0.1, key="v48_ai_strength")
    with s4:
        include_breadth = st.checkbox("כלול Breadth בחישוב Fear", value=True, key="v48_breadth")

    globals()["V45_AI_SLEEVE_ACTIVE"] = bool(ai_sleeve_enabled)
    globals()["V45_AI_SLEEVE_WEIGHT"] = float(ai_sleeve_weight)
    globals()["V45_AI_SLEEVE_STRENGTH"] = float(ai_sleeve_strength)

    default_labels = [w["Label"] for w in V40_MARKET_WINDOWS]
    default_pick = [x for x in default_labels if "2023-2025" in x or "Recent" in x]
    if not default_pick and default_labels:
        default_pick = [default_labels[-1]]
    selected_labels = st.multiselect("בחר תקופות בדיקה", default_labels, default=default_pick, key="v48_windows")
    selected_windows = [w for w in V40_MARKET_WINDOWS if w["Label"] in selected_labels]
    if selected_windows:
        safe_dataframe(pd.DataFrame(selected_windows), width='stretch', hide_index=True)

    if not st.button("הרץ V48 Regime Memory Replay", type="primary"):
        st.info("בחר תקופה והריץ. הגרף יציג תיק/מדדים, VIX, Fear Score, חשיפה רציפה ו-Regime Memory.")
        return

    all_summary, all_conclusions = [], []
    values_sheets, fear_sheets, rebalance_sheets, stops_sheets = {}, {}, {}, {}

    for w in selected_windows:
        label = w["Label"]
        with st.spinner(f"מריץ V48: {label}..."):
            try:
                result, rebalance_df, stops_df, vix_events, metrics, summary = walk_forward_vix_adaptive_v17(
                    initial_amount=amount,
                    period=w["Period"],
                    rebalance="M",
                    min_stocks=min_stocks,
                    max_stocks=max_stocks,
                    max_sector_weight=35,
                    satellite_weight=sat_weight,
                    selection_mode="v48 V34 Core + Regime Memory + AI Sleeve",
                    smart_score=65 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 69,
                    smart_rs=-12 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else -6,
                    smart_momentum=-3 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 0,
                    smart_max_persist_pct=75 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 60,
                    smart_max_rank=50 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 30,
                    stop_loss_threshold=0.17 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 0.145,
                )
                focus = _v40_slice_focus(result, w["Focus Start"], w["Focus End"])
                rows = _v40_build_comparison_rows(label, w["Type"], focus)
                if rows:
                    all_summary.extend(rows)
                values_df = result.reset_index() if result is not None and not result.empty else pd.DataFrame()
                if not values_df.empty:
                    values_sheets[label[:31]] = values_df
                    fear_df = _v48_build_dataset_for_values(values_df, label, include_breadth=include_breadth)
                    if not fear_df.empty:
                        fear_sheets[label[:25] + " V48"] = fear_df
                if rebalance_df is not None and not rebalance_df.empty:
                    rebalance_sheets[label[:28] + " R"] = rebalance_df
                if stops_df is not None and not stops_df.empty:
                    stops_sheets[label[:28] + " S"] = stops_df
            except Exception as e:
                all_summary.append({"Window": label, "Market Type": w["Type"], "Asset": "Model", "Status": f"Error: {e}"})

    summary_df = pd.DataFrame(all_summary)
    conclusion_df = _v40_conclusion(summary_df)
    all_fear_df = pd.concat(fear_sheets.values(), ignore_index=True) if fear_sheets else pd.DataFrame()
    heatmap_df = _v48_memory_heatmap(all_fear_df)
    combined_reb = pd.concat(rebalance_sheets.values(), ignore_index=True) if rebalance_sheets else pd.DataFrame()
    combined_stops = pd.concat(stops_sheets.values(), ignore_index=True) if stops_sheets else pd.DataFrame()

    st.subheader("📊 סיכום ביצועים")
    safe_dataframe(summary_df, width='stretch', hide_index=True)
    st.subheader("🧠 קריאה ראשונית")
    safe_dataframe(conclusion_df, width='stretch', hide_index=True)

    st.subheader("📈 3-Layer Replay + Regime Memory")
    if values_sheets:
        label, values_df = list(values_sheets.items())[-1]
        date_col = "Date" if "Date" in values_df.columns else values_df.columns[0]
        fear_df = list(fear_sheets.values())[-1] if fear_sheets else pd.DataFrame()
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                            row_heights=[0.53, 0.22, 0.25],
                            subplot_titles=(f"Portfolio / SPY / QQQ — {label}", "VIX Intelligence", "Fear Score + Smooth Exposure + AI Leadership"),
                            specs=[[{}], [{}], [{"secondary_y": True}]])
        for col in [c for c in values_df.columns if c not in [date_col, "VIX"]]:
            fig.add_trace(go.Scatter(x=values_df[date_col], y=values_df[col], mode="lines", name=str(col)), row=1, col=1)
        if not fear_df.empty:
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX"], mode="lines", name="VIX"), row=2, col=1)
            if "VIX MA20" in fear_df.columns:
                fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA20"], mode="lines", name="VIX MA20"), row=2, col=1)
            if "VIX MA50" in fear_df.columns:
                fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA50"], mode="lines", name="VIX MA50"), row=2, col=1)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Fear Score"], mode="lines", name="Fear Score"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Smooth Suggested Exposure"], mode="lines", name="Smooth Exposure"), row=3, col=1, secondary_y=True)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["AI Leadership Strength"], mode="lines", name="AI Leadership"), row=3, col=1, secondary_y=False)
            events = fear_df[fear_df["V48 Event"].astype(str).str.len() > 0].copy()
            if not events.empty:
                fig.add_trace(go.Scatter(x=events["Date"], y=events["Fear Score"], mode="markers", name="V48 Events",
                                         text=events["V48 Event"] + " | " + events["Market Regime Memory"], marker=dict(size=8)), row=3, col=1, secondary_y=False)
            fig.add_hline(y=50, line_dash="dot", row=3, col=1)
            fig.add_hline(y=75, line_dash="dot", row=3, col=1)
        fig.update_layout(height=940, title="V48 Market Regime Memory Replay", legend=dict(orientation="h"))
        fig.update_yaxes(title_text="Portfolio Value", row=1, col=1)
        fig.update_yaxes(title_text="VIX", row=2, col=1)
        fig.update_yaxes(title_text="Fear / AI", row=3, col=1, secondary_y=False)
        fig.update_yaxes(title_text="Exposure", row=3, col=1, secondary_y=True)
        st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

    st.subheader("🧩 Regime Memory Events")
    if not all_fear_df.empty:
        events_df = all_fear_df[all_fear_df["V48 Event"].astype(str).str.len() > 0].copy()
        show_cols = [c for c in ["Window","Date","VIX","Fear Score","Market Regime Memory","V48 Event","Smooth Suggested Exposure","AI Leadership Strength","Fear Persistence Days","Recovery Strength","SPY Future 20D %","QQQ Future 20D %","V48 Action Note"] if c in events_df.columns]
        safe_dataframe(events_df[show_cols].head(250), width='stretch', hide_index=True)

    st.subheader("🔥 Regime Memory Heatmap")
    if not heatmap_df.empty:
        safe_dataframe(heatmap_df, width='stretch', hide_index=True)

    st.subheader("📋 V48 Intelligence Dataset")
    if not all_fear_df.empty:
        cols = [c for c in ["Window","Date","VIX","VIX 3D %","VIX 9D %","VIX 21D %","VIX vs MA20 %","SPY 5D %","QQQ 5D %","Breadth Above MA50 %","Fear Score","Fear Persistence Days","Stress Persistence Days","Recovery Strength","AI Leadership Strength","Regime Memory Score","Market Regime Memory","Smooth Suggested Exposure","V48 Event","SPY Future 20D %","QQQ Future 20D %","V48 Action Note"] if c in all_fear_df.columns]
        safe_dataframe(all_fear_df[cols].tail(350), width='stretch', hide_index=True)

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="V48 Summary")
        conclusion_df.to_excel(writer, index=False, sheet_name="V48 Conclusions")
        pd.DataFrame(selected_windows).to_excel(writer, index=False, sheet_name="Test Windows")
        if not all_fear_df.empty: all_fear_df.to_excel(writer, index=False, sheet_name="Regime Memory Dataset")
        if not heatmap_df.empty: heatmap_df.to_excel(writer, index=False, sheet_name="Regime Heatmap")
        if not combined_reb.empty: combined_reb.to_excel(writer, index=False, sheet_name="All Rebalances")
        if not combined_stops.empty: combined_stops.to_excel(writer, index=False, sheet_name="All Stops")
        pd.DataFrame([{
            "Version": "V48",
            "Core Engine": "V34.1 Precision preserved; V61.2 enforced picker active",
            "New Layer": "Regime Memory: persistence, recovery speed, AI leadership, smooth exposure curve",
            "AI Sleeve Enabled": bool(ai_sleeve_enabled),
            "AI Sleeve Weight": float(ai_sleeve_weight),
            "AI Sleeve Strength": float(ai_sleeve_strength),
            "V58.3 Mega Cap Guard Active": bool(research_mega_guard),
            "V58.1 Mega Cap Threshold": float(research_mega_threshold),
            "V58.1 Mega Cap Max Rank": int(research_mega_rank),
        }]).to_excel(writer, index=False, sheet_name="V48 Settings")
        try:
            from openpyxl.styles import Font
            for ws in writer.book.worksheets:
                for cell in ws[1]:
                    cell.font = Font(bold=True)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 42)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    out.seek(0)
    st.download_button("⬇️ הורד V48 Regime Memory Excel", out, "v48_regime_memory_lab.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")



# =========================
# v49 Adaptive Exposure Intelligence Layer
# =========================

def _v49_add_market_structure(fear_df):
    """Add composite market-structure intelligence above V48.
    V49 does not replace the V34.1/V48 core. It adds a smoother context-aware
    exposure score using Fear Regime, AI Leadership, Breadth, Trend Strength
    and Recovery Strength.
    """
    if fear_df is None or fear_df.empty:
        return pd.DataFrame()
    df = fear_df.copy()
    df["Date"] = pd.to_datetime(df["Date"])
    for c in ["Fear Score","Smooth Suggested Exposure","AI Leadership Strength","Breadth Above MA50 %","Recovery Strength","SPY 5D %","QQQ 5D %","VIX","VIX 9D %","VIX 21D %"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    fear = df.get("Fear Score", pd.Series(0, index=df.index)).fillna(0)
    ai = df.get("AI Leadership Strength", pd.Series(0, index=df.index)).fillna(0)
    breadth = df.get("Breadth Above MA50 %", pd.Series(50, index=df.index)).fillna(50)
    rec = df.get("Recovery Strength", pd.Series(0, index=df.index)).fillna(0)
    spy5 = df.get("SPY 5D %", pd.Series(0, index=df.index)).fillna(0)
    qqq5 = df.get("QQQ 5D %", pd.Series(0, index=df.index)).fillna(0)
    vix9 = df.get("VIX 9D %", pd.Series(0, index=df.index)).fillna(0)

    # Trend strength: positive market action + QQQ leadership, capped.
    df["Trend Strength"] = (
        spy5.clip(-5, 8) * 5.0
        + qqq5.clip(-7, 10) * 4.0
        + (qqq5 - spy5).clip(-5, 8) * 3.0
        + (breadth - 50).clip(-30, 35) * 0.45
    ).clip(0, 100).round(2)

    # Breadth score transforms raw breadth into 0-100. 50 is neutral.
    df["Breadth Score"] = (50 + (breadth - 50) * 1.35).clip(0, 100).round(2)

    # Fear penalty is context adjusted: AI/breadth/recovery can soften fear.
    df["Context Adjusted Fear"] = (
        fear
        - ai.clip(0, 100) * 0.18
        - rec.clip(0, 70) * 0.20
        - (breadth - 50).clip(0, 35) * 0.45
        + (-breadth + 45).clip(0, 30) * 0.65
        + vix9.clip(0, 45) * 0.18
    ).clip(0, 100).round(2)

    # Composite Market State: 0=risk-off, 100=risk-on.
    df["Composite Market State"] = (
        (100 - df["Context Adjusted Fear"]) * 0.35
        + ai.clip(0, 100) * 0.25
        + df["Breadth Score"] * 0.20
        + df["Trend Strength"] * 0.10
        + rec.clip(0, 100) * 0.10
    ).clip(0, 100).round(2)

    # Smooth exposure: continuous curve, then rolling smoothing to reduce one-day noise.
    raw_exp = 0.34 + df["Composite Market State"] / 100 * 0.76
    # Risk floor/ceiling by state.
    raw_exp = raw_exp.where(df["Context Adjusted Fear"] < 85, raw_exp.clip(upper=0.55))
    raw_exp = raw_exp.where(~((ai > 58) & (breadth > 47) & (fear < 70)), raw_exp.clip(lower=0.95))
    raw_exp = raw_exp.where(~((rec > 35) & (df["Context Adjusted Fear"] < 60)), raw_exp.clip(lower=0.88))
    df["V49 Raw Exposure"] = raw_exp.clip(0.30, 1.10).round(3)
    df["V49 Adaptive Exposure"] = df["V49 Raw Exposure"].ewm(span=5, adjust=False).mean().clip(0.32, 1.08).round(3)

    def classify(r):
        cms = safe_number(r.get("Composite Market State"), 50)
        cf = safe_number(r.get("Context Adjusted Fear"), 0)
        ai_s = safe_number(r.get("AI Leadership Strength"), 0)
        br = safe_number(r.get("Breadth Above MA50 %"), 50)
        rec_s = safe_number(r.get("Recovery Strength"), 0)
        tr = safe_number(r.get("Trend Strength"), 0)
        if cf >= 82 and br < 42:
            return "Crash Risk"
        if cf >= 65 and cms < 45:
            return "Persistent Risk-Off"
        if ai_s >= 62 and br >= 48 and cf < 65:
            return "AI-Led Risk-On"
        if rec_s >= 38 and cf < 62:
            return "Recovery Re-Entry"
        if cf >= 45 and br >= 48 and ai_s >= 45:
            return "Healthy Pullback"
        if cms >= 72 and tr >= 35:
            return "Broad Risk-On"
        if cms <= 42:
            return "Caution / Choppy"
        return "Balanced Market"

    df["V49 Market Structure Regime"] = df.apply(classify, axis=1)

    def event(r):
        reg = r.get("V49 Market Structure Regime", "")
        if reg in ["AI-Led Risk-On", "Recovery Re-Entry"]:
            return "Risk-On / Re-Entry"
        if reg in ["Crash Risk", "Persistent Risk-Off"]:
            return "Risk-Control"
        if reg == "Healthy Pullback":
            return "Do-Not-Panic"
        return ""
    df["V49 Event"] = df.apply(event, axis=1)

    def note(r):
        reg = r.get("V49 Market Structure Regime", "")
        exp = safe_number(r.get("V49 Adaptive Exposure"), 1.0)
        if reg == "AI-Led Risk-On":
            return "AI leadership strong: keep winners running; avoid premature trimming."
        if reg == "Recovery Re-Entry":
            return "Recovery improving: rebuild exposure gradually."
        if reg == "Healthy Pullback":
            return "Fear exists, but structure is intact: reduce only weak holdings."
        if reg == "Crash Risk":
            return "Crash-risk context: protect capital and cut weak/high-beta exposure."
        if exp < 0.65:
            return "Cautious exposure: validate breadth and trend before adding risk."
        return "Balanced: normal rebalance and persistence rules."
    df["V49 Action Note"] = df.apply(note, axis=1)
    return df


def _v49_build_dataset_for_values(values_df, period_label, include_breadth=True):
    base = _v48_build_dataset_for_values(values_df, period_label, include_breadth=include_breadth)
    if base is None or base.empty:
        return pd.DataFrame()
    return _v49_add_market_structure(base)


def _v49_structure_heatmap(fear_df):
    if fear_df is None or fear_df.empty:
        return pd.DataFrame()
    df = fear_df.copy()
    agg_cols = [c for c in ["SPY Future 5D %", "SPY Future 20D %", "QQQ Future 5D %", "QQQ Future 20D %", "V49 Adaptive Exposure", "Composite Market State", "Context Adjusted Fear", "AI Leadership Strength", "Breadth Score", "Trend Strength"] if c in df.columns]
    if not agg_cols or "V49 Market Structure Regime" not in df.columns:
        return pd.DataFrame()
    out = df.groupby("V49 Market Structure Regime", dropna=False)[agg_cols].mean().reset_index()
    out["Days"] = df.groupby("V49 Market Structure Regime", dropna=False).size().values
    for c in agg_cols:
        out[c] = out[c].round(2)
    return out.sort_values("Days", ascending=False)


def render_v49_adaptive_exposure_lab():
    st.header("🧠 V49 Adaptive Exposure Intelligence Lab")
    st.write("V49 מוסיפה מעל V48 מנוע Market Structure: Fear + AI Leadership + Breadth + Trend + Recovery, עם חשיפה רציפה וחלקה יותר.")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        amount = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v49_amount")
    with col2:
        min_stocks = st.slider("מינימום מניות", 5, 12, 8, key="v49_min")
    with col3:
        max_stocks = st.slider("מקסימום מניות", min_stocks, 12, 8, key="v49_max")
    with col4:
        sat_weight = st.slider("Satellite בסיסי %", 0, 25, 10, key="v49_sat")

    st.subheader("⚙️ V49 Settings")
    s1, s2, s3, s4 = st.columns(4)
    with s1:
        ai_sleeve_enabled = st.checkbox("AI / QQQ Sleeve", value=True, key="v49_ai_sleeve")
    with s2:
        ai_sleeve_weight = st.slider("AI Sleeve יעד %", 0, 45, 24, key="v49_ai_weight")
    with s3:
        ai_sleeve_strength = st.slider("AI Sleeve עוצמה", 0.0, 3.0, 1.35, 0.1, key="v49_ai_strength")
    with s4:
        include_breadth = st.checkbox("כלול Breadth", value=True, key="v49_breadth")

    globals()["V45_AI_SLEEVE_ACTIVE"] = bool(ai_sleeve_enabled)
    globals()["V45_AI_SLEEVE_WEIGHT"] = float(ai_sleeve_weight)
    globals()["V45_AI_SLEEVE_STRENGTH"] = float(ai_sleeve_strength)

    default_labels = [w["Label"] for w in V40_MARKET_WINDOWS]
    default_pick = [x for x in default_labels if "2023-2025" in x or "Recent" in x or "2022" in x]
    selected_labels = st.multiselect("בחר תקופות בדיקה", default_labels, default=default_pick, key="v49_windows")
    selected_windows = [w for w in V40_MARKET_WINDOWS if w["Label"] in selected_labels]

    if not st.button("הרץ V49 Adaptive Exposure Replay", type="primary"):
        st.info("בחר תקופות והריץ. V49 יציג תיק/מדדים, VIX, Fear, AI Leadership וחשיפה אדפטיבית.")
        return

    _v60_selection_diag_reset()
    globals()["V61_FAST_MODE"] = (str(v613_run_mode) == "Fast")
    all_summary, values_sheets, fear_sheets, rebalances, stops, candidates = [], {}, {}, {}, {}, {}
    progress_bar = st.progress(0, text="מתחיל ריצה...")
    status_box = st.empty()
    for i, w in enumerate(selected_windows):
        label = w["Label"]
        with st.spinner(f"מריץ V49: {label}..."):
            try:
                result, rebalance_df, stops_df, vix_events, metrics, summary = walk_forward_vix_adaptive_v17(
                    initial_amount=amount, period=w["Period"], rebalance="M",
                    min_stocks=min_stocks, max_stocks=max_stocks,
                    max_sector_weight=35, satellite_weight=sat_weight,
                    selection_mode="v49 V34 Core + Adaptive Exposure Intelligence + AI Sleeve",
                    smart_score=64 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 68,
                    smart_rs=-13 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else -7,
                    smart_momentum=-3 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 0,
                    smart_max_persist_pct=80 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 65,
                    smart_max_rank=55 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 35,
                    stop_loss_threshold=0.18 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 0.15,
                )
                focus = _v40_slice_focus(result, w["Focus Start"], w["Focus End"])
                rows = (_v583_build_normalized_comparison_rows(label, w["Type"], focus, initial_amount=amount) if v613_normalize_summary else _v40_build_comparison_rows(label, w["Type"], focus))
                if rows: all_summary.extend(rows)
                values_df = result.reset_index() if result is not None and not result.empty else pd.DataFrame()
                if not values_df.empty:
                    values_sheets[label[:31]] = values_df
                    fdf = _v49_build_dataset_for_values(values_df, label, include_breadth=include_breadth)
                    if not fdf.empty: fear_sheets[label[:24] + " V49"] = fdf
                if rebalance_df is not None and not rebalance_df.empty: rebalances[label[:28] + " R"] = rebalance_df
                if stops_df is not None and not stops_df.empty: stops[label[:28] + " S"] = stops_df
                if cand_df is not None and not cand_df.empty: candidates[label[:24] + " C"] = cand_df
            except Exception as e:
                all_summary.append({"Window": label, "Market Type": w["Type"], "Asset": "Model", "Status": f"Error: {e}"})

    summary_df = pd.DataFrame(all_summary)
    conclusion_df = _v40_conclusion(summary_df)
    all_fear_df = pd.concat(fear_sheets.values(), ignore_index=True) if fear_sheets else pd.DataFrame()
    heatmap_df = _v49_structure_heatmap(all_fear_df)

    st.subheader("📊 סיכום ביצועים")
    safe_dataframe(summary_df, width='stretch', hide_index=True)
    st.subheader("🧠 קריאה ראשונית")
    safe_dataframe(conclusion_df, width='stretch', hide_index=True)

    st.subheader("📈 3-Layer Replay + Market Structure")
    if values_sheets:
        label, values_df = list(values_sheets.items())[-1]
        date_col = "Date" if "Date" in values_df.columns else values_df.columns[0]
        fear_df = list(fear_sheets.values())[-1] if fear_sheets else pd.DataFrame()
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                            row_heights=[0.53, 0.22, 0.25],
                            subplot_titles=(f"Portfolio / SPY / QQQ — {label}", "VIX Intelligence", "Fear + AI + Composite State + Adaptive Exposure"),
                            specs=[[{}], [{}], [{"secondary_y": True}]])
        for col in [c for c in values_df.columns if c not in [date_col, "VIX"]]:
            fig.add_trace(go.Scatter(x=values_df[date_col], y=values_df[col], mode="lines", name=str(col)), row=1, col=1)
        if not fear_df.empty:
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX"], mode="lines", name="VIX"), row=2, col=1)
            if "VIX MA20" in fear_df.columns: fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA20"], mode="lines", name="VIX MA20"), row=2, col=1)
            if "VIX MA50" in fear_df.columns: fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA50"], mode="lines", name="VIX MA50"), row=2, col=1)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Fear Score"], mode="lines", name="Fear Score"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["AI Leadership Strength"], mode="lines", name="AI Leadership"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Composite Market State"], mode="lines", name="Composite State"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["V49 Adaptive Exposure"], mode="lines", name="V49 Adaptive Exposure"), row=3, col=1, secondary_y=True)
            events = fear_df[fear_df["V49 Event"].astype(str).str.len() > 0].copy()
            if not events.empty:
                fig.add_trace(go.Scatter(x=events["Date"], y=events["Composite Market State"], mode="markers", name="V49 Events", text=events["V49 Event"] + " | " + events["V49 Market Structure Regime"], marker=dict(size=8)), row=3, col=1, secondary_y=False)
            fig.add_hline(y=50, line_dash="dot", row=3, col=1)
            fig.add_hline(y=75, line_dash="dot", row=3, col=1)
        fig.update_layout(height=940, title="V49 Adaptive Exposure Intelligence Replay", legend=dict(orientation="h"))
        fig.update_yaxes(title_text="Portfolio Value", row=1, col=1)
        fig.update_yaxes(title_text="VIX", row=2, col=1)
        fig.update_yaxes(title_text="State / Fear / AI", row=3, col=1, secondary_y=False)
        fig.update_yaxes(title_text="Exposure", row=3, col=1, secondary_y=True)
        st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

    st.subheader("🧩 Market Structure Events")
    if not all_fear_df.empty:
        events_df = all_fear_df[all_fear_df["V49 Event"].astype(str).str.len() > 0].copy()
        cols = [c for c in ["Window","Date","VIX","Fear Score","Context Adjusted Fear","Composite Market State","V49 Market Structure Regime","V49 Event","V49 Adaptive Exposure","AI Leadership Strength","Breadth Score","Trend Strength","SPY Future 20D %","QQQ Future 20D %","V49 Action Note"] if c in events_df.columns]
        safe_dataframe(events_df[cols].head(300), width='stretch', hide_index=True)

    st.subheader("🔥 V49 Market Structure Heatmap")
    if not heatmap_df.empty:
        safe_dataframe(heatmap_df, width='stretch', hide_index=True)

    st.subheader("📋 V49 Intelligence Dataset")
    if not all_fear_df.empty:
        cols = [c for c in ["Window","Date","VIX","Fear Score","Context Adjusted Fear","AI Leadership Strength","Breadth Score","Trend Strength","Composite Market State","V49 Adaptive Exposure","V49 Market Structure Regime","V49 Event","SPY Future 20D %","QQQ Future 20D %","V49 Action Note"] if c in all_fear_df.columns]
        safe_dataframe(all_fear_df[cols].tail(400), width='stretch', hide_index=True)

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="V49 Summary")
        conclusion_df.to_excel(writer, index=False, sheet_name="V49 Conclusions")
        pd.DataFrame(selected_windows).to_excel(writer, index=False, sheet_name="Test Windows")
        if not all_fear_df.empty: all_fear_df.to_excel(writer, index=False, sheet_name="Market Structure Dataset")
        if not heatmap_df.empty: heatmap_df.to_excel(writer, index=False, sheet_name="Structure Heatmap")
        try:
            _v614_quality_checks(summary_df, values_sheets, rebalances, _v60_diag_df(), initial_amount=amount).to_excel(writer, index=False, sheet_name="Model Quality Checks")
        except Exception:
            pass
        for k, v in values_sheets.items():
            v.to_excel(writer, index=False, sheet_name=("Values " + k)[:31])
        rb = pd.concat(rebalances.values(), ignore_index=True) if rebalances else pd.DataFrame()
        stp = pd.concat(stops.values(), ignore_index=True) if stops else pd.DataFrame()
        cand_export = pd.concat(candidates.values(), ignore_index=True) if candidates else pd.DataFrame()
        if not rb.empty: rb.to_excel(writer, index=False, sheet_name="All Rebalances")
        if not stp.empty: stp.to_excel(writer, index=False, sheet_name="All Stops")
        if not cand_export.empty: cand_export.to_excel(writer, index=False, sheet_name="Candidate Diagnostics")
        pd.DataFrame([{
            "Version": "V49",
            "Core Engine": "V34.1 Precision preserved; V61.2 enforced picker active",
            "New Layer": "Adaptive Exposure Intelligence: Fear + AI Leadership + Breadth + Trend + Recovery",
            "AI Sleeve Enabled": bool(ai_sleeve_enabled),
            "AI Sleeve Weight": float(ai_sleeve_weight),
            "AI Sleeve Strength": float(ai_sleeve_strength),
            "V58.3 Mega Cap Guard Active": bool(research_mega_guard),
            "V58.1 Mega Cap Threshold": float(research_mega_threshold),
            "V58.1 Mega Cap Max Rank": int(research_mega_rank),
        }]).to_excel(writer, index=False, sheet_name="V49 Settings")
        try:
            from openpyxl.styles import Font
            for ws in writer.book.worksheets:
                for cell in ws[1]: cell.font = Font(bold=True)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 44)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    out.seek(0)
    st.download_button("⬇️ הורד V49 Adaptive Exposure Excel", out, "v49_adaptive_exposure_lab.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")



# =========================
# v50 Early Regime Detection Layer
# =========================

def _v50_add_transition_intelligence(fear_df):
    """V50 adds early regime detection above V49:
    - Regime Transition Detector
    - Breadth Thrust / QQQ relative breakout proxy
    - Fear Decay Model
    - Adaptive Recovery Mode
    - Early Entry Signal
    The goal is not more aggression everywhere, but faster re-entry when fear fades and market structure improves.
    """
    if fear_df is None or fear_df.empty:
        return pd.DataFrame()
    df = _v49_add_market_structure(fear_df).copy()
    df["Date"] = pd.to_datetime(df["Date"])
    for c in ["Fear Score","Context Adjusted Fear","Composite Market State","V49 Adaptive Exposure","AI Leadership Strength",
              "Breadth Above MA50 %","Breadth Score","Trend Strength","Recovery Strength","SPY 5D %","QQQ 5D %","VIX","VIX 3D %","VIX 9D %","VIX 21D %"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    fear = df.get("Context Adjusted Fear", df.get("Fear Score", pd.Series(0, index=df.index))).fillna(0)
    raw_fear = df.get("Fear Score", pd.Series(0, index=df.index)).fillna(0)
    ai = df.get("AI Leadership Strength", pd.Series(40, index=df.index)).fillna(40)
    breadth = df.get("Breadth Above MA50 %", pd.Series(50, index=df.index)).fillna(50)
    trend = df.get("Trend Strength", pd.Series(35, index=df.index)).fillna(35)
    rec = df.get("Recovery Strength", pd.Series(0, index=df.index)).fillna(0)
    spy5 = df.get("SPY 5D %", pd.Series(0, index=df.index)).fillna(0)
    qqq5 = df.get("QQQ 5D %", pd.Series(0, index=df.index)).fillna(0)
    vix3 = df.get("VIX 3D %", pd.Series(0, index=df.index)).fillna(0)
    vix9 = df.get("VIX 9D %", pd.Series(0, index=df.index)).fillna(0)

    # Breadth thrust proxy: breadth improvement + positive short-term returns + QQQ relative leadership.
    breadth_delta_5 = breadth.diff(5).fillna(0)
    qqq_rel = (qqq5 - spy5).fillna(0)
    df["Breadth Thrust Score"] = (
        breadth_delta_5.clip(-20, 30) * 1.7
        + spy5.clip(-4, 7) * 5.5
        + qqq_rel.clip(-5, 8) * 4.0
        + (breadth - 48).clip(-25, 35) * 0.55
    ).clip(0, 100).round(2)

    # Fear decay: recent fear is falling while market action stabilizes.
    fear_peak_21 = raw_fear.rolling(21, min_periods=3).max()
    fear_drop = (fear_peak_21 - raw_fear).clip(lower=0)
    vix_cooling = (-vix3.clip(-40, 40) * 0.8 + -vix9.clip(-55, 55) * 0.35).clip(0, 100)
    df["Fear Decay Score"] = (fear_drop * 0.55 + vix_cooling * 0.45 + rec.clip(0, 80) * 0.30).clip(0,100).round(2)

    # Transition: detect when panic/caution may be turning to recovery before the old model fully re-enters.
    df["Recovery Transition Score"] = (
        df["Fear Decay Score"] * 0.30
        + df["Breadth Thrust Score"] * 0.30
        + ai.clip(0,100) * 0.18
        + trend.clip(0,100) * 0.14
        + (100 - fear).clip(0,100) * 0.08
    ).clip(0,100).round(2)

    # Late-entry bias reducer: when recovery transition is strong, lift exposure earlier but keep crash caps.
    base_exp = df.get("V49 Adaptive Exposure", pd.Series(0.85, index=df.index)).fillna(0.85)
    transition_boost = ((df["Recovery Transition Score"] - 55).clip(lower=0) / 45 * 0.20).fillna(0)
    breadth_boost = ((df["Breadth Thrust Score"] - 60).clip(lower=0) / 40 * 0.08).fillna(0)
    fear_drag = ((fear - 75).clip(lower=0) / 25 * 0.18).fillna(0)
    ai_floor = np.where((ai >= 58) & (breadth >= 46) & (fear < 72), 0.92, 0.0)
    rec_floor = np.where((df["Recovery Transition Score"] >= 68) & (fear < 75), 0.88, 0.0)

    raw_exp = base_exp + transition_boost + breadth_boost - fear_drag
    raw_exp = np.maximum(raw_exp, ai_floor)
    raw_exp = np.maximum(raw_exp, rec_floor)
    raw_exp = np.where((fear >= 88) & (breadth < 42) & (trend < 25), np.minimum(raw_exp, 0.55), raw_exp)
    df["V50 Raw Exposure"] = pd.Series(raw_exp, index=df.index).clip(0.32, 1.12).round(3)
    df["V50 Adaptive Exposure"] = df["V50 Raw Exposure"].ewm(span=7, adjust=False).mean().clip(0.34, 1.10).round(3)

    def transition_type(r):
        f = safe_number(r.get("Context Adjusted Fear"), 0)
        rt = safe_number(r.get("Recovery Transition Score"), 0)
        bt = safe_number(r.get("Breadth Thrust Score"), 0)
        ai_s = safe_number(r.get("AI Leadership Strength"), 0)
        br = safe_number(r.get("Breadth Above MA50 %"), 50)
        tr = safe_number(r.get("Trend Strength"), 0)
        if f >= 85 and br < 42 and tr < 28:
            return "Crash Defense"
        if rt >= 72 and bt >= 55:
            return "Early Recovery"
        if ai_s >= 62 and br >= 48 and f < 70:
            return "AI Momentum Expansion"
        if f >= 50 and bt >= 55 and ai_s >= 45:
            return "Healthy Pullback / Buyable"
        if rt >= 58 and f < 78:
            return "Recovery Watch"
        if f >= 65:
            return "Risk-Off Watch"
        if tr >= 45 and br >= 50:
            return "Trend Continuation"
        return "Neutral / Wait"

    df["V50 Transition Regime"] = df.apply(transition_type, axis=1)

    def event(r):
        reg = r.get("V50 Transition Regime", "")
        if reg in ["Early Recovery", "AI Momentum Expansion"]:
            return "Early Risk-On"
        if reg == "Healthy Pullback / Buyable":
            return "Buyable Pullback"
        if reg == "Crash Defense":
            return "Defense"
        if reg == "Recovery Watch":
            return "Watch Re-Entry"
        return ""
    df["V50 Event"] = df.apply(event, axis=1)

    def note(r):
        reg = r.get("V50 Transition Regime", "")
        exp = safe_number(r.get("V50 Adaptive Exposure"), 1.0)
        if reg == "Early Recovery":
            return "Early recovery detected: start rebuilding exposure before full confirmation."
        if reg == "AI Momentum Expansion":
            return "AI leadership and structure are strong: let winners run and avoid premature trimming."
        if reg == "Healthy Pullback / Buyable":
            return "Fear exists but breadth/AI are intact: treat as possible buy-the-dip, not panic."
        if reg == "Crash Defense":
            return "True risk-off context: protect capital, reduce high-beta and weak holdings."
        if reg == "Recovery Watch":
            return "Recovery forming but not confirmed: add gradually, keep stops disciplined."
        if exp < 0.65:
            return "Cautious exposure; wait for breadth thrust or fear decay before adding aggressively."
        return "Normal management: maintain exposure and use stock-selection edge."
    df["V50 Action Note"] = df.apply(note, axis=1)
    return df


def _v50_build_dataset_for_values(values_df, period_label, include_breadth=True):
    base = _v48_build_dataset_for_values(values_df, period_label, include_breadth=include_breadth)
    if base is None or base.empty:
        return pd.DataFrame()
    return _v50_add_transition_intelligence(base)


def _v50_transition_heatmap(fear_df):
    if fear_df is None or fear_df.empty or "V50 Transition Regime" not in fear_df.columns:
        return pd.DataFrame()
    agg_cols = [c for c in ["SPY Future 5D %", "SPY Future 20D %", "QQQ Future 5D %", "QQQ Future 20D %", "V50 Adaptive Exposure", "Recovery Transition Score", "Breadth Thrust Score", "Fear Decay Score", "Composite Market State", "AI Leadership Strength"] if c in fear_df.columns]
    out = fear_df.groupby("V50 Transition Regime", dropna=False)[agg_cols].mean().reset_index()
    out["Days"] = fear_df.groupby("V50 Transition Regime", dropna=False).size().values
    for c in agg_cols:
        out[c] = out[c].round(2)
    return out.sort_values("Days", ascending=False)


def render_v50_early_regime_lab():
    st.header("🚦 V50 Early Regime Detection Lab")
    st.write("V50 מוסיפה מעל V49 שכבת זיהוי מעבר מוקדם: Breadth Thrust, Fear Decay, Recovery Transition וחשיפה אדפטיבית שמנסה להיכנס מוקדם יותר כאשר המבנה משתפר.")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        amount = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v50_amount")
    with col2:
        min_stocks = st.slider("מינימום מניות", 5, 12, 8, key="v50_min")
    with col3:
        max_stocks = st.slider("מקסימום מניות", min_stocks, 12, 8, key="v50_max")
    with col4:
        sat_weight = st.slider("Satellite בסיסי %", 0, 25, 10, key="v50_sat")

    st.subheader("⚙️ V50 Settings")
    s1, s2, s3, s4 = st.columns(4)
    with s1:
        ai_sleeve_enabled = st.checkbox("AI / QQQ Sleeve", value=True, key="v50_ai_sleeve")
    with s2:
        ai_sleeve_weight = st.slider("AI Sleeve יעד %", 0, 50, 26, key="v50_ai_weight")
    with s3:
        ai_sleeve_strength = st.slider("AI Sleeve עוצמה", 0.0, 3.0, 1.45, 0.1, key="v50_ai_strength")
    with s4:
        include_breadth = st.checkbox("כלול Breadth", value=True, key="v50_breadth")

    globals()["V45_AI_SLEEVE_ACTIVE"] = bool(ai_sleeve_enabled)
    globals()["V45_AI_SLEEVE_WEIGHT"] = float(ai_sleeve_weight)
    globals()["V45_AI_SLEEVE_STRENGTH"] = float(ai_sleeve_strength)

    default_labels = [w["Label"] for w in V40_MARKET_WINDOWS]
    default_pick = [x for x in default_labels if "2023-2025" in x or "Recent" in x or "2022" in x]
    selected_labels = st.multiselect("בחר תקופות בדיקה", default_labels, default=default_pick, key="v50_windows")
    selected_windows = [w for w in V40_MARKET_WINDOWS if w["Label"] in selected_labels]

    if not st.button("הרץ V50 Early Regime Replay", type="primary"):
        st.info("בחר תקופות והריץ. V50 יציג תיק/מדדים, VIX, Fear, AI, Composite, Breadth Thrust וחשיפה אדפטיבית.")
        return

    _v60_selection_diag_reset()
    all_summary, values_sheets, fear_sheets, rebalances, stops = [], {}, {}, {}, {}
    for w in selected_windows:
        label = w["Label"]
        with st.spinner(f"מריץ V50: {label}..."):
            try:
                result, rebalance_df, stops_df, vix_events, metrics, summary = walk_forward_vix_adaptive_v17(
                    initial_amount=amount, period=w["Period"], rebalance="M",
                    min_stocks=min_stocks, max_stocks=max_stocks,
                    max_sector_weight=35, satellite_weight=sat_weight,
                    selection_mode="v50 V34 Core + Early Regime Detection + AI Sleeve",
                    smart_score=63 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 67,
                    smart_rs=-14 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else -8,
                    smart_momentum=-4 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else -1,
                    smart_max_persist_pct=82 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 68,
                    smart_max_rank=60 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 38,
                    stop_loss_threshold=0.19 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 0.155,
                )
                focus = _v40_slice_focus(result, w["Focus Start"], w["Focus End"])
                rows = _v40_build_comparison_rows(label, w["Type"], focus)
                if rows: all_summary.extend(rows)
                values_df = result.reset_index() if result is not None and not result.empty else pd.DataFrame()
                if not values_df.empty:
                    values_sheets[label[:31]] = values_df
                    fdf = _v50_build_dataset_for_values(values_df, label, include_breadth=include_breadth)
                    if not fdf.empty: fear_sheets[label[:24] + " V50"] = fdf
                if rebalance_df is not None and not rebalance_df.empty: rebalances[label[:28] + " R"] = rebalance_df
                if stops_df is not None and not stops_df.empty: stops[label[:28] + " S"] = stops_df
            except Exception as e:
                all_summary.append({"Window": label, "Market Type": w["Type"], "Asset": "Model", "Status": f"Error: {e}"})

    summary_df = pd.DataFrame(all_summary)
    conclusion_df = _v40_conclusion(summary_df)
    all_fear_df = pd.concat(fear_sheets.values(), ignore_index=True) if fear_sheets else pd.DataFrame()
    heatmap_df = _v50_transition_heatmap(all_fear_df)

    st.subheader("📊 סיכום ביצועים")
    safe_dataframe(summary_df, width='stretch', hide_index=True)
    st.subheader("🧠 קריאה ראשונית")
    safe_dataframe(conclusion_df, width='stretch', hide_index=True)

    st.subheader("📈 3-Layer Replay + Early Regime Detection")
    if values_sheets:
        label, values_df = list(values_sheets.items())[-1]
        date_col = "Date" if "Date" in values_df.columns else values_df.columns[0]
        fear_df = list(fear_sheets.values())[-1] if fear_sheets else pd.DataFrame()
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                            row_heights=[0.53, 0.22, 0.25],
                            subplot_titles=(f"Portfolio / SPY / QQQ — {label}", "VIX Intelligence", "Fear + AI + Transition + Adaptive Exposure"),
                            specs=[[{}], [{}], [{"secondary_y": True}]])
        for col in [c for c in values_df.columns if c not in [date_col, "VIX"]]:
            fig.add_trace(go.Scatter(x=values_df[date_col], y=values_df[col], mode="lines", name=str(col)), row=1, col=1)
        if not fear_df.empty:
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX"], mode="lines", name="VIX"), row=2, col=1)
            if "VIX MA20" in fear_df.columns: fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA20"], mode="lines", name="VIX MA20"), row=2, col=1)
            if "VIX MA50" in fear_df.columns: fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA50"], mode="lines", name="VIX MA50"), row=2, col=1)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Fear Score"], mode="lines", name="Fear Score"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["AI Leadership Strength"], mode="lines", name="AI Leadership"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Recovery Transition Score"], mode="lines", name="Recovery Transition"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Breadth Thrust Score"], mode="lines", name="Breadth Thrust"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["V50 Adaptive Exposure"], mode="lines", name="V50 Adaptive Exposure"), row=3, col=1, secondary_y=True)
            events = fear_df[fear_df["V50 Event"].astype(str).str.len() > 0].copy()
            if not events.empty:
                fig.add_trace(go.Scatter(x=events["Date"], y=events["Recovery Transition Score"], mode="markers", name="V50 Events", text=events["V50 Event"] + " | " + events["V50 Transition Regime"], marker=dict(size=8)), row=3, col=1, secondary_y=False)
            fig.add_hline(y=50, line_dash="dot", row=3, col=1)
            fig.add_hline(y=75, line_dash="dot", row=3, col=1)
        fig.update_layout(height=960, title="V50 Early Regime Detection Replay", legend=dict(orientation="h"))
        fig.update_yaxes(title_text="Portfolio Value", row=1, col=1)
        fig.update_yaxes(title_text="VIX", row=2, col=1)
        fig.update_yaxes(title_text="State / Fear / AI", row=3, col=1, secondary_y=False)
        fig.update_yaxes(title_text="Exposure", row=3, col=1, secondary_y=True)
        st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

    st.subheader("🧩 V50 Transition Events")
    if not all_fear_df.empty:
        events_df = all_fear_df[all_fear_df["V50 Event"].astype(str).str.len() > 0].copy()
        cols = [c for c in ["Window","Date","VIX","Fear Score","Context Adjusted Fear","Recovery Transition Score","Breadth Thrust Score","Fear Decay Score","V50 Transition Regime","V50 Event","V50 Adaptive Exposure","AI Leadership Strength","SPY Future 20D %","QQQ Future 20D %","V50 Action Note"] if c in events_df.columns]
        safe_dataframe(events_df[cols].head(400), width='stretch', hide_index=True)

    st.subheader("🔥 V50 Transition Heatmap")
    if not heatmap_df.empty:
        safe_dataframe(heatmap_df, width='stretch', hide_index=True)

    st.subheader("📋 V50 Intelligence Dataset")
    if not all_fear_df.empty:
        cols = [c for c in ["Window","Date","VIX","Fear Score","Context Adjusted Fear","AI Leadership Strength","Breadth Thrust Score","Fear Decay Score","Recovery Transition Score","V50 Adaptive Exposure","V50 Transition Regime","V50 Event","SPY Future 20D %","QQQ Future 20D %","V50 Action Note"] if c in all_fear_df.columns]
        safe_dataframe(all_fear_df[cols].tail(500), width='stretch', hide_index=True)

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="V50 Summary")
        conclusion_df.to_excel(writer, index=False, sheet_name="V50 Conclusions")
        pd.DataFrame(selected_windows).to_excel(writer, index=False, sheet_name="Test Windows")
        if not all_fear_df.empty: all_fear_df.to_excel(writer, index=False, sheet_name="Early Regime Dataset")
        if not heatmap_df.empty: heatmap_df.to_excel(writer, index=False, sheet_name="Transition Heatmap")
        try:
            _v614_quality_checks(summary_df, values_sheets, rebalances, _v60_diag_df(), initial_amount=amount).to_excel(writer, index=False, sheet_name="Model Quality Checks")
        except Exception:
            pass
        for k, v in values_sheets.items():
            v.to_excel(writer, index=False, sheet_name=("Values " + k)[:31])
        rb = pd.concat(rebalances.values(), ignore_index=True) if rebalances else pd.DataFrame()
        stp = pd.concat(stops.values(), ignore_index=True) if stops else pd.DataFrame()
        if not rb.empty: rb.to_excel(writer, index=False, sheet_name="All Rebalances")
        if not stp.empty: stp.to_excel(writer, index=False, sheet_name="All Stops")
        pd.DataFrame([{
            "Version": "V50",
            "Core Engine": "V34.1 Precision preserved; V61.2 enforced picker active",
            "New Layer": "Early Regime Detection: Breadth Thrust + Fear Decay + Recovery Transition",
            "AI Sleeve Enabled": bool(ai_sleeve_enabled),
            "AI Sleeve Weight": float(ai_sleeve_weight),
            "AI Sleeve Strength": float(ai_sleeve_strength),
            "V58.3 Mega Cap Guard Active": bool(research_mega_guard),
            "V58.1 Mega Cap Threshold": float(research_mega_threshold),
            "V58.1 Mega Cap Max Rank": int(research_mega_rank),
        }]).to_excel(writer, index=False, sheet_name="V50 Settings")
        try:
            from openpyxl.styles import Font
            for ws in writer.book.worksheets:
                for cell in ws[1]: cell.font = Font(bold=True)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 44)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    out.seek(0)
    st.download_button("⬇️ הורד V50 Early Regime Excel", out, "v50_early_regime_detection_lab.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")



# =========================
# v51 Market State Machine Layer
# =========================

def _v51_add_market_state_machine(fear_df):
    """V51 adds Market State Machine above V50.
    Main goal: avoid premature exposure cuts during narrow AI-led rallies.
    New layers:
    - AI Mania Override
    - Breadth Persistence Filter
    - Smooth Exposure Memory
    - Regime Confidence Score
    - Event Classification
    """
    if fear_df is None or fear_df.empty:
        return pd.DataFrame()
    df = _v50_add_transition_intelligence(fear_df).copy()
    df["Date"] = pd.to_datetime(df["Date"])
    for c in ["Fear Score","Context Adjusted Fear","Composite Market State","V50 Adaptive Exposure",
              "AI Leadership Strength","Breadth Above MA50 %","Breadth Thrust Score","Trend Strength",
              "Recovery Strength","Recovery Transition Score","SPY 5D %","QQQ 5D %","VIX","VIX 3D %","VIX 9D %","VIX 21D %"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    fear = df.get("Context Adjusted Fear", df.get("Fear Score", pd.Series(0, index=df.index))).fillna(0)
    raw_fear = df.get("Fear Score", pd.Series(0, index=df.index)).fillna(0)
    ai = df.get("AI Leadership Strength", pd.Series(40, index=df.index)).fillna(40)
    breadth = df.get("Breadth Above MA50 %", pd.Series(50, index=df.index)).fillna(50)
    breadth_thrust = df.get("Breadth Thrust Score", pd.Series(50, index=df.index)).fillna(50)
    trend = df.get("Trend Strength", pd.Series(40, index=df.index)).fillna(40)
    rec = df.get("Recovery Strength", pd.Series(0, index=df.index)).fillna(0)
    rec_transition = df.get("Recovery Transition Score", pd.Series(40, index=df.index)).fillna(40)
    spy5 = df.get("SPY 5D %", pd.Series(0, index=df.index)).fillna(0)
    qqq5 = df.get("QQQ 5D %", pd.Series(0, index=df.index)).fillna(0)
    vix3 = df.get("VIX 3D %", pd.Series(0, index=df.index)).fillna(0)
    vix9 = df.get("VIX 9D %", pd.Series(0, index=df.index)).fillna(0)

    # Breadth Persistence: do not overreact to one or two weak breadth days.
    weak_breadth = (breadth < 45).astype(int)
    severe_breadth = (breadth < 36).astype(int)
    df["Breadth Weak Days 5D"] = weak_breadth.rolling(5, min_periods=1).sum().astype(int)
    df["Breadth Severe Days 5D"] = severe_breadth.rolling(5, min_periods=1).sum().astype(int)
    df["Confirmed Breadth Deterioration"] = df["Breadth Weak Days 5D"] >= 3

    # AI Mania Score: a high score means narrow leadership can still be bullish, not automatically dangerous.
    qqq_rel = (qqq5 - spy5).fillna(0)
    ai_mania = (
        ai.clip(0,100) * 0.42
        + trend.clip(0,100) * 0.20
        + breadth_thrust.clip(0,100) * 0.14
        + (50 + qqq_rel.clip(-6, 9) * 5.2).clip(0,100) * 0.16
        + (100 - raw_fear.clip(0,100)).clip(0,100) * 0.08
    ).clip(0,100)
    df["AI Mania Score"] = ai_mania.round(2)
    df["AI Mania Active"] = (ai_mania >= 68) & (fear < 78) & (trend >= 45)

    # Interpret fear in context. AI mania and improving recovery reduce fear severity; confirmed weak breadth increases it.
    contextual_relief = np.where(df["AI Mania Active"], 18, 0) + np.where(rec_transition >= 68, 8, 0)
    confirmed_risk_add = np.where(df["Confirmed Breadth Deterioration"] & (ai_mania < 60), 12, 0) + np.where(df["Breadth Severe Days 5D"] >= 3, 8, 0)
    df["V51 Interpreted Fear"] = (fear - contextual_relief + confirmed_risk_add).clip(0,100).round(2)

    # Regime Confidence Score: how reliable the current risk-on/risk-off interpretation is.
    vol_stability = (100 - (vix3.abs().clip(0,35) * 1.2 + vix9.abs().clip(0,55) * 0.5)).clip(0,100)
    breadth_health = (50 + (breadth - 50) * 1.25).clip(0,100)
    df["Regime Confidence"] = (
        ai.clip(0,100) * 0.30
        + trend.clip(0,100) * 0.25
        + breadth_health * 0.18
        + vol_stability * 0.15
        + rec_transition.clip(0,100) * 0.12
    ).clip(0,100).round(2)

    # V51 target exposure: V50 base plus contextual adjustment.
    base = df.get("V50 Adaptive Exposure", pd.Series(0.85, index=df.index)).fillna(0.85)
    interpreted_fear = df["V51 Interpreted Fear"].fillna(50)
    risk_drag = ((interpreted_fear - 58).clip(lower=0) / 42 * 0.22).fillna(0)
    confidence_boost = ((df["Regime Confidence"] - 62).clip(lower=0) / 38 * 0.13).fillna(0)
    mania_boost = ((df["AI Mania Score"] - 65).clip(lower=0) / 35 * 0.16).fillna(0)
    confirmed_breadth_drag = np.where(df["Confirmed Breadth Deterioration"] & (~df["AI Mania Active"]), 0.10, 0.0)

    target = base + confidence_boost + mania_boost - risk_drag - confirmed_breadth_drag

    # Floors/caps: in AI mania do not cut too far unless true structural risk appears.
    mania_floor = np.where(df["AI Mania Active"], 0.72, 0.0)
    healthy_pullback_floor = np.where((ai_mania >= 58) & (fear < 82) & (trend >= 42), 0.62, 0.0)
    true_risk_cap = np.where((interpreted_fear >= 86) & (breadth < 40) & (trend < 32), 0.55, 1.15)
    target = np.maximum(target, mania_floor)
    target = np.maximum(target, healthy_pullback_floor)
    target = np.minimum(target, true_risk_cap)
    df["V51 Target Exposure"] = pd.Series(target, index=df.index).clip(0.35, 1.15).round(3)

    # Smooth Exposure Memory: less jumpy than V50.
    smooth_vals = []
    prev = None
    for val in df["V51 Target Exposure"].fillna(0.85):
        if prev is None:
            cur = float(val)
        else:
            # Faster to raise exposure in AI mania/recovery, slower to cut unless deterioration persists.
            alpha = 0.24
            cur = prev * (1 - alpha) + float(val) * alpha
        smooth_vals.append(cur)
        prev = cur
    df["V51 Smooth Exposure"] = pd.Series(smooth_vals, index=df.index).clip(0.36, 1.12).round(3)

    def classify(r):
        f = safe_number(r.get("V51 Interpreted Fear"), 50)
        ai_s = safe_number(r.get("AI Mania Score"), 0)
        conf = safe_number(r.get("Regime Confidence"), 0)
        br_days = safe_number(r.get("Breadth Weak Days 5D"), 0)
        br = safe_number(r.get("Breadth Above MA50 %"), 50)
        tr = safe_number(r.get("Trend Strength"), 0)
        rt = safe_number(r.get("Recovery Transition Score"), 0)
        if f >= 86 and br < 40 and tr < 32:
            return "Structural Risk"
        if ai_s >= 70 and tr >= 45 and f < 82:
            return "AI Mania Continuation"
        if rt >= 70 and f < 78:
            return "Recovery Launch"
        if br_days >= 3 and ai_s < 60:
            return "Confirmed Breadth Deterioration"
        if f >= 65 and ai_s >= 58:
            return "Healthy AI Pullback"
        if conf >= 68 and f < 62:
            return "Healthy Bull"
        if f >= 70:
            return "Caution / Stress"
        return "Neutral / Transition"

    df["V51 Regime"] = df.apply(classify, axis=1)

    def event(r):
        reg = r.get("V51 Regime", "")
        if reg in ["AI Mania Continuation", "Recovery Launch"]:
            return "Risk-On Hold"
        if reg == "Healthy AI Pullback":
            return "Do Not Panic"
        if reg == "Structural Risk":
            return "Defend"
        if reg == "Confirmed Breadth Deterioration":
            return "Reduce Gradually"
        return ""
    df["V51 Event"] = df.apply(event, axis=1)

    def note(r):
        reg = r.get("V51 Regime", "")
        if reg == "AI Mania Continuation":
            return "AI/QQQ leadership remains strong; keep exposure higher despite narrow breadth."
        if reg == "Healthy AI Pullback":
            return "Fear exists, but AI leadership is intact; avoid premature selling."
        if reg == "Recovery Launch":
            return "Recovery transition confirmed; rebuild exposure gradually but faster than V50."
        if reg == "Confirmed Breadth Deterioration":
            return "Breadth weakness persisted; reduce exposure gradually unless AI leadership reaccelerates."
        if reg == "Structural Risk":
            return "Fear + weak breadth + weak trend; protect capital."
        return "Normal management using V34 core selection and V51 exposure context."
    df["V51 Action Note"] = df.apply(note, axis=1)
    return df


def _v51_build_dataset_for_values(values_df, period_label, include_breadth=True):
    base = _v48_build_dataset_for_values(values_df, period_label, include_breadth=include_breadth)
    if base is None or base.empty:
        return pd.DataFrame()
    return _v51_add_market_state_machine(base)


def _v51_transition_heatmap(fear_df):
    if fear_df is None or fear_df.empty or "V51 Regime" not in fear_df.columns:
        return pd.DataFrame()
    agg_cols = [c for c in ["SPY Future 5D %", "SPY Future 20D %", "QQQ Future 5D %", "QQQ Future 20D %", "V51 Smooth Exposure", "V51 Interpreted Fear", "Regime Confidence", "AI Mania Score", "Breadth Weak Days 5D", "Composite Market State"] if c in fear_df.columns]
    out = fear_df.groupby("V51 Regime", dropna=False)[agg_cols].mean().reset_index()
    out["Days"] = fear_df.groupby("V51 Regime", dropna=False).size().values
    for c in agg_cols:
        out[c] = out[c].round(2)
    return out.sort_values("Days", ascending=False)


def render_v51_market_state_machine_lab():
    st.header("🧠 V51 Market State Machine Lab")
    st.write("V51 מוסיפה מעל V50 פרשנות פחד לפי הקשר: AI Mania Override, Breadth Persistence, Regime Confidence וחשיפה חלקה יותר.")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        amount = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v51_amount")
    with col2:
        min_stocks = st.slider("מינימום מניות", 5, 12, 8, key="v51_min")
    with col3:
        max_stocks = st.slider("מקסימום מניות", min_stocks, 12, 8, key="v51_max")
    with col4:
        sat_weight = st.slider("Satellite בסיסי %", 0, 25, 10, key="v51_sat")

    st.subheader("⚙️ V51 Settings")
    s1, s2, s3, s4 = st.columns(4)
    with s1:
        ai_sleeve_enabled = st.checkbox("AI / QQQ Sleeve", value=True, key="v51_ai_sleeve")
    with s2:
        ai_sleeve_weight = st.slider("AI Sleeve יעד %", 0, 55, 30, key="v51_ai_weight")
    with s3:
        ai_sleeve_strength = st.slider("AI Sleeve עוצמה", 0.0, 3.0, 1.65, 0.1, key="v51_ai_strength")
    with s4:
        include_breadth = st.checkbox("כלול Breadth", value=True, key="v51_breadth")

    globals()["V45_AI_SLEEVE_ACTIVE"] = bool(ai_sleeve_enabled)
    globals()["V45_AI_SLEEVE_WEIGHT"] = float(ai_sleeve_weight)
    globals()["V45_AI_SLEEVE_STRENGTH"] = float(ai_sleeve_strength)

    default_labels = [w["Label"] for w in V40_MARKET_WINDOWS]
    default_pick = [x for x in default_labels if "2023-2025" in x or "Recent" in x or "2022" in x]
    selected_labels = st.multiselect("בחר תקופות בדיקה", default_labels, default=default_pick, key="v51_windows")
    selected_windows = [w for w in V40_MARKET_WINDOWS if w["Label"] in selected_labels]

    if not st.button("הרץ V51 Market State Machine", type="primary"):
        st.info("בחר תקופות והריץ. V51 יציג תיק/מדדים, VIX, Fear, AI Mania, Regime Confidence, Breadth Persistence וחשיפה חלקה.")
        return

    _v60_selection_diag_reset()
    all_summary, values_sheets, fear_sheets, rebalances, stops = [], {}, {}, {}, {}
    for w in selected_windows:
        label = w["Label"]
        with st.spinner(f"מריץ V51: {label}..."):
            try:
                result, rebalance_df, stops_df, vix_events, metrics, summary = walk_forward_vix_adaptive_v17(
                    initial_amount=amount, period=w["Period"], rebalance="M",
                    min_stocks=min_stocks, max_stocks=max_stocks,
                    max_sector_weight=35, satellite_weight=sat_weight,
                    selection_mode="v51 V34 Core + Market State Machine + AI Mania Override",
                    smart_score=62 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 66,
                    smart_rs=-15 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else -9,
                    smart_momentum=-5 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else -1,
                    smart_max_persist_pct=86 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 72,
                    smart_max_rank=66 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 42,
                    stop_loss_threshold=0.20 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 0.16,
                )
                focus = _v40_slice_focus(result, w["Focus Start"], w["Focus End"])
                rows = _v40_build_comparison_rows(label, w["Type"], focus)
                if rows: all_summary.extend(rows)
                values_df = result.reset_index() if result is not None and not result.empty else pd.DataFrame()
                if not values_df.empty:
                    values_sheets[label[:31]] = values_df
                    fdf = _v51_build_dataset_for_values(values_df, label, include_breadth=include_breadth)
                    if not fdf.empty: fear_sheets[label[:24] + " V51"] = fdf
                if rebalance_df is not None and not rebalance_df.empty: rebalances[label[:28] + " R"] = rebalance_df
                if stops_df is not None and not stops_df.empty: stops[label[:28] + " S"] = stops_df
            except Exception as e:
                all_summary.append({"Window": label, "Market Type": w["Type"], "Asset": "Model", "Status": f"Error: {e}"})

    summary_df = pd.DataFrame(all_summary)
    conclusion_df = _v40_conclusion(summary_df)
    all_fear_df = pd.concat(fear_sheets.values(), ignore_index=True) if fear_sheets else pd.DataFrame()
    heatmap_df = _v51_transition_heatmap(all_fear_df)

    st.subheader("📊 סיכום ביצועים")
    safe_dataframe(summary_df, width='stretch', hide_index=True)
    st.subheader("🧠 קריאה ראשונית")
    safe_dataframe(conclusion_df, width='stretch', hide_index=True)

    st.subheader("📈 V51 3-Layer Replay")
    if values_sheets:
        label, values_df = list(values_sheets.items())[-1]
        date_col = "Date" if "Date" in values_df.columns else values_df.columns[0]
        fear_df = list(fear_sheets.values())[-1] if fear_sheets else pd.DataFrame()
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                            row_heights=[0.53, 0.22, 0.25],
                            subplot_titles=(f"Portfolio / SPY / QQQ — {label}", "VIX Intelligence", "V51 Fear Context + AI Mania + Confidence + Exposure"),
                            specs=[[{}], [{}], [{"secondary_y": True}]])
        for col in [c for c in values_df.columns if c not in [date_col, "VIX"]]:
            fig.add_trace(go.Scatter(x=values_df[date_col], y=values_df[col], mode="lines", name=str(col)), row=1, col=1)
        if not fear_df.empty:
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX"], mode="lines", name="VIX"), row=2, col=1)
            if "VIX MA20" in fear_df.columns: fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA20"], mode="lines", name="VIX MA20"), row=2, col=1)
            if "VIX MA50" in fear_df.columns: fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX MA50"], mode="lines", name="VIX MA50"), row=2, col=1)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["V51 Interpreted Fear"], mode="lines", name="V51 Interpreted Fear"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["AI Mania Score"], mode="lines", name="AI Mania Score"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Regime Confidence"], mode="lines", name="Regime Confidence"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Breadth Weak Days 5D"], mode="lines", name="Breadth Weak Days 5D"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["V51 Smooth Exposure"], mode="lines", name="V51 Smooth Exposure"), row=3, col=1, secondary_y=True)
            events = fear_df[fear_df["V51 Event"].astype(str).str.len() > 0].copy()
            if not events.empty:
                fig.add_trace(go.Scatter(x=events["Date"], y=events["AI Mania Score"], mode="markers", name="V51 Events", text=events["V51 Event"] + " | " + events["V51 Regime"], marker=dict(size=8)), row=3, col=1, secondary_y=False)
            fig.add_hline(y=50, line_dash="dot", row=3, col=1)
            fig.add_hline(y=75, line_dash="dot", row=3, col=1)
        fig.update_layout(height=980, title="V51 Market State Machine Replay", legend=dict(orientation="h"))
        fig.update_yaxes(title_text="Portfolio Value", row=1, col=1)
        fig.update_yaxes(title_text="VIX", row=2, col=1)
        fig.update_yaxes(title_text="State / AI / Confidence", row=3, col=1, secondary_y=False)
        fig.update_yaxes(title_text="Exposure", row=3, col=1, secondary_y=True)
        st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

    st.subheader("🧩 V51 Events")
    if not all_fear_df.empty:
        events_df = all_fear_df[all_fear_df["V51 Event"].astype(str).str.len() > 0].copy()
        cols = [c for c in ["Window","Date","VIX","Fear Score","V51 Interpreted Fear","AI Mania Score","Regime Confidence","Breadth Weak Days 5D","Confirmed Breadth Deterioration","V51 Regime","V51 Event","V51 Smooth Exposure","SPY Future 20D %","QQQ Future 20D %","V51 Action Note"] if c in events_df.columns]
        safe_dataframe(events_df[cols].head(500), width='stretch', hide_index=True)

    st.subheader("🔥 V51 Regime Heatmap")
    if not heatmap_df.empty:
        safe_dataframe(heatmap_df, width='stretch', hide_index=True)

    st.subheader("📋 V51 Intelligence Dataset")
    if not all_fear_df.empty:
        cols = [c for c in ["Window","Date","VIX","Fear Score","V51 Interpreted Fear","AI Mania Score","AI Mania Active","Regime Confidence","Breadth Weak Days 5D","Confirmed Breadth Deterioration","V51 Smooth Exposure","V51 Regime","V51 Event","SPY Future 20D %","QQQ Future 20D %","V51 Action Note"] if c in all_fear_df.columns]
        safe_dataframe(all_fear_df[cols].tail(600), width='stretch', hide_index=True)

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="V51 Summary")
        conclusion_df.to_excel(writer, index=False, sheet_name="V51 Conclusions")
        pd.DataFrame(selected_windows).to_excel(writer, index=False, sheet_name="Test Windows")
        if not all_fear_df.empty: all_fear_df.to_excel(writer, index=False, sheet_name="Market State Dataset")
        if not heatmap_df.empty: heatmap_df.to_excel(writer, index=False, sheet_name="V51 Regime Heatmap")
        try:
            _v614_quality_checks(summary_df, values_sheets, rebalances, _v60_diag_df(), initial_amount=amount).to_excel(writer, index=False, sheet_name="Model Quality Checks")
        except Exception:
            pass
        for k, v in values_sheets.items():
            v.to_excel(writer, index=False, sheet_name=("Values " + k)[:31])
        rb = pd.concat(rebalances.values(), ignore_index=True) if rebalances else pd.DataFrame()
        stp = pd.concat(stops.values(), ignore_index=True) if stops else pd.DataFrame()
        if not rb.empty: rb.to_excel(writer, index=False, sheet_name="All Rebalances")
        if not stp.empty: stp.to_excel(writer, index=False, sheet_name="All Stops")
        pd.DataFrame([{
            "Version": "V51",
            "Core Engine": "V34.1 Precision preserved; V61.2 enforced picker active",
            "New Layer": "Market State Machine: AI Mania Override + Breadth Persistence + Smooth Exposure + Regime Confidence",
            "AI Sleeve Enabled": bool(ai_sleeve_enabled),
            "AI Sleeve Weight": float(ai_sleeve_weight),
            "AI Sleeve Strength": float(ai_sleeve_strength),
            "V58.3 Mega Cap Guard Active": bool(research_mega_guard),
            "V58.1 Mega Cap Threshold": float(research_mega_threshold),
            "V58.1 Mega Cap Max Rank": int(research_mega_rank),
        }]).to_excel(writer, index=False, sheet_name="V51 Settings")
        try:
            from openpyxl.styles import Font
            for ws in writer.book.worksheets:
                for cell in ws[1]: cell.font = Font(bold=True)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 44)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    out.seek(0)
    st.download_button("⬇️ הורד V51 Market State Excel", out, "v51_market_state_machine_lab.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# v52 Recovery Re-Entry Engine

def _v52_add_recovery_reentry_engine(fear_df):
    """V52 builds on V51 and adds Recovery Re-Entry intelligence.
    Purpose: return to risk faster after confirmed recovery, without weakening true crash protection.
    """
    if fear_df is None or fear_df.empty:
        return pd.DataFrame()
    df = _v51_add_market_state_machine(fear_df).copy()

    for c in ["VIX 9D %", "VIX 21D %", "QQQ 5D %", "SPY 5D %", "Recovery Transition Score",
              "AI Leadership Strength", "AI Mania Score", "Regime Confidence", "V51 Interpreted Fear",
              "Breadth Score", "Breadth Weak Days 5D", "V51 Smooth Exposure", "Fear Decay Score"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    vix_cooling = (-df.get("VIX 9D %", pd.Series(0, index=df.index)).fillna(0)).clip(0, 45) / 45 * 100
    qqq_rebound = df.get("QQQ 5D %", pd.Series(0, index=df.index)).fillna(0).clip(0, 8) / 8 * 100
    spy_rebound = df.get("SPY 5D %", pd.Series(0, index=df.index)).fillna(0).clip(0, 6) / 6 * 100
    rec_base = df.get("Recovery Transition Score", pd.Series(0, index=df.index)).fillna(0).clip(0, 100)
    ai = df.get("AI Leadership Strength", pd.Series(0, index=df.index)).fillna(0).clip(0,100)
    mania = df.get("AI Mania Score", pd.Series(0, index=df.index)).fillna(0).clip(0,100)
    confidence = df.get("Regime Confidence", pd.Series(50, index=df.index)).fillna(50).clip(0,100)
    breadth = df.get("Breadth Score", pd.Series(50, index=df.index)).fillna(50).clip(0,100)
    fear = df.get("V51 Interpreted Fear", pd.Series(50, index=df.index)).fillna(50).clip(0,100)
    fear_decay = df.get("Fear Decay Score", pd.Series(0, index=df.index)).fillna(0).clip(0,100)

    recovery_confirmation = (
        rec_base * 0.26 +
        vix_cooling * 0.18 +
        qqq_rebound * 0.18 +
        spy_rebound * 0.10 +
        ai * 0.13 +
        confidence * 0.10 +
        fear_decay * 0.05
    ).clip(0,100)
    df["V52 Recovery Confirmation"] = recovery_confirmation.round(2)

    # Multi-speed fear: short fear matters less when recovery and AI are strong.
    short_fear_relief = np.where((recovery_confirmation >= 62) & (mania >= 50), 16, 0)
    post_panic_relief = np.where((recovery_confirmation >= 70) & (vix_cooling >= 45), 12, 0)
    structural_penalty = np.where((fear >= 82) & (breadth < 35) & (ai < 45), 18, 0)
    df["V52 Interpreted Fear"] = (fear - short_fear_relief - post_panic_relief + structural_penalty).clip(0,100).round(2)

    # Re-entry boost: faster return to market after confirmed recovery.
    rec_boost = ((recovery_confirmation - 55).clip(lower=0) / 45 * 0.22).fillna(0)
    ai_boost = ((mania - 58).clip(lower=0) / 42 * 0.10).fillna(0)
    confidence_boost = ((confidence - 65).clip(lower=0) / 35 * 0.06).fillna(0)
    confirmed_structural_drag = np.where((df.get("Confirmed Breadth Deterioration", False)) & (ai < 45) & (fear > 65), 0.12, 0.0)
    weak_recovery_drag = np.where((recovery_confirmation < 35) & (fear > 70), 0.08, 0.0)

    base = df.get("V51 Smooth Exposure", pd.Series(0.75, index=df.index)).fillna(0.75)
    target = (base + rec_boost + ai_boost + confidence_boost - confirmed_structural_drag - weak_recovery_drag).clip(0.34, 1.18)

    # Opportunity mode floor: after panic, if recovery is confirmed, do not stay too defensive.
    opportunity_floor = np.where((recovery_confirmation >= 70) & (df.get("VIX", pd.Series(0, index=df.index)).fillna(0) < 35), 0.74, 0.0)
    ai_floor = np.where((mania >= 70) & (fear < 82), 0.72, 0.0)
    target = np.maximum(target, np.maximum(opportunity_floor, ai_floor))
    df["V52 Target Exposure"] = pd.Series(target, index=df.index).clip(0.34,1.18).round(3)

    # Asymmetric smoothing: increase faster on confirmed recovery, reduce gradually unless true structural risk.
    vals = []
    prev = 0.85
    for i, row in df.iterrows():
        t = safe_number(row.get("V52 Target Exposure"), prev)
        rec = safe_number(row.get("V52 Recovery Confirmation"), 50)
        f = safe_number(row.get("V52 Interpreted Fear"), 50)
        br = safe_number(row.get("Breadth Score"), 50)
        ai_l = safe_number(row.get("AI Leadership Strength"), 50)
        if t >= prev:
            alpha = 0.46 if rec >= 68 else 0.32
        else:
            alpha = 0.38 if (f >= 85 and br < 35 and ai_l < 45) else 0.20
        prev = prev * (1 - alpha) + t * alpha
        vals.append(prev)
    df["V52 Smooth Exposure"] = pd.Series(vals, index=df.index).clip(0.34,1.16).round(3)

    def classify(row):
        f = safe_number(row.get("V52 Interpreted Fear"), 50)
        rec = safe_number(row.get("V52 Recovery Confirmation"), 50)
        man = safe_number(row.get("AI Mania Score"), 0)
        br = safe_number(row.get("Breadth Score"), 50)
        conf = safe_number(row.get("Regime Confidence"), 50)
        if f >= 85 and br < 35 and man < 45:
            return "Structural Risk"
        if rec >= 74 and man >= 55:
            return "Post-Panic AI Re-Entry"
        if rec >= 70:
            return "Recovery Re-Entry"
        if man >= 72 and f < 80:
            return "AI Continuation"
        if f >= 70 and br >= 45:
            return "Healthy Pullback"
        if conf >= 70:
            return "Healthy Bull"
        if f >= 60:
            return "Caution"
        return "Neutral / Hold"
    df["V52 Regime"] = df.apply(classify, axis=1)

    def event(row):
        reg = row.get("V52 Regime", "")
        if reg in ["Post-Panic AI Re-Entry", "Recovery Re-Entry"]:
            return "Re-Entry"
        if reg == "Structural Risk":
            return "Defend"
        if reg == "AI Continuation":
            return "AI Hold"
        if reg == "Healthy Pullback":
            return "Do Not Panic"
        return ""
    df["V52 Event"] = df.apply(event, axis=1)

    def note(row):
        reg = row.get("V52 Regime", "")
        if reg == "Post-Panic AI Re-Entry":
            return "Recovery is confirmed while AI leadership is active; re-risk faster but keep controls."
        if reg == "Recovery Re-Entry":
            return "Recovery confirmation improved; increase exposure gradually."
        if reg == "Structural Risk":
            return "Fear is high, breadth is weak and AI support is low; keep defensive exposure."
        if reg == "AI Continuation":
            return "AI leadership remains strong; avoid premature de-risking on temporary fear."
        if reg == "Healthy Pullback":
            return "Fear exists but structure is not broken; avoid aggressive selling."
        return "Normal V52 management."
    df["V52 Action Note"] = df.apply(note, axis=1)
    return df


def _v52_build_dataset_for_values(values_df, period_label, include_breadth=True):
    base = _v50_build_dataset_for_values(values_df, period_label, include_breadth=include_breadth)
    if base is None or base.empty:
        return pd.DataFrame()
    return _v52_add_recovery_reentry_engine(base)


def _v52_transition_heatmap(fear_df):
    if fear_df is None or fear_df.empty or "V52 Regime" not in fear_df.columns:
        return pd.DataFrame()
    agg_cols = [c for c in ["SPY Future 5D %", "SPY Future 20D %", "QQQ Future 5D %", "QQQ Future 20D %", "V52 Smooth Exposure", "V52 Interpreted Fear", "V52 Recovery Confirmation", "Regime Confidence", "AI Mania Score", "Breadth Weak Days 5D", "Composite Market State"] if c in fear_df.columns]
    out = fear_df.groupby("V52 Regime", dropna=False)[agg_cols].mean().reset_index()
    out["Days"] = fear_df.groupby("V52 Regime", dropna=False).size().values
    return out.sort_values("Days", ascending=False)



# =========================
# V61.4 Reliability / Quality checks
# =========================
def _v614_quality_checks(summary_df, values_sheets, rebalances, diagnostics_df=None, initial_amount=50000):
    rows = []
    try:
        for label, df in (values_sheets or {}).items():
            if df is None or df.empty:
                rows.append({"Check": "Values Sheet", "Window": label, "Status": "WARN", "Details": "No values data"})
                continue
            date_col = "Date" if "Date" in df.columns else df.columns[0]
            asset_cols = [c for c in df.columns if c not in [date_col, "VIX"]]
            for col in asset_cols:
                vals = pd.to_numeric(df[col], errors="coerce").dropna()
                if vals.empty:
                    rows.append({"Check": "Series Data", "Window": label, "Asset": col, "Status": "WARN", "Details": "Empty series"})
                    continue
                start = float(vals.iloc[0]); end = float(vals.iloc[-1])
                start_ok = abs(start - float(initial_amount)) <= max(1.0, 0.002 * float(initial_amount))
                rows.append({"Check": "Normalized Start", "Window": label, "Asset": col, "Status": "OK" if start_ok else "WARN", "Start Value": round(start,2), "End Value": round(end,2), "Details": "Starts at requested initial amount" if start_ok else "Start differs from requested initial amount"})
        if summary_df is not None and not summary_df.empty:
            for _, r in summary_df.iterrows():
                if str(r.get("Status", "OK")) != "OK":
                    rows.append({"Check": "Summary Status", "Window": r.get("Window"), "Asset": r.get("Asset"), "Status": "WARN", "Details": r.get("Status")})
                sv = r.get("Start Value")
                if pd.notna(sv):
                    start_ok = abs(float(sv) - float(initial_amount)) <= max(1.0, 0.002 * float(initial_amount))
                    rows.append({"Check": "Summary Start", "Window": r.get("Window"), "Asset": r.get("Asset"), "Status": "OK" if start_ok else "WARN", "Start Value": round(float(sv),2), "Details": "Summary uses normalized visible window" if start_ok else "Summary may include warmup or non-normalized start"})
        rb = pd.concat(rebalances.values(), ignore_index=True) if isinstance(rebalances, dict) and rebalances else pd.DataFrame()
        if rb.empty:
            rows.append({"Check": "Rebalances", "Status": "WARN", "Details": "No rebalance log exported"})
        else:
            rows.append({"Check": "Rebalances", "Status": "OK", "Rows": int(len(rb)), "Details": "Rebalance log exists"})
            if "Tickers" in rb.columns:
                too_concentrated = 0
                for _, rr in rb.iterrows():
                    ticks = [t.strip() for t in str(rr.get("Tickers", "")).split(",") if t.strip()]
                    if len(ticks) > 0 and len(set(ticks)) != len(ticks):
                        too_concentrated += 1
                rows.append({"Check": "Ticker Duplicates", "Status": "OK" if too_concentrated == 0 else "WARN", "Rows": int(too_concentrated), "Details": "No duplicate tickers inside selected portfolios" if too_concentrated == 0 else "Duplicate ticker rows found"})
        d = diagnostics_df if diagnostics_df is not None else _v60_diag_df()
        if d is None or d.empty:
            rows.append({"Check": "V61 Diagnostics", "Status": "WARN", "Details": "No Category Cap / Recovery diagnostics were recorded"})
        else:
            rows.append({"Check": "V61 Diagnostics", "Status": "OK", "Rows": int(len(d)), "Details": "Diagnostics recorded; enforced picker is active"})
            if "Decision" in d.columns:
                vc = d["Decision"].astype(str).value_counts().to_dict()
                rows.append({"Check": "Diagnostics Breakdown", "Status": "OK", "Details": str(vc)})
    except Exception as e:
        rows.append({"Check": "Quality Check Error", "Status": "WARN", "Details": str(e)})
    return pd.DataFrame(rows)

def render_v52_recovery_reentry_lab():
    st.header("🧠 Research Lab — Historical Validation Core")
    st.write("Research Lab משתמש במנוע ההיסטורי היציב לצורך בדיקות Backtest/Validation. שם המנוע הפנימי עדיין מבוסס על V61.x, אבל המסך שייך לגרסת העבודה V64.8.10.")

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        amount = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v52_amount")
    with col2:
        min_stocks = st.slider("מינימום מניות", 5, 12, 8, key="v52_min")
    with col3:
        max_stocks = st.slider("מקסימום מניות", min_stocks, 12, 8, key="v52_max")
    with col4:
        sat_weight = st.slider("Satellite בסיסי %", 0, 25, 10, key="v52_sat")

    st.subheader("⚙️ Market / AI Sleeve Settings")
    s1, s2, s3, s4 = st.columns(4)
    with s1:
        ai_sleeve_enabled = st.checkbox("AI / QQQ Sleeve", value=True, key="v52_ai_sleeve")
    with s2:
        ai_sleeve_weight = st.slider("AI Sleeve יעד %", 0, 60, 34, key="v52_ai_weight")
    with s3:
        ai_sleeve_strength = st.slider("AI Sleeve עוצמה", 0.0, 3.0, 1.85, 0.1, key="v52_ai_strength")
    with s4:
        include_breadth = st.checkbox("כלול Breadth", value=True, key="v52_breadth")

    st.subheader("🚀 Historical Validation Run Mode")
    rm1, rm2, rm3 = st.columns(3)
    with rm1:
        v613_run_mode = st.radio("מצב ריצה", ["Fast", "Deep"], index=0, horizontal=True, key="v614_run_mode")
    with rm2:
        v613_normalize_summary = st.checkbox("נרמל Summary ל-Start Value", value=True, key="v614_normalize_summary")
    with rm3:
        v613_skip_full_fear = st.checkbox("Full Cycle Lite: פחות Diagnostics", value=True, key="v614_skip_full_fear")
    st.caption("Fast מתאים ל-2019–2026: המודל עצמו נשאר זהה, אבל מצמצמים Diagnostics כבדים. הדוח מנרמל Summary ו-Values לתחילת חלון הבדיקה כדי שהמספרים יהיו אמינים וברורים.")

    st.subheader("🧪 Mega Cap Guard Test")
    mg1, mg2, mg3 = st.columns(3)
    research_mega_guard = mg1.checkbox("הפעל Mega Cap Guard במחקר", value=True, key="v58_research_mega_guard")
    research_mega_threshold = mg2.slider("Mega Avg Conviction", 65, 90, 75, 1, key="v58_research_mega_threshold")
    research_mega_rank = mg3.slider("Mega Max Rank", 8, 20, 12, 1, key="v58_research_mega_rank")

    globals()["V45_AI_SLEEVE_ACTIVE"] = bool(ai_sleeve_enabled)
    globals()["V45_AI_SLEEVE_WEIGHT"] = float(ai_sleeve_weight)
    globals()["V45_AI_SLEEVE_STRENGTH"] = float(ai_sleeve_strength)
    globals()["V58_MEGA_CAP_GUARD_ACTIVE"] = bool(research_mega_guard)
    globals()["V58_MEGA_CAP_GUARD_THRESHOLD"] = float(research_mega_threshold)
    globals()["V58_MEGA_CAP_GUARD_MAX_RANK"] = int(research_mega_rank)

    st.subheader("🧱 True Category Caps + Leadership Rotation")
    v60c1, v60c2, v60c3, v60c4 = st.columns(4)
    with v60c1:
        v60_caps_active = st.checkbox("הפעל Category Caps", value=True, key="v60_caps_active")
    with v60c2:
        v60_def_cap = st.slider("מקסימום Defense/Aerospace", 1, 5, 3, key="v60_def_cap")
    with v60c3:
        v60_semi_cap = st.slider("מקסימום AI/Semis", 1, 5, 3, key="v60_semi_cap")
    with v60c4:
        v60_recovery_leadership = st.checkbox("Recovery מחייב Mega + AI אם זמינים", value=True, key="v60_recovery_leadership")
    v60c5, v60c6, v60c7 = st.columns(3)
    with v60c5:
        v60_cloud_cap = st.slider("מקסימום Cloud High Beta", 0, 3, 1, key="v60_cloud_cap")
    with v60c6:
        v60_lead_rank = st.slider("Recovery Leadership Max Rank", 8, 25, 15, key="v60_lead_rank")
    with v60c7:
        v60_lead_conv = st.slider("Recovery Leadership Min Conviction", 55, 85, 68, key="v60_lead_conv")
    globals()["V60_CATEGORY_CAPS_ACTIVE"] = bool(v60_caps_active)
    globals()["V60_RECOVERY_LEADERSHIP_ACTIVE"] = bool(v60_recovery_leadership)
    globals()["V60_LEADERSHIP_MAX_RANK"] = int(v60_lead_rank)
    globals()["V60_LEADERSHIP_MIN_CONVICTION"] = float(v60_lead_conv)
    globals()["V60_CATEGORY_CAPS"] = {
        "Defense/Aerospace": int(v60_def_cap),
        "Semiconductors/AI": int(v60_semi_cap),
        "Cloud Software / High Beta": int(v60_cloud_cap),
        "Opportunistic/Growth": 2,
        "Mega Cap Quality": 2,
        "Benchmark ETF": 1,
        "Core/Balanced": 5,
    }
    st.caption("הערה: ה-slider הישן של 35% מגביל משקל אחרי הבחירה, אבל אינו מונע בחירה של 6 מניות Defense. כאן נאכף Cap אמיתי בתוך מנוע הבחירה עצמו, לפי קטגוריית Taxonomy ומספר מניות.")

    st.subheader("🧭 Transaction Discipline")
    td1, td2 = st.columns(2)
    with td1:
        research_transaction_discipline = st.checkbox(
            "Apply monthly action cap in Research",
            value=True,
            key="v6489_research_transaction_discipline",
        )
    with td2:
        research_monthly_action_limit = st.slider(
            "Monthly action limit",
            4,
            20,
            int(globals().get("V6489_MONTHLY_ACTION_LIMIT", 10)),
            1,
            key="v6489_research_monthly_action_limit",
        )
    st.caption("Initial portfolio build is budget-exempt. After that, each buy and each sell counts as one action; deferred/preserved tickers are exported in All Rebalances.")

    default_labels = [w["Label"] for w in V40_MARKET_WINDOWS]
    default_pick = [x for x in default_labels if "2023-2025" in x or "Recent" in x or "2020" in x or "2022" in x]
    selected_labels = st.multiselect("בחר תקופות בדיקה", default_labels, default=default_pick, key="v52_windows")
    selected_windows = [w for w in V40_MARKET_WINDOWS if w["Label"] in selected_labels]

    with st.expander("🧪 Mega Guard Diagnostics / Sensitivity — 2025–2026", expanded=False):
        st.caption("בודק האם Mega Guard באמת הופעל, למה לא הופעל, ומה קורה בשלוש רמות: Conservative / Balanced / Aggressive. כל הריצות מנורמלות לאותו Start Value ומוסיפות Soft Mega Bias + Replacement Guard.")
        if st.button("הרץ Mega Guard Diagnostics / Sensitivity 2025–2026", key="v583_ab_mega_guard_diag"):
            ab_rows=[]
            _v60_selection_diag_reset()
            diag_sheets={}
            ab_window = next((w for w in V40_MARKET_WINDOWS if w["Label"] == "Recent Live Environment 2025-2026"), None)
            profiles = [
                {"Name":"Without Mega Guard", "Active":False, "Threshold":research_mega_threshold, "Max Rank":research_mega_rank},
                {"Name":"Conservative Soft Bias", "Active":True, "Threshold":75, "Max Rank":12},
                {"Name":"Balanced Soft Bias", "Active":True, "Threshold":72, "Max Rank":15},
                {"Name":"Aggressive Soft Bias", "Active":True, "Threshold":70, "Max Rank":20},
            ]
            if ab_window is None:
                st.error("לא נמצא חלון 2025–2026")
            else:
                old_guard = bool(globals().get("V58_MEGA_CAP_GUARD_ACTIVE", False))
                old_th = float(globals().get("V58_MEGA_CAP_GUARD_THRESHOLD", 75.0))
                old_rank = int(globals().get("V58_MEGA_CAP_GUARD_MAX_RANK", 12))
                old_style = str(globals().get("V58_MEGA_CAP_GUARD_STYLE", "Soft Bias"))
                old_repl_guard = bool(globals().get("V58_MEGA_CAP_REPLACEMENT_GUARD", True))
                for prof in profiles:
                    guard_name = prof["Name"]
                    globals()["V58_MEGA_CAP_GUARD_ACTIVE"] = bool(prof["Active"])
                    globals()["V58_MEGA_CAP_GUARD_THRESHOLD"] = float(prof["Threshold"])
                    globals()["V58_MEGA_CAP_GUARD_MAX_RANK"] = int(prof["Max Rank"])
                    globals()["V58_MEGA_CAP_GUARD_STYLE"] = "Soft Bias"
                    globals()["V58_MEGA_CAP_REPLACEMENT_GUARD"] = True
                    _v58_mega_diag_reset()
                    with st.spinner(f"מריץ Sensitivity: {guard_name}..."):
                        try:
                            result, rb_df, stops_df, vix_events, train_df, cand_df, metrics, summary = walk_forward_v19_ml_selection(
                                initial_amount=amount, period=ab_window["Period"], rebalance="M",
                                min_stocks=min_stocks, max_stocks=max_stocks,
                                max_sector_weight=35, satellite_weight=sat_weight,
                                selection_mode=f"v34.1 Precision on v33 + V58.2 A/B {guard_name}",
                                smart_score=60 if ai_sleeve_enabled else 65,
                                smart_rs=-18 if ai_sleeve_enabled else -10,
                                smart_momentum=-7 if ai_sleeve_enabled else -2,
                                smart_max_persist_pct=90 if ai_sleeve_enabled else 76,
                                smart_max_rank=74 if ai_sleeve_enabled else 48,
                                stop_loss_threshold=0.21 if ai_sleeve_enabled else 0.165,
                                transaction_discipline=bool(research_transaction_discipline),
                                monthly_action_limit=int(research_monthly_action_limit),
                            )
                            focus = _v40_slice_focus(result, ab_window["Focus Start"], ab_window["Focus End"])
                            rows = _v583_build_normalized_comparison_rows(guard_name, ab_window["Type"], focus, initial_amount=amount)
                            diag_df = _v58_mega_diag_df()
                            forced_count = int((diag_df.get("Decision", pd.Series(dtype=str)).astype(str).isin(["FORCED", "SOFT_BIAS_APPLIED"])).sum()) if not diag_df.empty else 0
                            blocked_count = int((diag_df.get("Decision", pd.Series(dtype=str)).astype(str) == "Replacement Blocked").sum()) if not diag_df.empty else 0
                            no_action_count = int((diag_df.get("Decision", pd.Series(dtype=str)).astype(str) == "No Action").sum()) if not diag_df.empty else 0
                            monitor_count = int((diag_df.get("Decision", pd.Series(dtype=str)).astype(str) == "Monitor Only").sum()) if not diag_df.empty else 0
                            for rr in rows:
                                rr["Mega Guard Profile"] = guard_name
                                rr["Guard Active"] = bool(prof["Active"])
                                rr["Threshold"] = float(prof["Threshold"])
                                rr["Max Rank"] = int(prof["Max Rank"])
                                rr["Forced Count"] = forced_count
                                rr["No Action Count"] = no_action_count
                                rr["Monitor Count"] = monitor_count
                                rr["Replacement Blocked Count"] = blocked_count
                                rr["Normalized Start"] = float(amount)
                                ab_rows.append(rr)
                            diag_sheets[guard_name[:28]] = diag_df
                        except Exception as e:
                            ab_rows.append({"Window":guard_name,"Market Type":ab_window["Type"],"Asset":"Model","Status":f"Error: {e}", "Mega Guard Profile":guard_name})
                globals()["V58_MEGA_CAP_GUARD_ACTIVE"] = old_guard
                globals()["V58_MEGA_CAP_GUARD_THRESHOLD"] = old_th
                globals()["V58_MEGA_CAP_GUARD_MAX_RANK"] = old_rank
                globals()["V58_MEGA_CAP_GUARD_STYLE"] = old_style
                globals()["V58_MEGA_CAP_REPLACEMENT_GUARD"] = old_repl_guard
                ab_df = pd.DataFrame(ab_rows)
                st.subheader("A/B Result — Mega Guard Sensitivity 2025–2026")
                safe_dataframe(ab_df, width='stretch', hide_index=True)
                st.subheader("Mega Guard Diagnostics — למה הופעל / לא הופעל")
                if diag_sheets:
                    tabs = st.tabs(list(diag_sheets.keys()))
                    for tab, (name, df_diag) in zip(tabs, diag_sheets.items()):
                        with tab:
                            if df_diag is None or df_diag.empty:
                                st.info("אין אירועי Mega Guard בפרופיל זה.")
                            else:
                                safe_dataframe(df_diag, width='stretch', hide_index=True)
                export_sheets={"V58.1 AB Summary":ab_df}
                for name, df_diag in diag_sheets.items():
                    export_sheets[f"Diag {name[:24]}"] = df_diag
                if not ab_df.empty:
                    st.download_button("⬇️ הורד Mega Guard Diagnostics Excel", _df_to_excel_bytes(export_sheets), "v58_3_mega_guard_diagnostics_2025_2026.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    if not st.button("הרץ Research Validation", type="primary"):
        st.info("בחר תקופות והריץ. ל-2019–2026 מומלץ להתחיל ב-Fast; אם צריך ניתוח מלא של אירועים, עבור ל-Deep.")
        return

    _v60_selection_diag_reset()
    all_summary, values_sheets, fear_sheets, rebalances, stops = [], {}, {}, {}, {}
    for i, w in enumerate(selected_windows):
        label = w["Label"]
        try:
            status_box.info(f"מריץ {i+1}/{len(selected_windows)}: {label} | מצב: {v613_run_mode}")
            progress_bar.progress(i / max(len(selected_windows), 1), text=f"{i+1}/{len(selected_windows)} — {label}")
        except Exception:
            pass
        with st.spinner(f"מריץ Research Validation: {label}..."):
            try:
                # V61.2 critical fix: use walk_forward_v19_ml_selection, because it calls
                # _select_walk_forward_rows_v19_ml(), where the hard category caps and
                # recovery-leadership preselection are actually enforced.
                result, rebalance_df, stops_df, vix_events, train_df, cand_df, metrics, summary = walk_forward_v19_ml_selection(
                    initial_amount=amount, period=w["Period"], rebalance="M",
                    min_stocks=min_stocks, max_stocks=max_stocks,
                    max_sector_weight=35, satellite_weight=sat_weight,
                    selection_mode="v34.1 Precision on v33 + V61.4 Enforced Category Picker",
                    smart_score=60 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 65,
                    smart_rs=-18 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else -10,
                    smart_momentum=-7 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else -2,
                    smart_max_persist_pct=90 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 76,
                    smart_max_rank=74 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 48,
                    stop_loss_threshold=0.21 if ai_sleeve_enabled and w["Type"] in ["Bull", "Crash/Recovery"] else 0.165,
                    transaction_discipline=bool(research_transaction_discipline),
                    monthly_action_limit=int(research_monthly_action_limit),
                )
                focus = _v40_slice_focus(result, w["Focus Start"], w["Focus End"])
                # V61.4 reliability fix: use the exact visible focus window for both Summary and Values,
                # and normalize all tradable series to the same initial capital. This prevents misleading
                # Start Value numbers caused by warmup periods before the focus window.
                display_focus = _v583_normalize_focus_df(focus, initial_amount=amount) if bool(v613_normalize_summary) else focus.copy()
                rows = _v40_build_comparison_rows(label, w["Type"], display_focus)
                if rows: all_summary.extend(rows)
                values_df = display_focus.reset_index() if display_focus is not None and not display_focus.empty else pd.DataFrame()
                if not values_df.empty:
                    values_sheets[label[:31]] = values_df
                    skip_heavy_fear = (str(v613_run_mode) == "Fast" and bool(v613_skip_full_fear) and w.get("Type") == "Full Modern Cycle")
                    if not skip_heavy_fear:
                        fdf = _v52_build_dataset_for_values(values_df, label, include_breadth=include_breadth)
                        if not fdf.empty: fear_sheets[label[:24] + " V61"] = fdf
                if rebalance_df is not None and not rebalance_df.empty: rebalances[label[:28] + " R"] = rebalance_df
                if stops_df is not None and not stops_df.empty: stops[label[:28] + " S"] = stops_df
            except Exception as e:
                all_summary.append({"Window": label, "Market Type": w["Type"], "Asset": "Model", "Status": f"Error: {e}"})

    summary_df = pd.DataFrame(all_summary)
    conclusion_df = _v40_conclusion(summary_df)
    all_fear_df = pd.concat(fear_sheets.values(), ignore_index=True) if fear_sheets else pd.DataFrame()
    heatmap_df = _v52_transition_heatmap(all_fear_df)

    st.subheader("📊 סיכום ביצועים")
    safe_dataframe(summary_df, width='stretch', hide_index=True)
    st.subheader("🧠 קריאה ראשונית")
    safe_dataframe(conclusion_df, width='stretch', hide_index=True)

    st.subheader("📈 Historical 3-Layer Replay")
    if values_sheets:
        label, values_df = list(values_sheets.items())[-1]
        date_col = "Date" if "Date" in values_df.columns else values_df.columns[0]
        fear_df = list(fear_sheets.values())[-1] if fear_sheets else pd.DataFrame()
        fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                            row_heights=[0.53, 0.22, 0.25],
                            subplot_titles=(f"Portfolio / SPY / QQQ — {label}", "VIX Intelligence", "V61 Recovery + AI Mania + Confidence + Exposure"),
                            specs=[[{}], [{}], [{"secondary_y": True}]])
        for col in [c for c in values_df.columns if c not in [date_col, "VIX"]]:
            fig.add_trace(go.Scatter(x=values_df[date_col], y=values_df[col], mode="lines", name=str(col)), row=1, col=1)
        if not fear_df.empty:
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["VIX"], mode="lines", name="VIX"), row=2, col=1)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["V52 Interpreted Fear"], mode="lines", name="V52 Interpreted Fear"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["AI Mania Score"], mode="lines", name="AI Mania Score"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["V52 Recovery Confirmation"], mode="lines", name="Recovery Confirmation"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["Regime Confidence"], mode="lines", name="Regime Confidence"), row=3, col=1, secondary_y=False)
            fig.add_trace(go.Scatter(x=fear_df["Date"], y=fear_df["V52 Smooth Exposure"], mode="lines", name="V52 Smooth Exposure"), row=3, col=1, secondary_y=True)
            events = fear_df[fear_df["V52 Event"].astype(str).str.len() > 0].copy()
            if not events.empty:
                fig.add_trace(go.Scatter(x=events["Date"], y=events["V52 Recovery Confirmation"], mode="markers", name="V52 Events", text=events["V52 Event"] + " | " + events["V52 Regime"], marker=dict(size=8)), row=3, col=1, secondary_y=False)
            fig.add_hline(y=50, line_dash="dot", row=3, col=1)
            fig.add_hline(y=75, line_dash="dot", row=3, col=1)
        fig.update_layout(height=980, title="Historical Category + Recovery Replay", legend=dict(orientation="h"))
        fig.update_yaxes(title_text="Portfolio Value", row=1, col=1)
        fig.update_yaxes(title_text="VIX", row=2, col=1)
        fig.update_yaxes(title_text="Recovery / AI / Confidence", row=3, col=1, secondary_y=False)
        fig.update_yaxes(title_text="Exposure", row=3, col=1, secondary_y=True)
        st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

    st.subheader("🧩 Market / Recovery Events")
    if not all_fear_df.empty:
        events_df = all_fear_df[all_fear_df["V52 Event"].astype(str).str.len() > 0].copy()
        cols = [c for c in ["Window","Date","VIX","Fear Score","V52 Interpreted Fear","V52 Recovery Confirmation","AI Mania Score","Regime Confidence","Breadth Weak Days 5D","Confirmed Breadth Deterioration","V52 Regime","V52 Event","V52 Smooth Exposure","SPY Future 20D %","QQQ Future 20D %","V52 Action Note"] if c in events_df.columns]
        safe_dataframe(events_df[cols].head(600), width='stretch', hide_index=True)

    st.subheader("🔥 Regime Heatmap")
    if not heatmap_df.empty:
        safe_dataframe(heatmap_df, width='stretch', hide_index=True)

    st.subheader("🧱 Structure Diagnostics")
    v60_diag = _v60_diag_df()
    if v60_diag is not None and not v60_diag.empty:
        safe_dataframe(v60_diag.tail(500), width='stretch', hide_index=True)
    else:
        st.info("לא נרשמו אירועי Category Cap / Recovery Leadership בריצה זו.")

    st.subheader("🧾 Performance Attribution")
    rb_all_for_attr = pd.concat(rebalances.values(), ignore_index=True) if rebalances else pd.DataFrame()
    attribution_df = _v60_build_performance_attribution(summary_df, rb_all_for_attr)
    safe_dataframe(attribution_df, width='stretch', hide_index=True)

    st.subheader("🎯 Event Attribution — July 2025 / April 2026")
    event_attr_df = _v61_event_attribution(values_sheets, rebalances)
    safe_dataframe(event_attr_df, width='stretch', hide_index=True)

    st.subheader("✅ Model Quality Checks")
    quality_df = _v614_quality_checks(summary_df, values_sheets, rebalances, _v60_diag_df(), initial_amount=amount)
    safe_dataframe(quality_df, width='stretch', hide_index=True)

    st.subheader("📋 Intelligence Dataset")
    if not all_fear_df.empty:
        cols = [c for c in ["Window","Date","VIX","Fear Score","V52 Interpreted Fear","V52 Recovery Confirmation","AI Mania Score","AI Mania Active","Regime Confidence","Breadth Weak Days 5D","Confirmed Breadth Deterioration","V52 Smooth Exposure","V52 Regime","V52 Event","SPY Future 20D %","QQQ Future 20D %","V52 Action Note"] if c in all_fear_df.columns]
        safe_dataframe(all_fear_df[cols].tail(700), width='stretch', hide_index=True)

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        summary_df.to_excel(writer, index=False, sheet_name="V61 Summary")
        conclusion_df.to_excel(writer, index=False, sheet_name="V61 Conclusions")
        pd.DataFrame(selected_windows).to_excel(writer, index=False, sheet_name="Test Windows")
        if not all_fear_df.empty: all_fear_df.to_excel(writer, index=False, sheet_name="Recovery ReEntry Dataset")
        if not heatmap_df.empty: heatmap_df.to_excel(writer, index=False, sheet_name="V52 Regime Heatmap")
        v60_diag_export = _v60_diag_df()
        if v60_diag_export is not None and not v60_diag_export.empty:
            v60_diag_export.to_excel(writer, index=False, sheet_name="V61 Structure Diagnostics")
        try:
            rb_all_export = pd.concat(rebalances.values(), ignore_index=True) if rebalances else pd.DataFrame()
            _v60_build_performance_attribution(summary_df, rb_all_export).to_excel(writer, index=False, sheet_name="V61 Attribution")
            try:
                _v61_event_attribution(values_sheets, rebalances).to_excel(writer, index=False, sheet_name="V61 Event Attribution")
            except Exception:
                pass
        except Exception:
            pass
        try:
            _v614_quality_checks(summary_df, values_sheets, rebalances, _v60_diag_df(), initial_amount=amount).to_excel(writer, index=False, sheet_name="Model Quality Checks")
        except Exception:
            pass
        for k, v in values_sheets.items():
            v.to_excel(writer, index=False, sheet_name=("Values " + k)[:31])
        rb = pd.concat(rebalances.values(), ignore_index=True) if rebalances else pd.DataFrame()
        stp = pd.concat(stops.values(), ignore_index=True) if stops else pd.DataFrame()
        if not rb.empty: rb.to_excel(writer, index=False, sheet_name="All Rebalances")
        if not stp.empty: stp.to_excel(writer, index=False, sheet_name="All Stops")
        pd.DataFrame([{
            "Version": "V64.8.10 Research Validation Lab",
            "Core Engine": "V34.1 Precision preserved; V61.2 enforced picker active",
            "New Layer": "V64.8.7 benchmark-profit layer: QQQM sleeve + true QQQ participation score + relative-lag review + transaction-cost diagnostics",
            "AI Sleeve Enabled": bool(ai_sleeve_enabled),
            "AI Sleeve Weight": float(ai_sleeve_weight),
            "AI Sleeve Strength": float(ai_sleeve_strength),
            "V58.3 Mega Cap Guard Active": bool(research_mega_guard),
            "V58.1 Mega Cap Threshold": float(research_mega_threshold),
            "V58.1 Mega Cap Max Rank": int(research_mega_rank),
            "Historical Run Mode": str(v613_run_mode),
            "Normalized Summary": bool(v613_normalize_summary),
            "Full Cycle Lite": bool(v613_skip_full_fear),
            "Transaction Discipline Active": bool(research_transaction_discipline),
            "Monthly Action Limit": int(research_monthly_action_limit),
            "Initial Build Budget Exempt": True,
        }]).to_excel(writer, index=False, sheet_name="V52 Settings")
        try:
            from openpyxl.styles import Font
            for ws in writer.book.worksheets:
                for cell in ws[1]: cell.font = Font(bold=True)
                for col_cells in ws.columns:
                    max_len = min(max(len(str(c.value)) if c.value is not None else 0 for c in col_cells) + 2, 44)
                    ws.column_dimensions[col_cells[0].column_letter].width = max_len
        except Exception:
            pass
    out.seek(0)
    st.download_button("⬇️ הורד Research Validation Excel", out, "v64_8_10_research_validation_lab.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

with st.sidebar:
    st.header("הגדרות")
    page = st.radio("מסך", ["🟢 Live Trading Center", "📊 Research Lab", "😨 Fear Intelligence Center", "🧬 Stock Taxonomy", "📊 Stock Dashboard", "🔎 Screener", "🇮🇱 Israel Watch", "⚙️ Settings"])
    ticker = st.text_input("טיקר", "GOOGL").strip().upper()
    period = st.selectbox("טווח זמן", ["1d","5d","1wk","1mo","3mo","6mo","ytd","1y","2y","5y"], index=5)
    interval_label = st.selectbox("טיימפריים", ["Daily","Weekly","Monthly"], index=0)
    interval = {"Daily":"1d","Weekly":"1wk","Monthly":"1mo"}[interval_label]
    chart_type = st.selectbox("סוג גרף", ["Candlestick","Line"], index=0)

    st.markdown("---")
    st.subheader("🎛️ פרמטרים")
    params = {
        "min_score_filter": st.slider("מינימום Score לסינון", 40, 90, 60),
        "max_vol_filter": st.slider("מקסימום Volatility לסינון", 25, 80, 60),
        "max_dd_filter": st.slider("מקסימום Drawdown לסינון", -80, -10, -55),
        "min_buy_score": st.slider("מינימום Score ל-BUY", 60, 95, 80),
        "max_buy_vol": st.slider("מקסימום Volatility ל-BUY", 20, 60, 38),
        "max_drawdown_allowed": st.slider("Drawdown מינימלי ל-BUY", -50, -5, -30),
        "reduce_vol": st.slider("Volatility ל-REDUCE", 30, 80, 50),
        "sell_score": st.slider("Score ל-SELL", 20, 70, 50),
        "sell_drawdown": st.slider("Drawdown ל-SELL", -80, -20, -45),
        "rsi_low": st.slider("RSI נמוך", 10, 40, 30),
        "rsi_high": st.slider("RSI גבוה", 60, 90, 72),
        "max_opp_vol": st.slider("מקסימום Volatility ל-Opportunistic", 35, 90, 70),
        "max_position_weight": st.slider("מקסימום משקל למניה", 8, 25, 16),
        "min_position_weight": st.slider("מינימום משקל למניה", 1, 8, 3),
        "min_relative_strength": st.slider("מינימום Relative Strength מול SPY", -25, 20, -15),
    }

if page == "📊 Research Lab":
    render_v52_recovery_reentry_lab()
elif page == "🧠 V51 Market State Machine Lab":
    render_v51_market_state_machine_lab()
elif page == "🚦 V50 Early Regime Detection Lab":
    render_v50_early_regime_lab()
elif page == "🧠 V49 Adaptive Exposure Lab":
    render_v49_adaptive_exposure_lab()

elif page == "🧠 V48 Regime Memory Lab":
    render_v48_regime_memory_lab()

elif page == "🧠 V47 Fear Intelligence Lab":
    render_v47_fear_intelligence_lab()

elif page == "🧠 V46 VIX Precision Lab":
    render_v46_vix_precision_lab()

elif page == "🧪 V45 Hybrid Core Lab":
    render_v41_testing_lab()

elif page == "🟢 Live Trading Center":
    render_v35_live_simulation()

elif page == "😨 Fear Intelligence Center":
    st.header("😨 Fear Intelligence Center")
    st.caption("מרכז ייעודי ל-VIX / Fear / Exposure. כאן רואים את שכבת הסיכון בנפרד מה-Research Lab.")
    render_v47_fear_intelligence_lab()

elif page == "🧬 Stock Taxonomy":
    render_v59_stock_taxonomy_center(globals().get("V57_FULL_DAILY_UNIVERSE", pd.DataFrame()))

elif page == "🇮🇱 Israel Watch":
    st.header("🇮🇱 Israel Watch — הכנה עתידית")
    st.info("הטאב הוכן לעתיד: כאן נוסיף מניות ישראליות, סקטורים מקומיים, שער דולר/שקל, נזילות, ותמחור עמלות מקומי. בשלב זה אין חיבור מסחר/נתונים ישראלי פעיל.")
    safe_dataframe(pd.DataFrame([
        {"Area": "Universe", "Status": "Planned", "Notes": "רשימת מניות ישראליות לפי סקטור"},
        {"Area": "Data", "Status": "Planned", "Notes": "מחירי ת״א + שער דולר/שקל"},
        {"Area": "Risk", "Status": "Planned", "Notes": "נזילות, פערי ספרד, חשיפה לשקל"},
    ]), width='stretch', hide_index=True)

elif page == "⚙️ Settings":
    st.header("⚙️ Settings / About")
    st.info("V64.8.10 בנויה כשכבת עבודה חיה מעל מנועי המחקר ההיסטוריים: Active Nasdaq leader floor, Technical Health, Nasdaq grace, Daily Command Center, Changes & Decisions, Trade Tickets, Universe/Watchlist, Memory/Export, Historical Daily Replay, Research Validation action cap, ו-Transaction Discipline.")
    st.write("קובץ זיכרון מקומי:")
    st.code(str(_v37_state_path()))
    st.write("איך לשחזר זיכרון: Live Trading Center → Portfolio Memory, או להשתמש ב־Live Trading Center → אתמול מול היום לייבוא והשוואה חכמה.")
    st.markdown("""
    **Historical Research Logic:**
    - ה־slider הישן של מקסימום סקטור % מטפל במשקל, לא בהכרח במספר מניות מאותה קטגוריה.
    - V61 אוכפת מגבלת קטגוריות בתוך מנוע הבחירה: למשל עד 3 Defense/Aerospace ועד 3 AI/Semis.
    - במצב Recovery/Risk-On המערכת מנסה לוודא שיש לפחות Mega Core אחת ו־AI/Semi אחת אם הן מספיק איכותיות.
    - נוספה טבלת Performance Attribution שמסבירה למה המודל פיגר/הוביל מול SPY/QQQ.
    """)

elif page == "📊 Stock Dashboard":
    render_stock_dashboard(ticker, period, interval, chart_type)

elif page == "🔎 Screener":
    st.header("🔎 USA Screener")
    st.write("הסריקה משתמשת ב־VIX Overlay כדי להעניש מעט מניות תנודתיות בתקופות לחץ.")
    if st.button("סרוק מניות", type="primary"):
        df = run_screener(current_vix)
        if not df.empty:
            adjusted_params, _ = apply_market_regime_overlay(params, 10, current_regime)
            df["Decision"], df["Decision Reason"] = zip(*df.apply(lambda r: decision_engine(r, adjusted_params), axis=1))
            st.session_state["screener_df"] = df
            safe_dataframe(df, width='stretch', hide_index=True)
            out = io.BytesIO()
            with pd.ExcelWriter(out, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Screener")
            out.seek(0)
            st.download_button("הורד Excel", out, "screener_v6.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        else:
            st.error("לא נמצאו נתונים.")

elif page == "🤖 Decision Portfolio":
    st.header("🤖 Decision Portfolio + VIX Overlay")
    amount = st.number_input("סכום השקעה בדולרים", min_value=1000, max_value=1_000_000, value=50_000, step=1000)
    min_stocks = st.slider("מינימום מניות", 5, 15, 8)
    max_stocks = st.slider("מקסימום מניות", min_stocks, 20, 10)
    max_sector = st.slider("מקסימום משקל לסקטור", 20, 50, 35)
    base_sat_weight = st.slider("Satellite בסיסי %", 0, 20, 10)

    adjusted_params, adjusted_sat_weight = apply_market_regime_overlay(params, base_sat_weight, current_regime)
    st.info(f"Market Regime: {current_regime.get('Regime')} | Risk Score: {current_regime.get('Risk Score')}. Satellite הותאם מ־{base_sat_weight}% ל־{adjusted_sat_weight}%.")

    if st.button("בנה תיק והפק המלצות", type="primary"):
        df = st.session_state.get("screener_df")
        if df is None:
            df = run_screener(current_vix)
            st.session_state["screener_df"] = df

        p, sector_df, sleeve_df, action_df, stats = build_portfolio(
            df, amount, min_stocks, max_stocks, max_sector,
            adjusted_sat_weight, adjusted_params, current_vix
        )
        if p.empty:
            st.error("לא ניתן לבנות תיק מהנתונים.")
        else:
            st.session_state["portfolio_df"] = p
            c1,c2,c3,c4 = st.columns(4)
            c1.metric("Weighted Score", stats["Weighted Score"])
            c2.metric("Volatility", f'{stats["Weighted Volatility %"]}%')
            c3.metric("Drawdown", f'{stats["Weighted Drawdown %"]}%')
            c4.metric("Satellite", f'{stats["Satellite %"]}%')

            st.subheader("💡 Action Panel")
            safe_dataframe(action_df, width='stretch', hide_index=True)

            st.subheader("📦 Portfolio")
            safe_dataframe(p, width='stretch', hide_index=True)

            fig = go.Figure(data=[go.Pie(labels=p["Ticker"], values=p["Weight %"], hole=0.45)])
            st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

            st.subheader("פיזור לפי סקטור")
            safe_dataframe(sector_df, width='stretch', hide_index=True)

            out = io.BytesIO()
            with pd.ExcelWriter(out, engine="openpyxl") as writer:
                p.to_excel(writer, index=False, sheet_name="Portfolio")
                action_df.to_excel(writer, index=False, sheet_name="Action Panel")
                sector_df.to_excel(writer, index=False, sheet_name="Sector Allocation")
                sleeve_df.to_excel(writer, index=False, sheet_name="Core Satellite")
                pd.DataFrame([stats]).to_excel(writer, index=False, sheet_name="Stats")
                pd.DataFrame([adjusted_params]).to_excel(writer, index=False, sheet_name="Adjusted Parameters")
            out.seek(0)
            st.download_button("הורד Portfolio Excel", out, "decision_portfolio_v6.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

elif page == "📉 Static Backtest":
    st.header("📉 Static Backtest — Multi-Period")
    st.write("בודק את התיק שנבנה היום כאילו הוחזק אחורה מול SPY ו־QQQ.")

    amount = st.number_input(
        "סכום התחלתי לבדיקה",
        min_value=1000,
        max_value=1_000_000,
        value=50_000,
        step=1000,
        key="bt_amount_static"
    )

    static_period = st.selectbox(
        "תקופת בדיקה Static",
        ["2y", "3y", "5y"],
        index=1
    )

    portfolio_df = st.session_state.get("portfolio_df")

    if portfolio_df is None:
        st.info("עדיין אין תיק בזיכרון. עבור קודם ל־Decision Portfolio ובנה תיק.")
    else:
        if st.button("הרץ Static Backtest", type="primary"):
            result, metrics = portfolio_backtest_static(
                portfolio_df,
                initial_amount=amount,
                period=static_period
            )

            if result.empty:
                st.error("לא ניתן להריץ Backtest.")
            else:
                fig = go.Figure()

                for col in [c for c in result.columns if c != "VIX"]:
                    fig.add_trace(
                        go.Scatter(
                            x=result.index,
                            y=result[col],
                            mode="lines",
                            name=col
                        )
                    )

                fig.update_layout(height=520)
                st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

                metrics_df = pd.DataFrame(metrics).T.reset_index().rename(
                    columns={"index": "Asset"}
                )
                safe_dataframe(metrics_df, width='stretch', hide_index=True)


elif page == "🧪 Walk‑Forward Backtest":
    st.header("🧪 Walk-Forward Backtest — Monthly Rebalance")
    st.write(
        "בדיקה דינמית: v10 Hybrid — בסיס v7, תוספת Momentum/RS רכה, "
        "Stop Loss מרוכך 14%, ו־Weekly Risk Check."
    )

    amount = st.number_input(
        "סכום התחלתי",
        min_value=1000,
        max_value=1_000_000,
        value=50_000,
        step=1000,
        key="wf_amount"
    )

    wf_period = st.selectbox(
        "תקופת בדיקה Walk-Forward",
        ["2y", "3y", "5y"],
        index=1
    )

    min_stocks_wf = st.slider("מינימום מניות", 5, 15, 8, key="wf_min")
    max_stocks_wf = st.slider("מקסימום מניות", min_stocks_wf, 20, 10, key="wf_max")
    sat_weight_wf = st.slider("Satellite בסיסי %", 0, 20, 10, key="wf_sat")

    if st.button("הרץ Walk-Forward חודשי", type="primary"):
        result, trades_df, metrics = walk_forward_backtest(
            initial_amount=amount,
            period=wf_period,
            rebalance="M",
            min_stocks=min_stocks_wf,
            max_stocks=max_stocks_wf,
            max_sector_weight=35,
            satellite_weight=sat_weight_wf
        )

        if result.empty:
            st.error("לא ניתן להריץ Walk-Forward Backtest.")
        else:
            st.markdown(
                "<h2 style='text-align:center;'>📈 Walk-Forward מול מדדים + VIX</h2>",
                unsafe_allow_html=True
            )

            fig = make_subplots(
                rows=2,
                cols=1,
                shared_xaxes=True,
                vertical_spacing=0.06,
                row_heights=[0.70, 0.30],
                subplot_titles=("Portfolio / SPY / QQQ", "VIX")
            )

            for col in [c for c in result.columns if c != "VIX"]:
                fig.add_trace(
                    go.Scatter(
                        x=result.index,
                        y=result[col],
                        mode="lines",
                        name=col
                    ),
                    row=1,
                    col=1
                )

            if "VIX" in result.columns:
                fig.add_trace(
                    go.Scatter(
                        x=result.index,
                        y=result["VIX"],
                        mode="lines",
                        name="VIX"
                    ),
                    row=2,
                    col=1
                )

            fig.update_layout(
                height=760,
                margin=dict(l=20, r=20, t=70, b=20)
            )

            st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

            st.subheader("📊 מדדי ביצוע")
            metrics_df = pd.DataFrame(metrics).T.reset_index().rename(
                columns={"index": "Asset"}
            )
            safe_dataframe(metrics_df, width='stretch', hide_index=True)

            st.subheader("🔄 היסטוריית Rebalance חודשית")
            safe_dataframe(trades_df, width='stretch', hide_index=True)

            out = io.BytesIO()

            with pd.ExcelWriter(out, engine="openpyxl") as writer:
                result.to_excel(writer, sheet_name="Walk Forward Values")
                metrics_df.to_excel(writer, index=False, sheet_name="Metrics")
                trades_df.to_excel(writer, index=False, sheet_name="Rebalance History")

            out.seek(0)

            st.download_button(
                "הורד Walk-Forward Excel",
                out,
                "walk_forward_multi_period.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

    st.markdown("---")
    st.subheader("🧪 בדיקת יציבות מהירה — 2 / 3 / 5 שנים")
    st.write(
        "מריץ Walk-Forward על שלוש תקופות ומציג טבלת השוואה אחת. "
        "שים לב: בדיקת 5 שנים עשויה לקחת זמן."
    )

    if st.button("השווה 2 / 3 / 5 שנים", type="secondary"):
        all_metrics = []

        for p_label in ["2y", "3y", "5y"]:
            with st.spinner(f"מריץ Walk-Forward לתקופה {p_label}..."):
                result_cmp, trades_cmp, metrics_cmp = walk_forward_backtest(
                    initial_amount=amount,
                    period=p_label,
                    rebalance="M",
                    min_stocks=min_stocks_wf,
                    max_stocks=max_stocks_wf,
                    max_sector_weight=35,
                    satellite_weight=sat_weight_wf
                )

                if metrics_cmp:
                    mdf = pd.DataFrame(metrics_cmp).T.reset_index().rename(
                        columns={"index": "Asset"}
                    )
                    mdf.insert(0, "Period", p_label)
                    all_metrics.append(mdf)

        if all_metrics:
            combined = pd.concat(all_metrics, ignore_index=True)
            safe_dataframe(combined, width='stretch', hide_index=True)

            out = io.BytesIO()

            with pd.ExcelWriter(out, engine="openpyxl") as writer:
                combined.to_excel(writer, index=False, sheet_name="Period Comparison")

            out.seek(0)

            st.download_button(
                "הורד השוואת תקופות Excel",
                out,
                "stability_test_2y_3y_5y.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        else:
            st.error("לא התקבלו נתונים להשוואת תקופות.")




elif page == "🚀 v15 Smart Selection":
    st.header("🚀 v15 Smart Selection Engine — בדיקה 2 / 3 / 5 שנים")
    st.write("משווה שלושה מנועים: ללא זיכרון, Persistence מלא, ו־Smart Selection ששומר רק מניות קיימות חזקות וממלא את היתר במועמדות הטובות ביותר.")

    amount_v15 = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v15_amount")
    min_stocks_v15 = st.slider("מינימום מניות", 5, 15, 8, key="v15_min")
    max_stocks_v15 = st.slider("מקסימום מניות", min_stocks_v15, 20, 10, key="v15_max")
    sat_weight_v15 = st.slider("Satellite בסיסי %", 0, 20, 10, key="v15_sat")

    st.markdown("---")
    st.subheader("הגדרות Smart Selection")
    smart_score = st.slider("Score מינימלי לשמירה חכמה", 55, 90, 70, key="v15_smart_score")
    smart_rs = st.slider("Relative Strength מינימלי לשמירה חכמה", -25, 15, -5, key="v15_smart_rs")
    smart_momentum = st.slider("Momentum מינימלי לשמירה חכמה", -10, 20, 0, key="v15_smart_mom")
    smart_max_pct = st.slider("מקסימום אחוז תיק שנשמר מ-Rebalance קודם", 20, 80, 50, key="v15_max_pct")
    smart_rank = st.slider("דירוג מקסימלי לשמירת מניה קיימת", 10, 45, 25, key="v15_rank")

    run_periods = ["2y", "3y", "5y"]
    modes = ["No Persistence", "Full Persistence", "Smart Selection"]

    if st.button("הרץ v15 על 2 / 3 / 5 שנים", type="primary"):
        all_summaries = []
        all_rebalances = []
        all_stops = []
        results_store = {}

        for p_label in run_periods:
            for mode in modes:
                with st.spinner(f"מריץ {mode} לתקופה {p_label}..."):
                    result, reb, stops, metrics, summary = walk_forward_smart_selection_v15(
                        initial_amount=amount_v15,
                        period=p_label,
                        rebalance="M",
                        min_stocks=min_stocks_v15,
                        max_stocks=max_stocks_v15,
                        max_sector_weight=35,
                        satellite_weight=sat_weight_v15,
                        selection_mode=mode,
                        persist_score=65,
                        persist_rs=-10,
                        smart_score=smart_score,
                        smart_rs=smart_rs,
                        smart_momentum=smart_momentum,
                        smart_max_persist_pct=smart_max_pct,
                        smart_max_rank=smart_rank,
                        stop_loss_threshold=0.14
                    )
                    if summary:
                        all_summaries.append(summary)
                    if not reb.empty:
                        all_rebalances.append(reb)
                    if not stops.empty:
                        all_stops.append(stops)
                    if not result.empty:
                        results_store[(p_label, mode)] = result

        if not all_summaries:
            st.error("לא התקבלו מספיק נתונים להרצת v15.")
        else:
            comparison = pd.DataFrame(all_summaries)
            st.subheader("📊 השוואת ביצועים — 2 / 3 / 5 שנים")
            safe_dataframe(comparison, width='stretch', hide_index=True)

            st.subheader("📈 גרף לפי תקופה")
            chart_period = st.selectbox("בחר תקופה להצגה בגרף", run_periods, index=0, key="v15_chart_period")
            fig = go.Figure()
            for mode in modes:
                r = results_store.get((chart_period, mode))
                if r is not None and not r.empty and mode in r.columns:
                    fig.add_trace(go.Scatter(x=r.index, y=r[mode], mode="lines", name=mode))
            base_r = results_store.get((chart_period, "No Persistence"))
            if base_r is not None and not base_r.empty:
                if "SPY" in base_r.columns:
                    fig.add_trace(go.Scatter(x=base_r.index, y=base_r["SPY"], mode="lines", name="SPY"))
                if "QQQ" in base_r.columns:
                    fig.add_trace(go.Scatter(x=base_r.index, y=base_r["QQQ"], mode="lines", name="QQQ"))
            fig.update_layout(height=620, title=f"v15 Smart Selection — {chart_period}")
            st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

            reb_all = pd.concat(all_rebalances, ignore_index=True) if all_rebalances else pd.DataFrame()
            stops_all = pd.concat(all_stops, ignore_index=True) if all_stops else pd.DataFrame()

            st.subheader("🔄 Rebalance Log")
            safe_dataframe(reb_all, width='stretch', hide_index=True)

            st.subheader("🛑 Stop Loss Log")
            safe_dataframe(stops_all, width='stretch', hide_index=True)

            out = io.BytesIO()
            with pd.ExcelWriter(out, engine="openpyxl") as writer:
                comparison.to_excel(writer, index=False, sheet_name="V15 Comparison")
                if not reb_all.empty:
                    reb_all.to_excel(writer, index=False, sheet_name="Rebalance Log")
                if not stops_all.empty:
                    stops_all.to_excel(writer, index=False, sheet_name="Stop Loss Log")
                for (p_label, mode), r in results_store.items():
                    sheet = (p_label + " " + mode).replace("Persistence", "Persist")[:31]
                    r.to_excel(writer, sheet_name=sheet)
            out.seek(0)
            st.download_button(
                "הורד Excel v15",
                out,
                "v15_smart_selection_2y_3y_5y.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )


elif page == "🔄 v34.1 Precision on v33":
    st.header("💰 v34.1 — Precision Layer on v33")
    st.success("חדש: v33 כבסיס + Micro Warning עדין ל־90% + Acceleration ל־80% + Event-Based Rebalance + VIX מתחת לגרף.")
    st.write("המטרה: לבדוק האם החזקת מזומן בתקופות חלשות משפרת Drawdown/Sharpe בלי לפגוע יותר מדי בתשואה.")

    amount_v19 = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v19_amount")
    periods_v19 = st.multiselect(
        "תקופות בדיקה",
        ["2y", "3y", "5y", "2015-2020", "2018-2020"],
        default=["2015-2020", "2018-2020"],
        key="v19_periods_hist"
    )
    st.caption("2015-2020 = 2015-01-01 עד 2020-12-31 | 2018-2020 = 2018-01-01 עד 2020-12-31")
    c1, c2, c3, c4 = st.columns(4)
    min_stocks_v19 = c1.slider("מינימום מניות", 5, 15, 8, key="v19_min")
    max_stocks_v19 = c2.slider("מקסימום מניות", min_stocks_v19, 20, 8, key="v19_max")
    sat_weight_v19 = c3.slider("Satellite בסיסי %", 0, 20, 10, key="v19_sat")
    stop_v19 = c4.slider("Stop Loss", 0.08, 0.25, 0.14, step=0.01, key="v19_stop")

    st.markdown("#### 🧠 הגדרות ML")
    m1, m2, m3, m4 = st.columns(4)
    ml_threshold = m1.slider("סף ML Prob מינימלי", 0.35, 0.70, 0.50, step=0.01, key="v19_ml_threshold")
    min_train_samples = m2.slider("מינימום עסקאות לאימון RF", 15, 120, 35, step=5, key="v19_min_train")
    use_sklearn = m3.checkbox("הפעל RandomForest אם מותקן sklearn", value=True, key="v19_use_sklearn")
    compare_v18 = m4.checkbox("השווה מול v17 Turnover Control", value=True, key="v19_compare")

    st.markdown("#### 🔬 הגדרות Debug / Training")
    d1, d2, d3, d4 = st.columns(4)
    train_window_days = d1.slider("חלון אימון Rolling ימים", 180, 900, 540, step=30, key="v191_train_window")
    success_threshold = d2.slider("Label הצלחה מעל %", 0.0, 10.0, 4.0, step=0.5, key="v191_success")
    failure_threshold = d3.slider("Label כישלון מתחת %", -10.0, 0.0, -4.0, step=0.5, key="v191_failure")
    show_full_debug = d4.checkbox("הצג Debug מלא", value=True, key="v191_show_debug")

    st.markdown("#### ⚙️ הגדרות שמירת מניות")
    p1, p2, p3 = st.columns(3)
    smart_score_v19 = p1.slider("Score מינימלי לשימור", 55, 85, 65, key="v19_smart_score")
    smart_pct_v19 = p2.slider("מקסימום Persistence מהתיק %", 30, 90, 80, key="v19_smart_pct")
    smart_rank_v19 = p3.slider("שמירה אם עדיין עד Rank", 15, 70, 45, key="v19_smart_rank")

    st.markdown("#### 🧪 בדיקת גודל תיק")
    run_size_test = st.checkbox("הרץ גם בדיקת 6 / 8 / 10 מניות", value=True, key="v25_run_size_test")
    size_test_values_text = st.text_input("גדלי תיק לבדיקה", "6,8,10", key="v25_sizes")
    st.caption("ברירת המחדל להרצה הראשית היא 8 מניות; בדיקת הגודל משווה 6 / 8 / 10.")
    try:
        portfolio_sizes_v25 = sorted({int(x.strip()) for x in size_test_values_text.split(",") if x.strip()})
    except Exception:
        portfolio_sizes_v25 = [6, 8, 10]

    SECTOR_MAP = {
        # Technology / Semiconductors / Software
        "AAPL":"Technology", "MSFT":"Technology", "NVDA":"Semiconductors", "AVGO":"Semiconductors", "AMD":"Semiconductors",
        "INTC":"Semiconductors", "QCOM":"Semiconductors", "TXN":"Semiconductors", "AMAT":"Semiconductors", "LRCX":"Semiconductors",
        "KLAC":"Semiconductors", "MU":"Semiconductors", "MRVL":"Semiconductors", "ADI":"Semiconductors", "NXPI":"Semiconductors",
        "ARM":"Semiconductors", "SMCI":"Hardware/AI Infrastructure",
        "ADBE":"Software", "CRM":"Software", "NOW":"Software", "ORCL":"Software", "INTU":"Software", "SNOW":"Software/Cloud Data",
        "DDOG":"Software/Cloud Data", "MDB":"Software/Cloud Data", "PANW":"Cybersecurity", "CRWD":"Cybersecurity", "NET":"Software/Cloud Data",
        "SNPS":"Software", "CDNS":"Software",
        # Communication / Consumer internet
        "GOOGL":"Communication Services", "META":"Communication Services", "NFLX":"Communication Services",
        # Consumer
        "AMZN":"Consumer Cyclical", "TSLA":"Consumer Cyclical", "HD":"Consumer Cyclical", "LOW":"Consumer Cyclical", "BKNG":"Consumer Cyclical",
        "MAR":"Consumer Cyclical", "SBUX":"Consumer Cyclical", "MCD":"Consumer Defensive", "COST":"Consumer Defensive",
        "WMT":"Consumer Defensive", "PG":"Consumer Defensive", "PEP":"Consumer Defensive", "KO":"Consumer Defensive", "PM":"Consumer Defensive",
        # Healthcare
        "LLY":"Healthcare", "UNH":"Healthcare", "MRK":"Healthcare", "ABBV":"Healthcare", "TMO":"Healthcare", "DHR":"Healthcare",
        "AMGN":"Healthcare", "PFE":"Healthcare", "ISRG":"Healthcare", "SYK":"Healthcare", "REGN":"Healthcare", "VRTX":"Healthcare", "GILD":"Healthcare",
        # Financials
        "JPM":"Financials", "V":"Financials", "MA":"Financials", "BRK-B":"Financials", "BAC":"Financials", "GS":"Financials",
        "AXP":"Financials", "BLK":"Financials", "SPGI":"Financials",
        # Industrials / Defense
        "GE":"Industrials", "CAT":"Industrials", "HON":"Industrials", "UNP":"Industrials", "CSX":"Industrials",
        "LMT":"Defense/Aerospace", "RTX":"Defense/Aerospace", "NOC":"Defense/Aerospace", "GD":"Defense/Aerospace", "BA":"Defense/Aerospace",
        "HWM":"Defense/Aerospace", "TDG":"Defense/Aerospace", "TXT":"Defense/Aerospace", "LHX":"Defense/Aerospace",
        # Energy / Utilities / REIT
        "XOM":"Energy", "CVX":"Energy", "EQT":"Energy", "NEE":"Utilities", "LIN":"Materials", "PLD":"Real Estate",
        # Opportunistic / special
        "PLTR":"Software/AI", "SHOP":"Consumer/Software", "MELI":"Consumer Cyclical", "UBER":"Consumer/Platform",
    }

    def _sector_for_ticker(ticker: str) -> str:
        t = str(ticker).strip().upper()
        return SECTOR_MAP.get(t, "Other/Unknown")

    def _v19_simple_attribution(rebalance_df, period, initial_amount):
        if rebalance_df is None or rebalance_df.empty:
            return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        prices = download_prices(UNIVERSE + ["SPY", "QQQ"], period=period)
        if prices.empty:
            return pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        rows = []
        rb = rebalance_df.sort_values("Date").reset_index(drop=True)
        for i, r in rb.iterrows():
            start = r["Date"]
            end = rb.loc[i + 1, "Date"] if i + 1 < len(rb) else prices.index.max()
            tickers = [t.strip() for t in str(r.get("Tickers", "")).split(",") if t.strip()]
            for t in tickers:
                if t not in prices.columns:
                    continue
                s = prices[t].dropna()
                s = s[(s.index >= start) & (s.index <= end)]
                if len(s) < 2 or s.iloc[0] == 0:
                    continue
                ret = (s.iloc[-1] / s.iloc[0] - 1) * 100
                bucket = "Defense" if t in DEFENSE_AEROSPACE else ("Opportunistic/Growth" if t in OPPORTUNISTIC_GROWTH else ("Nasdaq100" if t in NASDAQ100 else "S&P500/Core"))
                rows.append({"Period": period, "Mode": r.get("Mode"), "Ticker": t, "Sector": _sector_for_ticker(t), "Bucket": bucket, "Entry Date": start, "Exit Date": end, "Holding Return %": round(ret, 2), "Approx Contribution %": round(ret / max(len(tickers), 1), 3)})
        raw = pd.DataFrame(rows)
        if raw.empty:
            return raw, pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        ticker_att = raw.groupby(["Period", "Mode", "Ticker", "Sector", "Bucket"], as_index=False).agg(
            Occurrences=("Ticker", "count"),
            Avg_Holding_Return_Pct=("Holding Return %", "mean"),
            Total_Approx_Contribution_Pct=("Approx Contribution %", "sum")
        ).sort_values(["Period", "Mode", "Total_Approx_Contribution_Pct"], ascending=[True, True, False])
        bucket_att = raw.groupby(["Period", "Mode", "Bucket"], as_index=False).agg(
            Occurrences=("Ticker", "count"),
            Avg_Holding_Return_Pct=("Holding Return %", "mean"),
            Total_Approx_Contribution_Pct=("Approx Contribution %", "sum")
        ).sort_values(["Period", "Mode", "Total_Approx_Contribution_Pct"], ascending=[True, True, False])
        sector_att = raw.groupby(["Period", "Mode", "Sector"], as_index=False).agg(
            Occurrences=("Ticker", "count"),
            Unique_Tickers=("Ticker", "nunique"),
            Win_Rate_Pct=("Holding Return %", lambda x: round((x > 0).mean() * 100, 1)),
            Avg_Holding_Return_Pct=("Holding Return %", "mean"),
            Median_Holding_Return_Pct=("Holding Return %", "median"),
            Total_Approx_Contribution_Pct=("Approx Contribution %", "sum")
        ).sort_values(["Period", "Mode", "Total_Approx_Contribution_Pct"], ascending=[True, True, False])
        # Helpful diagnostic: many trades with weak/negative contribution = noisy sector.
        sector_att["Contribution_per_Occurrence"] = (sector_att["Total_Approx_Contribution_Pct"] / sector_att["Occurrences"].replace(0, np.nan)).round(3)
        return raw, ticker_att, bucket_att, sector_att

    def _parse_ticker_list(text):
        if pd.isna(text) or text is None:
            return []
        return [x.strip() for x in str(text).split(",") if x.strip()]

    def _future_return(prices, ticker, start_date, days):
        """Forward return from the first available price on/after start_date to <= start_date+days."""
        try:
            if prices is None or prices.empty or ticker not in prices.columns:
                return np.nan
            start_ts = pd.to_datetime(start_date)
            end_ts = start_ts + pd.Timedelta(days=int(days))
            s = prices[ticker].dropna()
            s = s[(s.index >= start_ts) & (s.index <= end_ts)]
            if len(s) < 2 or s.iloc[0] == 0:
                return np.nan
            return float((s.iloc[-1] / s.iloc[0] - 1) * 100)
        except Exception:
            return np.nan

    def _bucket_for_ticker(t):
        return "Defense" if t in DEFENSE_AEROSPACE else ("Opportunistic/Growth" if t in OPPORTUNISTIC_GROWTH else ("Nasdaq100" if t in NASDAQ100 else "S&P500/Core"))

    def _build_decision_audit(rebalance_df, candidate_df, attribution_raw_df, stops_df, period):
        """v26 Decision Audit + Mistake Analyzer.
        Adds 60D/90D hindsight for every BUY/SELL, plus replacement-pair diagnostics.
        """
        if rebalance_df is None or rebalance_df.empty:
            return pd.DataFrame(), pd.DataFrame()
        try:
            prices = download_prices(UNIVERSE + ["SPY", "QQQ"], period=period)
        except Exception:
            prices = pd.DataFrame()
        rb = rebalance_df.copy()
        rb = rb[rb.get("Period", period).astype(str).eq(str(period))] if "Period" in rb.columns else rb
        rb = rb.sort_values("Date").reset_index(drop=True)
        rows = []
        cand = candidate_df.copy() if candidate_df is not None and not candidate_df.empty else pd.DataFrame()
        att = attribution_raw_df.copy() if attribution_raw_df is not None and not attribution_raw_df.empty else pd.DataFrame()
        stops = stops_df.copy() if stops_df is not None and not stops_df.empty else pd.DataFrame()

        for i, r in rb.iterrows():
            date = r.get("Date")
            mode = r.get("Mode")
            tickers_now = _parse_ticker_list(r.get("Tickers", ""))
            added = _parse_ticker_list(r.get("Added Tickers", ""))
            removed = _parse_ticker_list(r.get("Removed Tickers", ""))
            if not added and i == 0:
                added = tickers_now
            next_date = rb.loc[i + 1, "Date"] if i + 1 < len(rb) else (prices.index.max() if not prices.empty else date)

            # Pair-level replacement reference: compare average future return of added vs removed.
            added_60 = [ _future_return(prices, t, date, 60) for t in added ]
            removed_60 = [ _future_return(prices, t, date, 60) for t in removed ]
            added_90 = [ _future_return(prices, t, date, 90) for t in added ]
            removed_90 = [ _future_return(prices, t, date, 90) for t in removed ]
            avg_added_60 = np.nanmean(added_60) if len([x for x in added_60 if pd.notna(x)]) else np.nan
            avg_removed_60 = np.nanmean(removed_60) if len([x for x in removed_60 if pd.notna(x)]) else np.nan
            avg_added_90 = np.nanmean(added_90) if len([x for x in added_90 if pd.notna(x)]) else np.nan
            avg_removed_90 = np.nanmean(removed_90) if len([x for x in removed_90 if pd.notna(x)]) else np.nan
            replacement_error_60 = (avg_removed_60 - avg_added_60) if pd.notna(avg_removed_60) and pd.notna(avg_added_60) else np.nan
            replacement_error_90 = (avg_removed_90 - avg_added_90) if pd.notna(avg_removed_90) and pd.notna(avg_added_90) else np.nan

            # BUY rows
            for t in added:
                c_row = pd.DataFrame()
                if not cand.empty and "Ticker" in cand.columns:
                    cd = cand[cand["Ticker"].astype(str).str.upper().eq(t.upper())]
                    if "Date" in cd.columns:
                        cd = cd[cd["Date"].astype(str).eq(str(date))]
                    if not cd.empty:
                        c_row = cd.head(1)
                reason = "Initial/Added position"
                if not c_row.empty:
                    reason = str(c_row.iloc[0].get("Decision Explanation", reason))
                hold_ret = np.nan
                if not att.empty and {"Ticker","Entry Date","Holding Return %"}.issubset(att.columns):
                    a = att[(att["Ticker"].astype(str).str.upper()==t.upper()) & (att["Entry Date"].astype(str)==str(date))]
                    if not a.empty:
                        hold_ret = safe_number(a.iloc[0].get("Holding Return %"), np.nan)
                ret60 = _future_return(prices, t, date, 60)
                ret90 = _future_return(prices, t, date, 90)
                min_forward = np.nanmin([ret60, ret90]) if any(pd.notna(x) for x in [ret60, ret90]) else np.nan
                max_forward = np.nanmax([ret60, ret90]) if any(pd.notna(x) for x in [ret60, ret90]) else np.nan
                outcome = "Neutral/Unknown"
                if pd.notna(min_forward) and min_forward < -5:
                    outcome = "Bad Buy"
                elif pd.notna(max_forward) and max_forward > 5:
                    outcome = "Good Buy"
                elif pd.notna(hold_ret):
                    outcome = "Good Buy" if hold_ret > 2 else ("Bad Buy" if hold_ret < -2 else "Neutral Buy")
                rows.append({
                    "Period": period, "Mode": mode, "Date": date, "Action": "BUY", "Ticker": t,
                    "Sector": _sector_for_ticker(t), "Bucket": _bucket_for_ticker(t),
                    "Reason": reason,
                    "Candidate Rank": c_row.iloc[0].get("Candidate Rank") if not c_row.empty else None,
                    "Final Score": c_row.iloc[0].get("v24 Final Score") if not c_row.empty else None,
                    "ML Prob": c_row.iloc[0].get("ML Prob") if not c_row.empty else None,
                    "Momentum Score": c_row.iloc[0].get("Momentum Score") if not c_row.empty else None,
                    "Sector Notes": c_row.iloc[0].get("Sector Decision Notes") if not c_row.empty else None,
                    "Hindsight Return %": round(hold_ret,2) if pd.notna(hold_ret) else None,
                    "Forward Return 60D %": round(ret60,2) if pd.notna(ret60) else None,
                    "Forward Return 90D %": round(ret90,2) if pd.notna(ret90) else None,
                    "Replacement Error 60D %": round(replacement_error_60,2) if pd.notna(replacement_error_60) else None,
                    "Replacement Error 90D %": round(replacement_error_90,2) if pd.notna(replacement_error_90) else None,
                    "Audit Outcome": outcome,
                })

            # SELL rows
            for t in removed:
                stop_hit = False
                if not stops.empty and {"Ticker","Date"}.issubset(stops.columns):
                    ss = stops[(stops["Ticker"].astype(str).str.upper()==t.upper())]
                    if not ss.empty:
                        stop_hit = any(pd.to_datetime(ss["Date"], errors="coerce").dt.date == pd.to_datetime(date).date())
                post_ret_next = np.nan
                if not prices.empty and t in prices.columns:
                    s2 = prices[t].dropna()
                    s2 = s2[(s2.index >= pd.to_datetime(date)) & (s2.index <= pd.to_datetime(next_date))]
                    if len(s2) >= 2 and s2.iloc[0] != 0:
                        post_ret_next = (s2.iloc[-1] / s2.iloc[0] - 1) * 100
                ret60 = _future_return(prices, t, date, 60)
                ret90 = _future_return(prices, t, date, 90)
                max_forward = np.nanmax([ret60, ret90]) if any(pd.notna(x) for x in [ret60, ret90]) else np.nan
                min_forward = np.nanmin([ret60, ret90]) if any(pd.notna(x) for x in [ret60, ret90]) else np.nan
                reason = "Stop Loss" if stop_hit else "Removed at rebalance / replaced by stronger candidates"
                outcome = "Neutral/Unknown"
                if pd.notna(max_forward) and max_forward > 5:
                    outcome = "Sold Too Early"
                elif pd.notna(min_forward) and min_forward < -5:
                    outcome = "Good Sell"
                elif pd.notna(post_ret_next):
                    outcome = "Sold Too Early" if post_ret_next > 5 else ("Good Sell" if post_ret_next < -5 else "Neutral Sell")
                rows.append({
                    "Period": period, "Mode": mode, "Date": date, "Action": "SELL", "Ticker": t,
                    "Sector": _sector_for_ticker(t), "Bucket": _bucket_for_ticker(t),
                    "Reason": reason,
                    "Candidate Rank": None, "Final Score": None, "ML Prob": None, "Momentum Score": None, "Sector Notes": None,
                    "Hindsight Return %": round(post_ret_next,2) if pd.notna(post_ret_next) else None,
                    "Forward Return 60D %": round(ret60,2) if pd.notna(ret60) else None,
                    "Forward Return 90D %": round(ret90,2) if pd.notna(ret90) else None,
                    "Replacement Error 60D %": round(replacement_error_60,2) if pd.notna(replacement_error_60) else None,
                    "Replacement Error 90D %": round(replacement_error_90,2) if pd.notna(replacement_error_90) else None,
                    "Audit Outcome": outcome,
                })

        audit = pd.DataFrame(rows)
        if audit.empty:
            return audit, pd.DataFrame()
        # Impact: positive number = cost / missed opportunity; negative = good defensive action.
        def impact(row):
            vals = [safe_number(row.get("Forward Return 60D %"), np.nan), safe_number(row.get("Forward Return 90D %"), np.nan)]
            vals = [v for v in vals if pd.notna(v)]
            if not vals:
                return np.nan
            if row.get("Audit Outcome") == "Sold Too Early":
                return max(vals)
            if row.get("Audit Outcome") == "Bad Buy":
                return min(vals)
            if row.get("Audit Outcome") == "Good Sell":
                return min(vals)
            if row.get("Audit Outcome") == "Good Buy":
                return max(vals)
            return np.nan
        audit["Mistake/Decision Impact %"] = audit.apply(impact, axis=1).round(2)
        audit["Critical Mistake"] = audit["Audit Outcome"].isin(["Sold Too Early", "Bad Buy"])
        err_summary = audit.groupby(["Period", "Mode", "Action", "Audit Outcome"], dropna=False).agg(
            Count=("Ticker", "count"),
            Avg_Hindsight_Return=("Hindsight Return %", "mean"),
            Avg_60D=("Forward Return 60D %", "mean"),
            Avg_90D=("Forward Return 90D %", "mean"),
            Total_Impact=("Mistake/Decision Impact %", "sum")
        ).reset_index()
        for col in ["Avg_Hindsight_Return", "Avg_60D", "Avg_90D", "Total_Impact"]:
            err_summary[col] = err_summary[col].round(2)
        return audit, err_summary

    def _build_mistake_impact(audit_df):
        if audit_df is None or audit_df.empty:
            return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        df = audit_df.copy()
        crit = df[df["Audit Outcome"].isin(["Sold Too Early", "Bad Buy"])].copy()
        if crit.empty:
            return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        by_type = crit.groupby(["Period", "Mode", "Audit Outcome"], as_index=False).agg(
            Count=("Ticker", "count"),
            Avg_Impact=("Mistake/Decision Impact %", "mean"),
            Total_Impact=("Mistake/Decision Impact %", "sum"),
        )
        by_sector = crit.groupby(["Period", "Mode", "Sector", "Audit Outcome"], as_index=False).agg(
            Count=("Ticker", "count"),
            Avg_Impact=("Mistake/Decision Impact %", "mean"),
            Total_Impact=("Mistake/Decision Impact %", "sum"),
        )
        by_ticker = crit.groupby(["Period", "Mode", "Ticker", "Sector", "Audit Outcome"], as_index=False).agg(
            Count=("Ticker", "count"),
            Avg_Impact=("Mistake/Decision Impact %", "mean"),
            Total_Impact=("Mistake/Decision Impact %", "sum"),
        )
        for d in [by_type, by_sector, by_ticker]:
            for c in ["Avg_Impact", "Total_Impact"]:
                if c in d.columns:
                    d[c] = d[c].round(2)
        return by_type.sort_values("Total_Impact", ascending=False), by_sector.sort_values("Total_Impact", ascending=False), by_ticker.sort_values("Total_Impact", ascending=False)

    if st.button("הרץ v34.1 Precision on v33", type="primary"):
        all_results, all_summary, all_rb, all_stops, all_vix, all_train, all_candidates = [], [], [], [], [], [], []
        all_att_raw, all_att_ticker, all_att_bucket, all_att_sector = [], [], [], []
        all_audit, all_audit_summary = [], []
        size_summary_rows = []

        for p_label in periods_v19:
            if compare_v18:
                with st.spinner(f"מריץ v17 Turnover Control — {p_label}..."):
                    res0, rb0, st0, vx0, met0, sum0 = walk_forward_vix_adaptive_v17(
                        initial_amount=amount_v19, period=p_label, rebalance="M",
                        min_stocks=min_stocks_v19, max_stocks=max_stocks_v19,
                        satellite_weight=sat_weight_v19,
                        selection_mode="v17 Turnover Control",
                        smart_score=smart_score_v19, smart_rs=-10, smart_momentum=-2,
                        smart_max_persist_pct=smart_pct_v19, smart_max_rank=smart_rank_v19,
                        stop_loss_threshold=stop_v19,
                    )
                    all_results.append({"Period": p_label, "Mode": "v17 Turnover Control", "Result": res0}); all_summary.append(sum0); all_rb.append(rb0); all_stops.append(st0); all_vix.append(vx0)
                    raw0, tick0, buck0, sec0 = _v19_simple_attribution(rb0, p_label, amount_v19)
                    all_att_raw.append(raw0); all_att_ticker.append(tick0); all_att_bucket.append(buck0); all_att_sector.append(sec0)

            with st.spinner(f"מריץ v34.1 Precision on v33 — {p_label}..."):
                res, rb, stops, vixdf, train_df, cand_df, metrics, summary = walk_forward_v19_ml_selection(
                    initial_amount=amount_v19, period=p_label, rebalance="M",
                    min_stocks=min_stocks_v19, max_stocks=max_stocks_v19,
                    satellite_weight=sat_weight_v19,
                    selection_mode="v34.1 Precision on v33",
                    stop_loss_threshold=stop_v19,
                    ml_threshold=ml_threshold,
                    min_train_samples=min_train_samples,
                    use_sklearn=use_sklearn,
                    train_window_days=train_window_days,
                    success_threshold=success_threshold,
                    failure_threshold=failure_threshold,
                    smart_score=smart_score_v19,
                    smart_max_persist_pct=smart_pct_v19,
                    smart_max_rank=smart_rank_v19,
                )
                all_results.append({"Period": p_label, "Mode": "v34.1 Precision on v33", "Result": res}); all_summary.append(summary); all_rb.append(rb); all_stops.append(stops); all_vix.append(vixdf); all_train.append(train_df); all_candidates.append(cand_df)
                raw, tick, buck, sec = _v19_simple_attribution(rb, p_label, amount_v19)
                all_att_raw.append(raw); all_att_ticker.append(tick); all_att_bucket.append(buck); all_att_sector.append(sec)

        summary_df = pd.DataFrame(all_summary)
        rb_all = pd.concat([x for x in all_rb if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in all_rb) else pd.DataFrame()
        stops_all = pd.concat([x for x in all_stops if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in all_stops) else pd.DataFrame()
        vix_all = pd.concat([x for x in all_vix if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in all_vix) else pd.DataFrame()
        train_all = pd.concat([x for x in all_train if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in all_train) else pd.DataFrame()
        candidates_all = pd.concat([x for x in all_candidates if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in all_candidates) else pd.DataFrame()
        att_raw_all = pd.concat([x for x in all_att_raw if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in all_att_raw) else pd.DataFrame()
        att_ticker_all = pd.concat([x for x in all_att_ticker if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in all_att_ticker) else pd.DataFrame()
        att_bucket_all = pd.concat([x for x in all_att_bucket if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in all_att_bucket) else pd.DataFrame()
        att_sector_all = pd.concat([x for x in all_att_sector if x is not None and not x.empty], ignore_index=True) if any(x is not None and not x.empty for x in all_att_sector) else pd.DataFrame()

        # Build decision audit after all data is collected.
        if not rb_all.empty:
            for p_label in periods_v19:
                for mode_name in rb_all["Mode"].dropna().unique().tolist() if "Mode" in rb_all.columns else []:
                    rb_sub = rb_all[(rb_all.get("Period", p_label).astype(str) == str(p_label)) & (rb_all["Mode"].astype(str) == str(mode_name))] if "Period" in rb_all.columns else rb_all[rb_all["Mode"].astype(str) == str(mode_name)]
                    cand_sub = candidates_all[(candidates_all.get("Period", p_label).astype(str) == str(p_label))] if not candidates_all.empty and "Period" in candidates_all.columns else pd.DataFrame()
                    att_sub = att_raw_all[(att_raw_all.get("Period", p_label).astype(str) == str(p_label)) & (att_raw_all.get("Mode", mode_name).astype(str) == str(mode_name))] if not att_raw_all.empty and {"Period","Mode"}.issubset(att_raw_all.columns) else pd.DataFrame()
                    stop_sub = stops_all[(stops_all.get("Period", p_label).astype(str) == str(p_label)) & (stops_all.get("Mode", mode_name).astype(str) == str(mode_name))] if not stops_all.empty and {"Period","Mode"}.issubset(stops_all.columns) else pd.DataFrame()
                    aud, aud_sum = _build_decision_audit(rb_sub, cand_sub, att_sub, stop_sub, p_label)
                    if not aud.empty: all_audit.append(aud)
                    if not aud_sum.empty: all_audit_summary.append(aud_sum)
        audit_all = pd.concat(all_audit, ignore_index=True) if all_audit else pd.DataFrame()
        audit_summary_all = pd.concat(all_audit_summary, ignore_index=True) if all_audit_summary else pd.DataFrame()
        mistake_type_all, mistake_sector_all, mistake_ticker_all = _build_mistake_impact(audit_all)

        st.subheader("📊 טבלת השוואה v34.1")
        safe_dataframe(summary_df, width='stretch', hide_index=True)

        st.subheader("📈 גרף לפי תקופה + VIX")
        chart_period = st.selectbox("בחר תקופה להצגת גרף", periods_v19, key="v19_chart_period")

        # v28.1: main portfolio/benchmarks chart + VIX panel on the same time axis.
        fig = make_subplots(
            rows=2,
            cols=1,
            shared_xaxes=True,
            vertical_spacing=0.06,
            row_heights=[0.72, 0.28],
            subplot_titles=(f"Portfolio / SPY / QQQ — {chart_period}", "VIX")
        )
        matching_results = [x for x in all_results if x.get("Period") == chart_period]
        plotted_names = set()
        vix_plotted = False

        for item in matching_results:
            res = item.get("Result")
            if res is None or res.empty:
                continue
            for col in [c for c in res.columns if c not in ["VIX", "SPY", "QQQ"]]:
                # Avoid duplicate names only within the selected period.
                if col not in plotted_names:
                    fig.add_trace(go.Scatter(x=res.index, y=res[col], mode="lines", name=col), row=1, col=1)
                    plotted_names.add(col)

        # Add benchmarks and VIX from the first matching result for the selected period.
        for item in matching_results:
            res = item.get("Result")
            if res is not None and not res.empty and "SPY" in res.columns:
                fig.add_trace(go.Scatter(x=res.index, y=res["SPY"], mode="lines", name="SPY"), row=1, col=1)
                if "QQQ" in res.columns:
                    fig.add_trace(go.Scatter(x=res.index, y=res["QQQ"], mode="lines", name="QQQ"), row=1, col=1)
                if "VIX" in res.columns:
                    fig.add_trace(go.Scatter(x=res.index, y=res["VIX"], mode="lines", name="VIX"), row=2, col=1)
                    vix_plotted = True
                break

        if not vix_plotted:
            # Fallback: try to use any available result that contains VIX.
            for item in matching_results:
                res = item.get("Result")
                if res is not None and not res.empty and "VIX" in res.columns:
                    fig.add_trace(go.Scatter(x=res.index, y=res["VIX"], mode="lines", name="VIX"), row=2, col=1)
                    break

        fig.update_layout(
            height=760,
            title=f"v28.1 Rotation Engine + VIX — {chart_period}",
            margin=dict(l=20, r=20, t=70, b=20),
            legend=dict(orientation="v")
        )
        fig.update_yaxes(title_text="Portfolio Value", row=1, col=1)
        fig.update_yaxes(title_text="VIX", row=2, col=1)
        st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

        st.subheader("🔍 Decision Audit — כל קנייה/מכירה + בדיקת איכות בדיעבד")
        if audit_all.empty:
            st.info("אין עדיין נתוני Audit להצגה.")
        else:
            ac1, ac2, ac3 = st.columns(3)
            audit_period = ac1.selectbox("תקופה ל־Audit", periods_v19, key="v25_audit_period")
            audit_action = ac2.selectbox("פעולה", ["ALL", "BUY", "SELL"], key="v25_audit_action")
            audit_focus = ac3.text_input("טיקר / סקטור לחיפוש", "", key="v25_audit_focus").strip().upper()
            aud_view = audit_all[audit_all["Period"].astype(str).eq(str(audit_period))].copy()
            if audit_action != "ALL":
                aud_view = aud_view[aud_view["Action"].astype(str).eq(audit_action)]
            if audit_focus:
                mask = aud_view["Ticker"].astype(str).str.upper().str.contains(audit_focus, na=False) | aud_view["Sector"].astype(str).str.upper().str.contains(audit_focus, na=False)
                aud_view = aud_view[mask]
            safe_dataframe(aud_view, width='stretch', hide_index=True)
            if not audit_summary_all.empty:
                st.markdown("##### 📌 סיכום טעויות/הצלחות")
                safe_dataframe(audit_summary_all[audit_summary_all["Period"].astype(str).eq(str(audit_period))], width='stretch', hide_index=True)
                st.markdown("##### ⚠️ Top decision mistakes")
                mistakes = aud_view[aud_view["Audit Outcome"].isin(["Bad Buy", "Sold Too Early"])]
                if not mistakes.empty:
                    safe_dataframe(mistakes.sort_values("Hindsight Return %", ascending=False).head(30), width='stretch', hide_index=True)
                else:
                    st.success("לא נמצאו טעויות בולטות בפילטר הנוכחי.")

        st.subheader("🧨 Mistake Analyzer — השפעת טעויות 60/90 יום")
        if 'mistake_type_all' in locals() and not mistake_type_all.empty:
            mc1, mc2, mc3 = st.columns(3)
            with mc1:
                st.markdown("##### לפי סוג טעות")
                safe_dataframe(mistake_type_all, width='stretch', hide_index=True)
            with mc2:
                st.markdown("##### לפי סקטור")
                safe_dataframe(mistake_sector_all.head(30), width='stretch', hide_index=True)
            with mc3:
                st.markdown("##### לפי מניה")
                safe_dataframe(mistake_ticker_all.head(30), width='stretch', hide_index=True)
        else:
            st.info("אין מספיק טעויות קריטיות לניתוח השפעה.")

        st.subheader("🧪 Portfolio Size Test — 6 / 8 / 10 מניות")
        if run_size_test:
            st.caption("הבדיקה מריצה v26 בלבד עבור גדלי תיק שונים. אם זה איטי, כבה את הצ'קבוקס בהרצה הבאה.")
            size_rows = []
            for p_label_size in periods_v19:
                for ps in portfolio_sizes_v25:
                    if ps < 3:
                        continue
                    with st.spinner(f"בדיקת גודל תיק {ps} מניות — {p_label_size}..."):
                        try:
                            _res_s, _rb_s, _st_s, _vx_s, _train_s, _cand_s, _met_s, _sum_s = walk_forward_v19_ml_selection(
                                initial_amount=amount_v19, period=p_label_size, rebalance="M",
                                min_stocks=max(3, min(ps, min_stocks_v19)), max_stocks=ps,
                                satellite_weight=sat_weight_v19, selection_mode=f"v31 Size {ps}",
                                stop_loss_threshold=stop_v19, ml_threshold=ml_threshold, min_train_samples=min_train_samples,
                                use_sklearn=use_sklearn, train_window_days=train_window_days,
                                success_threshold=success_threshold, failure_threshold=failure_threshold,
                                smart_score=smart_score_v19, smart_max_persist_pct=smart_pct_v19, smart_max_rank=smart_rank_v19,
                            )
                            _sum_s["Portfolio Size"] = ps
                            size_rows.append(_sum_s)
                        except Exception as e:
                            size_rows.append({"Period": p_label_size, "Mode": f"v26 Size {ps}", "Portfolio Size": ps, "Error": str(e)})
            size_test_df = pd.DataFrame(size_rows)
            safe_dataframe(size_test_df, width='stretch', hide_index=True)
        else:
            size_test_df = pd.DataFrame()

        st.subheader("🧠 ML Training Dataset — העסקאות שהמודל למד מהן")
        if train_all.empty:
            st.info("עדיין אין מספיק עסקאות סגורות להצגת Dataset.")
        else:
            safe_dataframe(train_all, width='stretch', hide_index=True)

        st.subheader("🔎 Candidate Diagnostics — למה מניה נכנסה או נענשה")
        if candidates_all.empty:
            st.info("אין נתוני מועמדים.")
        else:
            focus = st.text_input("בדוק טיקר ספציפי, למשל SNOW", "SNOW", key="v19_focus").strip().upper()
            focus_df = candidates_all[candidates_all["Ticker"].astype(str).str.upper() == focus]
            debug_view = focus_df if not focus_df.empty else candidates_all.head(200)
            safe_dataframe(debug_view, width='stretch', hide_index=True)
            if show_full_debug and not debug_view.empty:
                st.markdown("##### 🧪 פירוק החלטת ML")
                debug_cols = [c for c in ["Period", "Date", "Ticker", "Selected", "Decision Status", "Decision Explanation", "Candidate Rank", "Sector Group", "v24 Final Score", "v24 Decision Pressure", "Sector Intelligence Bonus", "Sector Intelligence Penalty", "Sector Decision Notes", "ML Decision", "Penalty Reason", "ML Prob", "Heuristic Prob", "RF Prob", "Quality Component", "Momentum Component", "Risk Component", "Bucket Component", "History Component", "VIX Component", "Hist_Trades", "Hist_Win_Rate", "Hist_Avg_Return", "Model Status"] if c in debug_view.columns]
                safe_dataframe(debug_view[debug_cols], width='stretch', hide_index=True)

        st.subheader("📊 Sector Attribution — רווחיות/הפסדים לפי סקטור")
        if not att_sector_all.empty:
            safe_dataframe(att_sector_all, width='stretch', hide_index=True)
            st.markdown("##### 🟢 Top sectors / 🔴 Worst sectors")
            csec1, csec2 = st.columns(2)
            with csec1:
                safe_dataframe(att_sector_all.sort_values("Total_Approx_Contribution_Pct", ascending=False).head(20), width='stretch', hide_index=True)
            with csec2:
                safe_dataframe(att_sector_all.sort_values("Total_Approx_Contribution_Pct", ascending=True).head(20), width='stretch', hide_index=True)
        else:
            st.info("אין עדיין מספיק נתונים ל־Sector Attribution.")

        st.subheader("🏆 Attribution לפי מניה וסוג")
        if not att_ticker_all.empty:
            safe_dataframe(att_ticker_all, width='stretch', hide_index=True)
        if not att_bucket_all.empty:
            st.subheader("📦 Attribution לפי Bucket / סוג מניה")
            safe_dataframe(att_bucket_all, width='stretch', hide_index=True)

        out = io.BytesIO()
        with pd.ExcelWriter(out, engine="openpyxl") as writer:
            summary_df.to_excel(writer, index=False, sheet_name="Summary")
            if not rb_all.empty: rb_all.to_excel(writer, index=False, sheet_name="Rebalance")
            if not stops_all.empty: stops_all.to_excel(writer, index=False, sheet_name="Stop Loss")
            if not vix_all.empty: vix_all.to_excel(writer, index=False, sheet_name="VIX")
            if not train_all.empty: train_all.to_excel(writer, index=False, sheet_name="ML Training Dataset")
            if not candidates_all.empty: candidates_all.to_excel(writer, index=False, sheet_name="Candidate Diagnostics")
            if not audit_all.empty: audit_all.to_excel(writer, index=False, sheet_name="Decision Audit")
            if not audit_summary_all.empty: audit_summary_all.to_excel(writer, index=False, sheet_name="Audit Summary")
            try:
                if 'mistake_type_all' in locals() and not mistake_type_all.empty: mistake_type_all.to_excel(writer, index=False, sheet_name="Mistake By Type")
                if 'mistake_sector_all' in locals() and not mistake_sector_all.empty: mistake_sector_all.to_excel(writer, index=False, sheet_name="Mistake By Sector")
                if 'mistake_ticker_all' in locals() and not mistake_ticker_all.empty: mistake_ticker_all.to_excel(writer, index=False, sheet_name="Mistake By Ticker")
            except Exception:
                pass
            try:
                if 'size_test_df' in locals() and not size_test_df.empty: size_test_df.to_excel(writer, index=False, sheet_name="Portfolio Size Test")
            except Exception:
                pass
            if not att_ticker_all.empty: att_ticker_all.to_excel(writer, index=False, sheet_name="Attribution Ticker")
            if not att_bucket_all.empty: att_bucket_all.to_excel(writer, index=False, sheet_name="Attribution Bucket")
            if not att_sector_all.empty: att_sector_all.to_excel(writer, index=False, sheet_name="Sector Summary")
            if not att_raw_all.empty: att_raw_all.to_excel(writer, index=False, sheet_name="Attribution Raw")
        out.seek(0)
        st.download_button("הורד v34.1 Excel", out, "v34_1_precision_on_v33.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


elif page == "🧪 Persistence Experiment":
    st.header("🧪 ניסוי Persistence — עם זיכרון מול בלי זיכרון")
    st.write("משווה את המנוע הרגיל, שבונה תיק חדש בכל Rebalance, מול מנוע ששומר מניות קיימות שעוד עומדות בתנאי איכות.")

    amount_exp = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="exp_amount")
    exp_period = st.selectbox("תקופת ניסוי", ["2y", "3y", "5y"], index=0, key="exp_period")
    min_stocks_exp = st.slider("מינימום מניות", 5, 15, 8, key="exp_min")
    max_stocks_exp = st.slider("מקסימום מניות", min_stocks_exp, 20, 10, key="exp_max")
    sat_weight_exp = st.slider("Satellite בסיסי %", 0, 20, 10, key="exp_sat")

    st.markdown("---")
    st.subheader("תנאי שמירה למניה קיימת")
    persist_score = st.slider("Score מינימלי לשמירה", 55, 85, 65, key="persist_score")
    persist_rs = st.slider("Relative Strength מינימלי לשמירה מול SPY", -25, 10, -10, key="persist_rs")

    if st.button("הרץ השוואה: עם Persistence / בלי Persistence", type="primary"):
        with st.spinner("מריץ מודל רגיל ללא Persistence..."):
            result_base, reb_base, stops_base, metrics_base, summary_base = walk_forward_persistence_experiment(
                initial_amount=amount_exp,
                period=exp_period,
                rebalance="M",
                min_stocks=min_stocks_exp,
                max_stocks=max_stocks_exp,
                max_sector_weight=35,
                satellite_weight=sat_weight_exp,
                use_persistence=False,
                persist_score=persist_score,
                persist_rs=persist_rs
            )
        with st.spinner("מריץ מודל עם Persistence..."):
            result_persist, reb_persist, stops_persist, metrics_persist, summary_persist = walk_forward_persistence_experiment(
                initial_amount=amount_exp,
                period=exp_period,
                rebalance="M",
                min_stocks=min_stocks_exp,
                max_stocks=max_stocks_exp,
                max_sector_weight=35,
                satellite_weight=sat_weight_exp,
                use_persistence=True,
                persist_score=persist_score,
                persist_rs=persist_rs
            )

        if result_base.empty or result_persist.empty:
            st.error("לא התקבלו מספיק נתונים להרצת הניסוי.")
        else:
            comparison = pd.DataFrame([summary_base, summary_persist])
            st.subheader("📊 טבלת השוואה")
            safe_dataframe(comparison, width='stretch', hide_index=True)

            fig = go.Figure()
            fig.add_trace(go.Scatter(x=result_base.index, y=result_base["Walk Forward Portfolio"], mode="lines", name="No Persistence"))
            fig.add_trace(go.Scatter(x=result_persist.index, y=result_persist["Walk Forward Portfolio"], mode="lines", name="With Persistence"))
            if "SPY" in result_base.columns:
                fig.add_trace(go.Scatter(x=result_base.index, y=result_base["SPY"], mode="lines", name="SPY"))
            if "QQQ" in result_base.columns:
                fig.add_trace(go.Scatter(x=result_base.index, y=result_base["QQQ"], mode="lines", name="QQQ"))
            fig.update_layout(height=620, title="Persistence Experiment — Portfolio Value")
            st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

            st.subheader("🔄 Rebalance — רגיל")
            safe_dataframe(reb_base, width='stretch', hide_index=True)

            st.subheader("🔄 Rebalance — עם Persistence")
            safe_dataframe(reb_persist, width='stretch', hide_index=True)

            st.subheader("🛑 Stop Loss — השוואה")
            c1, c2 = st.columns(2)
            c1.metric("Stop Loss רגיל", len(stops_base))
            c2.metric("Stop Loss עם Persistence", len(stops_persist))

            out = io.BytesIO()
            with pd.ExcelWriter(out, engine="openpyxl") as writer:
                comparison.to_excel(writer, index=False, sheet_name="Comparison")
                result_base.to_excel(writer, sheet_name="Values No Persistence")
                result_persist.to_excel(writer, sheet_name="Values Persistence")
                reb_base.to_excel(writer, index=False, sheet_name="Rebalance No Persistence")
                reb_persist.to_excel(writer, index=False, sheet_name="Rebalance Persistence")
                stops_base.to_excel(writer, index=False, sheet_name="Stops No Persistence")
                stops_persist.to_excel(writer, index=False, sheet_name="Stops Persistence")
            out.seek(0)
            st.download_button(
                "הורד Excel ניסוי Persistence",
                out,
                "persistence_experiment_v14.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

elif page == "🔬 Debug Mode":
    st.header("🔬 Debug Mode — בדיקת מנגנון Walk‑Forward")
    st.write("בודק בפועל מתי היה Rebalance, כמה מניות נשארו פעילות, וכמה פעמים Stop Loss כיבה פוזיציות.")

    amount_dbg = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="dbg_amount")
    dbg_period = st.selectbox("תקופת Debug", ["2y", "3y", "5y"], index=0, key="dbg_period")
    min_stocks_dbg = st.slider("מינימום מניות", 5, 15, 8, key="dbg_min")
    max_stocks_dbg = st.slider("מקסימום מניות", min_stocks_dbg, 20, 10, key="dbg_max")
    sat_weight_dbg = st.slider("Satellite בסיסי %", 0, 20, 10, key="dbg_sat")

    if st.button("הרץ Debug Mode", type="primary"):
        result_dbg, debug_df, trades_df, stops_df, summary = walk_forward_debug_backtest(
            initial_amount=amount_dbg,
            period=dbg_period,
            rebalance="M",
            min_stocks=min_stocks_dbg,
            max_stocks=max_stocks_dbg,
            max_sector_weight=35,
            satellite_weight=sat_weight_dbg
        )

        if debug_df.empty:
            st.error("לא התקבלו נתוני Debug.")
        else:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("מספר Rebalance", summary.get("Rebalance Count"))
            c2.metric("Stop Loss Hits", summary.get("Stop Loss Hits"))
            c3.metric("ממוצע מניות פעילות", summary.get("Avg Active Holdings"))
            c4.metric("חשיפה ממוצעת", summary.get("Avg Exposure"))

            st.subheader("📉 מניות פעילות לאורך זמן")
            fig_active = go.Figure()
            fig_active.add_trace(go.Scatter(x=debug_df["Date"], y=debug_df["Active Holdings"], mode="lines", name="Active Holdings"))
            fig_active.add_trace(go.Scatter(x=debug_df["Date"], y=debug_df["Inactive / Stopped"], mode="lines", name="Inactive / Stopped"))
            fig_active.update_layout(height=420)
            st.plotly_chart(fig_active, width='stretch')

            st.subheader("🔄 Rebalance שבוצעו בפועל")
            rebalances_only = trades_df[trades_df["Event"] == "REBALANCE"].copy() if not trades_df.empty else pd.DataFrame()
            safe_dataframe(rebalances_only, width='stretch', hide_index=True)

            st.subheader("🛑 Stop Loss שנפגעו")
            if stops_df.empty:
                st.success("לא היו פגיעות Stop Loss בתקופה שנבדקה.")
            else:
                safe_dataframe(stops_df, width='stretch', hide_index=True)

            st.subheader("🧾 יומן יומי מלא")
            safe_dataframe(debug_df, width='stretch', hide_index=True)

            st.subheader("📊 מדדי ביצוע")
            if not result_dbg.empty:
                metrics_dbg = performance_metrics(result_dbg)
                metrics_dbg_df = pd.DataFrame(metrics_dbg).T.reset_index().rename(columns={"index": "Asset"})
                safe_dataframe(metrics_dbg_df, width='stretch', hide_index=True)

            out = io.BytesIO()
            with pd.ExcelWriter(out, engine="openpyxl") as writer:
                debug_df.to_excel(writer, index=False, sheet_name="Daily Debug")
                rebalances_only.to_excel(writer, index=False, sheet_name="Rebalances")
                stops_df.to_excel(writer, index=False, sheet_name="Stop Loss Hits")
                pd.DataFrame([summary]).to_excel(writer, index=False, sheet_name="Debug Summary")
                if not result_dbg.empty:
                    result_dbg.to_excel(writer, sheet_name="Values")
            out.seek(0)
            st.download_button("הורד Debug Excel", out, "walk_forward_debug_report.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")




elif page == "🔥 v17 VIX Adaptive":
    st.header("🔥 v17 VIX Adaptive Engine — בדיקה 2 / 3 / 5 שנים")
    st.write(
        "משווה בין v15, v16 ו־v17. v17 מוסיף Recovery Detection: כשה־VIX יורד מהר, המערכת חוזרת לחשיפה מהר יותר ולא נשארת זהירה מדי."
    )

    amount_v17 = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v17_amount")
    min_stocks_v17 = st.slider("מינימום מניות", 5, 15, 8, key="v17_min")
    max_stocks_v17 = st.slider("מקסימום מניות", min_stocks_v17, 20, 10, key="v17_max")
    sat_weight_v17 = st.slider("Satellite בסיסי %", 0, 20, 10, key="v17_sat")

    st.subheader("הגדרות Smart Selection")
    c1, c2, c3 = st.columns(3)
    smart_score_v17 = c1.slider("Score לשימור חכם", 60, 90, 70, key="v17_smart_score")
    smart_rs_v17 = c2.slider("RS לשימור חכם", -20, 15, -5, key="v17_smart_rs")
    smart_mom_v17 = c3.slider("Momentum מינימלי לשימור", -10, 20, 0, key="v17_smart_mom")
    c4, c5, c6 = st.columns(3)
    smart_pct_v17 = c4.slider("מקסימום Persistence מהתיק %", 10, 90, 50, key="v17_smart_pct")
    smart_rank_v17 = c5.slider("מקסימום Rank לשימור", 10, 60, 25, key="v17_smart_rank")
    stop_v17 = c6.slider("Stop Loss", 0.08, 0.25, 0.14, step=0.01, key="v17_stop")

    st.subheader("הגדרות VIX Adaptive")
    d1, d2, d3 = st.columns(3)
    vix_score_sens17 = d1.slider("רגישות סינון בעת VIX Spike", 0.0, 2.0, 1.0, step=0.1, key="v17_score_sens")
    vix_exp_sens17 = d2.slider("רגישות חשיפה בעת Spike", 0.0, 2.0, 1.0, step=0.1, key="v17_exp_sens")
    recovery_sens17 = d3.slider("רגישות Recovery / חזרה לגז", 0.0, 2.0, 1.0, step=0.1, key="v17_recovery_sens")

    if st.button("הרץ v17 על 2 / 3 / 5 שנים", type="primary"):
        periods = ["2y", "3y", "5y"]
        summaries = []
        all_values = {}
        all_rebalances = []
        all_stops = []
        all_vix = []

        for p_label in periods:
            with st.spinner(f"מריץ v15 Smart Selection לתקופה {p_label}..."):
                r15, rb15, st15, m15, s15 = walk_forward_smart_selection_v15(
                    initial_amount=amount_v17, period=p_label, rebalance="M",
                    min_stocks=min_stocks_v17, max_stocks=max_stocks_v17,
                    max_sector_weight=35, satellite_weight=sat_weight_v17,
                    selection_mode="v15 Smart Selection",
                    smart_score=smart_score_v17, smart_rs=smart_rs_v17, smart_momentum=smart_mom_v17,
                    smart_max_persist_pct=smart_pct_v17, smart_max_rank=smart_rank_v17,
                    stop_loss_threshold=stop_v17
                )
                summaries.append(s15)
                if not rb15.empty: all_rebalances.append(rb15)
                if not st15.empty: all_stops.append(st15)

            with st.spinner(f"מריץ v16 VIX Intelligence לתקופה {p_label}..."):
                r16, rb16, st16, vix16, m16, s16 = walk_forward_vix_intelligence_v16(
                    initial_amount=amount_v17, period=p_label, rebalance="M",
                    min_stocks=min_stocks_v17, max_stocks=max_stocks_v17,
                    max_sector_weight=35, satellite_weight=sat_weight_v17,
                    selection_mode="v16 Smart Selection + VIX",
                    smart_score=smart_score_v17, smart_rs=smart_rs_v17, smart_momentum=smart_mom_v17,
                    smart_max_persist_pct=smart_pct_v17, smart_max_rank=smart_rank_v17,
                    stop_loss_threshold=stop_v17,
                    vix_score_sensitivity=vix_score_sens17,
                    vix_exposure_sensitivity=vix_exp_sens17
                )
                summaries.append(s16)
                if not rb16.empty: all_rebalances.append(rb16)
                if not st16.empty: all_stops.append(st16)
                if not vix16.empty: all_vix.append(vix16)

            with st.spinner(f"מריץ v17 VIX Adaptive לתקופה {p_label}..."):
                r17, rb17, st17, vix17, m17, s17 = walk_forward_vix_adaptive_v17(
                    initial_amount=amount_v17, period=p_label, rebalance="M",
                    min_stocks=min_stocks_v17, max_stocks=max_stocks_v17,
                    max_sector_weight=35, satellite_weight=sat_weight_v17,
                    selection_mode="v17 VIX Adaptive",
                    smart_score=smart_score_v17, smart_rs=smart_rs_v17, smart_momentum=smart_mom_v17,
                    smart_max_persist_pct=smart_pct_v17, smart_max_rank=smart_rank_v17,
                    stop_loss_threshold=stop_v17,
                    vix_score_sensitivity=vix_score_sens17,
                    vix_exposure_sensitivity=vix_exp_sens17,
                    recovery_sensitivity=recovery_sens17
                )
                summaries.append(s17)
                if not rb17.empty: all_rebalances.append(rb17)
                if not st17.empty: all_stops.append(st17)
                if not vix17.empty: all_vix.append(vix17)

            merged = pd.DataFrame(index=sorted(set(r15.index.tolist() + r16.index.tolist() + r17.index.tolist())))
            if not r15.empty and "v15 Smart Selection" in r15.columns:
                merged["v15 Smart Selection"] = r15["v15 Smart Selection"].reindex(merged.index).ffill()
            if not r16.empty and "v16 Smart Selection + VIX" in r16.columns:
                merged["v16 Smart Selection + VIX"] = r16["v16 Smart Selection + VIX"].reindex(merged.index).ffill()
            if not r17.empty and "v17 VIX Adaptive" in r17.columns:
                merged["v17 VIX Adaptive"] = r17["v17 VIX Adaptive"].reindex(merged.index).ffill()
            if not r17.empty:
                for b in ["SPY", "QQQ", "VIX"]:
                    if b in r17.columns:
                        merged[b] = r17[b].reindex(merged.index).ffill()
            all_values[p_label] = merged.dropna(how="all")

        summary_df = pd.DataFrame(summaries)
        st.subheader("📊 טבלת השוואה v15 / v16 / v17")
        safe_dataframe(summary_df, width='stretch', hide_index=True)

        st.subheader("📈 גרפים לפי תקופה")
        chart_period = st.selectbox("בחר תקופה להצגת גרף", periods, key="v17_chart_period")
        if chart_period in all_values and not all_values[chart_period].empty:
            plot_df = all_values[chart_period]
            fig = go.Figure()
            for col in [c for c in plot_df.columns if c != "VIX"]:
                fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df[col], mode="lines", name=col))
            fig.update_layout(height=620, title=f"v17 VIX Adaptive — {chart_period}")
            st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

            if "VIX" in plot_df.columns:
                fig_vix = go.Figure()
                fig_vix.add_trace(go.Scatter(x=plot_df.index, y=plot_df["VIX"], mode="lines", name="VIX"))
                fig_vix.update_layout(height=320, title=f"VIX — {chart_period}")
                st.plotly_chart(fig_vix, width='stretch')

        rebalance_all = pd.concat(all_rebalances, ignore_index=True) if all_rebalances else pd.DataFrame()
        stops_all = pd.concat(all_stops, ignore_index=True) if all_stops else pd.DataFrame()
        vix_all = pd.concat(all_vix, ignore_index=True) if all_vix else pd.DataFrame()

        if not vix_all.empty:
            st.subheader("⚡ VIX Warning / Recovery Days")
            safe_dataframe(vix_all, width='stretch', hide_index=True)
        if not rebalance_all.empty:
            st.subheader("🔄 Rebalance Log")
            safe_dataframe(rebalance_all, width='stretch', hide_index=True)
        if not stops_all.empty:
            st.subheader("🛑 Stop Loss Log")
            safe_dataframe(stops_all, width='stretch', hide_index=True)

        out = io.BytesIO()
        with pd.ExcelWriter(out, engine="openpyxl") as writer:
            summary_df.to_excel(writer, index=False, sheet_name="Summary")
            for p_label, df_values in all_values.items():
                df_values.to_excel(writer, sheet_name=f"Values {p_label}")
            if not rebalance_all.empty:
                rebalance_all.to_excel(writer, index=False, sheet_name="Rebalance Log")
            if not stops_all.empty:
                stops_all.to_excel(writer, index=False, sheet_name="Stop Loss Log")
            if not vix_all.empty:
                vix_all.to_excel(writer, index=False, sheet_name="VIX Adaptive Days")
        out.seek(0)
        st.download_button("הורד v17 Excel", out, "v17_vix_adaptive_results.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

elif page == "🧠 v16 VIX Intelligence":
    st.header("🧠 v16 VIX Intelligence Layer — בדיקה 2 / 3 / 5 שנים")
    st.write(
        "משווה בין v15 Smart Selection לבין v16 שמוסיף זיהוי Spike/Momentum ב־VIX. "
        "המטרה: לבדוק האם תגובה מוקדמת לעלייה חדה בתנודתיות מפחיתה Drawdown ו־Stop Loss בלי לחנוק תשואה."
    )

    amount_v16 = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v16_amount")
    min_stocks_v16 = st.slider("מינימום מניות", 5, 15, 8, key="v16_min")
    max_stocks_v16 = st.slider("מקסימום מניות", min_stocks_v16, 20, 10, key="v16_max")
    sat_weight_v16 = st.slider("Satellite בסיסי %", 0, 20, 10, key="v16_sat")

    st.subheader("הגדרות Smart Selection")
    c1, c2, c3 = st.columns(3)
    smart_score_v16 = c1.slider("Score לשימור חכם", 60, 90, 70, key="v16_smart_score")
    smart_rs_v16 = c2.slider("RS לשימור חכם", -20, 15, -5, key="v16_smart_rs")
    smart_mom_v16 = c3.slider("Momentum מינימלי לשימור", -10, 20, 0, key="v16_smart_mom")
    c4, c5, c6 = st.columns(3)
    smart_pct_v16 = c4.slider("מקסימום Persistence מהתיק %", 10, 90, 50, key="v16_smart_pct")
    smart_rank_v16 = c5.slider("מקסימום Rank לשימור", 10, 60, 25, key="v16_smart_rank")
    stop_v16 = c6.slider("Stop Loss", 0.08, 0.25, 0.14, step=0.01, key="v16_stop")

    st.subheader("הגדרות VIX Intelligence")
    d1, d2 = st.columns(2)
    vix_score_sens = d1.slider("רגישות סינון בעת VIX Spike", 0.0, 2.0, 1.0, step=0.1, key="v16_score_sens")
    vix_exp_sens = d2.slider("רגישות הורדת חשיפה בעת VIX Spike", 0.0, 2.0, 1.0, step=0.1, key="v16_exp_sens")

    if st.button("הרץ v16 על 2 / 3 / 5 שנים", type="primary"):
        periods = ["2y", "3y", "5y"]
        summaries = []
        all_values = {}
        all_rebalances = []
        all_stops = []
        all_vix = []

        for p_label in periods:
            with st.spinner(f"מריץ v15 Smart Selection לתקופה {p_label}..."):
                r15, rb15, st15, m15, s15 = walk_forward_smart_selection_v15(
                    initial_amount=amount_v16,
                    period=p_label,
                    rebalance="M",
                    min_stocks=min_stocks_v16,
                    max_stocks=max_stocks_v16,
                    max_sector_weight=35,
                    satellite_weight=sat_weight_v16,
                    selection_mode="Smart Selection",
                    smart_score=smart_score_v16,
                    smart_rs=smart_rs_v16,
                    smart_momentum=smart_mom_v16,
                    smart_max_persist_pct=smart_pct_v16,
                    smart_max_rank=smart_rank_v16,
                    stop_loss_threshold=stop_v16
                )
                summaries.append(s15)
                if not rb15.empty:
                    all_rebalances.append(rb15)
                if not st15.empty:
                    all_stops.append(st15)

            with st.spinner(f"מריץ v16 VIX Intelligence לתקופה {p_label}..."):
                r16, rb16, st16, vix16, m16, s16 = walk_forward_vix_intelligence_v16(
                    initial_amount=amount_v16,
                    period=p_label,
                    rebalance="M",
                    min_stocks=min_stocks_v16,
                    max_stocks=max_stocks_v16,
                    max_sector_weight=35,
                    satellite_weight=sat_weight_v16,
                    selection_mode="Smart Selection + VIX",
                    smart_score=smart_score_v16,
                    smart_rs=smart_rs_v16,
                    smart_momentum=smart_mom_v16,
                    smart_max_persist_pct=smart_pct_v16,
                    smart_max_rank=smart_rank_v16,
                    stop_loss_threshold=stop_v16,
                    vix_score_sensitivity=vix_score_sens,
                    vix_exposure_sensitivity=vix_exp_sens
                )
                summaries.append(s16)
                if not rb16.empty:
                    all_rebalances.append(rb16)
                if not st16.empty:
                    all_stops.append(st16)
                if not vix16.empty:
                    all_vix.append(vix16)

            merged = pd.DataFrame(index=sorted(set(r15.index.tolist() + r16.index.tolist())))
            if not r15.empty and "Smart Selection" in r15.columns:
                merged["v15 Smart Selection"] = r15["Smart Selection"].reindex(merged.index).ffill()
            if not r16.empty and "Smart Selection + VIX" in r16.columns:
                merged["v16 Smart Selection + VIX"] = r16["Smart Selection + VIX"].reindex(merged.index).ffill()
            if not r16.empty:
                for b in ["SPY", "QQQ", "VIX"]:
                    if b in r16.columns:
                        merged[b] = r16[b].reindex(merged.index).ffill()
            all_values[p_label] = merged.dropna(how="all")

        summary_df = pd.DataFrame(summaries)
        st.subheader("📊 טבלת השוואה v15 מול v16")
        safe_dataframe(summary_df, width='stretch', hide_index=True)

        st.subheader("📈 גרפים לפי תקופה")
        chart_period = st.selectbox("בחר תקופה להצגת גרף", periods, key="v16_chart_period")
        if chart_period in all_values and not all_values[chart_period].empty:
            plot_df = all_values[chart_period]
            fig = go.Figure()
            for col in [c for c in plot_df.columns if c != "VIX"]:
                fig.add_trace(go.Scatter(x=plot_df.index, y=plot_df[col], mode="lines", name=col))
            fig.update_layout(height=620, title=f"v16 VIX Intelligence — {chart_period}")
            st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

            if "VIX" in plot_df.columns:
                fig_vix = go.Figure()
                fig_vix.add_trace(go.Scatter(x=plot_df.index, y=plot_df["VIX"], mode="lines", name="VIX"))
                fig_vix.update_layout(height=320, title=f"VIX — {chart_period}")
                st.plotly_chart(fig_vix, width='stretch')

        rebalance_all = pd.concat(all_rebalances, ignore_index=True) if all_rebalances else pd.DataFrame()
        stops_all = pd.concat(all_stops, ignore_index=True) if all_stops else pd.DataFrame()
        vix_all = pd.concat(all_vix, ignore_index=True) if all_vix else pd.DataFrame()

        st.subheader("⚠️ ימי VIX Warning שזוהו")
        if vix_all.empty:
            st.info("לא זוהו ימי VIX Warning לפי ההגדרות הנוכחיות.")
        else:
            safe_dataframe(vix_all, width='stretch', hide_index=True)

        st.subheader("🔄 Rebalance Log")
        safe_dataframe(rebalance_all, width='stretch', hide_index=True)

        st.subheader("🛑 Stop Loss Log")
        safe_dataframe(stops_all, width='stretch', hide_index=True)

        out = io.BytesIO()
        with pd.ExcelWriter(out, engine="openpyxl") as writer:
            summary_df.to_excel(writer, index=False, sheet_name="Summary")
            for p_label, dfv in all_values.items():
                dfv.to_excel(writer, sheet_name=f"Values {p_label}")
            if not rebalance_all.empty:
                rebalance_all.to_excel(writer, index=False, sheet_name="Rebalance Log")
            if not stops_all.empty:
                stops_all.to_excel(writer, index=False, sheet_name="Stop Loss Log")
            if not vix_all.empty:
                vix_all.to_excel(writer, index=False, sheet_name="VIX Warnings")
        out.seek(0)
        st.download_button(
            "הורד v16 Excel",
            out,
            "v16_vix_intelligence_2y_3y_5y.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )


elif page == "🧪 v18 Turnover + Attribution":
    st.header("🧪 v18 — Turnover + Attribution Lab")
    st.write("מעבדה להפחתת החלפות, כיול VIX וניתוח תרומת מניות. משווה v17 רגיל מול גרסאות שמרניות יותר.")

    amount_v18 = st.number_input("סכום התחלתי", min_value=1000, max_value=1_000_000, value=50_000, step=1000, key="v18_amount")
    periods_v18 = st.multiselect("תקופות בדיקה", ["2y", "3y", "5y"], default=["2y", "3y", "5y"], key="v18_periods")
    c1, c2, c3, c4 = st.columns(4)
    min_stocks_v18 = c1.slider("מינימום מניות", 5, 15, 8, key="v18_min")
    max_stocks_v18 = c2.slider("מקסימום מניות", min_stocks_v18, 20, 10, key="v18_max")
    sat_weight_v18 = c3.slider("Satellite בסיסי %", 0, 20, 10, key="v18_sat")
    stop_v18 = c4.slider("Stop Loss", 0.08, 0.25, 0.14, step=0.01, key="v18_stop")

    st.markdown("#### ⚙️ הגדרות Turnover Control")
    t1, t2, t3 = st.columns(3)
    tc_persist_pct = t1.slider("מקסימום Persistence מהתיק %", 30, 90, 70, key="v18_tc_pct")
    tc_rank = t2.slider("שמירה אם המניה עדיין עד Rank", 15, 60, 35, key="v18_tc_rank")
    tc_score = t3.slider("Score מינימלי לשימור", 55, 85, 65, key="v18_tc_score")

    st.markdown("#### 🧠 Fine Tune ל־VIX")
    v1, v2, v3 = st.columns(3)
    ft_score_sens = v1.slider("רגישות סינון ב־VIX", 0.5, 2.0, 1.2, step=0.1, key="v18_ft_score")
    ft_exp_sens = v2.slider("רגישות חשיפה ב־VIX", 0.5, 2.0, 1.1, step=0.1, key="v18_ft_exp")
    ft_rec_sens = v3.slider("רגישות Recovery", 0.5, 2.0, 1.15, step=0.1, key="v18_ft_rec")

    def _v18_simple_attribution(rebalance_df, period, initial_amount):
        """Approximate attribution: equal-weight return from each rebalance date to next rebalance date."""
        if rebalance_df is None or rebalance_df.empty:
            return pd.DataFrame(), pd.DataFrame()
        rows = []
        prices = download_prices(UNIVERSE + ["SPY", "QQQ"], period=period)
        rb = rebalance_df.sort_values("Date").copy()
        for i, r in rb.iterrows():
            tickers = [x.strip() for x in str(r.get("Tickers", "")).split(",") if x.strip()]
            if not tickers:
                continue
            start = pd.to_datetime(r["Date"])
            later = rb[rb["Date"] > start]
            end = pd.to_datetime(later.iloc[0]["Date"]) if not later.empty else prices.index.max()
            for t in tickers:
                if t not in prices.columns:
                    continue
                s = prices[t].dropna()
                s0 = s[s.index <= start]
                s1 = s[s.index <= end]
                if s0.empty or s1.empty or s0.iloc[-1] == 0:
                    continue
                ret = (s1.iloc[-1] / s0.iloc[-1] - 1) * 100
                approx_contribution = ret / max(len(tickers), 1)
                if t in DEFENSE_AEROSPACE:
                    bucket = "Defense"
                elif t in OPPORTUNISTIC_GROWTH:
                    bucket = "Opportunistic/Growth"
                elif t in NASDAQ100:
                    bucket = "Nasdaq100"
                elif t in SP500:
                    bucket = "S&P500/Core"
                else:
                    bucket = "Other"
                rows.append({
                    "Period": period,
                    "Mode": r.get("Mode"),
                    "From": start,
                    "To": end,
                    "Ticker": t,
                    "Bucket": bucket,
                    "Holding Return %": round(ret, 2),
                    "Approx Contribution %": round(approx_contribution, 2),
                })
        att = pd.DataFrame(rows)
        if att.empty:
            return att, pd.DataFrame()
        by_ticker = att.groupby(["Period", "Mode", "Ticker", "Bucket"], dropna=False).agg(
            Occurrences=("Ticker", "count"),
            Avg_Holding_Return_Pct=("Holding Return %", "mean"),
            Total_Approx_Contribution_Pct=("Approx Contribution %", "sum")
        ).reset_index().sort_values("Total_Approx_Contribution_Pct", ascending=False)
        return att, by_ticker

    if st.button("הרץ v18 Lab", type="primary"):
        summaries, all_values, all_rebalances, all_stops, all_vix = [], {}, [], [], []
        all_att_raw, all_att_ticker = [], []
        modes = [
            ("v17 Regular", dict(smart_score=70, smart_rs=-5, smart_momentum=0, smart_max_persist_pct=50, smart_max_rank=25, vix_score_sensitivity=1.0, vix_exposure_sensitivity=1.0, recovery_sensitivity=1.0)),
            ("v17 Turnover Control", dict(smart_score=tc_score, smart_rs=-10, smart_momentum=-2, smart_max_persist_pct=tc_persist_pct, smart_max_rank=tc_rank, vix_score_sensitivity=1.0, vix_exposure_sensitivity=1.0, recovery_sensitivity=1.0)),
            ("v17 Turnover + VIX Fine Tune", dict(smart_score=tc_score, smart_rs=-10, smart_momentum=-2, smart_max_persist_pct=tc_persist_pct, smart_max_rank=tc_rank, vix_score_sensitivity=ft_score_sens, vix_exposure_sensitivity=ft_exp_sens, recovery_sensitivity=ft_rec_sens)),
        ]
        for p_label in periods_v18:
            merged = pd.DataFrame()
            for mode_name, kwargs in modes:
                with st.spinner(f"מריץ {mode_name} לתקופה {p_label}..."):
                    res, rb, stops, vixdf, metrics, summary = walk_forward_vix_adaptive_v17(
                        initial_amount=amount_v18, period=p_label, rebalance="M",
                        min_stocks=min_stocks_v18, max_stocks=max_stocks_v18,
                        max_sector_weight=35, satellite_weight=sat_weight_v18,
                        selection_mode=mode_name,
                        stop_loss_threshold=stop_v18,
                        **kwargs
                    )
                summaries.append(summary)
                if not rb.empty: all_rebalances.append(rb)
                if not stops.empty: all_stops.append(stops)
                if not vixdf.empty: all_vix.append(vixdf)
                if not res.empty and mode_name in res.columns:
                    if merged.empty:
                        merged = pd.DataFrame(index=res.index)
                    merged[mode_name] = res[mode_name].reindex(merged.index).ffill()
                    for b in ["SPY", "QQQ"]:
                        if b in res.columns and b not in merged.columns:
                            merged[b] = res[b].reindex(merged.index).ffill()
                att_raw, att_ticker = _v18_simple_attribution(rb, p_label, amount_v18)
                if not att_raw.empty: all_att_raw.append(att_raw)
                if not att_ticker.empty: all_att_ticker.append(att_ticker)
            all_values[p_label] = merged.dropna(how="all") if not merged.empty else pd.DataFrame()

        summary_df = pd.DataFrame(summaries)
        st.subheader("📊 טבלת השוואה v18")
        safe_dataframe(summary_df, width='stretch', hide_index=True)

        st.subheader("📈 גרפים לפי תקופה")
        chart_period = st.selectbox("בחר תקופה להצגת גרף", periods_v18, key="v18_chart_period")
        if chart_period in all_values and not all_values[chart_period].empty:
            fig = go.Figure()
            for col in all_values[chart_period].columns:
                fig.add_trace(go.Scatter(x=all_values[chart_period].index, y=all_values[chart_period][col], mode="lines", name=col))
            fig.update_layout(height=620, title=f"v18 Turnover + Attribution — {chart_period}")
            st.plotly_chart(fig, width='stretch', key=f"chart_v647_{id(fig)}")

        rebalance_all = pd.concat(all_rebalances, ignore_index=True) if all_rebalances else pd.DataFrame()
        stops_all = pd.concat(all_stops, ignore_index=True) if all_stops else pd.DataFrame()
        vix_all = pd.concat(all_vix, ignore_index=True) if all_vix else pd.DataFrame()
        att_raw_all = pd.concat(all_att_raw, ignore_index=True) if all_att_raw else pd.DataFrame()
        att_ticker_all = pd.concat(all_att_ticker, ignore_index=True) if all_att_ticker else pd.DataFrame()

        st.subheader("🏆 Attribution — מניות שתרמו הכי הרבה")
        if att_ticker_all.empty:
            st.info("אין מספיק נתונים ל־Attribution.")
        else:
            top = att_ticker_all.sort_values("Total_Approx_Contribution_Pct", ascending=False).head(30)
            bottom = att_ticker_all.sort_values("Total_Approx_Contribution_Pct", ascending=True).head(30)
            st.write("Top Winners")
            safe_dataframe(top, width='stretch', hide_index=True)
            st.write("Top Losers")
            safe_dataframe(bottom, width='stretch', hide_index=True)
            bucket = att_ticker_all.groupby(["Period", "Mode", "Bucket"], dropna=False)["Total_Approx_Contribution_Pct"].sum().reset_index().sort_values("Total_Approx_Contribution_Pct", ascending=False)
            st.write("תרומה לפי Bucket")
            safe_dataframe(bucket, width='stretch', hide_index=True)

        st.subheader("🔄 Rebalance Log")
        safe_dataframe(rebalance_all, width='stretch', hide_index=True)
        st.subheader("🛑 Stop Loss Log")
        safe_dataframe(stops_all, width='stretch', hide_index=True)

        out = io.BytesIO()
        with pd.ExcelWriter(out, engine="openpyxl") as writer:
            summary_df.to_excel(writer, index=False, sheet_name="Summary")
            for p_label, dfv in all_values.items():
                if not dfv.empty:
                    dfv.to_excel(writer, sheet_name=f"Values {p_label}")
            if not rebalance_all.empty: rebalance_all.to_excel(writer, index=False, sheet_name="Rebalance Log")
            if not stops_all.empty: stops_all.to_excel(writer, index=False, sheet_name="Stop Loss Log")
            if not vix_all.empty: vix_all.to_excel(writer, index=False, sheet_name="VIX Events")
            if not att_ticker_all.empty: att_ticker_all.to_excel(writer, index=False, sheet_name="Attribution Ticker")
            if not att_raw_all.empty: att_raw_all.to_excel(writer, index=False, sheet_name="Attribution Raw")
        out.seek(0)
        st.download_button("הורד v18 Excel", out, "v18_turnover_attribution_lab.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")



st.warning("הכלי הוא כלי מחקר וסינון ראשוני בלבד ואינו מהווה ייעוץ השקעות.")
