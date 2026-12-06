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
6. Train and verify the churn models. `python part_b.py`

Step 5 prints the audit and query results as Markdown and regenerates
`data/clean/` and `data/tataplay.db`. The dependency file was captured with
`python -m pip freeze` after installing pandas, scikit-learn, and joblib in the virtual environment.
Step 6 prints the Part B results and regenerates the pipeline and test scores in `outputs/`.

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

### Business framing

1. **What are we predicting?** One binary outcome per subscriber: whether they churn in April 2026. Churn is the positive class.
2. **When is the prediction made and what can it use?** At the close of March 31, 2026, using the subscriber snapshot and October–March recharge history. The prediction horizon is April.
3. **Who uses the result and what action follows?** The retention team can prioritize outreach or review for subscribers whose score meets the operating threshold. The score represents risk and does not estimate an offer's causal effect.
4. **What are the consequences of errors?** A false negative misses a churner and costs INR 1,200. A false positive prompts unnecessary outreach or an offer and costs INR 300. Under the assignment's assumptions, correct decisions carry zero error cost.
5. **How is success measured?** Compare the frozen test policy's total error cost with the no-action and offer-everybody policies. Require test cost at most INR 74,160, recall at least 0.55, and F1 at least 0.50, so savings do not come at the expense of missing too many churners.

### Experimental protocol

The shared `features.build_features` counts successes and failures through the snapshot, excludes pending transactions from those counts, and derives recency from the last successful recharge. It fills absent event counts with zero and leaves recency missing when no success exists. Inference uses the twelve numeric and four categorical columns listed in `features.MODEL_FEATURES`.

A stratified split with seed 42 reserved 20% for test first and then 25% of the remainder for validation. Baseline preprocessing was fitted on training rows. Each cross-validation fold fitted its own median imputer, scaler, most-frequent imputer, and one-hot encoder on that fold's training examples. The tuned winners were refitted on the full training split. Validation predictions determined each operating threshold and the final model. After those choices were frozen, both models were evaluated on test. Test rows were used only for the split's stratification, descriptive reporting, final evaluation, and persistence checks. They were never used to fit preprocessing, tune a model, or select a threshold.

#### Features and split

Class balance **514 churners out of 2,400 (21.42%)**. Missing recency **76**. Full-data mean tenure **22.46 months**.

| Split | Rows | Churners |
| --- | --- | --- |
| Training | 1440 | 308 |
| Validation | 480 | 103 |
| Test | 480 | 103 |

#### Leakage and preprocessing

| Forest experiment | Validation accuracy | Validation F1 |
| --- | --- | --- |
| With leakage | 0.983 | 0.961 |
| Without leakage | 0.823 | 0.514 |

The closure flag is recorded as someone is leaving, and the next-cycle amount is known after the snapshot. Both are excluded from every subsequent predictive fit. The demonstration includes them only in the deliberately leaky forest.

| Training preprocessing check | Actual |
| --- | --- |
| Transformed columns | 31 |
| Learned median age | 38 |
| Scaler tenure mean | 22.65 |
| Missing or nonfinite values in transformed train and validation | 0 |

#### Baselines and tree depth

| Model | Train accuracy | Validation accuracy | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- |
| Majority class | 0.786 | 0.785 | 0.000 | 0.000 | 0.000 |
| Logistic regression | 0.833 | 0.833 | 0.646 | 0.495 | 0.560 |
| Unrestricted tree | 1.000 | 0.750 | 0.429 | 0.495 | 0.459 |
| Random forest | 1.000 | 0.823 | 0.625 | 0.437 | 0.514 |

| Max depth | Train accuracy | Validation F1 |
| --- | --- | --- |
| 1 | 0.815 | 0.434 |
| 2 | 0.832 | 0.413 |
| 3 | 0.839 | 0.408 |
| 4 | 0.844 | 0.422 |
| 5 | 0.863 | 0.529 |
| 6 | 0.883 | 0.545 |
| 7 | 0.908 | 0.488 |
| 8 | 0.924 | 0.489 |
| 9 | 0.944 | 0.468 |
| 10 | 0.957 | 0.440 |

Best validation depth was **6**, with **0.545 F1**. Unrestricted trees can closely fit training observations, including idiosyncrasies that fail to generalize. Validation F1 measures the performance on unseen churn cases; the depth sweep illustrates the trade-off between tree complexity and generalization.

#### Training-only cross-validation

| Model | Best parameters | Mean CV F1 | CV F1 SD | Combinations | CV fits |
| --- | --- | --- | --- | --- | --- |
| Logistic regression | C=100 | 0.507 | 0.035 | 5 | 25 |
| Random forest | max_depth=8, max_features=5, n_estimators=100 | 0.439 | 0.061 | 45 | 225 |

**Logistic regression** had the lower F1 standard deviation across folds. The fit counts exclude the final training-only refit for each winner.

#### Validation threshold sweep

