"""Segment subscribers, model nonchurner spend, and rank revenue at risk."""

from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.linear_model import Lasso, LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error, silhouette_score
from sklearn.model_selection import GridSearchCV, cross_val_score, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "outputs"
SEED = 42
CLUSTER_FEATURES = ["tenure_months", "hours_watched_per_week", "monthly_recharge_inr"]
VIEWING_FEATURES = [
    "hours_watched_per_week", "hd_hours_per_week", "sports_hours_per_week", "channels_watched",
]
SPEND_FEATURES = [
    "monthly_recharge_inr", "tenure_months", *VIEWING_FEATURES, "support_calls_90d",
]
TARGET = "next_cycle_recharge_inr"
ALPHAS = [0.001, 0.01, 0.1, 0.5, 1, 2, 3, 10, 30, 100]


def table(headers, rows):
    for row in (headers, ["---"] * len(headers), *rows):
        print("| " + " | ".join(map(str, row)) + " |")
    print()


def segment_subscribers(subscribers):
    print("### K-means segmentation\n")
    features = subscribers[CLUSTER_FEATURES]
    scaler = StandardScaler().fit(features)
    scaled = scaler.transform(features)
    models = {}
    rows = []
    for k in range(2, 9):
        model = KMeans(n_clusters=k, n_init=10, random_state=SEED).fit(scaled)
        models[k] = model
        rows.append([k, f"{model.inertia_:.1f}", f"{silhouette_score(scaled, model.labels_):.3f}"])
    table(["K", "Inertia", "Silhouette"], rows)
    model = models[4]
    print("Selected **K=4**. The reduction in inertia from 3 to 4 is larger "
          "than the reduction from 4 to 5. Silhouette is similar across 3–5, "
          "and four profiles separate newer high-churn subscribers, premium "
          "subscribers, and two established groups with different spend and "
          "viewing levels. K=8 has more centroids, so points can sit nearer "
          "their assigned centers and contribute less squared error. K=2 "
          "has the best silhouette here because its broad groups are more "
          "separated relative to their internal spread. Inertia tends to "
          "reward more clusters and silhouette can favor coarse splits. "
          "Both are considered alongside whether the segments support "
          "distinct business actions.\n")

    segments = subscribers[["subscriber_id"]].assign(segment_id=model.labels_)
    profiles = subscribers.assign(segment_id=model.labels_).groupby("segment_id").agg(
        subscribers=("subscriber_id", "size"),
        tenure=("tenure_months", "mean"),
        viewing=("hours_watched_per_week", "mean"),
        recharge=("monthly_recharge_inr", "mean"),
        churn_rate=("churned", "mean"),
    )
    premium = profiles["recharge"].idxmax()
    at_risk = profiles["churn_rate"].idxmax()
    if premium == at_risk:
        raise ValueError("The Premium and At-Risk profiles must be distinct for these segment names")
    value, regular = profiles.drop(index=[premium, at_risk]).sort_values("recharge").index
    names = {premium: "Premium", at_risk: "At-Risk", value: "Established Value",
             regular: "Established Regulars"}
    actions = {
        "Premium": "Provide proactive priority support when service issues recur.",
        "At-Risk": "Contact newer subscribers to resolve recharge or onboarding problems.",
        "Established Value": "Recommend a low-cost plan review that keeps base pricing predictable.",
        "Established Regulars": "Recommend an optional pack based on viewing habits.",
    }
    segments["segment_name"] = segments["segment_id"].map(names)
    table(["ID", "Segment", "Subscribers", "Mean tenure (months)", "Mean weekly hours",
           "Mean recharge (INR)", "Churn rate", "Recommended action"], [
        [i, names[i], row.subscribers, f"{row.tenure:.2f}", f"{row.viewing:.2f}",
         f"{row.recharge:.2f}", f"{row.churn_rate:.2%}", actions[names[i]]]
        for i, row in zip(profiles.index, profiles.itertuples())
    ])
    print("Churn labels were used after fitting to describe the segments. "
          "Cluster IDs are arbitrary labels with no inherent order.\n")

    print("#### Manual assignment for a new subscriber\n")
    new = pd.DataFrame([[4, 15, 520]], columns=CLUSTER_FEATURES)
    raw = new.iloc[0].to_numpy()
    standardized = (raw - scaler.mean_) / scaler.scale_
    table(["Feature", "Value", "Fitted mean", "Fitted scale", "(Value − mean) / scale"], [
        [feature, x, f"{mean:.6f}", f"{scale:.6f}",
         f"({x} − {mean:.6f}) / {scale:.6f} = {z:.6f}"]
        for feature, x, mean, scale, z in zip(
            CLUSTER_FEATURES, raw, scaler.mean_, scaler.scale_, standardized
        )
    ])
    distances = np.sqrt(np.sum((model.cluster_centers_ - standardized) ** 2, axis=1))
    table(["ID", "Segment", "Standardized centroid", "Euclidean distance"], [
        [i, names[i], ", ".join(f"{value:.6f}" for value in centroid), f"{distances[i]:.6f}"]
        for i, centroid in enumerate(model.cluster_centers_)
    ])
    manual = int(distances.argmin())
    predicted = int(model.predict(scaler.transform(new))[0])
    if manual != predicted:
        raise ValueError("Manual centroid assignment disagrees with kmeans.predict")
    print("Each distance is the square root of the sum of the three squared "
          "differences between the standardized subscriber values and a centroid. "
          f"The nearest segment is **{names[manual]}**, at **{distances[manual]:.3f}**. "
          f"The next-nearest distance is **{np.sort(distances)[1]:.3f}**. "
          "`kmeans.predict` returned the same cluster.\n")
    segments.to_csv(OUTPUT / "segments.csv", index=False)


