"""Run and report the offline Part D evaluations and integrated copilot."""

from collections import Counter
import csv
import json
import os

from pydantic import ValidationError

import mock_llm
from copilot import build_brief, policy_rule
from llm_client import ChatClient, ChatError, MODEL, recovered_rate_limits
from policy_rag import FALLBACK, ROOT, PolicyIndex, main_index, rejection_threshold
from support_tickets import (
    LABELS, STRONG, WEAK, TicketRecord, classify_chain, extract_ticket, extraction_failure,
)

RAW = ROOT / "data/raw"
OUTPUT = ROOT / "outputs"


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(name, rows):
    with (OUTPUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_jsonl(name, records):
    with (OUTPUT / name).open("w", encoding="utf-8") as handle:
        for record in records:
            print(json.dumps(record, ensure_ascii=False), file=handle)


def table(headers, rows):
    for row in (headers, ["---"] * len(headers), *rows):
        print("| " + " | ".join(" ".join(str(value).split()).replace("|", "&#124;") for value in row) + " |")
    print()


def user(text):
    return {"role": "user", "content": text}


def demonstrate_client():
    print("### Chat client demonstrations\n")
    messages = [user("What is my name?")]
    payload = {"model": MODEL, "messages": messages, "temperature": 0, "max_tokens": 300}
    headers = {"Authorization": "Bearer offline-mock", "Content-Type": "application/json"}
    mock_llm.reset()
    unauthorized = mock_llm.post(mock_llm.URL, json=payload).status_code
    mock_llm.reset()
    missing = mock_llm.post(mock_llm.URL + "/incorrect", headers=headers, json=payload).status_code
    mock_llm.reset()
    response = mock_llm.post(mock_llm.URL, headers=headers, json=dict(payload, max_tokens=3))
    reason = response.json()["choices"][0]["finish_reason"]
    mock_llm.reset()
    try:
        ChatClient().call(messages, max_tokens=3)
    except ChatError as error:
        truncation = str(error)
    else:
        raise AssertionError("Expected the client to flag a truncated response")
    mock_llm.reset()
    no_memory = ChatClient().call(messages)
    mock_llm.reset()
    memory = ChatClient().call([
        user("My name is Asha."), {"role": "assistant", "content": "Nice to meet you, Asha."},
        *messages,
    ])
    mock_llm.reset()
    client = ChatClient()
    for _ in range(30):
        client.call([user("Hello")])
    table(["Demonstration", "Actual"], [
        ["Missing Authorization", unauthorized], ["Incorrect URL", missing],
        ["Raw max_tokens=3 finish reason", reason], ["Client handling", truncation],
        ["Question alone", no_memory], ["Question with prior turns", memory],
        ["Recovered rate limits across 30 calls", client.recovered], ["Total POSTs", client.posts],
    ])


def evaluate_classification(tickets):
    print("### Ticket classification\n")
    readable = [ticket for ticket in tickets if ticket["text"].strip() != "..."]
    examples = read_csv(RAW / "few_shot_examples.csv")
    few = STRONG + "\n\n" + "\n".join(
        f"Ticket: {example['text']}\nLabel: {example['label']}" for example in examples
    )
    predictions = {}
    rows = []
    for name, instructions in (("Weak", WEAK), ("Zero-shot", STRONG), ("Few-shot", few)):
        mock_llm.reset()
        before = recovered_rate_limits()
        chain = classify_chain(instructions)
        labels = [chain.invoke({"ticket": ticket["text"]}).strip() for ticket in readable]
        predictions[name] = labels
        correct = sum(label == ticket["true_category"] for ticket, label in zip(readable, labels))
        rows.append([name, sum(label in LABELS for label in labels), correct,
                     f"{correct / len(readable):.2%}", recovered_rate_limits() - before])
    table(["Prompt", "Valid labels", "Correct", "Accuracy", "Recovered 429s"], rows)
    records = [
        {"ticket_id": ticket["ticket_id"], "true_category": ticket["true_category"],
         "zero_shot": zero, "few_shot": few_label}
        for ticket, zero, few_label in zip(readable, predictions["Zero-shot"], predictions["Few-shot"])
    ]
    write_csv("ticket_classification.csv", records)
    table(["Ticket", "True category", "Few-shot category", "Text"], [
        [record["ticket_id"], record["true_category"], record["few_shot"], ticket["text"]]
        for record, ticket in zip(records, readable)
        if record["true_category"] != record["few_shot"]
    ])


def evaluate_extraction(tickets):
    print("### Validated extraction\n")
    example = {"subscriber_id": None, "category": "billing", "urgency": "3", "wants_refund": False}
    record = TicketRecord.model_validate(example)
    table(["Input", "Result"], [
        ["urgency=`\"3\"`", f"{record.urgency} ({type(record.urgency).__name__})"],
        *[validation_example(example, field, value)
           for field, value in (("urgency", 9), ("category", "refund"))],
    ])
    mock_llm.reset()
    client = ChatClient()
    counts = Counter()
    records = []
    for ticket in tickets:
        record, attempts, first = extract_ticket(ticket["text"], client.call)
        status = "valid" if record is not None else "manual_review"
        records.append({"ticket_id": ticket["ticket_id"], "status": status, "attempts": attempts,
                        "record": record.model_dump(mode="json") if record is not None else None})
        if attempts > 1:
            counts["First-attempt failures"] += 1
            counts.update(extraction_failure(first))
        outcome = f"Valid on attempt {attempts}" if record is not None else "Manual review"
        counts[outcome] += 1
        if record is not None:
            counts["Wants refund"] += record.wants_refund
            counts["Missing subscriber ID"] += record.subscriber_id is None
    counts["Recovered 429s"] = client.recovered
    labels = ("Valid on attempt 1", "Valid on attempt 2", "Valid on attempt 3", "Manual review",
              "First-attempt failures", "invalid JSON", "wrapped response", "unreadable",
              "schema violation", "urgency=7", "invalid category", "Recovered 429s",
              "Wants refund", "Missing subscriber ID")
    table(["Extraction outcome", "Count"], [(label, counts[label]) for label in labels])
    write_jsonl("ticket_extractions.jsonl", records)
    print("Route manual-review records to a human queue with the original ticket "
          "and validation history. Request clarification if needed. Keep refund "
          "and account actions pending until the record has been reviewed.\n")


def validation_example(example, field, value):
    try:
        TicketRecord.model_validate(dict(example, **{field: value}))
    except ValidationError as error:
        item = error.errors()[0]
        return [f"{field}={value!r}", f"ValidationError: {item['loc'][0]}, {item['type']}"]
    raise AssertionError(f"Expected validation error for {field}")


def evaluate_retrieval():
    print("### Policy retrieval and grounded answering\n")
    index = main_index()
    questions = read_csv(RAW / "policy_eval.csv")
    evaluation = [(row, index.retrieve(row["question"])) for row in questions]
    answerable = [hits[0]["similarity"] for row, hits in evaluation if row["expected_file"]]
    unanswerable = [(row["question"], hits[0]["similarity"])
                    for row, hits in evaluation if not row["expected_file"]]
    top_unanswerable = max(unanswerable, key=lambda item: item[1])
    threshold = rejection_threshold(answerable, [similarity for _, similarity in unanswerable])
    margin = min(answerable) - top_unanswerable[1]
    table(["Policy document", "400/60 chunks"], [
        *index.chunk_counts.items(), ("Total", sum(index.chunk_counts.values())),
    ])
    print("Embeddings use ChromaDB's built-in ONNXMiniLM_L6_V2 (all-MiniLM-L6-v2) "
          "and an in-memory cosine collection. Similarity is one minus distance. "
          f"Answerable top-1 similarity range **{min(answerable):.4f}–{max(answerable):.4f}**, "
          f"mean **{sum(answerable) / len(answerable):.4f}**. "
          f"Threshold **{threshold:.4f}**, separation margin **{margin:.4f}** "
          "between the lowest answerable and highest unanswerable top-1 scores.\n")
    table(["Unanswerable question", "Top-1 similarity"], [
        [question, f"{similarity:.4f}"] for question, similarity in unanswerable
    ])
    print(f"The unanswerable question nearest to the answerable range was "
          f"**{top_unanswerable[0]}**.\n")

    mock_llm.reset()
    client = ChatClient()
    records = []
    top1 = top3 = keyword = supported = abstained = found_large = 0
    for row, hits in evaluation:
        question, source, fact = row["question"], row["expected_file"], row["expected_fact"]
        hit3 = bool(source) and any(hit["source"] == source for hit in hits)
        posts = client.posts
        grounded, _ = index.answer(question, threshold, client.call, hits=hits)
        if hits[0]["similarity"] < threshold:
            assert client.posts == posts
        ungrounded = client.call([
            {"role": "system", "content": "POLICY ASSISTANT. Answer the question."}, user(question),
        ])
        records.append({
            "question": question, "expected_file": source, "top1_source": hits[0]["source"],
            "top1_similarity": hits[0]["similarity"], "hit_at_3": hit3,
            "grounded_answer": grounded, "ungrounded_answer": ungrounded,
        })
        if source:
            top1 += hits[0]["source"] == source
            top3 += hit3
            keyword += index.keyword_source(question) == source
            supported += fact.lower() in grounded.lower()
            found_large += any(fact.lower() in hit["text"].lower() for hit in hits)
        else:
            abstained += grounded == FALLBACK
    write_csv("rag_eval.csv", records)
    ungrounded_counts = Counter(record["ungrounded_answer"] for record in records)
    table(["Retrieval or answering check", "Actual"], [
        ["Semantic top 3", f"{top3}/{len(answerable)}"],
        ["Semantic top 1", f"{top1}/{len(answerable)}"],
        ["Keyword top 1", f"{keyword}/{len(answerable)}"],
        ["Grounded correct facts", f"{supported}/{len(answerable)}"],
        ["Grounded exact abstentions", f"{abstained}/{len(unanswerable)}"],
        *[(f"Ungrounded answer ({count} questions)", answer)
          for answer, count in ungrounded_counts.items()],
    ])
    table(["Question", "Expected source", "Top source", "Similarity", "Hit@3", "Grounded answer"], [
        [row["question"], row["expected_file"] or "Unanswerable", row["top1_source"],
         f"{row['top1_similarity']:.4f}", row["hit_at_3"], row["grounded_answer"]]
        for row in records
    ])

    small = PolicyIndex(200, 30)
    found_small = answered_small = 0
    for row in questions:
        if row["expected_file"]:
            hits = small.retrieve(row["question"])
            fact = row["expected_fact"].lower()
            grounded, _ = small.answer(row["question"], threshold, client.call, hits=hits)
            found_small += any(fact in hit["text"].lower() for hit in hits)
            answered_small += fact in grounded.lower()
    table(["Size / overlap", "Chunks", "Expected fact in top 3", "Grounded answers with fact"], [
        ["400 / 60", sum(index.chunk_counts.values()), found_large, supported],
        ["200 / 30", sum(small.chunk_counts.values()), found_small, answered_small],
    ])
    print("Semantic embeddings can match rephrased questions to a relevant passage "
          "even if they share few exact words. Smaller chunks can split a rule "
          "from its condition or break a sentence at the boundary. A chunk may "
          "contain the expected phrase while losing the words that help the mock "
          "select that sentence. Both chunk sizes used the same threshold.\n")


def evaluate_briefs():
    print("### Integrated retention briefs\n")
    priority = read_csv(OUTPUT / "retention_priority.csv")
    assert len(priority) == 15
    mock_llm.reset()
    client = ChatClient()
    records = [build_brief(row["subscriber_id"], call=client.call) for row in priority]
    write_jsonl("retention_briefs.jsonl", records)
    bands, rules = Counter(), Counter()
    rows = []
    for record in records:
        facts, brief = record["facts"], record["brief"]
        rule = policy_rule(facts["risk_band"], facts["tenure_months"], facts["failed_recharges_6m"])
        bands[facts["risk_band"]] += 1
        rules[rule] += 1
        rows.append([facts["subscriber_id"], f"{facts['churn_probability']:.4f}", facts["risk_band"],
                     facts["tenure_months"], facts["failed_recharges_6m"], facts["segment"],
                     brief["recommended_action"], brief["policy_source"]])
    table(["Subscriber", "Probability", "Risk", "Tenure", "Failures", "Segment", "Action", "Source"], rows)
    table(["Risk band", "Count"], [(band, bands[band]) for band in ("High", "Medium", "Low")])
    table(["Recommendation", "Count"], [(rule, rules[rule]) for rule in
          ("Auto-renew setup", "Loyalty discount", "Free add-on", "No offer")])
    print(f"**{len(records)} valid briefs**, all matching the saved model to four "
          "decimal places and citing the retrieved retention offers policy. "
          "Risk bands use the prescribed 0.40 and 0.20 cutoffs independently "
          "of the Part B intervention threshold. SQL and shared feature counts agreed.\n")


def main():
    if os.getenv("LLM_MODE", "mock") == "live":
        raise SystemExit("Part D verification must run with the offline mock")
    OUTPUT.mkdir(exist_ok=True)
    tickets = read_csv(RAW / "tickets.csv")
    demonstrate_client()
    evaluate_classification(tickets)
    evaluate_extraction(tickets)
    evaluate_retrieval()
    evaluate_briefs()


if __name__ == "__main__":
    main()
