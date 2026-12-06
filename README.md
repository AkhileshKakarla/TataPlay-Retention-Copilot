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
7. Segment subscribers, evaluate spend models, and rank revenue at risk. `python part_c.py`

Step 5 prints the audit and query results as Markdown and regenerates
`data/clean/` and `data/tataplay.db`. The dependency file was captured with
`python -m pip freeze` after installing pandas, scikit-learn, and joblib in the virtual environment.
Step 6 prints the Part B results and regenerates the pipeline and test scores in `outputs/`.
Step 7 uses those test scores and the Part A clean subscriber data to regenerate
`outputs/segments.csv` and `outputs/retention_priority.csv`.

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

### K-means segmentation

| K | Inertia | Silhouette |
| --- | --- | --- |
| 2 | 3728.2 | 0.420 |
| 3 | 2813.0 | 0.346 |
| 4 | 2193.9 | 0.340 |
| 5 | 1781.1 | 0.343 |
| 6 | 1502.5 | 0.344 |
| 7 | 1292.8 | 0.364 |
| 8 | 1191.4 | 0.336 |

Selected **K=4**. The reduction in inertia from 3 to 4 is larger than the reduction from 4 to 5. Silhouette is similar across 3–5, and four profiles separate newer high-churn subscribers, premium subscribers, and two established groups with different spend and viewing levels. K=8 has more centroids, so points can sit nearer their assigned centers and contribute less squared error. K=2 has the best silhouette here because its broad groups are more separated relative to their internal spread. Inertia tends to reward more clusters and silhouette can favor coarse splits. Both are considered alongside whether the segments support distinct business actions.

| ID | Segment | Subscribers | Mean tenure (months) | Mean weekly hours | Mean recharge (INR) | Churn rate | Recommended action |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | Established Value | 593 | 23.58 | 7.08 | 301.33 | 22.43% | Recommend a low-cost plan review that keeps base pricing predictable. |
| 1 | Established Regulars | 543 | 34.16 | 22.24 | 559.73 | 13.44% | Recommend an optional pack based on viewing habits. |
| 2 | Premium | 480 | 34.20 | 33.64 | 942.32 | 10.62% | Provide proactive priority support when service issues recur. |
| 3 | At-Risk | 784 | 6.32 | 14.85 | 513.51 | 32.78% | Contact newer subscribers to resolve recharge or onboarding problems. |

Churn labels were used after fitting to describe the segments. Cluster IDs are arbitrary labels with no inherent order.

#### Manual assignment for a new subscriber

| Feature | Value | Fitted mean | Fitted scale | (Value − mean) / scale |
| --- | --- | --- | --- | --- |
| tenure_months | 4 | 22.460000 | 15.303351 | (4 − 22.460000) / 15.303351 = -1.206272 |
| hours_watched_per_week | 15 | 18.359208 | 10.413543 | (15 − 18.359208) / 10.413543 = -0.322581 |
| monthly_recharge_inr | 520 | 557.301250 | 261.045940 | (520 − 557.301250) / 261.045940 = -0.142892 |

| ID | Segment | Standardized centroid | Euclidean distance |
| --- | --- | --- | --- |
| 0 | Established Value | 0.073414, -1.083411, -0.980578 | 1.708266 |
| 1 | Established Regulars | 0.762852, 0.372675, 0.007458 | 2.093665 |
| 2 | Premium | 0.767288, 1.467296, 1.474919 | 3.117035 |
| 3 | At-Risk | -1.055969, -0.337899, -0.166713 | 0.152947 |

Each distance is the square root of the sum of the three squared differences between the standardized subscriber values and a centroid. The nearest segment is **At-Risk**, at **0.153**. The next-nearest distance is **1.708**. `kmeans.predict` returned the same cluster.

### Viewing feature correlations

| Feature | hours_watched_per_week | hd_hours_per_week | sports_hours_per_week | channels_watched |
| --- | --- | --- | --- | --- |
| hours_watched_per_week | 1.000 | 0.979 | 0.947 | 0.938 |
| hd_hours_per_week | 0.979 | 1.000 | 0.927 | 0.921 |
| sports_hours_per_week | 0.947 | 0.927 | 1.000 | 0.891 |
| channels_watched | 0.938 | 0.921 | 0.891 | 1.000 |

| Feature pair | Pearson r (|r| > 0.9) |
| --- | --- |
| hours_watched_per_week, hd_hours_per_week | 0.979 |
| hours_watched_per_week, sports_hours_per_week | 0.947 |
| hours_watched_per_week, channels_watched | 0.938 |
| hd_hours_per_week, sports_hours_per_week | 0.927 |
| hd_hours_per_week, channels_watched | 0.921 |

### Spend prediction for subscribers who stay

**1,508 training** and **378 test** rows. All models use the seven specified predictors. Each CV fold fits its own scaler on its training subset.

| Model | Best alpha | Mean CV R² | Test R² | MAE (INR) | RMSE (INR) |
| --- | --- | --- | --- | --- | --- |
| Linear regression | — | 0.994115 | 0.992995 | 20.16 | 24.70 |
| Ridge | 0.01 | 0.994115 | 0.992995 | 20.16 | 24.70 |
| Lasso | 0.1 | 0.994121 | 0.993025 | 20.11 | 24.65 |

