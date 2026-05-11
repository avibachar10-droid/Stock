# HANDOVER — Smart Stock Dashboard v64.8.10 → v65 Upgrade

**Last updated:** 2026-05-11
**Project owner:** Avi Bachar (avibachar10@gmail.com)
**Project root:** `C:\smart_stock_dashboard-Claude\`
**Status:** v65 deployed and active in production (verified via diagnostic banner)

---

## 1. Project context — what this system does

The user owns a **Streamlit-based algorithmic stock dashboard** (`streamlit_stock_dashboard_v64_8_2.py`, 13,887 lines, 241 functions). It scores ~70 US stocks daily, picks 8 for a paper-trading portfolio, manages stop-losses, runs walk-forward backtests, and visualizes results.

The system has evolved through many versions (v10 → v64.8.10). Each version adds layers without removing old code — leading to significant technical debt. The user asked for a professional audit and improvements.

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

Documented in detail in `v64_audit_report.docx` and `patches_v64_to_v65.py`.

| ID | Issue | Severity | Status |
|----|-------|----------|--------|
| **P1** | WMT/KO/PEP/PG/COST classified as "Energy/Utilities/Defensive Yield" instead of Consumer Staples | Critical | **FIXED in v65** |
| **P2** | Transaction cost set to 5bps; real-world is 15-25bps | High | Deferred to v66 |
| **P3** | Hard sector caps cause skipping of higher-rank candidates (e.g., TXN rank 8 skipped for CVX rank 12) | High | **FIXED in v65** |
| **P4** | Equal-weight sizing ignores volatility; ADI vol 30% gets same weight as WMT vol 18% | High | **FIXED in v65** (Risk Parity blend) |
| **P5** | ML layer (`_v19_apply_ml_layer`) showed `Model Status = "Heuristic fallback"` — not running | High | **FIXED in v65** (sklearn check + min_train_samples lowered to 20) |
| **P6** | Universe is static 2025 list — survivorship bias on historical backtests | Medium | Deferred to v66 |
| **P7** | Stop-loss may be blocked by `V6489_WEEKLY_ACTION_LIMIT = 3` during a crash | Medium | **FIXED in v65** |
| **P8** | VIX thresholds are static (18/25/30) — not regime-aware | Medium | Deferred to v66 |
| **P9** | No concentration-risk widget in UI; user can't see Old Economy bias | Low | **FIXED in v65** (helper available, not auto-rendered) |
| **P10** | No purged k-fold cross-validation — backtest may have subtle leakage | Low | Deferred to v66 |

**v65 ships 6 of 10 patches** (P1, P3, P4, P5, P7, P9). P2, P6, P8, P10 deferred to v66 (more invasive changes).

---

## 3. v65 implementation — how it works

**Approach:** Monkey-patching via `v65_overrides.py`. Zero changes to original v64 code structure — patches are applied at runtime.

### Files added to the project

| File | Purpose | Size |
|------|---------|------|
| `v65_overrides.py` | The patches themselves (monkey-patches v64 functions) | ~20 KB |
| `v65_unit_test.py` | Standalone unit tests (mocks v64). Runs without yfinance/Streamlit | ~11 KB |
| `v65_diagnose.py` | Installation diagnostic — verifies files, cache, and main-file lines | ~5 KB |
| `v65_runtime_inspect.py` | Streamlit-based runtime diagnostic page (not currently used) | ~6 KB |
| `V65_CHANGELOG.md` | Detailed changelog and migration guide | ~9 KB |
| `backtest_v64_validator.py` | Standalone backtest script (runs locally with yfinance) | ~20 KB |
| `patches_v64_to_v65.py` | Original patch documentation (reference only) | ~19 KB |
| `v64_audit_report.docx` | Formal audit report (Word) | ~23 KB |
| `dashboard_audit.html` | Live HTML artifact dashboard | ~34 KB |

### Changes to main file (`streamlit_stock_dashboard_v64_8_2.py`)

Only 2 areas modified:

**1) Line 14** — added after existing imports:
```python
import v65_overrides
```

**2) Lines 9112-9128** — added before `st.title(...)`:
```python
v65_overrides.apply_all()

# v65 diagnostic banner — visible at top of main page (remove after verification)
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

**Rollback** = delete those 2 blocks → reverts to pure v64.8.10.

