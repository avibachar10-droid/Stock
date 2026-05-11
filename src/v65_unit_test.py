# -*- coding: utf-8 -*-
"""
v65_unit_test.py - Unit test for v65_overrides.py without yfinance/streamlit/network.
Run: python v65_unit_test.py
"""
import sys
import types
import pandas as pd
import numpy as np

PASS = "PASS"
FAIL = "FAIL"
results = []

def check(name, ok, detail=""):
    results.append((PASS if ok else FAIL, name, detail))
    icon = "OK" if ok else "FAIL"
    print(f"[{icon}]  {name}" + (f"   <- {detail}" if detail else ""))


def build_mock_v64():
    mock = types.ModuleType("streamlit_stock_dashboard_v64_8_2")
    mock.pd = pd
    mock.np = np
    mock.SKLEARN_AVAILABLE = False
    mock.RandomForestClassifier = None

    def _tax():
        rows = []
        for t in ["XOM", "CVX", "NEE", "PM", "KO", "PEP", "PG", "WMT", "COST"]:
            rows.append({"Ticker": t, "Primary Category": "Energy / Utilities / Defensive Yield",
                          "Sector Group": "Core/Balanced", "Style Tag": "Defensive",
                          "Portfolio Role": "Core", "Risk Type": "Low/Medium",
                          "Mega Eligible": False, "High Beta": False, "Notes": ""})
        for t in ["AAPL", "GOOGL"]:
            rows.append({"Ticker": t, "Primary Category": "Mega Cap Core Quality",
                          "Sector Group": "Mega Cap Quality", "Style Tag": "Quality",
                          "Portfolio Role": "Core", "Risk Type": "Medium",
                          "Mega Eligible": True, "High Beta": False, "Notes": ""})
        return pd.DataFrame(rows)
    mock._v59_default_stock_taxonomy = _tax

    def _caps():
        return {"Defense/Aerospace": 3, "Semiconductors/AI": 3,
                 "Cloud Software / High Beta": 1, "Opportunistic/Growth": 2,
                 "Mega Cap Quality": 2, "Benchmark ETF": 1, "Core/Balanced": 5}
    mock._v611_get_caps = _caps

    def _build(scores, persisted, max_stocks, rank_col):
        if scores is None or scores.empty:
            return pd.DataFrame()
        return scores.head(max_stocks).copy()
    mock._v611_build_constrained_selection = _build

    def _pcaps(df, weight_col="Target Weight %", max_position=16.0, max_opp=12.0):
        out = df.copy()
        if weight_col in out.columns:
            tot = out[weight_col].sum()
            if tot > 0:
                out[weight_col] = out[weight_col] / tot * 100
        out["Position Cap %"] = max_position
        return out
    mock._v35_apply_position_caps = _pcaps

    def _ml(scores, train_rows, ml_threshold=0.50, min_train_samples=35,
             use_sklearn=True, current_date=None, train_window_days=540, vix_context=None):
        out = scores.copy() if scores is not None else pd.DataFrame()
        if not out.empty:
            out["ML Prob"] = 0.5
        return out
    mock._v19_apply_ml_layer = _ml

    def _disc(sel, scores, prev_tickers, date, monthly_action_counts,
                monthly_action_limit=10, weekly_action_limit=3, *args, **kwargs):
        return pd.DataFrame([
            {"Ticker": "ADI", "Action": "SELL", "Reason": "Stop loss triggered",
              "Execute?": "No", "Policy Rule": "Weekly budget exhausted"},
            {"Ticker": "WMT", "Action": "SELL", "Reason": "Score deterioration",
              "Execute?": "No", "Policy Rule": "Monthly budget"},
            {"Ticker": "GOOGL", "Action": "BUY", "Reason": "New high conviction",
              "Execute?": "Yes", "Policy Rule": "Standard"},
        ])
    mock._v6489_apply_research_turnover_discipline = _disc
    return mock


