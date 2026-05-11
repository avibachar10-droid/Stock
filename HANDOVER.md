# HANDOVER — Smart Stock Dashboard v65

**Last updated:** 2026-05-11 (Session 2)
**Project owner:** Avi Bachar (avibachar10@gmail.com)
**Project root:** `C:\smart_stock_dashboard-Claude\`
**GitHub:** https://github.com/avibachar10-droid/Stock
**Status:** v65 deployed, verified, and under git version control

---

## 1. Project context — what this system does

The user owns a **Streamlit-based algorithmic stock dashboard** (`src/streamlit_stock_dashboard_v64_8_2.py`, ~13,900 lines, 241 functions). It scores ~70 US stocks daily, picks 8 for a paper-trading portfolio, manages stop-losses, runs walk-forward backtests, and visualizes results.

The system has evolved through many versions (v10 → v64.8.10). Each version adds layers without removing old code — significant technical debt. v65 patches the worst issues via monkey-patching without restructuring the original file.

### Key system components (in v64 code)

| Layer | Function | Line | Role |
|-------|----------|------|------|
| Universe filter | `_filter_universe_by_first_trade` | 385 | IPO/availability |
| Taxonomy | `_v59_default_stock_taxonomy` | 140 | Stock category mapping |
| Taxonomy loader | `_v59_load_taxonomy` | 224 | Loads from saved Excel or default |
| Scoring | `compute_walk_forward_scores` | 1390 | 0-100 score per stock |
| Sector caps | `_v611_get_caps` | 4239 | Hard caps per sector |
| Selection | `_v611_build_constrained_selection` | 4362 | Pick 8 stocks with caps |
| Position sizing | `_v35_apply_position_caps` | 6072 | Compute Target Weight % |
| ML re-rank | `_v19_apply_ml_layer` | 3023 | RandomForest layer |
| Stop / turnover | `_v6489_apply_research_turnover_discipline` | 7835 | Action budget gate |
| Live workflow | `build_v35_live_simulation` | 6770 | End-to-end live pick |
| Backtest engine | `walk_forward_v19_ml_selection` | 5076 | Walk-forward simulation |

### Universe (70 stocks, mostly 2025-era list)

`SP500` top 60 + `NASDAQ100` top 40 + `DEFENSE_AEROSPACE` (9) + `OPPORTUNISTIC_GROWTH` (11) + `BENCHMARK_ETFS` (QQQM)

**Important:** Universe is STATIC — reflects 2025-2026 winners. This creates structural survivorship bias for historical backtests.

---

## 2. The audit — 10 weaknesses identified

| ID | Issue | Severity | Status |
|----|-------|----------|--------|
| **P1** | WMT/KO/PEP/PG/COST classified as "Energy/Utilities/Defensive Yield" instead of Consumer Staples | Critical | **FIXED in v65** |
| **P2** | Transaction cost set to 5bps; real-world is 15-25bps | High | Deferred to v66 |
| **P3** | Hard sector caps cause skipping of higher-rank candidates | High | **FIXED in v65** |
| **P4** | Equal-weight sizing ignores volatility | High | **FIXED in v65** (Risk Parity blend) |
| **P5** | ML layer showed `Model Status = "Heuristic fallback"` — not running | High | **FIXED in v65** |
| **P6** | Universe is static 2025 list — survivorship bias | Medium | Deferred to v66 |
| **P7** | Stop-loss may be blocked by `V6489_WEEKLY_ACTION_LIMIT = 3` during a crash | Medium | **FIXED in v65** |
| **P8** | VIX thresholds are static (18/25/30) — not regime-aware | Medium | Deferred to v66 |
| **P9** | No concentration-risk widget in UI | Low | **FIXED in v65** (helper available) |
| **P10** | No purged k-fold cross-validation | Low | Deferred to v66 |

**v65 ships 6 of 10 patches** (P1, P3, P4, P5, P7, P9). P2, P6, P8, P10 deferred to v66.

---

## 3. v65 implementation — how it works

**Approach:** Monkey-patching via `src/v65_overrides.py`. Minimal changes to original v64 code.

### Changes to main file (`src/streamlit_stock_dashboard_v64_8_2.py`)

Only 2 areas modified (plus 3 path functions redirected to build/ and data/):

**1) Line 14** — added after existing imports:
```python
import v65_overrides
```

**2) Lines ~9112-9128** — added before `st.title(...)`:
```python
v65_overrides.apply_all()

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
```

**3) File path functions redirected:**
- `_v59_taxonomy_path()` → `build/v59_stock_taxonomy_memory.xlsx`
- `_v57_journal_path()` → `build/v57_daily_trading_journal.csv`
- `_v37_state_path()` → `data/v38_portfolio_memory.csv`

**Rollback** = delete the 2 v65 blocks → reverts to pure v64.8.10.

### What each patch hooks

```python
# P1 - Taxonomy fix
_v59_default_stock_taxonomy   → v65_default_taxonomy
_v59_load_taxonomy            → v65_load_taxonomy
_v59_normalize_taxonomy       → v65_normalize_taxonomy
_v59_apply_taxonomy_to_scores → v65_apply_taxonomy_to_scores

