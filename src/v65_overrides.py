# -*- coding: utf-8 -*-
"""
================================================================================
v65_overrides.py — Override module for Smart Stock Dashboard v64.8.10
================================================================================
מטרה: שיפור 6 נקודות תורפה קריטיות בלי לגעת בקוד המקורי.
שיטה: monkey-patching של פונקציות נבחרות.

Patches מופעלים:
   P1 — תיקון טקסונומיה: WMT/KO/PEP/PG/COST → Consumer Staples
   P3 — Quality Override על Sector Caps
   P4 — Inverse-Volatility position sizing (Risk Parity)
   P5 — ML diagnostics + הפעלת ML
   P7 — Stop-Loss bypass לAction Budget
   P9 — Concentration Risk Widget

הוראות הפעלה (חשוב — קרא בעיון):

   הוסף 2 שורות ל-streamlit_stock_dashboard_v64_8_2.py:
   --------------------------------------------------------
   בראש הקובץ (אחרי ה-imports):
       import v65_overrides

   בסוף הקובץ (אחרי כל ה-def-ים, לפני שורות st.title/UI):
       v65_overrides.apply_all()
   --------------------------------------------------------

   Rollback: פשוט מחק את 2 השורות.

תיעוד מלא: V65_CHANGELOG.md
================================================================================
"""

import sys
import warnings

import numpy as np
import pandas as pd

V64_MODULE_NAME = "streamlit_stock_dashboard_v64_8_2"
V65_VERSION = "65.0.0-overrides"

V65_FLAGS = {
    "P1_taxonomy_fix":       True,
    "P3_quality_override":   True,
    "P4_risk_parity":        True,
    "P5_ml_diagnostics":     True,
    "P7_stop_loss_bypass":   True,
    "P9_concentration_ui":   True,
}

V65_CONFIG = {
    "risk_parity_max_weight":     0.18,
    "risk_parity_min_weight":     0.05,
    "quality_override_score":     75,
    "quality_override_max_extra": 1,
    "ml_min_train_samples":       20,
    "concentration_warn_pct":     40,
    "concentration_alert_pct":    55,
}


# ============================================================================
# Internal state
# ============================================================================
class _V65State:
    def __init__(self):
        self.applied_patches = []
        self.last_scores_df = None
        self.ml_diagnostic_run = False
        self.original_funcs = {}

_state = _V65State()


def _safe_log(msg):
    try:
        import streamlit as st
        st.toast(msg, icon="ℹ")
    except Exception:
        print(f"[v65] {msg}")


def _get_v64_module():
    """Find the v64 module. Streamlit runs the main script as __main__,
    not under its filename - so we check multiple candidates."""
    # 1) The named import path (when v64 is imported elsewhere)
    m = sys.modules.get(V64_MODULE_NAME, None)
    if m is not None and hasattr(m, "_v59_default_stock_taxonomy"):
        return m
    # 2) Streamlit runs main script as __main__
    m = sys.modules.get("__main__", None)
    if m is not None and hasattr(m, "_v59_default_stock_taxonomy"):
        return m
    # 3) Scan ALL loaded modules for one that looks like v64
    for name, mod in list(sys.modules.items()):
        if mod is not None and hasattr(mod, "_v59_default_stock_taxonomy") and hasattr(mod, "_v611_get_caps"):
            return mod
    return None


# ============================================================================
# PATCH 1 — Taxonomy fix
# ============================================================================
def _v65_apply_consumer_staples_fix(df):
    """תיקון מחלקות לConsumer Staples — מופעל הן על default והן על loaded taxonomy."""
    if df is None or not hasattr(df, "empty") or df.empty:
        return df
    if "Ticker" not in df.columns:
        return df
    cs_tickers = ["KO", "PEP", "PG", "WMT", "COST"]
    mask = df["Ticker"].astype(str).str.upper().isin(cs_tickers)
    if mask.any():
        if "Primary Category" in df.columns:
            df.loc[mask, "Primary Category"] = "Consumer Staples / Defensive"
        if "Style Tag" in df.columns:
            df.loc[mask, "Style Tag"] = "Defensive Compounder"
        if "Risk Type" in df.columns:
            df.loc[mask, "Risk Type"] = "Low"
        if "Notes" in df.columns:
            df.loc[mask, "Notes"] = "v65 fix: reclassified from Energy/Utilities"
    return df