| Lasso feature | Standardized coefficient |
| --- | --- |
| monthly_recharge_inr | 269.599989 |
| tenure_months | 0 (exact) |
| hours_watched_per_week | 0 (exact) |
| hd_hours_per_week | 30.980261 |
| sports_hours_per_week | 23.867188 |
| channels_watched | 0 (exact) |
| support_calls_90d | -0.930926 |

Exactly zero coefficients: tenure_months, hours_watched_per_week, channels_watched. The L1 penalty can set redundant coefficients to zero when correlated predictors supply similar information. A zero coefficient describes this fitted model and does not establish that the feature is irrelevant.

#### Coefficient stability across five training subsamples

| Subsample seed | Linear hours coefficient | Ridge hours coefficient |
| --- | --- | --- |
| 0 | -5.731495 | 13.259816 |
| 1 | -1.712164 | 15.553740 |
| 2 | -4.838557 | 13.581189 |
| 3 | -7.736449 | 13.023673 |
| 4 | -4.733469 | 13.786055 |
| Population SD | 1.945144 | 0.895522 |

With correlated features, several coefficient allocations can explain nearly the same outcome. Ridge's L2 penalty shrinks those coefficients and reduces their sensitivity to changes in the training sample. The stability experiment uses alpha 30 separately from the tuned Ridge model used for spend prediction.

### Revenue at risk

| Subscriber | Churn probability | Predicted recharge (INR) | Revenue at risk (INR) | Segment | Observed churn |
| --- | --- | --- | --- | --- | --- |
| TP00798 | 0.8176 | 973.55 | 796.00 | Premium | 1 |
| TP02346 | 0.7270 | 1012.06 | 735.79 | Premium | 1 |
| TP02228 | 0.5828 | 1194.10 | 695.89 | Premium | 1 |
| TP00923 | 0.5319 | 1298.76 | 690.81 | Premium | 1 |
| TP00986 | 0.7046 | 908.66 | 640.20 | At-Risk | 1 |
| TP00453 | 0.5758 | 1037.07 | 597.15 | At-Risk | 1 |
| TP00061 | 0.6887 | 866.39 | 596.67 | At-Risk | 1 |
| TP01620 | 0.6533 | 893.39 | 583.63 | At-Risk | 1 |
| TP00188 | 0.6572 | 784.09 | 515.33 | Established Regulars | 1 |
| TP02317 | 0.4429 | 1116.04 | 494.27 | Premium | 1 |
| TP01548 | 0.3662 | 1320.75 | 483.71 | Premium | 0 |
| TP01015 | 0.4021 | 1195.13 | 480.60 | Premium | 0 |
| TP00834 | 0.6513 | 726.82 | 473.37 | At-Risk | 1 |
| TP00447 | 0.4435 | 1059.25 | 469.76 | At-Risk | 0 |
| TP02113 | 0.7454 | 621.59 | 463.35 | Established Regulars | 1 |

**INR 8,716.53** total estimated revenue at risk. **12 of 15** actually churned. The minimum of 9 passed.

The best cross-validated Ridge model estimated next-cycle spend for all 480 Part B test subscribers, including those who churned. For each subscriber, the estimated spend was multiplied by the saved churn probability. Actual outcomes were attached after ranking. This is an illustration using a historical test set with known outcomes, not a forward-looking evaluation. The regression split is separate from the churn split, so some Part B test nonchurners can also be Ridge training rows. The method estimates conditional spend if a subscriber stays and does not estimate offer effectiveness.

### Reference and acceptance checks

All seven inertia and silhouette pairs matched the references at the reported
precision and were within ±5% and ±0.03 respectively. Segment sizes matched
593, 543, 480, and 784. At-Risk had 6.32 months of mean tenure versus about 6.3
and 32.78% churn versus about 33%. Premium averaged INR 942.32 recharge versus
about INR 942 and had 10.62% churn versus about 11%. The manual assignment
matched the expected At-Risk segment and distances of about 0.15 and 1.7.

All five above-threshold viewing correlations matched to three decimals.
The spend split matched 1,508/378, and all models reached about 0.993 test R²,
INR 20 MAE, and INR 25 RMSE. The best Ridge and Lasso alphas matched 0.01 and
0.1. The three exact Lasso zeros matched. The coefficient standard deviations
were 1.945144 for linear regression and 0.895522 for Ridge, close to the
respective 1.95 and 0.90 references.

The segment export contains 2,400 subscribers and the priority export contains
15 subscribers. Twelve priority subscribers churned, matching the approximate
reference of 12 and exceeding the required minimum of 9.

# Part D

Pending.

# Limitations and Next Steps

Source records and policies are synthetic. Preserve missing subscriber values
for downstream work. The churn label, closure flag, and next-cycle recharge
amount are retained in the clean CSV for analysis. Closure and next-cycle
recharge information is unavailable at prediction time and would leak future
information if used as churn predictors.
