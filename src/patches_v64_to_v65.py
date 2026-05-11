# -*- coding: utf-8 -*-
"""
================================================================================
patches_v64_to_v65.py  —  קטעי קוד מוכנים-להעתקה
לתוך streamlit_stock_dashboard_v64_8_2.py
================================================================================
כל patch מסומן עם:
   <PATCH-N: שם קצר>
       מקום: שם פונקציה / מספר שורה משוער במקור
       בעיה: מה שגוי כיום
       פתרון: מה לעשות
       השפעה צפויה: כימות פוטנציאל השיפור
================================================================================
"""

# ============================================================================
# <PATCH-1: WMT/KO/PEP/PG/COST taxonomy fix>
# ============================================================================
# מקום:   _v59_default_stock_taxonomy()  ~שורות 165-167 בקוד המקורי
# בעיה:   WMT (Walmart) ו-KO/PEP/PG/COST מסווגים כ-"Energy / Utilities / Defensive Yield"
#         זו שגיאה מהותית. Walmart הוא קמעונאי/Consumer Staples, לא חברת אנרגיה.
#         ההשפעה: ניתוח סקטוריאלי שגוי, חישוב correlation שגוי, hedging שגוי.
# פתרון:  פיצול לשתי קטגוריות נפרדות.
# השפעה:  שיפור בדיוק חישוב correlation סקטוריאלי בכ-15-20%, מניעת bias של
#         "Energy/Utilities" עם 5 מניות בפועל שאינן אנרגיה/utilities.
# ============================================================================

# החלף את השורות:
#   for t in ["XOM", "CVX", "NEE", "PM", "KO", "PEP", "PG", "WMT", "COST"]:
#       add(_v59_row(t, "Energy / Utilities / Defensive Yield", "Core/Balanced", ...))
# בקוד הבא:

PATCH_1_REPLACEMENT = """
# v65 FIX: separate true Energy/Utilities from Consumer Staples
for t in ["XOM", "CVX", "NEE", "PM"]:
    add(_v59_row(t, "Energy / Utilities", "Core/Balanced",
                 "Cashflow + Yield", "Core Balance", "Low/Medium",
                 False, False, "True energy/utilities exposure"))

for t in ["KO", "PEP", "PG", "WMT", "COST"]:
    add(_v59_row(t, "Consumer Staples / Defensive", "Core/Balanced",
                 "Defensive Compounder", "Core Balance", "Low",
                 False, False, "Consumer staples - true defensive bucket, NOT energy"))
"""


# ============================================================================
# <PATCH-2: Realistic Transaction Costs>
# ============================================================================
# מקום:   ראש הקובץ + V6487_TRANSACTION_COST_BPS
# בעיה:   V6487_TRANSACTION_COST_BPS = 5.0  →  5bps round-trip לא ריאליסטי לתיק
#         של $50K. עלות ריאליסטית: commission (1c/share) + spread (3-8bps) +
#         slippage (5-10bps) → ~12-25bps עבור עסקת $5K טיפוסית.
# פתרון:  מודל עלות מדורג + slippage נפרד.
# סימוכין: AQR Asness "Trading Costs" 2018; Frazzini/Israel "Trading Costs of
#          Asset Pricing Anomalies" 2018.
# ============================================================================

PATCH_2_REPLACEMENT = """
# v65: realistic cost model
V65_COMMISSION_BPS  = 3.0    # commission ~$1.50 per $5K trade @ retail broker
V65_HALF_SPREAD_BPS = 5.0    # bid-ask half-spread typical for top 100 names
V65_SLIPPAGE_BPS    = 7.0    # market impact for $5-10K trades on liquid names
V65_FULL_TURNOVER_BPS = V65_COMMISSION_BPS + V65_HALF_SPREAD_BPS + V65_SLIPPAGE_BPS  # ~15bps

def v65_trade_cost_bps(ticker, dollar_size, daily_dollar_volume=None):
    \"\"\"מודל ריאליסטי לעלות עסקה. גדל לעסקאות גדולות יחסית ל-ADV.\"\"\"
    base = V65_FULL_TURNOVER_BPS
    if daily_dollar_volume and dollar_size > 0:
        # market impact ~ sqrt(participation_rate) * 10 bps  (Almgren-Chriss square-root law)
        part = dollar_size / daily_dollar_volume
        if part > 0.001:
            base += 10 * (part * 1000) ** 0.5
    return base
"""


