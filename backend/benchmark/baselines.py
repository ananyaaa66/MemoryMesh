"""Baseline memory systems (B1 Naive Append, B2 Latest-Write-Wins) for quantitative benchmarking."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.engine.embeddings import cosine_similarity, embed_text
from app.engine.extractor import extract_claim


@dataclass
class BaselineRunOutput:
    """Output produced by running a single benchmark case on a baseline."""

    decisions: list[str]
    answer: str
    stale_count: int = 0
    detected_contradiction: bool = False
    llm_calls: int = 0


class NaiveAppendBaseline:
    """B1: Conventional vector-store memory (append every fact, retrieve by embedding similarity)."""

    name = "B1: Naive Append + Embedding"

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def run_case(self, case: dict[str, Any]) -> BaselineRunOutput:
        self.records.clear()
        decisions: list[str] = []

        for step in case["facts_sequence"]:
            claim = extract_claim(
                text=step.get("text"),
                claim_data=step.get("claim"),
                source=step.get("source", "unknown"),
                source_kind=step.get("source_kind", "unknown"),
                context=step.get("context") or {},
            )
            text_repr = f"{claim.subject} {claim.attribute} {claim.value_text} {claim.context}"
            self.records.append(
                {
                    "subject": claim.subject,
                    "attribute": claim.attribute,
                    "value": str(claim.value_text or claim.value),
                    "vec": embed_text(text_repr),
                }
            )
            decisions.append("CREATE")

        # Naive embedding retrieval: picks highest cosine similarity regardless of recency, trust, or time
        q_vec = embed_text(case["query"])
        best_val = ""
        best_sim = -1.0
        for rec in self.records:
            sim = cosine_similarity(q_vec, rec["vec"])
            if sim > best_sim:
                best_sim = sim
                best_val = rec["value"]

        return BaselineRunOutput(
            decisions=decisions,
            answer=best_val,
            stale_count=0,
            detected_contradiction=False,
            llm_calls=0,
        )


class LatestWriteWinsBaseline:
    """B2: Overwrite (entity, attribute) blindly with the newest incoming fact."""

    name = "B2: Latest-Write-Wins"

    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def run_case(self, case: dict[str, Any]) -> BaselineRunOutput:
        self.store.clear()
        decisions: list[str] = []

        for step in case["facts_sequence"]:
            claim = extract_claim(
                text=step.get("text"),
                claim_data=step.get("claim"),
                source=step.get("source", "unknown"),
                source_kind=step.get("source_kind", "unknown"),
                context=step.get("context") or {},
            )
            key = (claim.subject.lower(), claim.attribute.lower())
            action = "REPLACE" if key in self.store else "CREATE"
            self.store[key] = str(claim.value_text or claim.value)
            decisions.append(action)

        q_lower = case["query"].lower()
        answer = ""
        for (subj, _attr), val in self.store.items():
            if subj in q_lower:
                answer = val
                break

        return BaselineRunOutput(
            decisions=decisions,
            answer=answer,
            stale_count=0,
            detected_contradiction=False,
            llm_calls=0,
        )
