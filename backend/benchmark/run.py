"""Benchmark runner comparing MemoryMesh against B1 (Naive Append) and B2 (Latest-Write-Wins)."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.db.migrations import init_db
from app.db.models import Contradiction, Memory, MemoryStatus
from app.db.session import create_db_engine, get_session_factory
from app.engine.ingest import ingest_fact
from app.engine.propagator import add_dependency
from app.engine.retriever import answer_query
from app.llm import get_llm_provider
from app.llm.mock import MockProvider
from app.schemas import IngestRequest, QueryRequest
from benchmark.baselines import LatestWriteWinsBaseline, NaiveAppendBaseline
from benchmark.cases_builder import build_benchmark_cases, write_cases_json

BENCHMARK_DIR = Path(__file__).resolve().parent
CASES_PATH = BENCHMARK_DIR / "cases.json"
RESULTS_PATH = BENCHMARK_DIR / "results.json"


def load_cases() -> list[dict[str, Any]]:
    """Load 60 benchmark cases from cases.json, generating it if missing."""
    if not CASES_PATH.exists():
        write_cases_json(CASES_PATH)
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def _parse_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    dt = datetime.fromisoformat(val)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _eval_case_memorymesh(case: dict[str, Any], llm: MockProvider | Any) -> dict[str, Any]:
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    factory = get_session_factory(engine)
    start_calls = getattr(llm, "call_count", 0)
    t_start = time.perf_counter()

    with factory() as session:
        prev_mem_id: str | None = None
        actual_decisions: list[str] = []

        for step in case["facts_sequence"]:
            req = IngestRequest(
                text=step.get("text"),
                claim=step.get("claim"),
                source=step.get("source", "unknown"),
                source_kind=step.get("source_kind", "unknown"),
                context=step.get("context") or {},
                valid_from=_parse_dt(step.get("valid_from")),
                observed_at=_parse_dt(step.get("observed_at")),
            )
            res = ingest_fact(session, req, llm=llm, publish_events=False)
            actual_decisions.append(res.decision.action)

            if step.get("depends_on_prev") and prev_mem_id and res.primary_memory:
                add_dependency(session, prev_mem_id, res.primary_memory.id)
                session.commit()

            if res.primary_memory:
                prev_mem_id = res.primary_memory.id

        q_res = answer_query(
            session,
            QueryRequest(
                question=case["query"],
                as_of=_parse_dt(case.get("as_of")),
                known_at=_parse_dt(case.get("known_at")),
                context=case.get("query_context") or {},
            ),
            llm=llm,
        )

        stale_count = session.query(Memory).filter(Memory.status == MemoryStatus.STALE).count()
        contradiction_count = session.query(Contradiction).count()

    elapsed_ms = (time.perf_counter() - t_start) * 1000.0
    end_calls = getattr(llm, "call_count", 0)
    engine.dispose()

    expected_decisions = case["expected_decisions"]
    expected_answer = case["expected_answer"].lower()
    expected_stale = int(case.get("expected_stale_count", 0))
    expected_ctr = bool(case.get("expected_contradiction", False))

    decisions_ok = actual_decisions == expected_decisions
    answer_ok = expected_answer in q_res.answer.lower()
    stale_ok = stale_count == expected_stale
    ctr_detected = contradiction_count > 0

    return {
        "id": case["id"],
        "category": case["category"],
        "passed": decisions_ok and answer_ok and stale_ok and (ctr_detected == expected_ctr),
        "decisions_ok": decisions_ok,
        "answer_ok": answer_ok,
        "stale_ok": stale_ok,
        "expected_decisions": expected_decisions,
        "actual_decisions": actual_decisions,
        "expected_answer": case["expected_answer"],
        "actual_answer": q_res.answer,
        "expected_stale_count": expected_stale,
        "actual_stale_count": stale_count,
        "expected_contradiction": expected_ctr,
        "detected_contradiction": ctr_detected,
        "is_time_travel": bool(case.get("is_time_travel", False)),
        "latency_ms": elapsed_ms,
        "facts_count": len(case["facts_sequence"]),
        "llm_calls": max(0, end_calls - start_calls),
    }


def _aggregate_metrics(name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows) or 1
    decision_acc = sum(1 for r in rows if r["decisions_ok"]) / total
    stale_answer_rate = sum(1 for r in rows if not r["answer_ok"]) / total

    tp = sum(1 for r in rows if r["expected_contradiction"] and r["detected_contradiction"])
    fp = sum(1 for r in rows if (not r["expected_contradiction"]) and r["detected_contradiction"])
    fn = sum(1 for r in rows if r["expected_contradiction"] and (not r["detected_contradiction"]))
    ctr_prec = tp / (tp + fp) if (tp + fp) > 0 else (1.0 if fn == 0 else 0.0)
    ctr_rec = tp / (tp + fn) if (tp + fn) > 0 else 1.0

    dep_rows = [r for r in rows if r["expected_stale_count"] > 0]
    if dep_rows:
        exp_sum = sum(r["expected_stale_count"] for r in dep_rows)
        act_sum = sum(min(r["actual_stale_count"], r["expected_stale_count"]) for r in dep_rows)
        dep_recall = act_sum / exp_sum
    else:
        dep_recall = 1.0

    tt_rows = [r for r in rows if r["is_time_travel"]]
    tt_acc = sum(1 for r in tt_rows if r["answer_ok"]) / len(tt_rows) if tt_rows else 1.0

    avg_lat = sum(r["latency_ms"] for r in rows) / total
    total_facts = sum(r["facts_count"] for r in rows) or 1
    total_llm = sum(r["llm_calls"] for r in rows)
    llm_per_100 = (total_llm / total_facts) * 100.0

    return {
        "system": name,
        "total_cases": len(rows),
        "decision_accuracy": round(decision_acc * 100, 1),
        "stale_answer_rate": round(stale_answer_rate * 100, 1),
        "contradiction_precision": round(ctr_prec * 100, 1),
        "contradiction_recall": round(ctr_rec * 100, 1),
        "dependency_staleness_recall": round(dep_recall * 100, 1),
        "time_travel_accuracy": round(tt_acc * 100, 1),
        "avg_latency_ms": round(avg_lat, 2),
        "llm_calls_per_100_facts": round(llm_per_100, 2),
    }


def _eval_baseline(baseline: NaiveAppendBaseline | LatestWriteWinsBaseline, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for case in cases:
        t_start = time.perf_counter()
        out = baseline.run_case(case)
        elapsed_ms = (time.perf_counter() - t_start) * 1000.0

        exp_decs = case["expected_decisions"]
        exp_ans = case["expected_answer"].lower()
        exp_stale = int(case.get("expected_stale_count", 0))
        exp_ctr = bool(case.get("expected_contradiction", False))

        rows.append(
            {
                "id": case["id"],
                "category": case["category"],
                "decisions_ok": out.decisions == exp_decs,
                "answer_ok": exp_ans in out.answer.lower(),
                "stale_ok": out.stale_count == exp_stale,
                "expected_stale_count": exp_stale,
                "actual_stale_count": out.stale_count,
                "expected_contradiction": exp_ctr,
                "detected_contradiction": out.detected_contradiction,
                "is_time_travel": bool(case.get("is_time_travel", False)),
                "latency_ms": elapsed_ms,
                "facts_count": len(case["facts_sequence"]),
                "llm_calls": out.llm_calls,
            }
        )
    return rows


def run_benchmark(use_mock: bool = True, save: bool = True) -> dict[str, Any]:
    """Execute the full 60-case benchmark across MemoryMesh, B1, and B2."""
    cases = load_cases()
    llm = MockProvider() if use_mock else get_llm_provider(get_settings())

    mm_rows = [_eval_case_memorymesh(c, llm=llm) for c in cases]
    b1_rows = _eval_baseline(NaiveAppendBaseline(), cases)
    b2_rows = _eval_baseline(LatestWriteWinsBaseline(), cases)

    # Group by category
    categories: dict[str, dict[str, Any]] = {}
    for mm, b1, b2 in zip(mm_rows, b1_rows, b2_rows):
        cat = mm["category"]
        if cat not in categories:
            categories[cat] = {"category": cat, "count": 0, "mm_ok": 0, "b1_ok": 0, "b2_ok": 0}
        categories[cat]["count"] += 1
        if mm["passed"]:
            categories[cat]["mm_ok"] += 1
        if b1["decisions_ok"] and b1["answer_ok"]:
            categories[cat]["b1_ok"] += 1
        if b2["decisions_ok"] and b2["answer_ok"]:
            categories[cat]["b2_ok"] += 1

    by_category = [
        {
            "category": c["category"],
            "count": c["count"],
            "memorymesh_accuracy": round((c["mm_ok"] / c["count"]) * 100, 1),
            "b1_naive_accuracy": round((c["b1_ok"] / c["count"]) * 100, 1),
            "b2_lww_accuracy": round((c["b2_ok"] / c["count"]) * 100, 1),
        }
        for c in categories.values()
    ]

    case_results = [
        {
            "id": r["id"],
            "category": r["category"],
            "passed": r["passed"],
            "expected_decisions": r["expected_decisions"],
            "actual_decisions": r["actual_decisions"],
            "expected_answer": r["expected_answer"],
            "actual_answer": r["actual_answer"],
            "expected_stale_count": r["expected_stale_count"],
            "actual_stale_count": r["actual_stale_count"],
            "diff_note": (
                None
                if r["passed"]
                else f"decisions_ok={r['decisions_ok']}, answer_ok={r['answer_ok']}, stale_ok={r['stale_ok']}"
            ),
        }
        for r in mm_rows
    ]

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider": llm.name,
        "total_cases": len(cases),
        "systems": [
            _aggregate_metrics("MemoryMesh", mm_rows),
            _aggregate_metrics(NaiveAppendBaseline.name, b1_rows),
            _aggregate_metrics(LatestWriteWinsBaseline.name, b2_rows),
        ],
        "by_category": by_category,
        "case_results": case_results,
    }

    if save:
        RESULTS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return payload


if __name__ == "__main__":
    summary = run_benchmark(use_mock=True, save=True)
    print(json.dumps(summary["systems"], indent=2))