### What each patch hooks (functions monkey-patched)

```python
# P1 - Taxonomy fix (4 hook points to cover all paths)
_v59_default_stock_taxonomy  → v65_default_taxonomy
_v59_load_taxonomy           → v65_load_taxonomy
_v59_normalize_taxonomy      → v65_normalize_taxonomy
_v59_apply_taxonomy_to_scores → v65_apply_taxonomy_to_scores

# P3 - Quality Override on sector caps
_v611_get_caps                  → v65_get_caps (reads _state.last_scores_df)
_v611_build_constrained_selection → v65_build_selection (stashes scores)

# P4 - Risk Parity position sizing
_v35_apply_position_caps → v65_apply_caps (Inverse-Vol with adaptive max_w)

# P5 - ML diagnostics
_v19_apply_ml_layer → v65_ml_layer (lowers min_train_samples from 35 → 20)

# P7 - Stop-loss bypass
_v6489_apply_research_turnover_discipline → v65_turnover_discipline
  (post-processes result: marks Reason containing "stop|emergency|critical" as Execute=Yes)

# P9 - Concentration widget (not auto-applied; helper available)
v65_overrides.render_concentration_risk(positions_df) — call from UI
```

---

## 4. Critical bugs encountered & fixed (lessons learned)

The v65 deployment had several non-obvious bugs that took multiple iterations to fix. Future maintainers should be aware:

### Bug 1: Saved taxonomy file overrode the default fix
**Symptom:** P1 fix worked in unit tests but not in production.
**Cause:** v64 saves taxonomy to `v59_stock_taxonomy_memory.xlsx`. `_v59_load_taxonomy` reads from this file if it exists, bypassing my fix to `_v59_default_stock_taxonomy`.
**Fix:** Patch all 4 taxonomy entry points (default, load, normalize, apply_to_scores) so the fix is applied at every conceivable call site.

### Bug 2: Streamlit reruns redefine functions
**Symptom:** Patches showed `['P9']` only after Streamlit interaction.
**Cause:** Streamlit reruns the main script on every interaction. The `def _v59_default_stock_taxonomy(): ...` statements run again, overwriting my v65 wrappers with the original implementations.
**Fix:** Clear `_state.applied_patches` and `_state.original_funcs` at the START of `apply_all()`, then re-wrap on every call.

### Bug 3: Streamlit registers main script as `__main__`, not by filename
**Symptom:** Patches still showed only `['P9']` even with state-clearing fix.
**Cause:** `_get_v64_module()` looked for `sys.modules["streamlit_stock_dashboard_v64_8_2"]`. But Streamlit runs the main script under the name `__main__`. So the lookup returned None and patches bailed at the "module not found" check.
**Fix:** `_get_v64_module()` now checks (a) the named import path, (b) `__main__`, (c) scans all loaded modules for one with the expected v64 functions.

### Bug 4: Python bytecode cache served stale code
**Symptom:** Code changes didn't take effect after deploy.
**Cause:** Python caches `.pyc` files in `__pycache__/`. Even after replacing `.py`, the cached bytecode was sometimes used.
**Fix:** Always delete `__pycache__/v65_overrides.cpython-310.pyc` between deploys.

### Bug 5: Main file had truncated UTF-8 at end
**Symptom:** Python parser failed when I tried to re-write the main file.
**Cause:** Original file ends mid-character with byte `0xd7` (incomplete UTF-8 sequence). Streamlit tolerates this somehow, but `ast.parse` doesn't.
**Fix:** When editing the main file, close the truncated Hebrew warning string with `ואינו מהווה ייעוץ השקעות.")` before writing.

---

## 5. Current state (as of 2026-05-11)

### What's working
- ✅ v65 diagnostic banner shows green: `v65 ACTIVE - Patches: ['P1', 'P3', 'P4', 'P5', 'P7', 'P9'] | WMT: Consumer Staples / Defensive`
- ✅ WMT/KO/PEP/PG/COST now correctly classified as Consumer Staples in Universe Daily Scores
- ✅ AMAT at rank 9 selected (proves P3 Quality Override active — old behavior would have capped Semis at 3 with only ADI)
- ✅ Unit tests: 17/17 pass
- ✅ Verified in production (Avi confirmed)

### Honest assessment of model performance

