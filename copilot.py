"""Generate and verify policy-grounded retention briefs for priority subscribers."""

from contextlib import closing
from functools import lru_cache
from pathlib import Path
import sqlite3
from typing import Literal

import joblib
from langchain_core.output_parsers import PydanticOutputParser
import numpy as np
import pandas as pd
from pydantic import BaseModel

from features import MODEL_FEATURES, SNAPSHOT, build_features
from llm_client import call_llm
from policy_rag import context_text, main_index
from support_tickets import parse_with_retry

ROOT = Path(__file__).resolve().parent
RETENTION_SOURCE = "retention_offers_policy.txt"
RULES = {
    "Auto-renew setup": ("auto-renew setup call", "7 day grace extension"),
    "Loyalty discount": ("15 percent", "next three recharges"),
    "Free add-on": ("free add-on pack", "2 months"),
    "No offer": ("no retention offer", "monitoring"),
}


class RetentionBrief(BaseModel):
    subscriber_id: str
    risk_band: Literal["High", "Medium", "Low"]
    recommended_action: str
    policy_source: str


@lru_cache(maxsize=1)
def inputs():
    path = ROOT / "outputs"
    return (
        pd.read_csv(path / "retention_priority.csv").set_index("subscriber_id"),
        pd.read_csv(path / "segments.csv").set_index("subscriber_id"),
        joblib.load(path / "churn_model.joblib"),
    )


def subscriber_data(subscriber_id):
    start = SNAPSHOT + pd.Timedelta(days=1) - pd.DateOffset(months=6)
    db = ROOT / "data/tataplay.db"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as connection:
        subscriber = pd.read_sql_query(
            "SELECT * FROM subscribers WHERE subscriber_id = ?", connection,
            params=(subscriber_id,),
        ).replace({None: np.nan})
        if len(subscriber) != 1:
            raise ValueError(f"Expected one subscriber for {subscriber_id}")
        recharges = pd.read_sql_query(
            "SELECT * FROM recharges WHERE subscriber_id = ?", connection, params=(subscriber_id,)
        )
        failed = connection.execute(
            """SELECT COUNT(*) FROM recharges WHERE subscriber_id = ?
               AND status = 'failed' AND recharge_date BETWEEN ? AND ?""",
            (subscriber_id, start.date().isoformat(), SNAPSHOT.date().isoformat()),
        ).fetchone()[0]
    return subscriber, recharges, failed


def policy_rule(band, tenure, failed):
    if band != "High":
        return "No offer"
    if failed >= 3:
        return "Auto-renew setup"
    return "Loyalty discount" if tenure >= 12 else "Free add-on"


def build_brief(subscriber_id, *, call=call_llm):
    """Rescore a subscriber and generate a brief validated against policy and facts."""
    priority, segments, model = inputs()
    subscribers, recharges, failed = subscriber_data(subscriber_id)
    features = build_features(subscribers, recharges)
    tenure = int(subscribers["tenure_months"].iloc[0])
    if int(features["n_failed_6m"].iloc[0]) != failed:
        raise ValueError(f"SQL and shared feature counts differ for {subscriber_id}")
    score = float(model.predict_proba(features[MODEL_FEATURES])[0, 1])
    saved_score = float(priority.loc[subscriber_id, "churn_probability"])
    if round(score, 4) != round(saved_score, 4):
        raise ValueError(f"Saved and recomputed probabilities differ for {subscriber_id}")
    band = "High" if saved_score >= 0.40 else "Medium" if saved_score >= 0.20 else "Low"
    facts = {
        "subscriber_id": subscriber_id, "risk_band": band, "tenure_months": tenure,
        "failed_recharges_6m": int(failed), "segment": segments.loc[subscriber_id, "segment_name"],
    }
    query = (
        f"Retention offers policy eligibility for {band} risk subscriber with "
        f"tenure {tenure} months and {failed} failed recharges in the last six months. "
        "Loyalty discount, free add-on pack, auto-renew setup and grace extension; "
        "when no retention offers are available."
    )
    index = main_index()
    hits = index.retrieve(query)
    fact_text = "\n".join(f"{key}: {value}" for key, value in facts.items())
    user = f"FACTS:\n{fact_text}\n\nPOLICY CONTEXT:\n{context_text(hits)}"
    rule = policy_rule(band, tenure, failed)

    def validate(brief):
        if brief.subscriber_id != subscriber_id or brief.risk_band != band:
            raise ValueError("Subscriber ID or risk band does not match the supplied facts")
        if brief.policy_source not in index.documents or brief.policy_source != RETENTION_SOURCE:
            raise ValueError("The brief must cite the retention offers policy")
        if brief.policy_source not in {hit["source"] for hit in hits}:
            raise ValueError("The cited policy was not retrieved")
        action = brief.recommended_action.lower()
        if not all(phrase in action for phrase in RULES[rule]):
            raise ValueError(f"The recommendation does not meet the {rule} policy rule")

    parser = PydanticOutputParser(pydantic_object=RetentionBrief)
    messages = [
        {"role": "system", "content": "RETENTION BRIEF. Return one JSON object only. "
         "Use only the supplied policy context. " + parser.get_format_instructions()},
        {"role": "user", "content": user},
    ]
    brief, attempts, _ = parse_with_retry(messages, parser, call, validate, retry_context=user)
    if brief is None:
        raise ValueError(f"No valid, policy-grounded brief for {subscriber_id} after {attempts} attempts")
    return {"facts": dict(facts, churn_probability=saved_score),
            "brief": brief.model_dump(mode="json")}
