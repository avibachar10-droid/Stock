Smart Stock Dashboard — v65
===========================

Owner:   Avi Bachar (avibachar10@gmail.com)
GitHub:  https://github.com/avibachar10-droid/Stock
Updated: 2026-05-11

WHAT THIS IS
------------
A Streamlit-based algorithmic stock dashboard that:
- Scores ~70 US stocks daily using a multi-factor model
- Selects 8 stocks for a paper-trading portfolio
- Manages stop-losses and position sizing (Risk Parity)
- Runs walk-forward backtests and visualizes results
- v65 patches deployed via monkey-patching (no rewrite of original code)

FOLDER STRUCTURE
----------------
src/      All Python source files (tracked in git)
build/    App-generated outputs: Excel, CSV, PDF (gitignored)
data/     Persistent state: v38_portfolio_memory.csv (gitignored)
venv/     Python virtual environment (gitignored)

HOW TO RUN
----------
1. Activate virtual environment:
   venv\Scripts\activate

2. Start the dashboard:
   streamlit run src/streamlit_stock_dashboard_v64_8_2.py

3. Verify the green banner at the top:
   "v65 ACTIVE - Patches: ['P1', 'P3', 'P4', 'P5', 'P7', 'P9'] | WMT: Consumer Staples / Defensive"

HOW TO RUN A BACKTEST
---------------------
1. Edit START_DATE and END_DATE in src/backtest_v64_validator.py (lines 42-43)
2. Run:
   python -X utf8 src/backtest_v64_validator.py
3. Results saved to build/backtest_results.xlsx and build/backtest_summary.txt

HOW TO RUN TESTS
----------------
   python src/v65_unit_test.py
   (should show: 17 passed, 0 failed)

GIT WORKFLOW
------------
After each work session:
   git add src/ HANDOVER.md README.txt
   git commit -m "describe what changed"
   git push

IMPORTANT NOTES
---------------
- Backtest numbers from the dashboard are inflated ~1.5x due to survivorship
  bias (static 2025 universe) and unrealistic 5bps transaction costs.
  Use backtest_v64_validator.py (20bps) for honest numbers.

- The model has never been tested with real money. Paper trade 60-90 days
  before deploying capital.

- v38_portfolio_memory.csv (in data/) is the daily portfolio state file.
  The app loads and saves it automatically — do not edit manually.

- Read HANDOVER.md for full technical context, open items, and session history.

DISCLAIMER
----------
This tool is for research and screening purposes only.
It does not constitute investment advice.