def _patch_1_apply():
    if not V65_FLAGS["P1_taxonomy_fix"]:
        return
    m = _get_v64_module()
    if m is None:
        return
    if "_v59_default_stock_taxonomy" in _state.original_funcs:
        return  # already patched

    # תיקון 1 — _v59_default_stock_taxonomy (מקרה ללא קובץ שמור)
    if hasattr(m, "_v59_default_stock_taxonomy"):
        original_default = m._v59_default_stock_taxonomy
        def v65_default_taxonomy():
            return _v65_apply_consumer_staples_fix(original_default())
        m._v59_default_stock_taxonomy = v65_default_taxonomy
        _state.original_funcs["_v59_default_stock_taxonomy"] = original_default

    # תיקון 2 — _v59_load_taxonomy (מקרה עם קובץ שמור — הראשי בייצור!)
    if hasattr(m, "_v59_load_taxonomy"):
        original_load = m._v59_load_taxonomy
        def v65_load_taxonomy():
            return _v65_apply_consumer_staples_fix(original_load())
        m._v59_load_taxonomy = v65_load_taxonomy
        _state.original_funcs["_v59_load_taxonomy"] = original_load

    # תיקון 3 — _v59_normalize_taxonomy (מקרה שמועבר taxonomy מבחוץ)
    if hasattr(m, "_v59_normalize_taxonomy"):
        original_norm = m._v59_normalize_taxonomy
        def v65_normalize_taxonomy(df):
            return _v65_apply_consumer_staples_fix(original_norm(df))
        m._v59_normalize_taxonomy = v65_normalize_taxonomy
        _state.original_funcs["_v59_normalize_taxonomy"] = original_norm

    # תיקון 4 (v65.1) — _v59_apply_taxonomy_to_scores (Universe display path)
    # זה הניתוב שמשמש את ה-Universe Daily Scores tab. בלי הזה, WMT עדיין מוצג כ-Energy.
    if hasattr(m, "_v59_apply_taxonomy_to_scores"):
        original_apply = m._v59_apply_taxonomy_to_scores
        def v65_apply_taxonomy_to_scores(df):
            result = original_apply(df)
            # Post-process: force-fix Consumer Staples even if merge logic missed it
            return _v65_apply_consumer_staples_fix(result)
        m._v59_apply_taxonomy_to_scores = v65_apply_taxonomy_to_scores
        _state.original_funcs["_v59_apply_taxonomy_to_scores"] = original_apply

    _state.applied_patches.append("P1")


# ============================================================================
# PATCH 3 — Quality Override
# ============================================================================
def _patch_3_apply():
    if not V65_FLAGS["P3_quality_override"]:
        return
    m = _get_v64_module()
    if m is None or not hasattr(m, "_v611_get_caps") or not hasattr(m, "_v611_build_constrained_selection"):
        return
    if "_v611_get_caps" in _state.original_funcs:
        return
    original_get_caps = m._v611_get_caps
    original_build = m._v611_build_constrained_selection

    def v65_get_caps():
        caps = original_get_caps()
        scores = _state.last_scores_df
        if scores is None or len(scores) == 0:
            return caps
        if "Sector Group" not in scores.columns:
            return caps
        try:
            top8 = scores.head(8)
            min_score = V65_CONFIG["quality_override_score"]
            extra_allowed = V65_CONFIG["quality_override_max_extra"]
            sec_counts = top8.groupby("Sector Group").size().to_dict()
            for sec, cnt in sec_counts.items():
                cur_cap = int(caps.get(sec, 99))
                if cnt > cur_cap:
                    in_sec = top8[top8["Sector Group"] == sec]
                    in_sec_scores = pd.to_numeric(in_sec.get("Score", 0), errors="coerce").fillna(0)
                    in_sec_mom = pd.to_numeric(in_sec.get("Momentum Score", 0), errors="coerce").fillna(0)
                    high_q = in_sec[(in_sec_scores >= min_score) & (in_sec_mom > 0)]
                    if len(high_q) > cur_cap:
                        caps[sec] = cur_cap + extra_allowed
        except Exception as e:
            warnings.warn(f"[v65 P3] {e}")
        return caps

    def v65_build_selection(scores, persisted_rows, max_stocks, rank_col):
        _state.last_scores_df = scores
        try:
            return original_build(scores, persisted_rows, max_stocks, rank_col)
        finally:
            _state.last_scores_df = None

    m._v611_get_caps = v65_get_caps
    m._v611_build_constrained_selection = v65_build_selection
    _state.original_funcs["_v611_get_caps"] = original_get_caps
    _state.original_funcs["_v611_build_constrained_selection"] = original_build
    _state.applied_patches.append("P3")


