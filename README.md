# Overview

The Tata Play Subscriber Retention & Support Copilot capstone uses deterministic,
fictional data. Part A audits raw subscriber and recharge records, cleans them,
and loads a local SQLite database for analysis.

# Reproduce

Run these commands in order from the repository root using Python 3.12.

1. Create the virtual environment. `python3.12 -m venv .venv`
2. Activate it. `source .venv/bin/activate`
3. Install the frozen dependencies. `python -m pip install -r requirements.txt`
4. Generate inputs and policy documents. `python generate_data.py`
5. Audit, clean, store, and query. `python part_a.py`

Step 5 prints the audit and query results as Markdown and regenerates
`data/clean/` and `data/tataplay.db`. The dependency file was captured with
`python -m pip freeze` after installing pandas in the virtual environment.

# Part A

Executed with Python 3.12.14. All supplied numerical checkpoints matched.

| Generated input | Count |
| --- | ---: |
| `few_shot_examples.csv` | 13 |
| `plans.csv` | 6 |
| `policy_eval.csv` | 16 |
| `recharges.csv` | 13,055 |
| `subscribers.csv` | 2,415 |
| `tickets.csv` | 150 |
| Policy documents | 5 |

#### Raw subscribers

Shape **2,415 rows × 17 columns**. Exact duplicate rows **15**. Distinct `subscriber_id` values **2,400**.

| Column | Inferred pandas dtype | Missing | Missing % |
| --- | --- | --- | --- |
| subscriber_id | str | 0 | 0.00% |
| city | str | 0 | 0.00% |
| plan_id | str | 0 | 0.00% |
| tenure_months | int64 | 0 | 0.00% |
| age | float64 | 99 | 4.10% |
| payment_mode | str | 116 | 4.80% |
| auto_renew | str | 0 | 0.00% |
| add_on_count | int64 | 0 | 0.00% |
| monthly_recharge_inr | int64 | 0 | 0.00% |
| hours_watched_per_week | float64 | 0 | 0.00% |
| hd_hours_per_week | float64 | 0 | 0.00% |
| sports_hours_per_week | float64 | 0 | 0.00% |
| channels_watched | int64 | 0 | 0.00% |
| support_calls_90d | int64 | 0 | 0.00% |
| closure_request_logged | str | 0 | 0.00% |
| next_cycle_recharge_inr | float64 | 516 | 21.37% |
| churned | int64 | 0 | 0.00% |

- Ages outside 10–100 **6**. Values and frequencies are {-1.0: 2, 0.0: 2, 150.0: 2}.
- `city` has **22** distinct nonblank spellings. `'BENGALURU '`, `'Bangalore'`, `'Bengaluru'`, `'Bombay'`, `'Calcutta'`, `'Chennai'`, `'Delhi'`, `'Hyd'`, `'Hyderabad'`, `'Kolkata'`, `'Madras'`, `'Mumbai'`, `'New Delhi'`, `'PUNE'`, `'Pune'`, `'bengaluru'`, `'chennai'`, `'delhi'`, `'hyderabad'`, `'kolkata'`, `'mumbai'`, `'pune'`.
- `auto_renew` has **6** distinct nonblank spellings. `'N'`, `'No'`, `'Y'`, `'Yes'`, `'no'`, `'yes'`.
- `payment_mode` has **4** distinct nonblank spellings. `'Card'`, `'Cash'`, `'NetBanking'`, `'UPI'`.

Missing next-cycle amounts are retained. The generator leaves these blank for churned subscribers.

#### Raw recharges

Shape **13,055 rows × 6 columns**. Exact duplicate rows **60**. Distinct `recharge_id` values **12,995**.

| Column | Inferred pandas dtype | Missing | Missing % |
| --- | --- | --- | --- |
| recharge_id | str | 0 | 0.00% |
| subscriber_id | str | 0 | 0.00% |
| recharge_date | str | 0 | 0.00% |
| amount_inr | str | 0 | 0.00% |
| status | str | 0 | 0.00% |
| channel | str | 0 | 0.00% |

- Nonblank amounts that are not plain numbers **366**.
- Recharge rows with nonexistent subscribers **10**.
- Distinct subscriber IDs in recharges **2342**, including **10** unknown IDs.
- Status has **6** distinct nonblank spellings. `'FAILED'`, `'SUCCESS'`, `'Success'`, `'failed'`, `'pending'`, `'success'`.
- Unparseable nonblank dates **0**.