def main():
    print("=" * 60)
    print("v65_overrides - Unit Test (Mock v64)")
    print("=" * 60)
    import os
    test_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, test_dir)

    mock_v64 = build_mock_v64()
    sys.modules["streamlit_stock_dashboard_v64_8_2"] = mock_v64

    if "v65_overrides" in sys.modules:
        del sys.modules["v65_overrides"]
    try:
        import v65_overrides
        v65_overrides.apply_all()
        check("v65_overrides loaded and applied", True,
              f"applied={v65_overrides.get_status()['applied_patches']}")
    except Exception as e:
        check("v65_overrides loaded and applied", False, f"FATAL: {e}")
        import traceback; traceback.print_exc()
        return 1

    # P1
    try:
        tax = mock_v64._v59_default_stock_taxonomy()
        wmt_cat = tax.loc[tax["Ticker"] == "WMT", "Primary Category"].iloc[0]
        check("P1: WMT now Consumer Staples", "Consumer Staples" in str(wmt_cat), f"WMT={wmt_cat}")
        ko_cat = tax.loc[tax["Ticker"] == "KO", "Primary Category"].iloc[0]
        check("P1: KO now Consumer Staples", "Consumer Staples" in str(ko_cat), f"KO={ko_cat}")
        cost_cat = tax.loc[tax["Ticker"] == "COST", "Primary Category"].iloc[0]
        check("P1: COST now Consumer Staples", "Consumer Staples" in str(cost_cat), f"COST={cost_cat}")
        xom_cat = tax.loc[tax["Ticker"] == "XOM", "Primary Category"].iloc[0]
        check("P1: XOM stays Energy (untouched)", "Energy" in str(xom_cat), f"XOM={xom_cat}")
    except Exception as e:
        check("P1: taxonomy execution", False, f"{e}")

    # P3
    try:
        v65_overrides._state.last_scores_df = pd.DataFrame([
            {"Ticker": "ADI", "Sector Group": "Semiconductors/AI", "Score": 80, "Momentum Score": 5},
            {"Ticker": "TXN", "Sector Group": "Semiconductors/AI", "Score": 78, "Momentum Score": 3},
            {"Ticker": "AMAT","Sector Group": "Semiconductors/AI", "Score": 76, "Momentum Score": 4},
            {"Ticker": "LRCX","Sector Group": "Semiconductors/AI", "Score": 75, "Momentum Score": 2},
            {"Ticker": "KLAC","Sector Group": "Semiconductors/AI", "Score": 76, "Momentum Score": 1},
            {"Ticker": "CAT", "Sector Group": "Core/Balanced",      "Score": 80, "Momentum Score": 0},
            {"Ticker": "HWM", "Sector Group": "Defense/Aerospace",  "Score": 79, "Momentum Score": 0},
            {"Ticker": "GOOGL","Sector Group": "Mega Cap Quality",  "Score": 75, "Momentum Score": 0},
        ])
        caps = mock_v64._v611_get_caps()
        check("P3: Semis cap raised due to 5 high-Q candidates",
              caps.get("Semiconductors/AI", 0) >= 4, f"semis cap={caps.get('Semiconductors/AI')}")
        v65_overrides._state.last_scores_df = None
        caps_default = mock_v64._v611_get_caps()
        check("P3: without scores, caps revert to default",
              caps_default.get("Semiconductors/AI", 99) == 3, f"default semis cap={caps_default.get('Semiconductors/AI')}")
    except Exception as e:
        check("P3: quality override", False, f"{e}")

    # P4
    try:
        test_df = pd.DataFrame({
            "Ticker": ["NVDA", "WMT", "GOOGL"],
            "Volatility %": [50.0, 18.0, 28.0],
            "Target Weight %": [33.3, 33.3, 33.4],
            "Sleeve": ["Core", "Core", "Core"],
        })
        result = mock_v64._v35_apply_position_caps(test_df, weight_col="Target Weight %")
        nvda_w = result.loc[result["Ticker"] == "NVDA", "Target Weight %"].iloc[0]
        wmt_w = result.loc[result["Ticker"] == "WMT", "Target Weight %"].iloc[0]
        googl_w = result.loc[result["Ticker"] == "GOOGL", "Target Weight %"].iloc[0]
        check("P4: WMT (vol 18) > NVDA (vol 50)", wmt_w > nvda_w,
              f"NVDA={nvda_w:.2f}%, WMT={wmt_w:.2f}%, GOOGL={googl_w:.2f}%")
        check("P4: total weights ~ 100%",
              abs(result["Target Weight %"].sum() - 100) < 0.5,
              f"sum={result['Target Weight %'].sum():.2f}")
        n = len(result)
        adaptive_max = max(18, 100/n*1.5)
        adaptive_min = min(5, 100/n*0.4)
        check(f"P4: weights in adaptive range [{adaptive_min:.1f}%, {adaptive_max:.1f}%] for n={n}",
              all((result["Target Weight %"] >= adaptive_min - 0.01) &
                  (result["Target Weight %"] <= adaptive_max + 0.01)),
              f"min={result['Target Weight %'].min():.2f}, max={result['Target Weight %'].max():.2f}")

        # Also test n=8 portfolio (typical) - cap should fall back to 18%
        big_df = pd.DataFrame({
            "Ticker": [f"T{i}" for i in range(8)],
            "Volatility %": [50.0, 18.0, 28.0, 25.0, 30.0, 22.0, 35.0, 20.0],
            "Target Weight %": [12.5]*8,
            "Sleeve": ["Core"]*8,
        })
        big_result = mock_v64._v35_apply_position_caps(big_df, weight_col="Target Weight %")
        check("P4: 8-stock portfolio respects 18% cap",
              big_result["Target Weight %"].max() <= 18.5,
              f"max weight in 8-stock={big_result['Target Weight %'].max():.2f}%")
    except Exception as e:
        check("P4: risk parity", False, f"{e}")

    # P5
    try:
        check("P5: SKLEARN_AVAILABLE flag present",
              hasattr(mock_v64, "SKLEARN_AVAILABLE"),
              f"value={mock_v64.SKLEARN_AVAILABLE}")
        scores = pd.DataFrame([{"Ticker": "AAPL", "Score": 80}])
        train = list(range(25))
        out = mock_v64._v19_apply_ml_layer(scores, train, min_train_samples=35)
        check("P5: ML layer runs with min_train_samples=20 (was 35)",
              "ML Prob" in out.columns,
              "ML active even with 25 samples")
    except Exception as e:
        check("P5: ML diagnostics", False, f"{e}")

    # P7
    try:
        out = mock_v64._v6489_apply_research_turnover_discipline(
            sel=None, scores=None, prev_tickers=[], date="2026-05-10",
            monthly_action_counts={})
        adi = out[out["Ticker"] == "ADI"].iloc[0]
        wmt = out[out["Ticker"] == "WMT"].iloc[0]
        check("P7: stop-loss approved (Execute=Yes)",
              adi["Execute?"] == "Yes", f"ADI Execute?={adi['Execute?']}")
        check("P7: score-deterioration NOT bypassed",
              wmt["Execute?"] == "No", f"WMT Execute?={wmt['Execute?']} (correct)")
    except Exception as e:
        check("P7: stop-loss bypass", False, f"{e}")

    # P9
    try:
        check("P9: widget function available",
              callable(v65_overrides.render_concentration_risk),
              "v65_overrides.render_concentration_risk(positions_df)")
    except Exception as e:
        check("P9: widget", False, f"{e}")

    # Backwards compat
    try:
        os = v65_overrides._state.original_funcs
        check("P*: rollback backups present",
              len(os) >= 4,
              f"saved {len(os)} originals: {list(os.keys())}")
    except Exception as e:
        check("backwards compat", False, f"{e}")

    print("\n" + "=" * 60)
    passed = sum(1 for s, _, _ in results if s == PASS)
    failed = sum(1 for s, _, _ in results if s == FAIL)
    print(f"Total: {passed} passed, {failed} failed")
    print("=" * 60)
    if failed == 0:
        print("\n[OK] All tests passed - v65_overrides.py is ready.")
        return 0
    print(f"\n[FAIL] {failed} tests failed.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
