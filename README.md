# 🦉 Zippto Night Owl: are late-night orders making or losing money?

**India AI Open 2026 · Round 2 · Data Analyst (Gen AI) · Build**

Zippto launched midnight-to-4 AM grocery delivery in 4 cities and waived the night delivery fee for a random half of users.
The CFO says nights burn cash; Growth says they build a habit. This repo settles the question with a reproducible pipeline
(DuckDB SQL + Python), a 7-page Streamlit dashboard, a statistical experiment readout and a one-page CFO memo.

![Executive overview](docs/screenshots/executive_overview.png)

## The answer in one paragraph

Night delivery **loses ₹21.52 per order** (−₹6.32 lakh in 8 weeks); day orders earn ₹97.17. It is a **density problem**:
a night store-night costs ₹2,300 and a night order adds ₹48.71 of variable margin, so a store needs ~47 orders a night and
gets 32.7. Hyderabad (−₹52.14) and Gurugram (−₹50.65) run ~23 orders per store-night; Bengaluru (−₹1.77) is near break-even.
The free-delivery experiment raises night orders per assigned user by **+14.85%** (95% CI 10.0–19.7%, p < 10⁻⁹), but the lift
**fades from 22% to 7%** between the first and second four weeks, only 13% of free orders are incremental, and the waiver costs ₹193 in
fees per extra order. **Recommendation:** keep night delivery, end the blanket fee waiver, consolidate night stores in Hyderabad and
Gurugram from 4 to 2 (pilot first). On the same 8 weeks that moves night from −₹6.32 lakh to about +₹1.47 lakh.

## Deliverables

| Deliverable | Where |
|---|---|
| 12-question answer table (answer + query + interpretation + assumptions) | [`reports/answer_table.md`](reports/answer_table.md) · `outputs/answer_table.csv` |
| SQL, one file per question | [`sql/answers/`](sql/answers) · cleaning: [`sql/02_cleaning.sql`](sql/02_cleaning.sql) · profiling: [`sql/01_profiling.sql`](sql/01_profiling.sql) |
| Data quality report (M1) | [`reports/data_quality_report.md`](reports/data_quality_report.md) |
| Business analysis: unit economics (M2), experiment (M4), bonus | [`reports/business_analysis.md`](reports/business_analysis.md) |
| CFO memo, 1 page (M6) | [`reports/cfo_memo.pdf`](reports/cfo_memo.pdf) |
| AI judgment (M7) | [`reports/ai_judgment.md`](reports/ai_judgment.md) |
| Dashboard (M5) | `streamlit run app.py` · live URL: *add after deploying* |
| Notebook (executed, with outputs) | [`notebooks/analysis.ipynb`](notebooks/analysis.ipynb) |
| Methodology · assumptions · data dictionary | [`docs/`](docs) |
| Rubric self-assessment | [`docs/self_assessment.md`](docs/self_assessment.md) |

## The 12 answers

| # | Question | Answer |
|---|---|---|
| 1 | Delivered orders after cleaning | **316,981** |
| 2 | Net GMV by city since launch | 1. Bengaluru ₹3.21 Cr · 2. Mumbai ₹2.92 Cr · 3. Gurugram ₹1.70 Cr · 4. Hyderabad ₹1.68 Cr |
| 3 | Night share of orders since launch | **16.89%** |
| 4 | AOV night / day | **₹475.08 / ₹575.30** |
| 5 | On-time % night / day | **80.31% / 66.58%** |
| 6 | Contribution margin per order night / day | **−₹21.52 / ₹97.17** |
| 7 | Most negative CM per night order | **Hyderabad (−₹52.14)** |
| 8 | Night repeat rate | **85.72%** |
| 9 | Refund rate night / day | **2.72% / 1.81%** |
| 10 | Duplicate order rows removed | **3,702** |
| 11 | Raw rows stamped in UTC | **102,224** |
| 12 | Night orders per assigned user, free / control, lift | **0.7467 / 0.6501, +14.85%** |

Exact figures and the query behind each are in `reports/answer_table.md`. Definitions and their sensitivity are in [`docs/assumptions.md`](docs/assumptions.md).

## Data quality in brief