#### Subscriber cleaning

- Removed **15** exact duplicates.
- Trimmed and normalized city names, including aliases. Changed **892** values.
- Mapped auto-renew spellings to Yes or No. Changed **695** values.
- Set **6** ages outside 10–100 to missing. Existing blanks were preserved.

**2,400** subscribers, **104** missing ages, **114** missing payment modes, and **514** blank next-cycle amounts. **514** churned (**21.42%**).

| City | Subscribers |
| --- | --- |
| Mumbai | 524 |
| Delhi | 436 |
| Chennai | 391 |
| Bengaluru | 386 |
| Hyderabad | 262 |
| Pune | 245 |
| Kolkata | 156 |

| Auto-renew | Subscribers |
| --- | --- |
| No | 1355 |
| Yes | 1045 |

#### Recharge and plan cleaning

- Removed **60** exact duplicates, then removed **10** orphan recharge rows.
- Lowercased status, changing **5,099** values.
- Converted **12,621** amounts directly and rebuilt **364** nonnumeric amounts from the subscriber's monthly recharge.
- Parsed **12,985** recharge dates with the ISO date format.
- Copied the plans CSV byte for byte. Changed **0** plan rows.

**12,985** clean recharge rows. Total successful recharge amount **INR 6,457,573**.

| Status | Recharges |
| --- | --- |
| success | 11442 |
| failed | 1422 |
| pending | 121 |

#### Q1 — Revenue by plan

| Plan | Total revenue (INR) | Average amount (INR) | Distinct subscribers |
| --- | --- | --- | --- |
| Premium | 1471199 | 860.35 | 339 |
| Standard | 1323622 | 492.60 | 559 |
| Standard HD | 1283471 | 645.61 | 407 |
| Premium Plus | 1262398 | 1075.30 | 228 |
| Basic | 782554 | 326.61 | 493 |
| Basic Lite | 334329 | 224.83 | 298 |

A pandas groupby independently matched all three SQL aggregates for every plan.

#### Q2 — Subscribers without a successful recharge

**76** subscribers had no successful recharge. **68** had zero months of tenure. The LEFT JOIN retains subscribers without a successful match so the NULL recharge key can identify them. An INNER JOIN would discard those subscribers.

#### Q3 — Ranking within each city

| City | RANK = 1 | ROW_NUMBER = 1 |
| --- | --- | --- |
| Bengaluru | 10 | 1 |
| Chennai | 10 | 1 |
| Delhi | 5 | 1 |
| Hyderabad | 5 | 1 |
| Kolkata | 2 | 1 |
| Mumbai | 6 | 1 |
| Pune | 4 | 1 |

| Subscriber | Total (INR) | RANK | DENSE_RANK | ROW_NUMBER |
| --- | --- | --- | --- | --- |
| TP00074 | 6876.0 | 1 | 1 | 1 |
| TP00917 | 6876.0 | 1 | 1 | 2 |
| TP00143 | 6582.0 | 3 | 2 | 3 |
| TP01355 | 6582.0 | 3 | 2 | 4 |

Use ROW_NUMBER with subscriber ID as the tie-breaker when exactly one winner per city is required. RANK and DENSE_RANK both assign 1 to all joint leaders. RANK skips positions after ties, while DENSE_RANK keeps positions consecutive. The ranking population is subscribers with at least one successful recharge.

#### Q4 — Running total for TP00010

| Recharge date | Recharge ID | Amount (INR) | Running total (INR) |
| --- | --- | --- | --- |
| 2025-10-15 | R000053 | 498.0 | 498.0 |
| 2025-12-15 | R000055 | 498.0 | 996.0 |
| 2026-01-15 | R000056 | 498.0 | 1494.0 |
| 2026-02-15 | R000057 | 498.0 | 1992.0 |
| 2026-03-13 | R000058 | 498.0 | 2490.0 |

**5** successful recharges, ending at **INR 2,490**.

# Part B

Pending.

# Part C

Pending.

# Part D

Pending.

# Limitations and Next Steps

Source records and policies are synthetic. Preserve missing subscriber values
for downstream work. The churn label, closure flag, and next-cycle recharge
amount are retained in the clean CSV for analysis. Closure and next-cycle
recharge information is unavailable at prediction time and would leak future
information if used as churn predictors.