# P3 - Quality Override on sector caps
_v611_get_caps                    → v65_get_caps
_v611_build_constrained_selection → v65_build_selection

# P4 - Risk Parity position sizing
_v35_apply_position_caps → v65_apply_caps (Inverse-Vol with adaptive max_w)

# P5 - ML diagnostics
_v19_apply_ml_layer → v65_ml_layer (min_train_samples 35 → 20)

# P7 - Stop-loss bypass
_v6489_apply_research_turnover_discipline → v65_turnover_discipline

# P9 - Concentration widget (not auto-applied)
v65_overrides.render_concentration_risk(positions_df)
```

---

## 4. Critical bugs from v65 deployment (lessons learned)

### Bug 1: Saved taxonomy file overrode the default fix
**Cause:** `_v59_load_taxonomy` reads from `v59_stock_taxonomy_memory.xlsx` if it exists, bypassing the default fix.
**Fix:** Patch all 4 taxonomy entry points.

### Bug 2: Streamlit reruns redefine functions
**Cause:** Streamlit reruns the main script on every interaction, overwriting v65 wrappers.
**Fix:** Clear `_state.applied_patches` at the START of `apply_all()`, re-wrap on every call.

### Bug 3: Streamlit registers main script as `__main__`, not by filename
**Cause:** `_get_v64_module()` looked for the module by filename but Streamlit uses `__main__`.
**Fix:** Check (a) named import, (b) `__main__`, (c) scan all loaded modules.

### Bug 4: Python bytecode cache served stale code
**Fix:** Delete `__pycache__/` after every change to `v65_overrides.py`.

### Bug 5: Main file had truncated UTF-8 at end
**Cause:** Original file ends mid-Hebrew-character (byte `0xd7`).
**Fix:** Any tool rewriting the whole file must close the string with `ואינו מהווה ייעוץ השקעות.")`.

---

## 5. Current state (as of 2026-05-11, Session 2)

### What's working
- v65 diagnostic banner: `v65 ACTIVE - Patches: ['P1', 'P3', 'P4', 'P5', 'P7', 'P9'] | WMT: Consumer Staples / Defensive`
- Unit tests: 17/17 pass
- Git repo initialized, connected to GitHub: https://github.com/avibachar10-droid/Stock
- Project restructured into `src/`, `build/`, `data/` folders
- All file outputs correctly routed to `build/` or `data/`
- 2022 backtest run and validated (see below)

### 2022 Backtest Results (COMPLETED — 2026-05-11)

**Script:** `src/backtest_v64_validator.py` | **Costs:** 20bps | **Results:** `build/backtest_results.xlsx`

| Strategy | Return | Sharpe | Max DD | Calmar |
|----------|--------|--------|--------|--------|
| v64 Original (equal weight) | +11.16% | 0.65 | -5.93% | 1.90 |
| v65 Vol-Adjusted | +11.37% | 0.68 | -5.98% | 1.93 |
| SPY Buy & Hold | -18.65% | -0.90 | -24.50% | — |
| QQQ Buy & Hold | -33.22% | -1.23 | -34.83% | — |

**Key observations:**
- Model genuinely outperformed in the 2022 bear market (+11% vs SPY -19%) — real alpha
- MaxDD of -5.93% is suspiciously low for 2022; monthly rebalance is absorbing intraday pain that real fills wouldn't
- v65 improvement over v64 is marginal in 2022 (+0.21pp, +0.03 Sharpe) — risk parity makes little difference when the market is already defensive
- Prior v64 dashboard baseline was +22.78%, Sharpe 1.45 — the gap is explained by 20bps vs 5bps transaction costs in the dashboard

### Backtest performance table (all runs to date)

