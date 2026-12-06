"""Train, validate, and evaluate the Part B churn models."""

import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import GridSearchCV, StratifiedKFold, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

from features import CATEGORICAL_FEATURES, MODEL_FEATURES, NUMERIC_FEATURES, build_features

ROOT = Path(__file__).resolve().parent
SEED = 42
FN_COST = 1200
FP_COST = 300


def table(headers, rows):
    for row in (headers, ["---"] * len(headers), *rows):
        print("| " + " | ".join(str(value) for value in row) + " |")
    print()


def make_pipeline(model, *, leakage=False):
    numeric = NUMERIC_FEATURES + (["next_cycle_recharge_inr"] if leakage else [])
    categorical = CATEGORICAL_FEATURES + (["closure_request_logged"] if leakage else [])
    preprocess = ColumnTransformer([
        ("num", Pipeline([("impute", SimpleImputer(strategy="median")),
                          ("scale", StandardScaler())]), numeric),
        ("cat", Pipeline([("impute", SimpleImputer(strategy="most_frequent")),
                          ("encode", OneHotEncoder(handle_unknown="ignore"))]), categorical),
    ])
    return Pipeline([("preprocess", preprocess), ("model", model)])


def metrics(actual, predicted):
    tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[0, 1]).ravel()
    precision, recall, f1, _ = precision_recall_fscore_support(
        actual, predicted, average="binary", zero_division=0
    )
    return {
        "tn": tn, "fp": fp, "fn": fn, "tp": tp,
        "accuracy": accuracy_score(actual, predicted),
        "precision": precision, "recall": recall, "f1": f1,
        "cost": FN_COST * fn + FP_COST * fp,
    }


def metric_cells(result):
    return [f"{result[key]:.3f}" for key in ("accuracy", "precision", "recall", "f1")]


def forest():
    return RandomForestClassifier(n_estimators=100, random_state=SEED)


def run_baselines(train, validation):
    x_train, x_val = train[MODEL_FEATURES], validation[MODEL_FEATURES]
    y_train, y_val = train["churned"], validation["churned"]
    print("#### Leakage and preprocessing\n")
    leaky = make_pipeline(forest(), leakage=True).fit(train, y_train)
    models = {
        "Majority class": DummyClassifier(strategy="most_frequent"),
        "Logistic regression": LogisticRegression(max_iter=1000),
        "Unrestricted tree": DecisionTreeClassifier(random_state=SEED),
        "Random forest": forest(),
    }
    fitted = {name: make_pipeline(model).fit(x_train, y_train) for name, model in models.items()}
    table(["Forest experiment", "Validation accuracy", "Validation F1"], [
        [label, f"{result['accuracy']:.3f}", f"{result['f1']:.3f}"]
        for label, result in [
            ("With leakage", metrics(y_val, leaky.predict(validation))),
            ("Without leakage", metrics(y_val, fitted["Random forest"].predict(x_val))),
        ]
    ])
    print("The closure flag is recorded as someone is leaving, and the next-cycle "
          "amount is known after the snapshot. Both are excluded from every "
          "subsequent predictive fit. The demonstration includes them only in "
          "the deliberately leaky forest.\n")

    preprocess = fitted["Logistic regression"]["preprocess"]
    numeric = preprocess.named_transformers_["num"]
    transformed = preprocess.transform(x_train)
    validation_matrix = preprocess.transform(x_val)
    assert np.isfinite(transformed).all() and np.isfinite(validation_matrix).all()
    age_position = NUMERIC_FEATURES.index("age")
    tenure_position = NUMERIC_FEATURES.index("tenure_months")
    table(["Training preprocessing check", "Actual"], [
        ["Transformed columns", transformed.shape[1]],
        ["Learned median age", f"{numeric['impute'].statistics_[age_position]:g}"],
        ["Scaler tenure mean", f"{numeric['scale'].mean_[tenure_position]:.2f}"],
        ["Missing or nonfinite values in transformed train and validation", 0],
    ])

    print("#### Baselines and tree depth\n")
    table(["Model", "Train accuracy", "Validation accuracy", "Precision", "Recall", "F1"], [
        [name, f"{pipeline.score(x_train, y_train):.3f}",
         *metric_cells(metrics(y_val, pipeline.predict(x_val)))]
        for name, pipeline in fitted.items()
    ])
    depths = []
    for depth in range(1, 11):
        tree = make_pipeline(DecisionTreeClassifier(max_depth=depth, random_state=SEED))
        tree.fit(x_train, y_train)
        depths.append((depth, tree.score(x_train, y_train),
                       metrics(y_val, tree.predict(x_val))["f1"]))
    table(["Max depth", "Train accuracy", "Validation F1"], [
        [depth, f"{accuracy:.3f}", f"{f1:.3f}"] for depth, accuracy, f1 in depths
    ])
    best = max(depths, key=lambda row: row[2])
    print(f"Best validation depth was **{best[0]}**, with **{best[2]:.3f} F1**. "
          "Unrestricted trees can closely fit training observations, including "
          "idiosyncrasies that fail to generalize. Validation F1 measures the "
          "performance on unseen churn cases; the depth sweep illustrates the "
          "trade-off between tree complexity and generalization.\n")