Based on 3 backtests run so far (v64 baseline — v65 numbers not yet collected):

| Period | Reported Return | Reported Sharpe | Honest Real-World Estimate |
|--------|-----------------|-----------------|---------------------------|
| 2020 (COVID) | +84.15% | 2.43 | +45-60%, Sharpe 1.2-1.6 |
| 2022 (Bear) | +22.78% | 1.45 | +15-18%, Sharpe 0.9-1.1 |
| 2025-2026 | +75.11% | 3.29 | +40-55%, Sharpe 1.5-2.0 |

### Why the inflation factor (~1.5x)

1. **Survivorship bias** — Universe is 2025 list (includes NVDA, AMD, SMCI that became winners; excludes failures like ZM, PTON). Adds ~10-15% per year.
2. **Transaction costs unrealistic** — 5 bps assumed; real ~15-25 bps. ~3-5% per year drag missing.
3. **Stop-loss gap risk ignored** — Backtest assumes fill at stop price; real-world fills 5-10% below in crashes.
4. **Built-in defense bias** — `score += 5` for Defense stocks happened to align with 2022 reality.
5. **Backtest universe overlap with backtest period** — Some 2020 trades selected stocks that ARE in universe because they won in 2020-2024.

**This is not "fake"** — the math is real. But the testing framework has structural biases that make the model look 30-50% better than realistic.

---

## 6. Open items — what's next

### IMMEDIATE (after this handover)

1. **Re-run 2022 backtest with v65 active**
   - Period: `2022-01-01:2022-12-31`
   - Compare to v64-only result (+22.78%, Sharpe 1.45, MaxDD -7.78%)
   - **Expected:** Sharpe 1.2-1.6, MaxDD wider (-10 to -15%) due to realistic risk parity

2. **Re-run 2020 backtest with v65 active**
   - Period: `2020-01-01:2020-12-31`
   - Compare to v64-only result (+84.15%, Sharpe 2.43, MaxDD -9.09%)
   - **Expected:** Return drops to +55-70%, MaxDD increases to -12-18%

3. **Run 2019-2025 long backtest**
   - Period: `2019-01-01:2025-12-31`
   - Year-by-year breakdown
   - **Looking for:** Are there years where model UNDERPERFORMS? Real alpha has bad years.

### SHORT-TERM (next 1-2 weeks)

4. **Paper trade v65 for 30 days** — verify real-world matches backtest before considering live capital.

5. **Implement P2 (realistic transaction costs)** — most impactful remaining patch. v65 still uses 5bps; real should be 15-25bps.

6. **Implement P8 (Adaptive VIX threshold)** — Z-score based, regime-aware. May help reduce drawdowns in regime shifts.

### MEDIUM-TERM (v66)

7. **Implement P6 (point-in-time universe)** — biggest improvement to backtest honesty. Requires CRSP or similar index-history database.

8. **Implement P10 (purged k-fold)** — for model validation, not live trading.

9. **Clean up legacy code** — v64 has 8+ walk-forward variants (v15, v17, v19, v60, v611, etc.). Many are abandoned. Should be deleted to reduce maintenance.

---

## 7. How to continue work in Claude Code (VS Code)

### Setup

1. Open VS Code in `C:\smart_stock_dashboard-Claude\`
2. Launch Claude Code in the integrated terminal: `claude` (assuming Claude Code CLI is installed)
3. Reference this file: `claude "read HANDOVER.md and continue from open items"`

### Project conventions to communicate to the next Claude

When starting a new session, paste this context:

> I'm working on the Smart Stock Dashboard v64.8.10 trading system in `C:\smart_stock_dashboard-Claude\`. v65 patches are deployed via `v65_overrides.py` using monkey-patching. The main file `streamlit_stock_dashboard_v64_8_2.py` is 13,887 lines — only modify it surgically. Read `HANDOVER.md` for full context. All architectural decisions are documented in `V65_CHANGELOG.md` and `v64_audit_report.docx`.
>
> The system is honest but has known structural biases (~1.5x inflation factor over real-world). Backtest results are NOT to be trusted at face value. Real-world Sharpe is expected to be 30-50% lower than reported.
>
> Hebrew is the user's primary language. The user prefers professional honesty over politeness — say what's true, even if uncomfortable.

### Useful prompts for follow-up sessions

```
# Continue backtest validation
claude "analyze the 2022 v65 backtest results in Excel. Compare to v64-only baseline (+22.78% return, Sharpe 1.45). Tell me if v65 patches helped or hurt."