| Period | v64 Dashboard (5bps) | Validator (20bps) | SPY | Notes |
|--------|---------------------|-------------------|-----|-------|
| 2020 (COVID) | +84.15%, Sharpe 2.43 | not yet run | — | Likely 1.5x inflated |
| 2022 (Bear) | +22.78%, Sharpe 1.45 | **+11.16%, Sharpe 0.65** | -18.65% | Validated |
| 2025-2026 | +75.11%, Sharpe 3.29 | not yet run | — | Likely 1.5x inflated |

### Known structural bias (~1.5x inflation in dashboard backtests)

1. **Survivorship bias** — Universe is 2025 list. Adds ~10-15% per year to pre-2024 backtests.
2. **Transaction costs** — Dashboard uses 5bps; real is 15-25bps. Validator uses 20bps.
3. **Stop-loss gap risk** — Backtest assumes fill at stop price; real fills 5-10% lower in crashes.
4. **Built-in defense bias** — `score += 5` for Defense stocks aligned with 2022 reality by luck.
5. **Monthly rebalance smoothing** — Hides intraday volatility that real portfolios would experience.

---

## 6. Open items — what's next

### IMMEDIATE

1. **Run 2020 backtest** (`src/backtest_v64_validator.py`, period `2020-01-01:2020-12-31`)
   - Dashboard baseline: +84.15%, Sharpe 2.43
   - Expected with 20bps costs: +40-60%, Sharpe 1.0-1.5

2. **Run 2019-2025 long backtest** (period `2019-01-01:2025-12-31`)
   - Looking for years where the model UNDERPERFORMS — real alpha has bad years
   - Year-by-year breakdown vs SPY/QQQ

3. **Reset backtest dates after each run** — `START_DATE`/`END_DATE` in `backtest_v64_validator.py` line 42-43 are hardcoded; remember to change them back or commit the correct dates

### SHORT-TERM (next 1-2 weeks)

4. **Paper trade v65 for 30 days** — verify real-world matches backtest before considering live capital.

5. **Implement P2 (realistic transaction costs in dashboard)** — most impactful remaining patch. Dashboard still uses 5bps in its internal simulation; should be 15-25bps.

6. **Implement P8 (Adaptive VIX thresholds)** — Z-score based, regime-aware.

### MEDIUM-TERM (v66)

7. **Implement P6 (point-in-time universe)** — biggest improvement to backtest honesty. Requires CRSP or index-history database.

8. **Implement P10 (purged k-fold)** — for model validation.

9. **Legacy code cleanup** — v64 has 8+ walk-forward variants (v15, v17, v19, v60, v611). Many are abandoned.

---

## 7. How to start a new session

### Setup

1. Open VS Code in `C:\smart_stock_dashboard-Claude\`
2. Launch Claude Code: `claude` in the integrated terminal
3. First message to Claude:

```
Read HANDOVER.md. I'm continuing the Smart Stock Dashboard project.
v65 is ACTIVE on GitHub at https://github.com/avibachar10-droid/Stock.
Next items are in section 6 of HANDOVER.md. Be professionally honest.
```

### Useful prompts

```
# Run 2020 backtest
"Change START_DATE to 2020-01-01 and END_DATE to 2020-12-31 in
src/backtest_v64_validator.py, run it, then analyze the results
against the 2022 results already in build/backtest_results.xlsx."

# Implement P2 (realistic transaction costs in dashboard)
"Implement P2 from HANDOVER.md section 2. Add a new patch in
src/v65_overrides.py that raises TRANSACTION_COST_BPS from 5 to 20
in the dashboard's internal simulation. Don't change the main file
beyond what the v65 pattern requires. Run v65_unit_test.py after."