def tune(train, jobs):
    print("#### Training-only cross-validation\n")
    grids = {
        "Logistic regression": (LogisticRegression(max_iter=1000), {
            "model__C": [0.01, 0.1, 1, 10, 100],
        }),
        "Random forest": (forest(), {
            "model__n_estimators": [50, 100, 150],
            "model__max_depth": [3, 4, 5, 6, 8],
            "model__max_features": [3, 4, 5],
        }),
    }
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
    searches = {}
    rows = []
    for name, (estimator, grid) in grids.items():
        search = GridSearchCV(
            make_pipeline(estimator), grid, scoring="f1", cv=folds,
            n_jobs=jobs, error_score="raise",
        ).fit(train[MODEL_FEATURES], train["churned"])
        searches[name] = search
        params = ", ".join(f"{key.removeprefix('model__')}={value}"
                           for key, value in search.best_params_.items())
        candidates = len(search.cv_results_["params"])
        std = search.cv_results_["std_test_score"][search.best_index_]
        rows.append([name, params, f"{search.best_score_:.3f}", f"{std:.3f}",
                     candidates, candidates * folds.n_splits])
    table(["Model", "Best parameters", "Mean CV F1", "CV F1 SD", "Combinations", "CV fits"], rows)
    consistent = min(searches, key=lambda name: searches[name].cv_results_["std_test_score"][
        searches[name].best_index_
    ])
    print(f"**{consistent}** had the lower F1 standard deviation across folds. "
          "The fit counts exclude the final training-only refit for each winner.\n")
    return {name: search.best_estimator_ for name, search in searches.items()}


def choose_thresholds(models, validation):
    print("#### Validation threshold sweep\n")
    actual = validation["churned"]
    thresholds = {}
    costs = {}
    rows = []
    for name, model in models.items():
        probabilities = model.predict_proba(validation[MODEL_FEATURES])[:, 1]
        sweep = []
        for percent in range(10, 91, 5):
            threshold = percent / 100
            result = metrics(actual, probabilities >= threshold)
            sweep.append((result["cost"], threshold))
            rows.append([name, f"{threshold:.2f}", result["fn"], result["fp"], result["cost"]])
        costs[name], thresholds[name] = min(sweep)
    table(["Model", "Threshold", "FN", "FP", "Cost (INR)"], rows)
    table(["Model", "Frozen threshold", "Validation cost (INR)"], [
        [name, f"{threshold:.2f}", costs[name]] for name, threshold in thresholds.items()
    ])
    selected = min(models, key=costs.get)
    print(f"Selected **{selected} at {thresholds[selected]:.2f}** before evaluating "
          "the test set. Equal-cost thresholds use the lower threshold. Model "
          "cost ties follow the fixed model order in the table.\n")
    return selected, thresholds


def interpret(models):
    print("#### Model interpretation\n")
    rf = models["Random forest"]
    names = rf["preprocess"].get_feature_names_out()
    importance = pd.Series(rf["model"].feature_importances_, index=names).nlargest(5)
    table(["Random forest transformed feature", "Impurity importance"], [
        [feature, f"{value:.4f}"] for feature, value in importance.items()
    ])
    logistic = models["Logistic regression"]
    coefficients = pd.Series(logistic["model"].coef_[0],
                             index=logistic["preprocess"].get_feature_names_out())
    interpretations = {
        "support_calls_90d": "Repeat support contacts can reflect ongoing unresolved issues.",
        "tenure_months": "Tenure reflects how long a subscriber has stayed with the service.",
        "n_failed_6m": "Failed payments can signal payment friction or service interruption.",
    }
    rows = []
    for feature, explanation in interpretations.items():
        coefficient = coefficients[f"num__{feature}"]
        direction = "higher" if coefficient > 0 else "lower" if coefficient < 0 else "unchanged"
        rows.append([feature, f"{coefficient:+.4f}",
                     f"Higher values imply {direction} modeled churn log-odds. {explanation}"])
    table(["Logistic numeric feature", "Coefficient", "Conditional interpretation"], rows)
    print("Numeric coefficients apply per training standard deviation with other "
          "features held fixed. These associations do not establish causation. "
          "Impurity importance measures the fitted forest's split gains and can "
          "favor continuous features or distribute credit among correlated inputs.\n")