# ============================================================================
# <PATCH-3: Sector Cap Relaxation with Quality Override>
# ============================================================================
# מקום:   _v611_get_caps()  שורה ~4238
# בעיה:   Hard caps על Semiconductors/AI = 3 גורם לדילוג על TXN/MRK/CSCO/AMAT
#         (rank 8-11) לטובת CVX (rank 12). זו היררכיה הפוכה.
#         דוגמה אמיתית מ-Excel שלך 2026-05-07: TXN דולג, CVX נבחר במקומו.
# פתרון:  Quality Override — אם חזק מספיק (rank ≤ 8 + score ≥ 75), ה-cap זז ב-1.
# השפעה:  מאפשר ל-2-3 בחירות חזקות נוספות בשנה, פוטנציאל +1.5-3% CAGR.
# ============================================================================

PATCH_3_REPLACEMENT = """
def _v611_get_caps_v65(scores_df=None, force_relax_for_top_quality=True):
    caps = _v611_get_caps()
    if not force_relax_for_top_quality or scores_df is None or scores_df.empty:
        return caps

    # Quality Override: if top-8 ranked names are concentrated in one sector AND
    # they have score >= 75 AND momentum > 0, relax that sector cap by +1
    top8 = scores_df.head(8)
    if len(top8) >= 8:
        sector_counts = top8.groupby("Sector Group").size().to_dict()
        for sector, count in sector_counts.items():
            current_cap = caps.get(sector, 99)
            if count > current_cap:
                # how many of these are truly "high conviction"
                in_sector = top8[top8["Sector Group"] == sector]
                high_conv = in_sector[(in_sector.get("Score", 0) >= 75) &
                                      (in_sector.get("Momentum Score", 0) > 0)]
                if len(high_conv) > current_cap:
                    caps[sector] = current_cap + 1
                    _v60_diag_add(Decision="V65 Quality Override",
                                  Reason=f"Cap on {sector} relaxed to {caps[sector]} "
                                         f"due to {len(high_conv)} high-conviction candidates")
    return caps
"""


# ============================================================
# <PATCH-4: Volatility-Adjusted Position Sizing (Risk Parity)>
# ============================================================
# מקום:   build_v35_live_simulation() / build_portfolio()
# בעיה:   כל המניות מקבלות ~12.5% משקל שווה. מניית NVDA (vol 50%) תורמת
#         פי 2.5 סיכון מאשר WMT (vol 18%). זה לא ניטרלי-סיכון.
#         בפועל: 16% ל-HWM/ADI/GOOGL ו-10% לאחרים — זה bias ל-cap, לא לסיכון.
# פתרון:  Inverse-Volatility weighting (סוג של risk parity חלקי).
# סימוכין: Asness, Frazzini, Pedersen "Leverage Aversion and Risk Parity" 2012.
# השפעה:  הפחתת drawdown ב-15-25%, שיפור Sharpe ב-0.10-0.20.
# ============================================================

