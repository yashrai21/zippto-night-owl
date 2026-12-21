# AI judgment: where AI helped, how it was checked, where it was wrong

This project was built with an AI coding assistant (Claude Code) working in the repository: it profiled the data, wrote the SQL and Python,
ran everything and read the results. This document lists what actually happened in that build. Every error below can be traced to
a specific file, check or test in the repo.

> **Note for the submitter:** the sections below describe the AI-assisted build. Before submitting, add your own review notes
> (what you re-checked by hand, and anything you changed) under "Human review" at the end. The walkthrough will ask about them.

## Where AI helped

| Area | What the AI did | Artifact |
|---|---|---|
| Profiling | Found the planted issues from evidence: 13 city spellings, `T…Z` timestamps that match `legacy_pos` exactly, `-R` refund rows stamped exactly 6h after their order, test orders flagged three consistent ways, and 3,702 repeated order_ids, 1,547 of them as UTC/IST copies of the same order | `sql/01_profiling.sql`, `reports/data_quality_report.md` |
| SQL | Wrote the cleaning model and the 12 answer queries | `sql/02_cleaning.sql`, `sql/answers/` |
| Statistics | Proposed and implemented the experiment toolkit (SRM, balance, Welch, delta method, bootstrap, permutation, NB-GLM, ANCOVA, CUPED, weekly novelty tests) | `src/experiment.py` |
| Business framing | Turned the margin gap into a break-even density metric, and the experiment into an incremental-economics calculation | `src/unit_economics.py`, `reports/cfo_memo.pdf` |
| Dashboard & bonus | Built the Streamlit app, forecast backtest and whitelisted ask-the-data router | `pages/`, `src/forecasting.py`, `src/ask_data.py` |

## How AI output was checked

* **23 validation checks** run on every pipeline build, which aborts on failure (`src/validation.py`, `outputs/validation_checks.csv`): row
  waterfall reconciliation, refund totals vs raw rows, store-night calendar = stores × nights, night + day = total, zero night orders
  before launch, FK integrity, experiment population = assignment file.
* **Independent re-implementation.** The timestamp rule is written a second time in pure Python (`src/timestamps.py`). The notebook
  re-converts all 340,249 raw rows and finds 0 mismatches with the SQL.
* **Hand-computed synthetic dataset.** 11 raw rows built to hit every edge case (UTC crossing midnight, the 04:00:00 boundary, a duplicate across
  systems, a test order, a refund, a zero-order store-night). Expected answers were worked out by hand and asserted in `tests/` (54 tests).
* **Cross-method agreement.** Dashboard KPIs are asserted equal to the SQL answer files (`tests/test_metrics.py`). The experiment lift
  agrees across Welch, bootstrap, NB-GLM and ANCOVA.
* **Reading the output, not just the exit code.** Every page of the dashboard was rendered and screenshotted, and every generated
  sentence was read against its numbers.

## Where AI was wrong (real, traceable examples)

### 1. Phantom store-nights inflated night losses (the main one)
* **What was wrong.** The first `store_nights` block ended the calendar at `max(created_at_ist)` over *all* cleaned rows. Refund rows are
  stamped 6h after their order, so the latest timestamp was a refund on 23 Nov. That added a 57th night outside the 16-week window:
  16 extra store-nights, ₹36,800 of cost and 16 "zero-order store-nights" that never existed.
* **Effect.** Night CM came out at −₹22.78 instead of −₹21.52, and Hyderabad at −₹53.96 instead of −₹52.14 (912 vs 896 store-nights).
* **How it was detected.** Q6 reported 16 zero-order store-nights, but profiling had shown every night-enabled store had orders on every
  night. That contradiction led to the calendar's end date.
* **Fix.** The calendar now ends on the last *order* date (`sql/02_cleaning.sql`, comment in `store_nights`). Guarded by a new
  validation check and a synthetic test (`test_calendar_ignores_refund_timestamps`).
* **Why human judgment mattered.** The brief stresses "including store-nights with no orders". An AI eager to match the brief could have
  taken 16 zero-order nights as confirmation. The number only looked wrong because it disagreed with earlier evidence.

### 2. A generated insight stated a conclusion before checking it
* **What was wrong.** The first draft of the "do night users order more by day?" answer said *"Night delivery reaches the heaviest
  users"*. The data says the opposite: before launch, night users ordered by day at **1.0×** the rate of everyone else.
* **How it was detected.** Reading the chat answer next to its own numbers ("1.0× more … 0.43 vs 0.42").
* **Fix.** The sentence is now chosen from the data (`src/ask_data.py::a_day_behaviour`). The same rule was applied everywhere else:
  numbers in `src/insights.py` and the memo are computed, not typed (for example, the "~72%" share of night volume before 02:00 is now a query).

### 3. A validation check that could never pass on clean data
* **What was wrong.** The refund reconciliation subtracted `-sum(gmv)` of removed duplicate refund rows. When there are none,
  SQL `sum()` returns NULL, so the whole check is NULL and reads as a failure. The real data happens to have 123 duplicate refunds,
  so the bug was invisible there.
* **How it was detected.** The synthetic-dataset test (`test_validation_checks_pass_on_synthetic`) failed.
* **Fix.** `coalesce(…, 0)` in `src/validation.py`.

### 4. Smaller errors caught the same way
* **Q10 definition drift.** The first audit removed test orders before de-duplicating and reported 3,685 duplicates. Re-reading the
  question ("duplicate order rows") led to de-duplicating the raw file first (3,702). Both numbers are documented (`docs/assumptions.md` A1).
* **Library name clash.** `C = "control"` in `src/experiment.py` shadowed patsy's `C()` in a regression formula and crashed the ANCOVA.
  Replaced with explicit dummy columns.
* **Redundant forecast model.** A "daily day-of-week + trend" model gave forecasts *identical* to the weekly linear trend on complete
  weeks. It was dropped rather than presented as an independent second model.
* **A typed-in README number was wrong.** The README's data-quality table first said 58,377 rows had city spelling variants. The
  computed figure is 102,359. It was caught by checking the README against `outputs/data_quality_summary.csv`, and
  `tests/test_docs_consistency.py` now fails the build if the README's headline numbers drift from the generated outputs.
* **The AI's own test was wrong once.** A hand-computed expectation used the ₹34 rider rate for a 04:00 order. The cost file says ₹42.
  The code was right and the test was fixed, which is a reminder that tests need checking too.

## Deliberately tested failure mode: timezone handling
The obvious AI shortcut is to parse every timestamp as IST. `sql/01_profiling.sql::naive_parse_error` measures the damage:
**3,483 pre-launch orders would be classified as 00:00–04:00 "night" orders**, although night delivery did not exist yet. After the
correct conversion there are zero (validated on every build).

## Limits of the AI-built analysis
* The recommendation's consolidation step assumes demand survives a larger delivery radius. Neither the AI nor the data can
  verify that; it has to be piloted.
* Secondary experiment outcomes were chosen after looking at the data, so treat their p-values as exploratory.

## Human review
*(To be completed by the submitter.)*