# ============================================================================
# PATCH 4 — Inverse-Volatility position sizing
# ============================================================================
def _patch_4_apply():
    if not V65_FLAGS["P4_risk_parity"]:
        return
    m = _get_v64_module()
    if m is None or not hasattr(m, "_v35_apply_position_caps"):
        return
    if "_v35_apply_position_caps" in _state.original_funcs:
        return
    original = m._v35_apply_position_caps

    def v65_apply_caps(df, weight_col="Target Weight %", max_position=None, max_opp=None):
        if df is None or len(df) == 0:
            if max_position is not None:
                return original(df, weight_col, max_position, max_opp)
            return original(df, weight_col)

        try:
            out = df.copy()
            n = len(out)
            vols = pd.to_numeric(out.get("Volatility %", 30), errors="coerce").fillna(30)
            vols = vols.clip(lower=10, upper=80)
            inv_vol = 1.0 / vols
            risk_par = inv_vol / inv_vol.sum() * 100

            existing = pd.to_numeric(out[weight_col], errors="coerce").fillna(0)
            if existing.sum() > 0:
                existing_norm = existing / existing.sum() * 100
                blended = 0.6 * risk_par + 0.4 * existing_norm
            else:
                blended = risk_par

            equal_w = 100.0 / max(n, 1)
            max_w = max(V65_CONFIG["risk_parity_max_weight"] * 100, equal_w * 1.5)
            min_w = min(V65_CONFIG["risk_parity_min_weight"] * 100, equal_w * 0.4)

            for _ in range(8):
                blended = blended.clip(lower=min_w, upper=max_w)
                tot = blended.sum()
                if tot > 0:
                    blended = blended / tot * 100
                if blended.max() <= max_w + 0.01 and blended.min() >= min_w - 0.01:
                    break

            out[weight_col] = blended.round(4)
        except Exception as e:
            warnings.warn(f"[v65 P4] {e}, using original")
            if max_position is not None:
                return original(df, weight_col, max_position, max_opp)
            return original(df, weight_col)

        if max_position is not None:
            return original(out, weight_col, max_position, max_opp)
        return original(out, weight_col)

    m._v35_apply_position_caps = v65_apply_caps
    _state.original_funcs["_v35_apply_position_caps"] = original
    _state.applied_patches.append("P4")