def analyze_correlations(subscribers):
    print("### Viewing feature correlations\n")
    correlation = subscribers[VIEWING_FEATURES].corr()
    table(["Feature", *VIEWING_FEATURES], [
        [feature, *(f"{value:.3f}" for value in correlation.loc[feature])]
        for feature in VIEWING_FEATURES
    ])
    table(["Feature pair", "Pearson r (|r| > 0.9)"], [
        [f"{left}, {right}", f"{correlation.loc[left, right]:.3f}"]
        for left, right in combinations(VIEWING_FEATURES, 2)
        if abs(correlation.loc[left, right]) > 0.9
    ])


def fit_spend_models(subscribers):
    print("### Spend prediction for subscribers who stay\n")
    retained = subscribers.loc[subscribers["churned"].eq(0)]
    x_train, x_test, y_train, y_test = train_test_split(
        retained[SPEND_FEATURES], retained[TARGET], test_size=0.2, random_state=SEED,
    )
    print(f"**{len(x_train):,} training** and **{len(x_test):,} test** rows. "
          "All models use the seven specified predictors. Each CV fold fits "
          "its own scaler on its training subset.\n")
    linear = make_pipeline(StandardScaler(), LinearRegression())
    linear_cv = cross_val_score(linear, x_train, y_train, cv=5, scoring="r2").mean()
    linear.fit(x_train, y_train)
    results = [("Linear regression", linear, None, linear_cv)]
    for name, estimator in (("Ridge", Ridge()), ("Lasso", Lasso(max_iter=10000))):
        pipeline = make_pipeline(StandardScaler(), estimator)
        grid = GridSearchCV(
            pipeline, {f"{name.lower()}__alpha": ALPHAS}, cv=5, scoring="r2",
            error_score="raise",
        ).fit(x_train, y_train)
        results.append((name, grid.best_estimator_, next(iter(grid.best_params_.values())),
                        grid.best_score_))

    rows = []
    for name, pipeline, alpha, cv_score in results:
        prediction = pipeline.predict(x_test)
        rows.append([name, "—" if alpha is None else alpha, f"{cv_score:.6f}",
                     f"{r2_score(y_test, prediction):.6f}",
                     f"{mean_absolute_error(y_test, prediction):.2f}",
                     f"{root_mean_squared_error(y_test, prediction):.2f}"])
    table(["Model", "Best alpha", "Mean CV R²", "Test R²", "MAE (INR)", "RMSE (INR)"], rows)
    lasso = results[2][1].named_steps["lasso"]
    coefficients = pd.Series(lasso.coef_, index=SPEND_FEATURES)
    table(["Lasso feature", "Standardized coefficient"], [
        [name, f"{value:.6f}" if value != 0 else "0 (exact)"]
        for name, value in coefficients.items()
    ])
    print("Exactly zero coefficients: " + ", ".join(coefficients.index[coefficients.eq(0)]) + ". "
          "The L1 penalty can set redundant coefficients to zero when correlated "
          "predictors supply similar information. A zero coefficient describes "
          "this fitted model and does not establish that the feature is irrelevant.\n")
    compare_coefficient_stability(x_train, y_train)
    return results[1][1]


