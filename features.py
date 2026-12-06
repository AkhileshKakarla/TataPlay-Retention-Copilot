"""Build point-in-time churn features from the Part A tables."""

import pandas as pd

SNAPSHOT = pd.Timestamp("2026-03-31")
NUMERIC_FEATURES = [
    "tenure_months", "age", "add_on_count", "monthly_recharge_inr",
    "hours_watched_per_week", "hd_hours_per_week", "sports_hours_per_week",
    "channels_watched", "support_calls_90d", "n_success_6m", "n_failed_6m",
    "recency_days",
]
CATEGORICAL_FEATURES = ["city", "plan_id", "payment_mode", "auto_renew"]
MODEL_FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES


def build_features(subscribers, recharges, *, snapshot=SNAPSHOT):
    """Preserve subscriber row order and attach six calendar months of history.

    The snapshot is the last day observed. For March 31 the window is October 1
    through March 31, inclusive. No successful payment leaves recency missing.
    """
    snapshot = pd.Timestamp(snapshot).normalize()
    start = snapshot + pd.Timedelta(days=1) - pd.DateOffset(months=6)
    dates = pd.to_datetime(recharges["recharge_date"], errors="raise").dt.normalize()
    history = recharges.assign(recharge_date=dates).loc[dates.between(start, snapshot)]
    features = subscribers.copy()
    for status, column in (("success", "n_success_6m"), ("failed", "n_failed_6m")):
        count = history.loc[history["status"].eq(status)].groupby("subscriber_id").size()
        features[column] = features["subscriber_id"].map(count).fillna(0).astype(int)
    successful = history.loc[history["status"].eq("success")]
    last_success = successful.groupby("subscriber_id")["recharge_date"].max()
    # Reindex preserves the datetime dtype even when no subscriber has a success.
    last_dates = last_success.reindex(features["subscriber_id"]).array
    features["recency_days"] = (snapshot - pd.Series(last_dates, index=features.index)).dt.days
    return features