# ============================================================================
# PATCH 5 — ML diagnostics + lower threshold
# ============================================================================
def _patch_5_apply():
    if not V65_FLAGS["P5_ml_diagnostics"]:
        return
    m = _get_v64_module()
    if m is None:
        return
    try:
        from sklearn.ensemble import RandomForestClassifier
        m.SKLEARN_AVAILABLE = True
        m.RandomForestClassifier = RandomForestClassifier
        sklearn_ok = True
    except Exception:
        sklearn_ok = False

    if not hasattr(m, "_v19_apply_ml_layer"):
        return
    if "_v19_apply_ml_layer" in _state.original_funcs:
        return
    original = m._v19_apply_ml_layer

    def v65_ml_layer(scores, train_rows, ml_threshold=0.50, min_train_samples=None,
                      use_sklearn=True, current_date=None, train_window_days=540, vix_context=None):
        threshold = V65_CONFIG["ml_min_train_samples"]
        if min_train_samples is None or min_train_samples > threshold:
            min_train_samples = threshold
        if not _state.ml_diagnostic_run:
            _state.ml_diagnostic_run = True
            n = len(train_rows) if train_rows is not None else 0
            if not sklearn_ok:
                _safe_log("v65 ML: sklearn לא מותקן — pip install scikit-learn")
            elif n < min_train_samples:
                _safe_log(f"v65 ML: {n}/{min_train_samples} דגימות אימון")
            else:
                _safe_log(f"v65 ML: פעיל ({n} דגימות, sklearn OK)")
        return original(scores, train_rows, ml_threshold, min_train_samples,
                         use_sklearn, current_date, train_window_days, vix_context)

    m._v19_apply_ml_layer = v65_ml_layer
    _state.original_funcs["_v19_apply_ml_layer"] = original
    _state.applied_patches.append("P5")


# ============================================================================
# PATCH 7 — Stop-Loss bypass
# ============================================================================
def _patch_7_apply():
    if not V65_FLAGS["P7_stop_loss_bypass"]:
        return
    m = _get_v64_module()
    if m is None or not hasattr(m, "_v6489_apply_research_turnover_discipline"):
        return
    if "_v6489_apply_research_turnover_discipline" in _state.original_funcs:
        return
    original = m._v6489_apply_research_turnover_discipline

    def v65_turnover_discipline(*args, **kwargs):
        result = original(*args, **kwargs)
        if isinstance(result, pd.DataFrame) and not result.empty:
            try:
                if "Reason" in result.columns and "Execute?" in result.columns:
                    is_stop = result["Reason"].astype(str).str.lower().str.contains(
                        "stop|emergency|critical", na=False, regex=True)
                    if is_stop.any():
                        result.loc[is_stop, "Execute?"] = "Yes"
                        if "Policy Rule" in result.columns:
                            result.loc[is_stop, "Policy Rule"] = "v65: Stop-loss bypasses budget"
            except Exception as e:
                warnings.warn(f"[v65 P7] {e}")
        return result

    m._v6489_apply_research_turnover_discipline = v65_turnover_discipline
    _state.original_funcs["_v6489_apply_research_turnover_discipline"] = original
    _state.applied_patches.append("P7")


