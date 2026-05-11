# -*- coding: utf-8 -*-
"""
================================================================================
backtest_v64_validator.py
Standalone walk-forward Backtest מקצועי לאימות מערכת ההמלצות של
streamlit_stock_dashboard_v64_8_2.py

מחבר: יועץ Quant חיצוני
תאריך: 2026-05-10
מטרה: לבדוק האם הלוגיקה של בחירת 8 המניות מייצרת תשואה עודפת
       (Alpha) על SPY/QQQ לאחר ניכוי עלויות עסקה ריאליסטיות.

הוראות הרצה:
    1. צור venv: python -m venv venv && venv\\Scripts\\activate (Windows)
    2. התקן: pip install yfinance pandas numpy openpyxl
    3. הרץ:  python backtest_v64_validator.py

פלט: backtest_results.xlsx + backtest_summary.txt
================================================================================
"""

import sys
import json
import warnings
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

try:
    import yfinance as yf
except ImportError:
    sys.exit("FATAL: yfinance לא מותקן. הרץ: pip install yfinance")


# ============================================================
# הגדרות מרכזיות (תואמות ל-v64.8.x של המערכת המקורית)
# ============================================================
START_DATE = "2021-01-01"
END_DATE   = "2026-05-01"
INITIAL_CAPITAL = 50_000.0
TARGET_STOCKS = 8
REBALANCE_FREQ = "M"  # M=monthly, W=weekly, BMS=business month start
STOP_LOSS_PCT = 0.14
LOOKBACK_DAYS = 252  # 1y for scoring
TRANSACTION_COST_BPS = 15.0  # ריאליסטי לתיק קמעונאי קטן (commission + spread + slippage)
SLIPPAGE_BPS = 5.0
SECTOR_CAP = {
    "Defense/Aerospace":            3,
    "Semiconductors/AI":            3,
    "Cloud Software / High Beta":   1,
    "Opportunistic/Growth":         2,
    "Mega Cap Quality":             2,
    "Benchmark ETF":                1,
    "Core/Balanced":                5,
}

# היקום (זהה ל-v64.8.x)
SP500 = ["AAPL","MSFT","NVDA","GOOGL","AMZN","META","BRK-B","LLY","AVGO","TSLA",
         "JPM","V","UNH","XOM","MA","PG","HD","COST","MRK","ABBV","PEP","KO","CVX",
         "ADBE","CRM","NFLX","AMD","INTC","WMT","BAC","ORCL","ACN","CSCO","MCD",
         "DHR","LIN","TXN","NEE","QCOM","PM","GE","IBM","CAT","GS","RTX","HON",
         "LOW","AXP","BKNG","SPGI","TMO","AMGN","PFE","ISRG","NOW","UBER","UNP",
         "PLD","BLK","SYK"]
NASDAQ100 = ["AAPL","MSFT","NVDA","GOOGL","AMZN","META","TSLA","AVGO","COST","AMD",
             "INTC","ADBE","CSCO","QCOM","NFLX","TXN","AMAT","INTU","ISRG","BKNG",
             "ADI","MU","LRCX","KLAC","PANW","SNPS","CDNS","CRWD","WDAY","MDB",
             "REGN","VRTX","MELI","ADP","MAR","SBUX","GILD","CSX","MRVL","NXPI"]
DEFENSE = ["LMT","RTX","NOC","GD","BA","HWM","TDG","TXT","LHX"]
OPPORTUNISTIC = ["PLTR","SNOW","NET","DDOG","SHOP","CRWD","MDB","TSLA","AMD","SMCI","ARM"]
BENCHMARK_ETFS = ["SPY","QQQ","QQQM"]

UNIVERSE = sorted(set(SP500 + NASDAQ100 + DEFENSE + OPPORTUNISTIC))

# טקסונומיה — תיקון WMT/KO/PEP/PG/COST שלא יסווגו כ-"Energy/Utilities"
TAXONOMY = {}
for t in BENCHMARK_ETFS:                       TAXONOMY[t] = "Benchmark ETF"
for t in ["AAPL","MSFT","GOOGL","META","AMZN"]:TAXONOMY[t] = "Mega Cap Quality"
for t in ["NFLX","TSLA","MELI","SHOP"]:        TAXONOMY[t] = "Opportunistic/Growth"
for t in ["NVDA","AMD","AVGO","ARM","SMCI","MU","QCOM","AMAT","LRCX","KLAC",
          "MRVL","ADI","TXN","NXPI","INTC"]:   TAXONOMY[t] = "Semiconductors/AI"