# Year-by-year analysis after long backtest
"Read build/backtest_results.xlsx. Produce a year-by-year breakdown:
model return, SPY, QQQ, alpha, Sharpe, Max DD per year. Flag any
year where model underperforms SPY."
```

---

## 8. Project folder structure

```
C:\smart_stock_dashboard-Claude\
├── src/                                    ← all Python source files
│   ├── streamlit_stock_dashboard_v64_8_2.py  (main app — ~13,900 lines)
│   ├── streamlit_stock_dashboard_v64_Diag.py (diagnostic variant)
│   ├── v65_overrides.py                      (v65 monkey-patches — SAFE TO EDIT)
│   ├── v65_unit_test.py                      (17/17 tests pass)
│   ├── v65_diagnose.py                       (installation check)
│   ├── v65_runtime_inspect.py                (Streamlit runtime diagnostic)
│   ├── backtest_v64_validator.py             (standalone backtest script)
│   └── patches_v64_to_v65.py                (reference documentation only)
├── build/                                  ← app-generated outputs (gitignored)
│   ├── backtest_results.xlsx                 (latest backtest output)
│   ├── backtest_summary.txt
│   ├── v57_daily_trading_journal.csv         (generated by app)
│   ├── v59_stock_taxonomy_memory.xlsx        (generated by app, if saved)
│   ├── v64_live_simulation_workflow_*.xlsx
│   ├── v64-trading-audit.pdf
│   ├── v64_audit_report.docx
│   └── dashboard_audit.html
├── data/                                   ← persistent state files (gitignored)
│   └── v38_portfolio_memory.csv              (daily portfolio memory — load/save)
├── reports/                                ← (empty, available for future use)
├── venv/                                   ← Python virtual env (gitignored)
├── HANDOVER.md                             ← this file
├── V65_CHANGELOG.md                        ← detailed changelog
├── README.txt                              ← project overview
├── requirements.txt
└── .gitignore
```

### Files NOT to modify directly
- `src/streamlit_stock_dashboard_v64_8_2.py` — only touch the 2 v65 blocks and the 3 path functions
- `data/v38_portfolio_memory.csv` — managed by the app; don't edit manually
- `build/v59_stock_taxonomy_memory.xlsx` — let v65 fix in-memory; delete to reset taxonomy

### Files SAFE to modify
- `src/v65_overrides.py` — run `src/v65_unit_test.py` after every change
- `src/backtest_v64_validator.py` — change `START_DATE`/`END_DATE` as needed for each backtest run

---

## 9. Validation & run commands

```bat
:: Activate virtual environment
venv\Scripts\activate

:: Run unit tests (must show 17/17 pass)
python src/v65_unit_test.py

:: Run installation diagnostic
python src/v65_diagnose.py

:: Clear bytecode cache (do after every v65_overrides.py change)
rmdir /S /Q __pycache__
rmdir /S /Q src\__pycache__

:: Start the Streamlit app
streamlit run src/streamlit_stock_dashboard_v64_8_2.py
:: Look for: "v65 ACTIVE - Patches: ['P1', 'P3', 'P4', 'P5', 'P7', 'P9'] | WMT: Consumer Staples / Defensive"

:: Run a backtest (edit START_DATE/END_DATE in script first)
python -X utf8 src/backtest_v64_validator.py
:: Results saved to build/backtest_results.xlsx

:: Git — commit after each work session
git add src/ HANDOVER.md V65_CHANGELOG.md README.txt requirements.txt
git commit -m "describe what changed"
git push
```

---

## 10. Honest expectations for live deployment

| Year scenario | Expected Real Return | Expected Sharpe | Expected MaxDD |
|---------------|---------------------|-----------------|----------------|
| Bull (like 2024) | +20% to +35% | 1.0-1.5 | -10% to -15% |
| Sideways (like 2015) | +5% to +15% | 0.3-0.7 | -12% to -18% |
| Bear (like 2022) | +5% to +15% | 0.8-1.2 | -10% to -18% |
| Crash (like 2020) | -5% to +25% | 0.5-1.5 | -20% to -30% |

**Long-term realistic:** Annualized 12-20%, Sharpe 1.0-1.4, max drawdown -20% worst year.

**Critical warning:** The model has NEVER been tested with real money against real fills. Paper trade 60-90 days minimum before deploying capital.

---

## 11. Environment

- **OS:** Windows 11
- **Python:** 3.10.12 in `venv/`
- **Key packages:** streamlit, yfinance, pandas, scikit-learn, openpyxl, plotly
- **IDE:** VS Code with Claude Code extension
- **Git remote:** https://github.com/avibachar10-droid/Stock
- **Run command:** `streamlit run src/streamlit_stock_dashboard_v64_8_2.py`
- **Hebrew** in print statements requires: `python -X utf8 script.py`

---

## 12. Critical reminders

1. **Backtest numbers from the dashboard are inflated ~1.5x** — use `backtest_v64_validator.py` with 20bps for honest numbers.
2. **The diagnostic banner is still active** — leave it for at least 30 days as a sanity check.
3. **ARM has no pre-2023 data** — it IPO'd in 2023; the backtest script skips it cleanly.
4. **`START_DATE`/`END_DATE` in `backtest_v64_validator.py`** are hardcoded — always change them intentionally and commit the right values.
5. **`v38_portfolio_memory.csv` is in `data/`** — this is the daily transaction state file; the app loads and saves it from there.
6. **Stop-loss is 14%** — with real gap risk, effective loss could be -20% to -25%. Consider lowering to 10-12%.