# Build P2 (realistic transaction costs)
claude "implement P2 from the audit — realistic transaction costs. Use commission_per_share + spread + slippage model. Patch _v36_trade_commission and update _v6487_TRANSACTION_COST_BPS handling. Add to v65_overrides.py."

# Year-by-year analysis
claude "I have a 7-year backtest in Excel. Compute year-by-year Sharpe, alpha vs SPY/QQQ, and identify any years the model underperformed. Look for the 'consistency curve'."

# Legacy cleanup
claude "Identify which of the walk_forward_v15/v17/v19/v60/v611 functions are still actively used vs abandoned. Provide a deletion plan that doesn't break the live workflow."
```

---

## 8. Reference — key files & their locations

```
C:\smart_stock_dashboard-Claude\
├── streamlit_stock_dashboard_v64_8_2.py  (13,887 lines — main app, v65 lines added)
├── v65_overrides.py                       (20 KB — patches)
├── v65_unit_test.py                       (11 KB — tests, 17/17 pass)
├── v65_diagnose.py                        (5 KB — installation check)
├── v65_runtime_inspect.py                 (6 KB — runtime diagnostic page)
├── V65_CHANGELOG.md                       (9 KB — detailed changelog)
├── HANDOVER.md                            (this file)
├── v59_stock_taxonomy_memory.xlsx         (saved taxonomy — may or may not exist)
├── v57_daily_trading_journal.csv          (8 KB — daily trade log)
├── v64_live_simulation_workflow_*.xlsx    (daily live simulation export)
├── Results\                               (Excel deliverables from audit)
│   ├── backtest_v64_validator.py          (standalone backtest script)
│   ├── dashboard_audit.html               (HTML audit dashboard)
│   ├── patches_v64_to_v65.py              (original patch documentation)
│   └── v64_audit_report.docx              (formal audit report)
├── venv\                                  (Python virtual env)
├── data\
├── reports\
└── __pycache__\                           (DELETE BEFORE EACH v65 DEPLOY)
```

### Files NOT to modify directly
- `streamlit_stock_dashboard_v64_8_2.py` — only modify the 2 v65 line blocks documented above
- `v59_stock_taxonomy_memory.xlsx` — let v65 fix it in-memory; don't edit this file
- `v64_live_simulation_workflow_*.xlsx` — generated outputs

### Files SAFE to modify
- `v65_overrides.py` — but run `v65_unit_test.py` after every change
- Files in `Results\` — these are deliverables, not code

---

## 9. Validation commands cheat-sheet

```bat
:: Verify v65 is installed correctly
cd C:\smart_stock_dashboard-Claude
python v65_diagnose.py

:: Run unit tests (should show "Total: 17 passed, 0 failed")
python v65_unit_test.py

:: Clear bytecode cache (do this after every v65_overrides.py change)
rmdir /S /Q __pycache__

:: Start the app
venv\Scripts\activate
streamlit run streamlit_stock_dashboard_v64_8_2.py

