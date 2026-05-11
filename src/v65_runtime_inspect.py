# -*- coding: utf-8 -*-
"""
v65_runtime_inspect.py — Streamlit-aware runtime inspector for v65 patches.

Usage:
    streamlit run v65_runtime_inspect.py

This is a SEPARATE Streamlit app. It imports v64 + v65, applies patches,
then prints DIAGNOSTIC info to identify exactly why WMT is not showing
as Consumer Staples.
"""
import sys
import streamlit as st
import pandas as pd

st.set_page_config(page_title="v65 Runtime Inspector", layout="wide")
st.title("🔍 v65 Runtime Inspector")
st.caption("This page imports v64 + v65 and reports the actual state of patches.")

# 1. Import v65 first
st.subheader("1. Import v65_overrides")
try:
    import v65_overrides
    st.success(f"v65_overrides imported. Version: {v65_overrides.V65_VERSION}")
except Exception as e:
    st.error(f"FATAL: cannot import v65_overrides: {e}")
    st.stop()

# 2. Show what file is loaded
st.code(f"v65_overrides.__file__ = {v65_overrides.__file__}")

# 3. Import v64 main module
st.subheader("2. Import v64 main module")
try:
    import streamlit_stock_dashboard_v64_8_2 as v64
    st.success("v64 module imported successfully")
except Exception as e:
    st.error(f"v64 import failed: {e}")
    st.code(str(e))
    st.stop()

# 4. Apply patches explicitly
st.subheader("3. Apply v65 patches")
v65_overrides.apply_all()
status = v65_overrides.get_status()
st.json(status)

if not status["applied_patches"]:
    st.error("⚠ No patches applied! v65 is not hooking into v64.")
    st.stop()

# 5. Check what is currently bound to _v59_load_taxonomy
st.subheader("4. Function identity check")
load_fn = v64._v59_load_taxonomy
default_fn = v64._v59_default_stock_taxonomy
st.write(f"v64._v59_load_taxonomy = `{load_fn.__name__}` (id={id(load_fn)})")
st.write(f"v64._v59_default_stock_taxonomy = `{default_fn.__name__}` (id={id(default_fn)})")

if load_fn.__name__ == "v65_load_taxonomy":
    st.success("✅ _v59_load_taxonomy is patched to v65_load_taxonomy")
else:
    st.error(f"❌ _v59_load_taxonomy is NOT patched. Current name: {load_fn.__name__}")

if default_fn.__name__ == "v65_default_taxonomy":
    st.success("✅ _v59_default_stock_taxonomy is patched to v65_default_taxonomy")
else:
    st.error(f"❌ _v59_default_stock_taxonomy is NOT patched. Current name: {default_fn.__name__}")

# 6. Call the function directly and check WMT
st.subheader("5. Direct call to _v59_load_taxonomy()")
try:
    tax = v64._v59_load_taxonomy()
    if tax is None or tax.empty:
        st.error("Taxonomy is empty!")
    else:
        st.write(f"Taxonomy shape: {tax.shape}")
        # Filter to Consumer Staples tickers
        cs = tax[tax["Ticker"].astype(str).str.upper().isin(["KO", "PEP", "PG", "WMT", "COST"])]
        st.write("**Consumer Staples tickers — what does the taxonomy say?**")
        if cs.empty:
            st.error("None of KO/PEP/PG/WMT/COST found in taxonomy!")
        else:
            st.dataframe(cs[["Ticker", "Primary Category", "Sector Group", "Style Tag", "Risk Type"]],
                          use_container_width=True)

            # Verify WMT specifically
            wmt = tax[tax["Ticker"].astype(str).str.upper() == "WMT"]
            if wmt.empty:
                st.error("WMT NOT FOUND in taxonomy")
            else:
                wmt_cat = wmt.iloc[0]["Primary Category"]
                if "Consumer Staples" in str(wmt_cat):
                    st.success(f"✅ WMT Primary Category = '{wmt_cat}'  — patch IS working at this level")
                else:
                    st.error(f"❌ WMT Primary Category = '{wmt_cat}'  — patch NOT applied")
except Exception as e:
    st.error(f"Error calling _v59_load_taxonomy: {e}")

# 7. Look for the saved taxonomy file
st.subheader("6. Saved taxonomy file check")
from pathlib import Path
tax_file = Path.cwd() / "v59_stock_taxonomy_memory.xlsx"
if tax_file.exists():
    st.warning(f"Found saved file: {tax_file}")
    try:
        saved = pd.read_excel(tax_file)
        wmt_saved = saved[saved["Ticker"].astype(str).str.upper() == "WMT"]
        if not wmt_saved.empty:
            st.write(f"WMT in saved file: **{wmt_saved.iloc[0]['Primary Category']}**")
            if "Energy" in str(wmt_saved.iloc[0]['Primary Category']):
                st.error("Saved file has OLD WMT classification — patch should fix in-memory")
    except Exception as e:
        st.error(f"Cannot read saved file: {e}")
else:
    st.success("No saved taxonomy file — using default with v65 fix")

# 8. Test _v59_apply_taxonomy_to_scores directly
st.subheader("7. End-to-end: simulated universe row through full path")
test_row = pd.DataFrame([
    {"Ticker": "WMT", "Sector Group": "Core/Balanced", "Score": 82, "Primary Category": "Energy / Utilities / Defensive Yield"},
    {"Ticker": "KO",  "Sector Group": "Core/Balanced", "Score": 75},
    {"Ticker": "AAPL","Sector Group": "Mega Cap Quality", "Score": 70},
])
st.write("Input (with intentionally wrong WMT category):")
st.dataframe(test_row, use_container_width=True)

try:
    result = v64._v59_apply_taxonomy_to_scores(test_row)
    st.write("After _v59_apply_taxonomy_to_scores():")
    st.dataframe(result[["Ticker", "Primary Category", "Sector Group"]], use_container_width=True)

    wmt_result = result[result["Ticker"] == "WMT"]
    if not wmt_result.empty:
        wmt_final = wmt_result.iloc[0]["Primary Category"]
        if "Consumer Staples" in str(wmt_final):
            st.success(f"✅ End-to-end works: WMT becomes '{wmt_final}'")
        else:
            st.error(f"❌ End-to-end FAILS: WMT shows '{wmt_final}'")
            st.write("This means there's a path through `_v59_apply_taxonomy_to_scores` that bypasses the taxonomy")
except Exception as e:
    st.error(f"Error in end-to-end test: {e}")

# 9. Bytecode check
st.subheader("8. Loaded source check")
import inspect
try:
    src = inspect.getsource(v64._v59_load_taxonomy)
    st.code(src, language="python")
    if "v65" in src or "_v65_apply_consumer_staples_fix" in src:
        st.success("Function source contains v65 markers — wrapper is in place")
    else:
        st.error("Function source does NOT contain v65 markers — patch did NOT apply")
except Exception as e:
    st.error(f"Cannot inspect source: {e}")

st.divider()
st.info("Send a screenshot of this entire page so we can diagnose exactly where the issue is.")
