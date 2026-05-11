# Smart Stock Dashboard v65.0.0 — Changelog & Migration Guide

**תאריך:** 10 במאי 2026
**שיטה:** Override Module (monkey-patching) — ללא נגיעה בקוד המקורי
**Rollback:** מחיקת 2 שורות import = חזרה מלאה ל-v64.8.10

---

## הוראות הפעלה (3 צעדים)

### צעד 1 — וודא שהקבצים קיימים
בתיקייה הראשית של הפרויקט:
```
C:\smart_stock_dashboard-Claude\
├── streamlit_stock_dashboard_v64_8_2.py     (קובץ קיים — לא נוגעים)
├── v65_overrides.py                         (חדש)
├── v65_unit_test.py                         (חדש — אופציונלי, לבדיקה)
└── V65_CHANGELOG.md                         (קובץ זה)
```

### צעד 2 — וודא שהבדיקה היחידנית עוברת
```bat
cd C:\smart_stock_dashboard-Claude
python v65_unit_test.py
```
תוצאה צפויה: `Total: 17 passed, 0 failed`

אם sklearn לא מותקן ועדיין תרצה להפעיל את ה-ML:
```bat
pip install scikit-learn
```

### צעד 3 — הוסף 2 שורות בקובץ הראשי
פתח את `streamlit_stock_dashboard_v64_8_2.py`:

**(א) בראש הקובץ אחרי כל ה-imports** (לפני `warnings.filterwarnings`):
```python
import v65_overrides
```

**(ב) בסוף הקובץ** (אחרי כל ה-`def`-ים, **לפני** השורות `st.title(...)` של ה-UI שמתחילות בערך בשורה 9111):
```python
v65_overrides.apply_all()
```

### Rollback
פשוט מחק את 2 השורות. הקוד יחזור להתנהגות v64.8.10 המקורית.

---

## רשימת השינויים (6 patches)

| ID | תיאור | פונקציה שמתוקנת | השפעה צפויה |
|----|-------|-----------------|-------------|
| P1 | תיקון טקסונומיה: KO/PEP/PG/WMT/COST → Consumer Staples | `_v59_default_stock_taxonomy` | תיקון analytics, dashboard accuracy |
| P3 | Quality Override על Sector Caps | `_v611_get_caps` + `_v611_build_constrained_selection` | +1.5-3% CAGR בtrend strong |
| P4 | Inverse-Volatility position sizing (Risk Parity) | `_v35_apply_position_caps` | +0.10-0.20 Sharpe, -15% MaxDD |
| P5 | ML diagnostics + הפעלת ML | `_v19_apply_ml_layer` + sklearn detection | +1-3% CAGR (אם ML עובד) |
| P7 | Stop-Loss bypass לAction Budget | `_v6489_apply_research_turnover_discipline` | -2-5% MaxDD ב-tail event |
| P9 | Concentration Risk Widget | פונקציה חדשה `render_concentration_risk` | מודעות ל-overconcentration |

---

## פרטי כל patch

### P1 — Taxonomy Fix
**הבעיה:** `_v59_default_stock_taxonomy()` שורה 165 קבץ XOM/CVX/NEE/PM (Energy/Utilities) יחד עם KO/PEP/PG/WMT/COST (Consumer Staples) תחת קטגוריה "Energy / Utilities / Defensive Yield". זו שגיאה.

**הפתרון:** Wrapper על `_v59_default_stock_taxonomy` שמקצה ל-5 ה-Consumer Staples קטגוריה חדשה: `"Consumer Staples / Defensive"`.

**אימות:** ב-Excel הסימולציה: WMT צריך להופיע עם Primary Category = `"Consumer Staples / Defensive"` במקום `"Energy / Utilities / Defensive Yield"`.

### P3 — Quality Override
**הבעיה:** Hard caps על Semiconductors=3 ו-Mega=2 גרמו לדילוג על TXN/MRK/CSCO/AMAT (rank 8-11) לטובת CVX (rank 12).

**הפתרון:** `_v611_get_caps` הופך לdynamic. אם ב-top-8 יש >cap מועמדים בסקטור עם Score≥75 ו-Momentum>0, ה-cap מורם ב-1.

**אימות:** במצבי momentum סקטוריאלי חזק (לדוגמה AI rally Q4 2025), צפה לראות 4 Semis בתיק במקום 3.

### P4 — Risk Parity
**הבעיה:** משקלים שווים בין ADI (vol 30%) ל-WMT (vol 18%) → תרומת סיכון לא מאוזנת.

**הפתרון:** Inverse-Volatility (60%) + Score-based (40%). Cap אדפטיבי לפי גודל תיק:
- 8 מניות → max 18%, min 5% (כמו עכשיו)
- 5 מניות → max 30% min 8%
- אדפטיבי כדי שלא ינתק תיקים קטנים

**אימות:** בתיק 8 מניות, צפה לראות WMT (vol נמוך) במשקל ~14% ו-NVDA (אם נכלל) במשקל ~9%.

