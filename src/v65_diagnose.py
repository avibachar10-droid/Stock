# -*- coding: utf-8 -*-
"""
v65_diagnose.py - Run this BEFORE starting Streamlit to check if v65 is correctly installed.

Usage:
    cd C:\\smart_stock_dashboard-Claude
    python v65_diagnose.py
"""
import os
import sys
import shutil
from pathlib import Path

OK = "[OK]"
FAIL = "[FAIL]"
WARN = "[WARN]"

print("=" * 70)
print("v65 Installation Diagnostic")
print("=" * 70)

cwd = Path.cwd()
print(f"Working dir: {cwd}")

# 1. Check v65_overrides.py exists and has the new patches
v65_path = cwd / "v65_overrides.py"
if not v65_path.exists():
    print(f"{FAIL}  v65_overrides.py NOT FOUND in {cwd}")
    sys.exit(1)

with open(v65_path, "r", encoding="utf-8") as f:
    content = f.read()

print(f"{OK}  v65_overrides.py exists ({len(content)} bytes)")

# Check for the new fix (load_taxonomy patch)
if "_v59_load_taxonomy" in content and "v65_load_taxonomy" in content:
    print(f"{OK}  P1 fix v2 present (patches load_taxonomy)")
else:
    print(f"{FAIL}  P1 fix v2 MISSING - you have the old version")
    print("       Re-download v65_overrides.py from latest deliverable")
    sys.exit(1)

if "_v65_apply_consumer_staples_fix" in content:
    print(f"{OK}  Consumer Staples fix function present")
else:
    print(f"{FAIL}  Consumer Staples fix function missing")
    sys.exit(1)

# 2. Clear Python bytecode cache to force reload
pycache = cwd / "__pycache__"
if pycache.exists():
    for f in pycache.iterdir():
        if "v65" in f.name.lower():
            try:
                f.unlink()
                print(f"{OK}  Cleared bytecode cache: {f.name}")
            except Exception as e:
                print(f"{WARN}  Could not delete {f.name}: {e}")
else:
    print(f"{OK}  No __pycache__ to clear")

# 3. Check that the main file has the import + apply lines
main_file = cwd / "streamlit_stock_dashboard_v64_8_2.py"
if not main_file.exists():
    print(f"{FAIL}  streamlit_stock_dashboard_v64_8_2.py NOT FOUND")
    sys.exit(1)

with open(main_file, "r", encoding="utf-8") as f:
    main_content = f.read()

import_line_present = "import v65_overrides" in main_content
apply_line_present = "v65_overrides.apply_all()" in main_content

if import_line_present:
    print(f"{OK}  'import v65_overrides' line found in main file")
else:
    print(f"{FAIL}  'import v65_overrides' line MISSING from main file!")

if apply_line_present:
    print(f"{OK}  'v65_overrides.apply_all()' line found in main file")
else:
    print(f"{FAIL}  'v65_overrides.apply_all()' line MISSING from main file!")

if not (import_line_present and apply_line_present):
    print("\nFix: open streamlit_stock_dashboard_v64_8_2.py and add the 2 lines.")
    sys.exit(1)

# 4. Check the saved taxonomy file
tax_file = cwd / "v59_stock_taxonomy_memory.xlsx"
if tax_file.exists():
    print(f"{WARN}  Saved taxonomy file exists: {tax_file.name}")
    print(f"       v65 will fix this in-memory at runtime")
    try:
        import pandas as pd
        df = pd.read_excel(tax_file)
        wmt = df[df["Ticker"].astype(str).str.upper() == "WMT"]
        if not wmt.empty:
            cat = wmt.iloc[0].get("Primary Category", "")
            print(f"       WMT in saved file: {cat}")
            if "Energy" in str(cat):
                print(f"{WARN}  Saved file has OLD WMT classification (will be fixed in-memory)")
            elif "Consumer Staples" in str(cat):
                print(f"{OK}  Saved file already has correct WMT classification")
        else:
            print(f"       WMT not in saved taxonomy file")
    except Exception as e:
        print(f"{WARN}  Could not read taxonomy file: {e}")
else:
    print(f"{OK}  No saved taxonomy file - will use default with v65 fix applied")

# 5. Check for Streamlit cache
streamlit_cache = cwd / ".streamlit"
if streamlit_cache.exists():
    print(f"{WARN}  Found .streamlit folder - may contain cached data")
    print(f"       If WMT still shows wrong category, delete it")

# 6. Final
print()
print("=" * 70)
print("Next steps:")
print("=" * 70)
print("1. If any FAIL above, fix them before continuing")
print("2. STOP any running Streamlit (Ctrl+C in terminal)")
print("3. Run: streamlit run streamlit_stock_dashboard_v64_8_2.py")
print("4. WAIT for the page to fully load")
print("5. Look for a small toast notification (top-right):")
print('   "v65 overrides applied: [\'P1\', \'P3\', ...]"')
print("6. Click 'Clear cache' from Streamlit menu (top-right hamburger)")
print("7. Click 'Rerun' to refresh")
print("8. Go to Universe Daily Scores - check WMT category")
print()
print("If WMT still shows 'Energy / Utilities / Defensive Yield':")
print("   The v65 module is loaded but Streamlit is caching old display data.")
print("   Solution: in Streamlit menu (3 dots top-right) -> 'Clear cache'")