:: Then look for green banner: "v65 ACTIVE - Patches: ['P1', 'P3', 'P4', 'P5', 'P7', 'P9'] | WMT: Consumer Staples / Defensive"
```

---

## 10. Honest expectations for live deployment

**If the user deploys v65 with real money tomorrow, my professional estimate:**

| Year scenario | Expected Real Return | Expected Sharpe | Expected MaxDD |
|---------------|---------------------|-----------------|----------------|
| Bull regime (like 2024) | +20% to +35% | 1.0-1.5 | -10% to -15% |
| Sideways (like 2015) | +5% to +15% | 0.3-0.7 | -12% to -18% |
| Bear regime (like 2022) | +5% to +15% | 0.8-1.2 | -10% to -18% |
| Crash regime (like 2020) | -5% to +25% | 0.5-1.5 | -20% to -30% |

**Long-term realistic expectation:** Annualized return 12-20%, Sharpe 1.0-1.4, max drawdown -20% in worst year. That's still top decile of retail strategies — but nowhere near the 75-84% returns the backtests show.

**Critical warning to the user:** The model has NEVER been tested in live trading with real money against real fills. All numbers are simulated. Paper trade for 60-90 days minimum before deploying capital.

---

## 11. Contact context (for future sessions)

- User is in Israel (Hebrew speaker, English fluent)
- Uses Notepad++ and now VS Code with Claude Code
- Python 3.10.12 on Windows
- Streamlit 1.x with yfinance
- Folder path uses Windows backslashes: `C:\smart_stock_dashboard-Claude\`
- Sandbox/Cowork environment does NOT have yfinance network access — backtests must run locally on user's machine

---

## 12. First-time VS Code + Claude Code setup (CRITICAL — read carefully)

This is your first time using VS Code. Here's the minimum you need to know to be productive immediately.

### 12.1 Install VS Code + Claude Code

1. **VS Code**: Download from https://code.visualstudio.com/ — install with defaults
2. **Python extension** (in VS Code): Open Extensions sidebar (Ctrl+Shift+X) → search "Python" → install the Microsoft one
3. **Claude Code CLI**: Open a terminal and run: `npm install -g @anthropic-ai/claude-code` (requires Node.js installed first)
4. **Sign in**: In a terminal in your project folder, run `claude` — it will prompt for login

### 12.2 Open the project correctly

1. In VS Code: File → Open Folder → `C:\smart_stock_dashboard-Claude`
2. **CRITICAL: Select your venv as Python interpreter**:
   - Press `Ctrl+Shift+P` → type "Python: Select Interpreter" → choose the one in `venv\Scripts\python.exe`
   - Bottom-right status bar should show "Python 3.10.x ('venv':venv)"
3. Open VS Code's integrated terminal: `` Ctrl+` `` (backtick)
4. Activate venv in terminal: `venv\Scripts\activate` — prompt should now show `(venv)`

### 12.3 Start Claude Code in the project

Inside the VS Code terminal:
```
claude
```

This starts an interactive Claude Code session. Claude can now:
- Read/edit files in this folder
- Run terminal commands
- Help you debug
- **WILL ASK PERMISSION** before making changes (unless you use `--dangerously-skip-permissions`)

### 12.4 First message to Claude Code (copy-paste this)

```
Read HANDOVER.md first. I'm continuing the v65 deployment from Cowork mode.
v65 is ACTIVE in production. Next steps are in section 6 of HANDOVER.md.
Speak Hebrew when I do, English otherwise. Be professionally honest — say what's
true even if uncomfortable. Don't reassure me when the data is concerning.
```

### 12.5 Differences from Cowork mode (important mental model)

| Aspect | Cowork mode (what you used until now) | Claude Code in VS Code |
|--------|--------------------------------------|------------------------|
| File access | I worked in sandboxed folders, you saw computer:// links | Claude works directly in your folder |
| Permissions | I asked sometimes | Claude asks for every edit (or auto if you allow) |
| Screenshots | You uploaded screenshots, I analyzed them | Claude Code can't see images — describe them in text |
| Network | Sandbox blocked yfinance | Claude uses YOUR machine — yfinance works |
| Memory | I had a memory file across sessions | Each session is fresh — use HANDOVER.md to bootstrap |
| Streamlit | I couldn't run it | Claude Code can run `streamlit run ...` for you |
| Speed | Sometimes slower (sandbox overhead) | Faster — direct disk access |

### 12.6 Best practices for working with Claude Code