### P5 — ML Diagnostics
**הבעיה:** ב-Excel: `Model Status = "Heuristic fallback"`. ה-ML לא רץ.

**הפתרון:**
1. בדיקה אקטיבית של sklearn זמינות, ועדכון `m.SKLEARN_AVAILABLE` בהתאם.
2. הפחתת `min_train_samples` מ-35 ל-20 — מאפשר ML יותר מוקדם.
3. הודעות st.toast() ברורות על מצב.

**אימות:** הריצה הבאה צריכה להציג toast: `"v65 ML: פעיל (N דגימות, sklearn OK)"` או הודעה ברורה למה לא.

### P7 — Stop-Loss Bypass
**הבעיה:** `V6489_WEEKLY_ACTION_LIMIT=3` יכול לחסום stop-loss של מניה רביעית בקריסה.

**הפתרון:** Wrapper על `_v6489_apply_research_turnover_discipline` שמסמן כל פעולה עם reason המכיל "stop|emergency|critical" כ-`Execute? = Yes`, ללא קשר ל-budget.

**אימות:** במקרה קריסה, כל ה-stop-loss orders יקבלו `Execute? = Yes` גם אם budget שלילי.

### P9 — Concentration Risk Widget
**שימוש:** הוסף בדף ה-Live Simulation, אחרי שהטבלה הראשית מוצגת:
```python
v65_overrides.render_concentration_risk(live_df)
```
מציג: מספר סקטורים, ריכוז מקסימלי, HHI, אחוז Old Economy, אזהרות אוטומטיות.

---

## בקרת איכות

### Backups לrollback בריצה
לכל פונקציה שעוברת patch נשמרת רפרנס לפונקציה המקורית ב-`v65_overrides._state.original_funcs`. כדי לכבות patch ספציפי בריצה:
```python
import v65_overrides
v65_overrides.disable_patch("P4")  # מכבה רק את Risk Parity
```

### לוג דיאגנוסטי
קריאה מהירה למצב:
```python
v65_overrides.get_status()
```
מחזיר: גרסה, פצ'ים פעילים, פלאגים, קונפיגורציה.

### A/B Testing מומלץ
לפני שאתה מסתמך על v65 ל-live, הרץ:
1. `python backtest_v64_validator.py` — baseline
2. הוסף `import v65_overrides; v65_overrides.apply_all()` בסוף הסקריפט
3. הרץ שוב — השווה תוצאות
4. בדוק את הbacktest_results.xlsx — חיפוש patches הם של גישה משתפרת

---

## קבצים שהופקו ב-v65

| קובץ | מטרה |
|------|------|
| `v65_overrides.py` | מודול ה-overrides (חובה לטעון) |
| `v65_unit_test.py` | בדיקה יחידנית מהירה (אופציונלי) |
| `V65_CHANGELOG.md` | קובץ זה |
| `patches_v64_to_v65.py` | תיעוד מורחב של כל patch (מ-Audit הקודם) |

---

## שאלות נפוצות

**ש: האם זה משנה את הקוד המקורי?**
ת: לא. v65_overrides.py מבצע monkey-patch בריצה. הקוד המקורי על הדיסק נשאר זהה. מחיקת השורה `import v65_overrides` = רוורט מלא.

**ש: מה אם משהו ישבר?**
ת: שלוש אפשרויות: (1) `disable_patch("Pn")` בריצה לכיבוי patch ספציפי, (2) מחיקת השורה `v65_overrides.apply_all()` בסוף הקובץ, (3) מחיקת שתי השורות לחזרה מלאה.

**ש: האם נדרש להריץ עוד פעם את הbacktest?**
ת: מאוד מומלץ. v65 משנה את לוגיקת בחירת המניות (P3) ואת sizing (P4), ולכן ה-backtest החדש יציג תוצאות שונות מהקודם. השווה: CAGR, Sharpe, MaxDD, Hit Rate.

**ש: מה הסיכון העיקרי?**
ת: שינוי לוגיקת sizing (P4) משנה profile סיכון של התיק. במצבי שוק שונים זה יכול לגרום ל-underperformance זמני (במיוחד בtrend חזק חד-כיווני). מטרה: יציבות לאורך זמן, לא max תשואה לטווח קצר.

---

## גרסה הבאה — v66 Roadmap (לעתיד)

הפצ'ים שלא נכללו ב-v65 (P2/P6/P8/P10 מה-Audit הקודם):
- **P2** — Realistic transaction costs (12-25bps): 3 שעות עבודה, השפעה: ריאליזם בbacktest
- **P6** — Survivorship bias awareness: 16 שעות, השפעה: תיעוד אמין
- **P8** — Adaptive VIX threshold: 4 שעות, השפעה: הפחתת drawdown ב-regime shifts
- **P10** — Purged k-fold validation: 8 שעות, השפעה: אמינות backtest

**המלצה:** הריץ את v65 לחודש paper-trading. אם התוצאות חיוביות, עבור ל-v66 ועדכן עם P2 + P8.