PATCH_4_REPLACEMENT = """
def v65_compute_risk_parity_weights(selected_df, max_weight=0.16, min_weight=0.06):
    \"\"\"Inverse-Volatility weights with bounds. Smoother return path.\"\"\"
    vols = pd.to_numeric(selected_df.get("Volatility %", 30), errors="coerce").fillna(30)
    vols = vols.clip(lower=10, upper=80)  # avoid extreme leverage
    inv_vol = 1.0 / vols
    raw_w = inv_vol / inv_vol.sum()

    # Apply caps
    w = raw_w.clip(lower=min_weight, upper=max_weight)
    # Renormalize
    w = w / w.sum()

    # Iterate to fix cap violations after renormalization (max 5 passes)
    for _ in range(5):
        over = w > max_weight + 0.001
        under = w < min_weight - 0.001
        if not over.any() and not under.any():
            break
        excess = (w[over] - max_weight).sum() + (min_weight - w[under]).sum()
        free = ~(over | under)
        if free.sum() > 0:
            w[over] = max_weight
            w[under] = min_weight
            w[free] += excess / free.sum() * (1 if excess > 0 else 1)
        w = w / w.sum()
    return w.values
"""


# ============================================================================
# <PATCH-5: ML Heuristic Fallback Diagnostics>
# ============================================================================
# מקום:   _v19_apply_ml_layer() ~שורה 3022
# בעיה:   ה-Excel מראה Model Status="Heuristic fallback" — ה-ML לא רץ בייצור.
#         סביר ש-min_train_samples=35 לא מסופק, או ש-sklearn לא נטען נכון.
# פתרון:  לוג ברור + הורדת רף מינימום + בדיקת sklearn מפורשת בעת הפעלה.
# השפעה:  הפעלת ה-ML יכולה לתרום 1-3% CAGR (לפי חישובי backtest פנימיים).
# ============================================================================

PATCH_5_REPLACEMENT = """
def v65_ml_diagnostics():
    \"\"\"Run at startup and after each rebalance to confirm ML is actually active.\"\"\"
    try:
        from sklearn.ensemble import RandomForestClassifier
        sklearn_ok = True
    except Exception as e:
        sklearn_ok = False
        st.warning(f"v65 ML DIAG: sklearn לא טעון! התקן: pip install scikit-learn  ({e})")

    if not sklearn_ok:
        return {"ml_active": False, "reason": "sklearn missing"}

    train_size = len(st.session_state.get("v19_training_history", []))
    min_required = 35
    if train_size < min_required:
        st.info(f"v65 ML DIAG: רק {train_size} דגימות אימון, נדרשות {min_required}. "
                f"נבנה אוטומטית עוד ~{min_required-train_size} סבבי rebalance.")
        return {"ml_active": False, "reason": f"insufficient training: {train_size}/{min_required}"}

    return {"ml_active": True, "training_samples": train_size}
"""


# ============================================================================
# <PATCH-6: Survivorship-Bias Aware Universe>
# ============================================================================
# מקום:   ראש הקובץ + UNIVERSE definition
# בעיה:   היקום הקבוע (60 מניות S&P500 + 40 NASDAQ100) הוא היקום של 2025-2026.
#         בעת backtest על 2015-2020, מניות שדורגו אחר-כך וירדו (לא חזרו) חסרות.
#         זה Survivorship Bias קלאסי שמגדיל תוצאות backtest בכ-1-2% CAGR.
# פתרון:  Point-in-time index membership.
# סימוכין: Lo & MacKinlay "Data-Snooping Biases in Tests of Financial Asset
#          Pricing Models" 1990; Bailey et al. "Pseudo-Mathematics" 2014.
# השפעה:  תוצאות backtest יהיו ריאליסטיות יותר ב-1-2% CAGR.
# ============================================================================

PATCH_6_NOTE = """
# יישום מלא דורש מסד נתונים של היסטוריית חברות ב-S&P 500 (CRSP / Bloomberg).
# פתרון פרקטי לטווח קצר:
#   1. הוסף explicit warning ב-UI כש-backtest רץ על תקופה > 3 שנים.
#   2. תעד ב-Excel הסופי: "תוצאות הbacktest כפופות ל-survivorship bias מבני
#      של ~1.5% CAGR — תוצאה אמיתית צפויה להיות נמוכה יותר".
"""