| Model | Threshold | FN | FP | Cost (INR) |
| --- | --- | --- | --- | --- |
| Logistic regression | 0.10 | 10 | 178 | 65400 |
| Logistic regression | 0.15 | 17 | 136 | 61200 |
| Logistic regression | 0.20 | 19 | 112 | 56400 |
| Logistic regression | 0.25 | 28 | 90 | 60600 |
| Logistic regression | 0.30 | 32 | 77 | 61500 |
| Logistic regression | 0.35 | 36 | 64 | 62400 |
| Logistic regression | 0.40 | 41 | 49 | 63900 |
| Logistic regression | 0.45 | 46 | 38 | 66600 |
| Logistic regression | 0.50 | 53 | 29 | 72300 |
| Logistic regression | 0.55 | 57 | 23 | 75300 |
| Logistic regression | 0.60 | 62 | 17 | 79500 |
| Logistic regression | 0.65 | 64 | 12 | 80400 |
| Logistic regression | 0.70 | 69 | 10 | 85800 |
| Logistic regression | 0.75 | 72 | 7 | 88500 |
| Logistic regression | 0.80 | 76 | 2 | 91800 |
| Logistic regression | 0.85 | 82 | 0 | 98400 |
| Logistic regression | 0.90 | 91 | 0 | 109200 |
| Random forest | 0.10 | 5 | 236 | 76800 |
| Random forest | 0.15 | 11 | 168 | 63600 |
| Random forest | 0.20 | 15 | 126 | 55800 |
| Random forest | 0.25 | 22 | 93 | 54300 |
| Random forest | 0.30 | 27 | 69 | 53100 |
| Random forest | 0.35 | 36 | 52 | 58800 |
| Random forest | 0.40 | 39 | 38 | 58200 |
| Random forest | 0.45 | 48 | 28 | 66000 |
| Random forest | 0.50 | 59 | 16 | 75600 |
| Random forest | 0.55 | 72 | 11 | 89700 |
| Random forest | 0.60 | 83 | 3 | 100500 |
| Random forest | 0.65 | 89 | 1 | 107100 |
| Random forest | 0.70 | 91 | 0 | 109200 |
| Random forest | 0.75 | 99 | 0 | 118800 |
| Random forest | 0.80 | 102 | 0 | 122400 |
| Random forest | 0.85 | 102 | 0 | 122400 |
| Random forest | 0.90 | 103 | 0 | 123600 |

| Model | Frozen threshold | Validation cost (INR) |
| --- | --- | --- |
| Logistic regression | 0.20 | 56400 |
| Random forest | 0.30 | 53100 |

Selected **Random forest at 0.30** before evaluating the test set. Equal-cost thresholds use the lower threshold. Model cost ties follow the fixed model order in the table.

#### Model interpretation

| Random forest transformed feature | Impurity importance |
| --- | --- |
| num__support_calls_90d | 0.1961 |
| num__recency_days | 0.0906 |
| num__tenure_months | 0.0818 |
| num__n_success_6m | 0.0786 |
| num__hd_hours_per_week | 0.0668 |

| Logistic numeric feature | Coefficient | Conditional interpretation |
| --- | --- | --- |
| support_calls_90d | +1.0747 | Higher values imply higher modeled churn log-odds. Repeat support contacts can reflect ongoing unresolved issues. |
| tenure_months | -0.5112 | Higher values imply lower modeled churn log-odds. Tenure reflects how long a subscriber has stayed with the service. |
| n_failed_6m | +0.2111 | Higher values imply higher modeled churn log-odds. Failed payments can signal payment friction or service interruption. |

Numeric coefficients apply per training standard deviation with other features held fixed. These associations do not establish causation. Impurity importance measures the fitted forest's split gains and can favor continuous features or distribute credit among correlated inputs.

#### Frozen test evaluation and persistence

| Model or policy | TN | FP | FN | TP | Precision | Recall | F1 | Cost (INR) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Logistic regression | 275 | 102 | 17 | 86 | 0.457 | 0.835 | 0.591 | 51000 |
| Random forest | 310 | 67 | 29 | 74 | 0.525 | 0.718 | 0.607 | 54900 |
| No action | 377 | 0 | 103 | 0 | 0.000 | 0.000 | 0.000 | 123600 |
| Offer everybody | 0 | 377 | 0 | 103 | 0.215 | 1.000 | 0.353 | 113100 |

| Selected model criterion | Result |
| --- | --- |
| Test cost ≤ INR 74,160 | Pass |
| Recall ≥ 0.55 | Pass |
| F1 ≥ 0.50 | Pass |

Saved the fitted pipeline and its `churn_threshold_` to `outputs/churn_model.joblib` and **480** test scores to `outputs/test_scores.csv`. Reloaded probabilities and actions were identical. Rebuilding features from clean tables reproduced every saved probability to four decimal places.

### Reference comparison

The class balance, recency count, data splits, preprocessing statistics, majority
and logistic baseline metrics, tree depth, grid sizes, threshold choices, and
comparison policy costs matched the references at the reported precision.
Leakage and tree/forest baseline metrics were within ±0.03. Both tuned models'
test precision, recall, and F1 were within ±0.03, and all confusion counts were
within ±15%.

| Check | Actual | Reference |
| --- | ---: | ---: |
| Tuned forest mean CV F1 | 0.439 | approximately 0.434 |
| Tuned forest CV F1 SD | 0.061 | approximately 0.060 |
| Forest validation cost at 0.30 (INR) | 53,100 | 51,900 |
| Forest test TN / FP / FN / TP | 310 / 67 / 29 / 74 | 311 / 66 / 29 / 74 |
| Forest test precision / recall / F1 | 0.525 / 0.718 / 0.607 | 0.529 / 0.718 / 0.609 |
| Forest test cost (INR) | 54,900 | 54,600 |
| Logistic test cost (INR) | 51,000 | 51,000 |

The forest cost was INR 1,200 above the validation reference and INR 300 above
the test reference. The validation result selected the forest before test
scoring. Logistic regression's lower test cost did not change that selection.

For downstream inference, select `features.MODEL_FEATURES` from the output of
`features.build_features`, then use the loaded pipeline's
`predict_proba(frame)[:, 1]` and `churn_threshold_` for the decision.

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
