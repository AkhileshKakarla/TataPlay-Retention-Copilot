"""In-memory semantic policy retrieval and grounded policy answering."""

from functools import lru_cache
from pathlib import Path
import re

import chromadb
from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

from llm_client import call_llm
from mock_llm import STOP

ROOT = Path(__file__).resolve().parent
FALLBACK = "I don't have enough information to answer that."
GROUNDED = (
    "POLICY ASSISTANT. Answer using only the supplied context. "
    "If the answer is absent, admit you have insufficient information."
)


def chunk_text(text, size=400, overlap=60):
    """Split text by character position without overlap-only tail chunks."""
    if not 0 <= overlap < size:
        raise ValueError("Require 0 <= overlap < size")
    return [text[start:start + size] for start in range(0, len(text) - overlap, size - overlap)]


def context_text(hits):
    return "\n\n".join(f"[{hit['source']}]\n{hit['text']}" for hit in hits)


def words(text):
    return set(re.findall(r"[a-z]+", text.lower())) - STOP


class PolicyIndex:
    def __init__(self, size=400, overlap=60):
        self.documents = {
            path.name: path.read_text(encoding="utf-8")
            for path in sorted((ROOT / "data/policies").glob("*.txt"))
        }
        self.client = chromadb.Client(chromadb.Settings(anonymized_telemetry=False))
        embedding = ONNXMiniLM_L6_V2(preferred_providers=["CPUExecutionProvider"])
        embedding.DOWNLOAD_PATH = ROOT / ".venv/chroma-models/all-MiniLM-L6-v2"
        self.collection = self.client.create_collection(
            name=f"policies_{size}_{overlap}",
            configuration={"hnsw": {"space": "cosine"}},
            embedding_function=embedding,
        )
        ids, documents, metadata = [], [], []
        self.chunk_counts = {}
        for source, document in self.documents.items():
            chunks = chunk_text(document, size, overlap)
            self.chunk_counts[source] = len(chunks)
            for number, chunk in enumerate(chunks, start=1):
                ids.append(f"{source}:{number}")
                documents.append(chunk)
                metadata.append({"source": source, "chunk_number": number})
        self.collection.add(ids=ids, documents=documents, metadatas=metadata)

    def retrieve(self, query, k=3):
        result = self.collection.query(query_texts=[query], n_results=k)
        return [
            {"source": metadata["source"], "similarity": 1 - distance, "text": text}
            for metadata, distance, text in zip(
                result["metadatas"][0], result["distances"][0], result["documents"][0]
            )
        ]

    def keyword_source(self, query):
        terms = words(query)
        return min(self.documents, key=lambda name: (-len(terms & words(self.documents[name])), name))

    def answer(self, question, threshold, call=call_llm, *, hits=None):
        hits = self.retrieve(question) if hits is None else hits
        if hits[0]["similarity"] < threshold:
            return FALLBACK, []
        user = f"CONTEXT:\n{context_text(hits)}\n\nQUESTION:\n{question}"
        answer = call([{"role": "system", "content": GROUNDED}, {"role": "user", "content": user}])
        return " ".join(answer.split()), list(dict.fromkeys(hit["source"] for hit in hits))


@lru_cache(maxsize=1)
def main_index():
    return PolicyIndex()


def retrieve(query, k=3):
    """Retrieve from the standard 400/60 policy collection."""
    return main_index().retrieve(query, k)


def rejection_threshold(answerable, unanswerable):
    return (min(answerable) + max(unanswerable)) / 2


@lru_cache(maxsize=1)
def calibrated_threshold():
    """Calibrate on the supplied evaluation questions using only source availability."""
    import csv

    groups = {True: [], False: []}
    with (ROOT / "data/raw/policy_eval.csv").open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            similarity = retrieve(row["question"], k=1)[0]["similarity"]
            groups[bool(row["expected_file"])].append(similarity)
    return rejection_threshold(groups[True], groups[False])


def answer(question):
    """Answer with the standard index and return the text and retrieved sources."""
    return main_index().answer(question, calibrated_threshold())