for t in ["CRM","NOW","ADBE","ORCL","WDAY","INTU","ACN","SNPS","CDNS","IBM",
          "CSCO"]:                             TAXONOMY[t] = "Core/Balanced"
for t in ["SNOW","DDOG","MDB","NET"]:          TAXONOMY[t] = "Cloud Software / High Beta"
for t in ["CRWD","PANW"]:                      TAXONOMY[t] = "Opportunistic/Growth"
for t in DEFENSE:                              TAXONOMY[t] = "Defense/Aerospace"
# v65 FIX: Energy/Utilities (XOM,CVX,NEE,PM) ⊕ Consumer Staples (KO,PEP,PG,WMT,COST)
for t in ["XOM","CVX","NEE","PM"]:             TAXONOMY[t] = "Core/Balanced"   # Energy/Util
for t in ["KO","PEP","PG","WMT","COST"]:       TAXONOMY[t] = "Core/Balanced"   # Consumer Staples
for t in ["JPM","BAC","GS","BLK","AXP","V","MA","SPGI","BRK-B"]: TAXONOMY[t]="Core/Balanced"
for t in ["LLY","UNH","MRK","ABBV","AMGN","PFE","ISRG","REGN","VRTX","TMO","DHR",
          "SYK","GILD"]:                       TAXONOMY[t] = "Core/Balanced"
for t in ["GE","CAT","HON","LIN","UNP","CSX","ADP","MAR","BKNG","HD","LOW","MCD",
          "SBUX","PLD","UBER"]:                TAXONOMY[t] = "Core/Balanced"
for t in UNIVERSE:
    TAXONOMY.setdefault(t, "Core/Balanced")


# ============================================================
# הורדת מחירים
# ============================================================
def download_all_prices():
    print("[1/5] הורדת מחירים מ-yfinance ...")
    tickers = UNIVERSE + ["SPY", "QQQ", "^VIX"]
    raw = yf.download(tickers, start=START_DATE, end=END_DATE,
                      auto_adjust=True, progress=True, threads=True)
    if isinstance(raw.columns, pd.MultiIndex):
        prices = raw["Close"].dropna(axis=1, how="all")
    else:
        prices = raw[["Close"]] if "Close" in raw.columns else raw
    prices.columns = [str(c).upper() for c in prices.columns]
    print(f"     - הורדו {prices.shape[1]} סדרות, {prices.shape[0]} ימי מסחר")
    return prices


# ============================================================
# Scoring (מותאם לוגיקה של compute_walk_forward_scores)
# ============================================================
def score_universe(prices, as_of):
    rows = []
    data = prices[prices.index <= as_of]
    spy = data["SPY"].dropna() if "SPY" in data.columns else pd.Series(dtype=float)

    for ticker in UNIVERSE:
        if ticker not in data.columns:
            continue
        s = data[ticker].dropna().tail(LOOKBACK_DAYS)
        if len(s) < 120:
            continue

        ret_1y = (s.iloc[-1] / s.iloc[0] - 1) * 100
        ret_3m = (s.tail(63).iloc[-1] / s.tail(63).iloc[0] - 1) * 100 if len(s) >= 63 else np.nan
        ret_6m = (s.tail(126).iloc[-1] / s.tail(126).iloc[0] - 1) * 100 if len(s) >= 126 else np.nan
        daily = s.pct_change().dropna()
        vol = daily.std() * np.sqrt(252) * 100
        peak = s.cummax(); dd = (s / peak - 1).min() * 100

        # Relative Strength vs SPY (126d)
        rs_spy = np.nan
        if len(spy) >= 126:
            spy_tail = spy.tail(126)
            stk_tail = s.tail(126)
            if len(stk_tail) >= 126:
                stk_r = (stk_tail.iloc[-1]/stk_tail.iloc[0] - 1) * 100
                spy_r = (spy_tail.iloc[-1]/spy_tail.iloc[0] - 1) * 100
                rs_spy = stk_r - spy_r

        # Quality score (0-100)
        score = 50
        if ret_1y > 30:   score += 16
        elif ret_1y > 15: score += 10
        elif ret_1y < -20:score -= 10
        if vol < 25:      score += 8
        elif vol > 45:    score -= 10
        if dd > -20:      score += 8
        elif dd < -40:    score -= 10

        # סוג מניה
        cat = TAXONOMY.get(ticker, "Core/Balanced")
        if cat == "Defense/Aerospace": score += 5
        elif cat == "Mega Cap Quality": score += 4
        elif cat == "Opportunistic/Growth" and (ret_1y > 25 or vol > 35): score += 3

        # Hybrid weight
        smart = score + min(max(ret_1y, -30), 80) * 0.25 - max(vol-25, 0)*0.55 - max(abs(dd)-20, 0)*0.45
        mom = (np.nan_to_num(ret_3m) + np.nan_to_num(ret_6m)) * 0.25 + np.nan_to_num(rs_spy) * 0.20
        hybrid = smart + max(min(mom, 45), -25) * 0.18 + max(min(np.nan_to_num(rs_spy), 35), -25) * 0.12 - max(vol-38, 0)*0.12
        hybrid = max(hybrid, 10)

        rows.append({
            "Ticker": ticker, "Score": min(100, max(0, score)),
            "Hybrid Weight": hybrid, "1Y Return %": ret_1y,
            "3M Return %": ret_3m, "Vol %": vol, "DD %": dd,
            "RS vs SPY %": rs_spy, "Sector Group": cat,
        })

    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.sort_values(["Hybrid Weight", "Score"], ascending=[False, False]).reset_index(drop=True)