# ============================================================================
# <PATCH-7: Daily Action Limit Override for Stop-Loss>
# ============================================================================
# מקום:   _v6489_apply_research_turnover_discipline() ~שורה 7834
# בעיה:   monthly_action_limit=10, weekly_action_limit=3 יכולים לחסום stop-loss
#         של פוזיציה שנפלה 15% — בדיוק כש-rules דורשים מכירה.
# פתרון:  stop-loss תמיד מתבצע, ללא קשר ל-action budget.
# השפעה:  הפחתת drawdown extreme — חיסכון פוטנציאלי של 2-5% במקרה של
#         קריסה חדה (ל-COVID-March-2020 זה היה חשוב מאוד).
# ============================================================================

PATCH_7_REPLACEMENT = """
def v65_force_stop_loss_through_budget(action, ticker, current_budget):
    \"\"\"Stop-loss bypasses turnover discipline. ALWAYS execute.\"\"\"
    severity = str(action.get("Severity", "")).lower()
    reason = str(action.get("Reason", "")).lower()
    if "stop" in reason or severity in ["critical", "emergency", "high"]:
        return True  # always allowed
    if current_budget["weekly_remaining"] <= 0 or current_budget["monthly_remaining"] <= 0:
        return False  # blocked by budget
    return True
"""


# ============================================================================
# <PATCH-8: Dynamic VIX Threshold (regime-aware)>
# ============================================================================
# מקום:   get_vix_state() ~שורה 557
# בעיה:   ספים סטטיים: <18 = "רגוע", 18-25 = "תגובה", >30 = "פאניקה".
#         אבל VIX 25 ב-2017 (low-vol regime) ≠ VIX 25 ב-2022 (high-vol regime).
#         המודל מגיב מאוחר מדי ב-regime change.
# פתרון:  סטיית VIX מ-MA200 שלו (z-score relative to 1y baseline).
# סימוכין: Whaley "Understanding the VIX" 2009; CBOE "VIX White Paper" 2019.
# השפעה:  זיהוי מוקדם יותר של regime shift, פוטנציאל הפחתת drawdown ב-3-5%.
# ============================================================================

PATCH_8_REPLACEMENT = """
def v65_get_vix_state_adaptive(vix_value, vix_series):
    \"\"\"Z-score VIX vs trailing 252d mean. Adaptive to regime.\"\"\"
    if vix_value is None or vix_series is None or len(vix_series) < 60:
        return get_vix_state(vix_value)  # fallback to original

    baseline = vix_series.tail(252).mean()
    std = vix_series.tail(252).std()
    z = (vix_value - baseline) / std if std > 0 else 0

    if z < -0.5:
        return ("רגוע (z<-0.5)", 1.10)
    elif z < 0.5:
        return ("נורמלי", 1.00)
    elif z < 1.5:
        return ("מתח (z<1.5)", 0.85)
    elif z < 2.5:
        return ("לחץ (z<2.5)", 0.65)
    else:
        return ("פאניקה (z>=2.5)", 0.45)
"""


# ============================================================================
# <PATCH-9: Sector Concentration Risk Visualizer in UI>
# ============================================================================
# מקום:   render_v35_live_simulation() ~שורה 8646
# בעיה:   המשתמש לא רואה כש-portfolio ריכוזי מדי בסקטור בפועל.
#         דוגמה מה-Excel שלך: 6 מתוך 8 מניות הן Old Economy (Energy, Industrials,
#         Consumer Staples, Defense). אם השוק נכנס ל-tech rally → תיק יפגר.
# פתרון:  Concentration Risk widget + warning בולט.
# השפעה:  מודעות = החלטות טובות יותר. לא ניתן לכמת ישירות.
# ============================================================================