# ============================================================================
# PATCH 9 — Concentration Widget
# ============================================================================
def render_concentration_risk(positions_df):
    if not V65_FLAGS["P9_concentration_ui"]:
        return
    try:
        import streamlit as st
    except ImportError:
        return
    if positions_df is None or len(positions_df) == 0:
        return

    weight_col = None
    for c in ["Actual Portfolio Weight %", "Target Weight %", "Portfolio Weight %", "Weight %"]:
        if c in positions_df.columns:
            weight_col = c
            break
    if weight_col is None:
        return

    sector_col = None
    for c in ["Sector Group", "Sector", "Primary Category"]:
        if c in positions_df.columns:
            sector_col = c
            break
    if sector_col is None:
        return

    df = positions_df.dropna(subset=[weight_col]).copy()
    if df.empty:
        return

    sector_w = df.groupby(sector_col)[weight_col].sum().sort_values(ascending=False)
    max_pct = float(sector_w.iloc[0]) if len(sector_w) > 0 else 0
    max_name = str(sector_w.index[0]) if len(sector_w) > 0 else "—"
    n_sec = int(len(sector_w))
    hhi = float(((sector_w / 100) ** 2).sum() * 10000)

    st.markdown("### 🔍 Concentration Risk (v65)")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("מספר סקטורים", n_sec)
    delta_color = "inverse" if max_pct > V65_CONFIG["concentration_warn_pct"] else "normal"
    c2.metric("ריכוז מקסימלי", f"{max_pct:.1f}%", delta=f"top: {max_name}", delta_color=delta_color)
    hhi_status = "ריכוזי" if hhi > 5000 else ("בינוני" if hhi > 2500 else "מפוזר")
    c3.metric("HHI", f"{hhi:.0f}", delta=hhi_status,
               delta_color="inverse" if hhi > 5000 else "normal")

    old_econ_cats = ["Defense/Aerospace", "Energy / Utilities",
                      "Energy / Utilities / Defensive Yield",
                      "Industrials / Infrastructure / Consumer",
                      "Consumer Staples / Defensive", "Industrials"]
    cat_col = "Primary Category" if "Primary Category" in df.columns else sector_col
    old_econ_pct = float(df[df[cat_col].astype(str).isin(old_econ_cats)][weight_col].sum())
    c4.metric("Old Economy %", f"{old_econ_pct:.1f}%",
               delta="bias" if old_econ_pct > 60 else "balanced",
               delta_color="inverse" if old_econ_pct > 60 else "normal")

    if max_pct > V65_CONFIG["concentration_alert_pct"]:
        st.error(f"⚠ ריכוז סיכון גבוה: {max_pct:.0f}% ב-{max_name}")
    elif max_pct > V65_CONFIG["concentration_warn_pct"]:
        st.warning(f"ריכוז סקטור משמעותי: {max_pct:.0f}% ב-{max_name}")

    if old_econ_pct > 70:
        st.info(f"💡 התיק מוטה Old Economy ({old_econ_pct:.0f}%). אם השוק נכנס ל-tech rally, התיק יפגר.")

    with st.expander("פירוט סקטוריאלי מלא"):
        sw_df = sector_w.reset_index()
        sw_df.columns = ["Sector", "Weight %"]
        sw_df["Weight %"] = sw_df["Weight %"].round(2)
        st.dataframe(sw_df, hide_index=True, use_container_width=True)


# ============================================================================
# Public API
# ============================================================================
def apply_all():
    """החל את כל ה-patches המופעלים. Streamlit-aware: מאפס state ומפעיל מחדש כל קריאה.
    Streamlit reruns the main script on every interaction, which redefines v64 functions
    back to their originals - so we must re-wrap them on each call."""
    # Reset state on every call — Streamlit redefines functions each rerun
    _state.applied_patches.clear()
    _state.original_funcs.clear()

    _patch_1_apply()
    _patch_3_apply()
    _patch_4_apply()
    _patch_5_apply()
    _patch_7_apply()
    if V65_FLAGS["P9_concentration_ui"]:
        _state.applied_patches.append("P9")
    if _state.applied_patches:
        _safe_log(f"v65 overrides applied: {sorted(set(_state.applied_patches))}")


def get_status():
    return {
        "version": V65_VERSION,
        "applied_patches": sorted(set(_state.applied_patches)),
        "flags": dict(V65_FLAGS),
        "config": dict(V65_CONFIG),
    }


def disable_patch(patch_id):
    flag_map = {"P1": "P1_taxonomy_fix", "P3": "P3_quality_override",
                 "P4": "P4_risk_parity", "P5": "P5_ml_diagnostics",
                 "P7": "P7_stop_loss_bypass", "P9": "P9_concentration_ui"}
    if patch_id in flag_map:
        V65_FLAGS[flag_map[patch_id]] = False


__all__ = ["apply_all", "get_status", "disable_patch", "render_concentration_risk",
           "V65_FLAGS", "V65_CONFIG", "V65_VERSION"]


# Optional auto-apply on import — only if v64 is fully loaded
def _try_auto_apply():
    m = _get_v64_module()
    if m is None:
        return False
    required = ["_v59_default_stock_taxonomy", "_v611_get_caps",
                "_v35_apply_position_caps", "_v19_apply_ml_layer",
                "_v6489_apply_research_turnover_discipline"]
    if all(hasattr(m, fn) for fn in required):
        appl