# ============================================================
# בחירת 8 מניות עם hard sector caps (תואם v611)
# ============================================================
def select_8_v611(scores_df, prev_holdings=None):
    selected = []
    cap_count = {k: 0 for k in SECTOR_CAP}

    # 1) עדיפות לחזקות פוזיציות שעדיין רלוונטיות (top 30 ב-rank)
    if prev_holdings:
        prev_in_top = scores_df[scores_df["Ticker"].isin(prev_holdings)].head(30)
        for _, r in prev_in_top.iterrows():
            cat = r["Sector Group"]
            if cap_count.get(cat, 99) < SECTOR_CAP.get(cat, 99) and len(selected) < TARGET_STOCKS:
                selected.append(r.to_dict())
                cap_count[cat] = cap_count.get(cat, 0) + 1

    used = {r["Ticker"] for r in selected}

    # 2) מילוי לפי איכות עם כיבוד caps
    for _, r in scores_df.iterrows():
        if len(selected) >= TARGET_STOCKS:
            break
        if r["Ticker"] in used:
            continue
        cat = r["Sector Group"]
        if cap_count.get(cat, 0) >= SECTOR_CAP.get(cat, 99):
            continue
        selected.append(r.to_dict())
        cap_count[cat] = cap_count.get(cat, 0) + 1
        used.add(r["Ticker"])

    return pd.DataFrame(selected)


# ============================================================
# חישוב משקלים: equal weight + cap לפי vol (improvement vs current)
# ============================================================
def compute_position_weights(selected_df, mode="equal"):
    """
    mode='equal'        : 1/N equal weight
    mode='vol_adjusted' : משקל הפוך לתנודתיות (improvement)
    """
    if mode == "vol_adjusted":
        inv_vol = 1.0 / np.maximum(selected_df["Vol %"].fillna(30), 5)
        w = inv_vol / inv_vol.sum()
        return w.values
    return np.ones(len(selected_df)) / len(selected_df)