def compare_coefficient_stability(x_train, y_train):
    print("#### Coefficient stability across five training subsamples\n")
    position = SPEND_FEATURES.index("hours_watched_per_week")
    rows = []
    for seed in range(5):
        sample = x_train.sample(frac=0.8, random_state=seed)
        targets = y_train.loc[sample.index]
        coefficients = []
        for estimator in (LinearRegression(), Ridge(alpha=30)):
            fit = make_pipeline(StandardScaler(), estimator).fit(sample, targets)
            coefficients.append(fit.steps[-1][1].coef_[position])
        rows.append(coefficients)
    variability = np.std(rows, axis=0, ddof=0)
    table(["Subsample seed", "Linear hours coefficient", "Ridge hours coefficient"], [
        [seed, f"{linear:.6f}", f"{ridge:.6f}"]
        for seed, (linear, ridge) in enumerate(rows)
    ] + [["Population SD", f"{variability[0]:.6f}", f"{variability[1]:.6f}"]])
    if variability[1] >= variability[0]:
        raise ValueError("Ridge did not reduce the hours coefficient variability")
    print("With correlated features, several coefficient allocations can explain "
          "nearly the same outcome. Ridge's L2 penalty shrinks those coefficients "
          "and reduces their sensitivity to changes in the training sample. "
          "The stability experiment uses alpha 30 separately from the tuned "
          "Ridge model used for spend prediction.\n")


def prioritize(subscribers, ridge):
    print("### Revenue at risk\n")
    scores = pd.read_csv(OUTPUT / "test_scores.csv")
    segments = pd.read_csv(OUTPUT / "segments.csv")
    if len(scores) != 480 or not scores["subscriber_id"].is_unique:
        raise ValueError("Expected 480 distinct Part B test subscribers")
    # Keep observed outcomes separate until after ranking.
    candidates = scores[["subscriber_id", "churn_probability"]].merge(
        subscribers[["subscriber_id", *SPEND_FEATURES]], on="subscriber_id",
        how="left", validate="one_to_one",
    ).merge(segments[["subscriber_id", "segment_name"]], on="subscriber_id",
            how="left", validate="one_to_one")
    if candidates[SPEND_FEATURES + ["segment_name"]].isna().any().any():
        raise ValueError("Missing spend features or segments for a test subscriber")
    candidates["predicted_next_recharge_inr"] = ridge.predict(candidates[SPEND_FEATURES])
    candidates["revenue_at_risk_inr"] = (
        candidates["churn_probability"] * candidates["predicted_next_recharge_inr"]
    )
    columns = ["subscriber_id", "churn_probability", "predicted_next_recharge_inr",
               "revenue_at_risk_inr", "segment_name"]
    priority = candidates.sort_values(
        ["revenue_at_risk_inr", "subscriber_id"], ascending=[False, True]
    ).head(15)[columns].merge(scores[["subscriber_id", "churned"]], on="subscriber_id",
                             validate="one_to_one")
    priority.to_csv(OUTPUT / "retention_priority.csv", index=False)
    table(["Subscriber", "Churn probability", "Predicted recharge (INR)",
           "Revenue at risk (INR)", "Segment", "Observed churn"], [
        [row.subscriber_id, f"{row.churn_probability:.4f}", f"{row.predicted_next_recharge_inr:.2f}",
         f"{row.revenue_at_risk_inr:.2f}", row.segment_name, row.churned]
        for row in priority.itertuples()
    ])
    observed = int(priority["churned"].sum())
    total = priority["revenue_at_risk_inr"].sum()
    print(f"**INR {total:,.2f}** total estimated revenue at risk. "
          f"**{observed} of {len(priority)}** actually churned. "
          f"The minimum of 9 {'passed' if observed >= 9 else 'failed'}.\n")
    print("The best cross-validated Ridge model estimated next-cycle spend for "
          "all 480 Part B test subscribers, including those who churned. For "
          "each subscriber, the estimated spend was multiplied by the saved "
          "churn probability. Actual outcomes were attached after ranking. "
          "This is an illustration using a historical test set with known "
          "outcomes, not a forward-looking evaluation. The regression split "
          "is separate from the churn split, so some Part B test nonchurners "
          "can also be Ridge training rows. The method estimates conditional "
          "spend if a subscriber stays and does not estimate offer effectiveness.\n")
    if observed < 9:
        raise ValueError("Fewer than 9 of the 15 priority subscribers churned")


def main():
    subscribers = pd.read_csv(ROOT / "data/clean/subscribers.csv")
    if len(subscribers) != 2400 or not subscribers["subscriber_id"].is_unique:
        raise ValueError("Expected 2,400 distinct clean subscribers")
    OUTPUT.mkdir(exist_ok=True)
    with threadpool_limits(limits=1):
        segment_subscribers(subscribers)
        analyze_correlations(subscribers)
        ridge = fit_spend_models(subscribers)
        prioritize(subscribers, ridge)


if __name__ == "__main__":
    main()