def evaluate_and_save(models, selected, thresholds, test, subscribers, recharges):
    print("#### Frozen test evaluation and persistence\n")
    actual = test["churned"]
    results, scores = {}, {}
    for name, model in models.items():
        scores[name] = model.predict_proba(test[MODEL_FEATURES])[:, 1]
        results[name] = metrics(actual, scores[name] >= thresholds[name])
    for name, action in (("No action", 0), ("Offer everybody", 1)):
        results[name] = metrics(actual, np.full(len(test), action))
    table(["Model or policy", "TN", "FP", "FN", "TP", "Precision", "Recall", "F1", "Cost (INR)"], [
        [name, *(result[key] for key in ("tn", "fp", "fn", "tp")),
         *metric_cells(result)[1:], result["cost"]]
        for name, result in results.items()
    ])
    result = results[selected]
    checks = {
        "Test cost ≤ INR 74,160": result["cost"] <= 74160,
        "Recall ≥ 0.55": result["recall"] >= 0.55,
        "F1 ≥ 0.50": result["f1"] >= 0.50,
    }
    table(["Selected model criterion", "Result"], [
        [label, "Pass" if passed else "Fail"] for label, passed in checks.items()
    ])

    output = ROOT / "outputs"
    output.mkdir(exist_ok=True)
    model_path = output / "churn_model.joblib"
    # Store the operating threshold alongside the fitted pipeline without changing its API.
    models[selected].churn_threshold_ = thresholds[selected]
    joblib.dump(models[selected], model_path)
    reloaded = joblib.load(model_path)
    reloaded_scores = reloaded.predict_proba(test[MODEL_FEATURES])[:, 1]
    np.testing.assert_array_equal(reloaded_scores, scores[selected])
    np.testing.assert_array_equal(reloaded_scores >= reloaded.churn_threshold_,
                                  scores[selected] >= thresholds[selected])

    score_path = output / "test_scores.csv"
    pd.DataFrame({
        "subscriber_id": test["subscriber_id"],
        "churn_probability": scores[selected],
        "churned": actual,
    }).to_csv(score_path, index=False, float_format="%.17g")
    saved_scores = pd.read_csv(score_path)
    assert len(saved_scores) == len(test) and saved_scores["subscriber_id"].is_unique
    rebuilt = build_features(subscribers, recharges).set_index("subscriber_id")
    rebuilt_test = rebuilt.loc[saved_scores["subscriber_id"], MODEL_FEATURES]
    np.testing.assert_array_equal(
        reloaded.predict_proba(rebuilt_test)[:, 1].round(4),
        saved_scores["churn_probability"].to_numpy().round(4),
    )
    print(f"Saved the fitted pipeline and its `churn_threshold_` to "
          f"`{model_path.relative_to(ROOT)}` and **{len(saved_scores)}** test scores "
          f"to `{score_path.relative_to(ROOT)}`. Reloaded probabilities and actions "
          "were identical. Rebuilding features from clean tables reproduced every "
          "saved probability to four decimal places.\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=2, help="parallel CV jobs")
    args = parser.parse_args()
    subscribers = pd.read_csv(ROOT / "data/clean/subscribers.csv")
    recharges = pd.read_csv(ROOT / "data/clean/recharges.csv")
    features = build_features(subscribers, recharges)
    train_validation, test = train_test_split(
        features, test_size=0.20, stratify=features["churned"], random_state=SEED,
    )
    train, validation = train_test_split(
        train_validation, test_size=0.25, stratify=train_validation["churned"],
        random_state=SEED,
    )
    assert len(set(train.index) | set(validation.index) | set(test.index)) == len(features)
    print("#### Features and split\n")
    print(f"Class balance **{features['churned'].sum():,} churners out of {len(features):,} "
          f"({features['churned'].mean():.2%})**. Missing recency "
          f"**{features['recency_days'].isna().sum()}**. Full-data mean tenure "
          f"**{features['tenure_months'].mean():.2f} months**.\n")
    table(["Split", "Rows", "Churners"], [
        [name, len(frame), frame["churned"].sum()] for name, frame in
        (("Training", train), ("Validation", validation), ("Test", test))
    ])
    run_baselines(train, validation)
    models = tune(train, args.jobs)
    selected, thresholds = choose_thresholds(models, validation)
    interpret(models)
    evaluate_and_save(models, selected, thresholds, test, subscribers, recharges)


if __name__ == "__main__":
    main()