| Issue | Rows | Fix |
|---|---:|---|
| Duplicate order rows (mostly the same order exported by both systems, one copy in UTC, one in IST) | 3,702 | One row per order_id; each group verified identical |
| Timestamps in UTC (`…T…Z`, all `legacy_pos`) | 102,224 | +05:30 to IST; naive IST rows left untouched |
| City spellings (Bombay, BLR, Gurgaon, Hyd, case, spaces) | 102,359 | Mapping table → 4 cities |
| Test orders (`is_test`, `T…` ids, `C_TEST_QA`) | 917 raw / 900 unique | Excluded |
| Refunds as negative `-R` rows | 10,128 raw / 10,005 unique | Linked to the parent order |

Without the UTC fix, 3,483 pre-launch orders would count as "night" orders. 23 validation checks run on every build.

## Architecture

```
data/raw (never modified) ─► src/ingestion.py ─► sql/02_cleaning.sql ─► src/validation.py (23 checks)
      ─► data/processed/*.parquet ─► sql/answers/q01..q12.sql ─► src/{metrics,unit_economics,experiment,forecasting}.py
      ─► outputs/*.csv · reports/*.md · reports/cfo_memo.pdf (src/pipeline.py, src/reporting.py)
      ─► Streamlit app (app.py + pages/), using the same SQL and metric functions, so dashboard numbers equal the answer table
```

Stack: Python 3.13 · DuckDB · pandas · SciPy / statsmodels · Streamlit · Plotly · ReportLab. Optional: Anthropic SDK.

## Run it

```bash
pip install -r requirements-dev.txt
```

Put the competition dataset in `data/raw/` (the raw files are not committed; the cleaned parquet the app needs is):

```bash
unzip zippto_night_owl_v1.1.zip -d data/raw/
```

Rebuild everything (≈6 s): clean, validate, answer, analyse, write the reports and the memo:

```bash
python -m src.pipeline
```

Run the tests (54):

```bash
python -m pytest -q
```

Start the dashboard:

```bash
streamlit run app.py
```

Optional: copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY` to let Claude route "ask the data" questions. Without a key,
a deterministic keyword router is used. Either way, every number comes from predefined analysis functions, never from generated SQL.

## Dashboard

7 pages with global filters (city, store, night/day, hour band, experiment group, date range, week, since-launch toggle).
Every page shows its scope so all-time and since-launch numbers are never mixed. CSV export is on the key tables.

| Page | Highlights |
|---|---|
| Executive overview | Verdict, 10 KPIs, weekly orders, city night CM, quantified plan |
| Data quality | Row waterfall, issue/fix table, timestamp and duplicate evidence, 23 validation checks |
| Revenue & performance | Net GMV ranking, weekly net GMV and AOV, city drill-down to store |
| Unit economics | Margin waterfall, city cost stack, hour × city heatmap, store density vs break-even, what-if sliders, refund sensitivity |
| Customer analytics | Repeat rate, frequency, retention cohorts, segments, do night users order more by day? |
| Experiment | Weekly lift with CIs (novelty), lift across methods and cities, secondary outcomes, balance, economics |
| Insights, forecast & ask the data | Metric-driven insights, 4-week forecast with backtest, chat |

| Unit economics | Experiment | Ask the data |
|---|---|---|
| ![](docs/screenshots/unit_economics.png) | ![](docs/screenshots/experiment.png) | ![](docs/screenshots/ask_the_data.png) |

## Deploying (Streamlit Community Cloud)

Push this repo to GitHub (public), then on share.streamlit.io choose **New app**, pick the repo, branch `main` and the file
`app.py`. `requirements.txt` and `.streamlit/config.toml` are picked up automatically, and the app reads the committed
`data/processed/*.parquet` and `outputs/*.csv`, so it does not need the raw files. To enable Claude routing, add `ANTHROPIC_API_KEY` under the app's
*Secrets*.

## Repository layout

```
app.py, pages/          Streamlit app (7 pages)
src/                    ingestion, cleaning, validation, timestamps, metrics, unit_economics, experiment,
                        forecasting, insights, ask_data, reporting, pipeline, ui
sql/                    01_profiling.sql, 02_cleaning.sql, answers/q01..q12
notebooks/              analysis.ipynb (executed)
data/processed/         cleaned parquet model (committed, used by the app)
outputs/                every analytical table as CSV
reports/                answer table, data quality, business analysis, CFO memo (PDF), AI judgment
tests/                  54 pytest tests (synthetic hand-computed fixtures + real-data reconciliation)
docs/                   methodology, assumptions, data dictionary, self-assessment, screenshots
```