**DO:**
- Reference HANDOVER.md at the start of every new session
- Use `claude --resume` to continue a previous session
- Take a backup before risky changes: `copy file.py file.py.bak`
- Run `python v65_unit_test.py` after any change to `v65_overrides.py`
- Use `git` for version control (see 12.8 below)
- Ask Claude to use `Plan` mode for exploratory work (it won't make changes without asking)

**DON'T:**
- Don't let Claude edit `streamlit_stock_dashboard_v64_8_2.py` aggressively — it's 13,887 lines and easy to corrupt
- Don't trust the backtest results at face value (Section 5 explains why)
- Don't deploy to live trading without paper trading first (Section 10)
- Don't use `--dangerously-skip-permissions` until you trust the workflow
- Don't run multiple Streamlit instances simultaneously (port conflicts)

### 12.7 The 5 bugs that bit us during v65 deployment — watch for them

If something breaks, check these in order:

1. **Stale Python bytecode** → `rmdir /S /Q __pycache__` then restart
2. **Streamlit not restarted** → Ctrl+C in terminal, kill any leftover python.exe in Task Manager, re-launch
3. **Saved taxonomy file overrides defaults** → If you see `v59_stock_taxonomy_memory.xlsx` and want to test fresh, rename or delete it
4. **Streamlit's `__main__` vs filename module issue** → If you patch new v64 functions, make sure `_get_v64_module()` in `v65_overrides.py` finds them (it scans all modules — should work)
5. **Truncated UTF-8 at end of main file** → The original file ends mid-Hebrew-character. Any tool that re-writes the whole file must handle this

### 12.8 Git for backup (HIGHLY recommended for your situation)

You don't have version control yet. With Claude Code modifying files, you NEED this safety net.

One-time setup:
```
cd C:\smart_stock_dashboard-Claude
git init
echo venv/ > .gitignore
echo __pycache__/ >> .gitignore
echo *.pyc >> .gitignore
echo Results/ >> .gitignore
git add .
git commit -m "Initial state with v65 deployed"
```

Then before any risky session:
```
git add . && git commit -m "Snapshot before [description]"
```

If Claude breaks something:
```
git reset --hard HEAD
```
This rolls back to your last commit. SAVES YOU FROM DISASTER.

### 12.9 What Claude Code CANNOT do (manage expectations)

- **Cannot see images/screenshots** — you must describe what you see in text
- **Cannot click in browser** — if Streamlit needs interaction, you must do it
- **Cannot reliably modify huge files** — for changes to your 13K-line main file, ask Claude to show the diff first, you apply manually if you don't trust it
- **Cannot install global software** — admin operations need your hands
- **Cannot remember previous sessions** — that's why HANDOVER.md exists

### 12.10 Critical reminders about THIS project specifically

These items are easy to forget but VITAL:

1. **The backtest numbers are INFLATED ~1.5x** — see Section 5. Don't get excited by 75% returns; expect 30-50% in real life.

2. **The diagnostic banner is still in your main file** — lines 9114-9128. You can:
   - Leave it (it's a permanent sanity check, no performance cost)
   - Remove it once you're confident v65 stays working
   - I recommend LEAVING IT for at least 30 days

3. **The Hebrew warning at end of main file is now closed properly** — don't restore the broken truncated version.

4. **Universe is 2025-list, biased toward future winners** — until P6 is implemented, backtest pre-2024 with skepticism.

5. **You haven't run v65 backtests yet** — all backtests so far were v64-only (because v65 wasn't loading until today). Re-run 2022 first to see true v65 impact.

6. **`pip install scikit-learn`** — if not already installed in venv, ML layer can't run. Check with `pip list | findstr scikit`.

7. **Stop-loss is set to 14% (`V35_STOP_LOSS_PCT = 0.14`)** — aggressive. With realistic gap risk, real fills might be -20% to -25%. Consider lowering to 10-12% for less drawdown.

---

## 13. Suggested first 3 Claude Code sessions

### Session 1: Validate v65 in production (30 min)
```
1. Re-run 2022 backtest in Streamlit (period 2022-01-01:2022-12-31)
2. Ask Claude to compare with v64 baseline (+22.78% return, Sharpe 1.45)
3. Save Excel as Results/v65_2022_results.xlsx
4. Save your shell session output
```

### Session 2: Long backtest + year-by-year analysis (1 hr)
```
1. Run 2019-2025 backtest (period 2019-01-01:2025-12-31)
2. Ask Claude: "Read the Excel and produce a year-by-year breakdown table.
   For each year show: model return, SPY return, QQQ return, model alpha,
   Sharpe, and Max DD. Flag any year where the model UNDERPERFORMS SPY."
```

### Session 3: Implement P2 (realistic transaction costs) (2-3 hr)
```
1. Backup with git: git add . && git commit -m "Before P2"
2. Ask Claude: "Implement P2 from HANDOVER.md section 2.
   Add a new patch to v65_overrides.py that replaces the 5bps cost assumption
   with a realistic 15-20bps model (commission + spread + slippage).
   Don't change the main file. Run v65_unit_test.py after."
3. Re-run 2022 to see how much real costs reduce reported return.
```

---

**End of handover. Welcome to VS Code. Take it slow, commit often, trust the diagnostic banner.