# ============================================================
# Walk-forward execution loop
# ============================================================
def run_walk_forward(prices, weight_mode="equal", label="Original"):
    print(f"[2/5] Walk-forward backtest [{label}, weights={weight_mode}] ...")
    rebalance_dates = pd.date_range(start=START_DATE, end=END_DATE, freq=REBALANCE_FREQ)
    rebalance_dates = [d for d in rebalance_dates if d in prices.index or
                       (prices.index.searchsorted(d) < len(prices.index))]

    portfolio_value = INITIAL_CAPITAL
    cash = INITIAL_CAPITAL
    positions = {}   # ticker -> shares
    entry_px = {}    # ticker -> entry_price
    history = []
    trades = []
    holdings_log = []

    daily_idx = prices.index[(prices.index >= pd.to_datetime(START_DATE)) &
                              (prices.index <= pd.to_datetime(END_DATE))]

    last_rebalance = None
    next_rebal_idx = 0
    rebalance_dates_sorted = sorted(rebalance_dates)

    for current in daily_idx:
        # Stop-loss check
        for tkr in list(positions.keys()):
            if tkr in prices.columns:
                px = prices.at[current, tkr] if current in prices.index else np.nan
                ent = entry_px.get(tkr)
                if pd.notna(px) and ent and px <= ent * (1 - STOP_LOSS_PCT):
                    proceeds = positions[tkr] * px
                    cost = proceeds * (TRANSACTION_COST_BPS + SLIPPAGE_BPS) / 10000
                    cash += proceeds - cost
                    trades.append({"Date": current, "Ticker": tkr, "Action": "STOP-SELL",
                                   "Price": px, "Shares": positions[tkr], "Cost": cost})
                    del positions[tkr]; del entry_px[tkr]

        # Rebalance day?
        if next_rebal_idx < len(rebalance_dates_sorted) and current >= rebalance_dates_sorted[next_rebal_idx]:
            next_rebal_idx += 1
            scores = score_universe(prices, current)
            if scores.empty:
                continue
            prev_tickers = list(positions.keys())
            sel = select_8_v611(scores, prev_tickers)
            if sel.empty:
                continue
            target_w = compute_position_weights(sel, mode=weight_mode)

            # Build target $ positions
            current_value = cash + sum(positions[t] * (prices.at[current, t] if t in prices.columns and current in prices.index else 0)
                                        for t in positions)
            target_dollars = {sel.iloc[i]["Ticker"]: current_value * target_w[i] for i in range(len(sel))}

            # Sell stocks not in target
            for tkr in list(positions.keys()):
                if tkr not in target_dollars:
                    if tkr in prices.columns and current in prices.index:
                        px = prices.at[current, tkr]
                        if pd.notna(px):
                            proceeds = positions[tkr] * px
                            cost = proceeds * (TRANSACTION_COST_BPS + SLIPPAGE_BPS) / 10000
                            cash += proceeds - cost
                            trades.append({"Date": current, "Ticker": tkr, "Action": "SELL",
                                           "Price": px, "Shares": positions[tkr], "Cost": cost})
                            del positions[tkr]; entry_px.pop(tkr, None)

            # Buy/adjust to targets
            for tkr, tgt_dol in target_dollars.items():
                if tkr not in prices.columns or current not in prices.index:
                    continue
                px = prices.at[current, tkr]
                if pd.isna(px) or px <= 0:
                    continue
                cur_dol = positions.get(tkr, 0) * px
                delta_dol = tgt_dol - cur_dol
                delta_sh = delta_dol / px
                gross = abs(delta_dol)
                cost = gross * (TRANSACTION_COST_BPS + SLIPPAGE_BPS) / 10000
                if delta_sh > 0 and cash >= delta_dol + cost:
                    cash -= (delta_dol + cost)
                    positions[tkr] = positions.get(tkr, 0) + delta_sh
                    if tkr not in entry_px:
                        entry_px[tkr] = px
                    trades.append({"Date": current, "Ticker": tkr, "Action": "BUY",
                                   "Price": px, "Shares": delta_sh, "Cost": cost})
                elif delta_sh < 0:
                    sell_sh = -delta_sh
                    proceeds = sell_sh * px
                    cost = proceeds * (TRANSACTION_COST_BPS + SLIPPAGE_BPS) / 10000
                    cash += proceeds - cost
                    positions[tkr] -= sell_sh
                    trades.append({"Date": current, "Ticker": tkr, "Action": "TRIM",
                                   "Price": px, "Shares": sell_sh, "Cost": cost})

            holdings_log.append({"Date": current, "Tickers": ",".join(sorted(positions.keys())),
                                  "Cash": cash, "PortfolioValue": current_value})

        # Mark-to-market
        eq = cash + sum(positions[t] * (prices.at[current, t] if t in prices.columns and current in prices.index else 0)
                        for t in positions)
        history.append({"Date": current, "Equity": eq, "Cash": cash, "NumStocks": len(positions)})

    hist_df = pd.DataFrame(history).set_index("Date")
    return hist_df, pd.DataFrame(trades), pd.DataFrame(holdings_log)


# ============================================================
# Performance metrics
# ============================================================
def compute_metrics(equity_series, label="Strategy"):
    s = equity_series.dropna()
    if len(s) < 30:
        return {}
    daily_ret = s.pct_change().dropna()
    n_years = (s.index[-1] - s.index[0]).days / 365.25
    cagr = (s.iloc[-1] / s.iloc[0]) ** (1 / n_years) - 1
    vol = daily_ret.std() * np.sqrt(252)
    sharpe = (daily_ret.mean() * 252 - 0.04) / vol if vol > 0 else 0  # rf=4%
    peak = s.cummax(); dd = (s / peak - 1).min()
    sortino_denom = daily_ret[daily_ret < 0].std() * np.sqrt(252)
    sortino = (daily_ret.mean() * 252 - 0.04) / sortino_denom if sortino_denom > 0 else 0
    calmar = cagr / abs(dd) if dd < 0 else np.nan
    pos_days = (daily_ret > 0).sum()
    return {
        "Label": label,
        "Final Equity $": round(s.iloc[-1], 0),
        "Total Return %": round((s.iloc[-1]/s.iloc[0] - 1) * 100, 2),
        "CAGR %": round(cagr * 100, 2),
        "Volatility %": round(vol * 100, 2),
        "Sharpe (rf=4%)": round(sharpe, 2),
        "Sortino": round(sortino, 2),
        "Max Drawdown %": round(dd * 100, 2),
        "Calmar": round(calmar, 2) if pd.notna(calmar) else None,
        "Hit Rate %": round(pos_days / len(daily_ret) * 100, 2),
        "Years": round(n_years, 2),
    }