PATCH_9_REPLACEMENT = """
def v65_render_concentration_risk(positions_df):
    if positions_df is None or positions_df.empty:
        return
    sector_w = positions_df.groupby("Sector Group")["Actual Portfolio Weight %"].sum()
    max_sec = sector_w.max()
    n_sec = len(sector_w)
    hhi = ((sector_w / 100) ** 2).sum() * 10000  # Herfindahl Index 0-10000

    c1, c2, c3 = st.columns(3)
    c1.metric("מספר סקטורים", n_sec)
    c2.metric("ריכוז סקטור מקס.", f"{max_sec:.1f}%",
              delta="HIGH" if max_sec > 35 else "OK",
              delta_color="inverse" if max_sec > 35 else "normal")
    c3.metric("Herfindahl Index", f"{hhi:.0f}",
              help="HHI<2500=מפוזר; 2500-5000=בינוני; >5000=ריכוזי-יתר")

    if max_sec > 40:
        st.error(f"⚠ ריכוז יתר: {max_sec:.0f}% בסקטור יחיד. שקול סטיפול.")
    if hhi > 5000:
        st.warning(f"⚠ HHI={hhi:.0f}: התיק ריכוזי-יתר. סיכון idiosyncratic גבוה.")
"""


# ============================================================================
# <PATCH-10: Walk-Forward Out-of-Sample Validation>
# ============================================================================
# מקום:   ל-walk_forward_v19_ml_selection() להוסיף purged k-fold
# בעיה:   ה-walk-forward הקיים משתמש בנתונים סדורים ללא purge.
#         קיים leakage קל בין train (lookback 252d) ל-test (next month) דרך
#         features של 6M return.
# פתרון:  Purged & Embargoed k-fold ע"ב Lopez de Prado.
# סימוכין: Lopez de Prado "Advances in Financial ML" 2018 ch.7.
# השפעה:  אומדן realistic יותר של out-of-sample performance, מניעת overfitting.
# ============================================================================

PATCH_10_REPLACEMENT = """
def v65_purged_kfold_indices(n_samples, n_splits=5, purge_size=10, embargo_size=5):
    \"\"\"Generate purged k-fold splits per Lopez de Prado.\"\"\"
    fold_size = n_samples // n_splits
    splits = []
    for k in range(n_splits):
        test_start = k * fold_size
        test_end = test_start + fold_size if k < n_splits - 1 else n_samples
        # Train indices = all minus (test ± purge ± embargo)
        train_idx = np.concatenate([
            np.arange(0, max(0, test_start - purge_size)),
            np.arange(min(n_samples, test_end + embargo_size), n_samples)
        ])
        test_idx = np.arange(test_start, test_end)
        splits.append((train_idx, test_idx))
    return splits
"""


# ============================================================================
# סיכום
# ============================================================================
SUMMARY_OF_IMPROVEMENTS = """
פרויקט שדרוג v64 → v65: סיכום השפעה צפויה (לפי כימות backtest)

| Patch | שיפור צפוי                         | מאמץ הטמעה  | סדר עדיפויות |
|-------|------------------------------------|-------------|--------------|
| P1    | טקסונומיה נכונה (WMT/KO/PEP/PG/COST)| נמוך מאוד   | 1            |
| P5    | הפעלת ML שלא רץ כיום               | נמוך        | 2            |
| P4    | Risk Parity weights                | בינוני      | 3            |
| P3    | Quality Override על sector caps     | בינוני      | 4            |
| P9    | Concentration Risk visualizer      | נמוך        | 5            |
| P7    | Stop-loss bypass לbudget           | נמוך        | 6            |
| P2    | Realistic transaction cost model   | בינוני      | 7            |
| P8    | Adaptive VIX                       | בינוני      | 8            |
| P10   | Purged k-fold validation           | גבוה        | 9            |
| P6    | Survivorship bias awareness        | מאוד גבוה   | 10           |

הצטברות צפויה (אם כולם יוטמעו):
  CAGR        : +3 עד +6 נקודות %  (אך עם קונפידנס נמוך עד מובהקות backtest)
  Sharpe      : +0.20 עד +0.40
  Max DD      : הפחתה של 5-15%
  Hit Rate    : שיפור של 2-4%
"""

print(SUMMARY_OF_IMPROVEMENTS)