# ============================================================
# main
# ============================================================
def main():
    out_dir = Path(__file__).parent.parent / "build"
    out_dir.mkdir(exist_ok=True)
    prices = download_all_prices()

    # 1. Original equal-weight, original taxonomy
    hist1, trades1, hold1 = run_walk_forward(prices, weight_mode="equal", label="Original v64")
    # 2. Improvement: vol-adjusted weights
    hist2, trades2, hold2 = run_walk_forward(prices, weight_mode="vol_adjusted", label="v65 Vol-Adjusted")

    # Benchmarks
    spy = prices["SPY"].dropna() if "SPY" in prices.columns else pd.Series(dtype=float)
    qqq = prices["QQQ"].dropna() if "QQQ" in prices.columns else pd.Series(dtype=float)
    spy_eq = spy / spy.iloc[0] * INITIAL_CAPITAL
    qqq_eq = qqq / qqq.iloc[0] * INITIAL_CAPITAL

    print("[3/5] חישוב מדדי ביצוע ...")
    summary = pd.DataFrame([
        compute_metrics(hist1["Equity"], "v64 Original (equal weight, 8 stocks)"),
        compute_metrics(hist2["Equity"], "v65 Vol-Adjusted (improved sizing)"),
        compute_metrics(spy_eq, "SPY Buy & Hold"),
        compute_metrics(qqq_eq, "QQQ Buy & Hold"),
    ])

    print("\n" + "="*80)
    print("BACKTEST RESULTS — Walk-Forward Monthly Rebalance")
    print(f"Period: {START_DATE} → {END_DATE}  |  Initial: ${INITIAL_CAPITAL:,.0f}  |  Costs: {TRANSACTION_COST_BPS+SLIPPAGE_BPS:.0f}bps")
    print("="*80)
    print(summary.to_string(index=False))
    print("="*80)

    # Save Excel
    print("[4/5] שומר תוצאות ל-Excel ...")
    out_xlsx = out_dir / "backtest_results.xlsx"
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as xw:
        summary.to_excel(xw, sheet_name="Summary", index=False)
        hist1.to_excel(xw, sheet_name="Original Equity Curve")
        hist2.to_excel(xw, sheet_name="v65 Equity Curve")
        trades1.to_excel(xw, sheet_name="Original Trades", index=False)
        trades2.to_excel(xw, sheet_name="v65 Trades", index=False)
        hold1.to_excel(xw, sheet_name="Original Holdings Log", index=False)

    # Save text summary
    print("[5/5] שומר סיכום ...")
    with open(out_dir / "backtest_summary.txt", "w", encoding="utf-8") as f:
        f.write(f"BACKTEST RESULTS  {datetime.now().isoformat()}\n")
        f.write(f"Period: {START_DATE} → {END_DATE}\n")
        f.write(f"Initial: ${INITIAL_CAPITAL:,.0f}\n")
        f.write(f"Transaction Costs: {TRANSACTION_COST_BPS+SLIPPAGE_BPS:.0f} bps round-trip\n\n")
        f.write(summary.to_string(index=False))
        f.write(f"\n\nTotal Trades (Original): {len(trades1)}\n")
        f.write(f"Total Trades (v65 Vol-Adj): {len(trades2)}\n")
        # Turnover analysis
        if not trades1.empty:
            avg_yearly_trades = len(trades1) / max((pd.to_datetime(END_DATE) - pd.to_datetime(START_DATE)).days/365, 1)
            f.write(f"Avg Trades/Year (Original): {avg_yearly_trades:.1f}\n")

    print(f"\nDONE.\n  Excel: {out_xlsx}\n  TXT  : {out_dir / 'backtest_summary.txt'}")
    return summary


if __name__ == "__main__":
    main()
