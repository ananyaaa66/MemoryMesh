"""Deterministic generator for the 60-case MemoryMesh conflict benchmark dataset."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def build_benchmark_cases() -> list[dict[str, Any]]:
    """Generate 60 evaluation cases matching Section 9 category distribution."""
    t0 = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    cases: list[dict[str, Any]] = []

    def iso(days: int = 0, seconds: int = 0) -> str:
        return (t0 + timedelta(days=days, seconds=seconds)).isoformat()

    # 1. Simple replacement (10 cases)
    repl_pairs = [
        ("Server Alpha", "3.10", "3.12"),
        ("Worker Node", "3.9", "3.11"),
        ("Auth Service", "TLS 1.2", "TLS 1.3"),
        ("Billing API", "v1.4", "v2.0"),
        ("Search Node", "v2.1", "v2.4"),
        ("Cache Proxy", "Redis 6.2", "Redis 7.2"),
        ("Primary DB", "PostgreSQL 14", "PostgreSQL 16"),
        ("Metrics Collector", "v0.9", "v1.2"),
        ("Ingress Router", "v1.8", "v2.2"),
        ("Batch Runner", "3.11", "3.12"),
    ]
    for i, (subj, old_v, new_v) in enumerate(repl_pairs, 1):
        ask_past = i > 7
        cases.append(
            {
                "id": f"repl_{i:02d}",
                "category": "simple_replacement",
                "facts_sequence": [
                    {
                        "text": f"{subj} uses {old_v}",
                        "source": "Terraform Config",
                        "source_kind": "config",
                        "valid_from": iso(0),
                        "observed_at": iso(0),
                    },
                    {
                        "text": f"{subj} migrated to {new_v}",
                        "source": "Fleet Monitor",
                        "source_kind": "monitoring",
                        "valid_from": iso(10),
                        "observed_at": iso(10),
                    },
                ],
                "expected_decisions": ["CREATE", "REPLACE"],
                "query": f"What was {subj} running as of {iso(5)[:10]}?" if ask_past else f"What is {subj} running?",
                "as_of": iso(5) if ask_past else None,
                "expected_answer": old_v if ask_past else new_v,
                "expected_stale_count": 0,
                "expected_contradiction": False,
                "is_time_travel": ask_past,
            }
        )

    # 2. Refinement / modify (8 cases)
    ref_pairs = [
        ("App Server 1", "Python 3.12", "Python 3.12.4", "3.12.4"),
        ("App Server 2", "Python 3.11", "Python 3.11.9", "3.11.9"),
        ("Ledger DB", "PostgreSQL 16", "PostgreSQL 16.3", "PostgreSQL 16.3"),
        ("Cache Store", "Redis 7", "Redis 7.2", "Redis 7.2"),
        ("Edge Gateway", "v2.1", "v2.1.5", "v2.1.5"),
        ("Scheduler", "v3.0", "v3.0.2", "v3.0.2"),
        ("Queue Broker", "v1.4", "v1.4.8", "v1.4.8"),
        ("Analytics DB", "MySQL 8.0", "MySQL 8.0.36", "MySQL 8.0.36"),
    ]
    for i, (subj, v1, v2, ans) in enumerate(ref_pairs, 1):
        cases.append(
            {
                "id": f"ref_{i:02d}",
                "category": "refinement_modify",
                "facts_sequence": [
                    {
                        "text": f"{subj} uses {v1}",
                        "source": "Alice",
                        "source_kind": "human",
                        "observed_at": iso(0),
                    },
                    {
                        "text": f"{subj} uses {v2}",
                        "source": "Fleet Monitor",
                        "source_kind": "monitoring",
                        "observed_at": iso(0, seconds=30),
                    },
                ],
                "expected_decisions": ["CREATE", "MODIFY"],
                "query": f"What is {subj} running?",
                "expected_answer": ans,
                "expected_stale_count": 0,
                "expected_contradiction": False,
            }
        )

    # 3. Context coexistence (8 cases)
    ctx_pairs = [
        ("Web Service", "3.12", "3.11", {"env": "prod"}, {"env": "staging"}),
        ("Orders API", "v2.4", "v2.5", {"env": "prod"}, {"env": "qa"}),
        ("Auth Node", "TLS 1.3", "TLS 1.2", {"region": "EU"}, {"region": "US"}),
        ("Core DB", "PostgreSQL 16", "PostgreSQL 15", {"tenant": "acme"}, {"tenant": "globex"}),
        ("Worker Pool", "3.12", "3.10", {"env": "prod"}, {"env": "dev"}),
        ("Stream Processor", "v1.9", "v2.0", {"region": "us-east"}, {"region": "eu"}),
        ("Session Cache", "Redis 7.2", "Redis 7.0", {"env": "prod"}, {"env": "staging"}),
        ("Billing Worker", "v3.1", "v3.2", {"tenant": "enterprise"}, {"tenant": "sandbox"}),
    ]
    for i, (subj, v1, v2, c1, c2) in enumerate(ctx_pairs, 1):
        ctx_key = next(iter(c2.keys()))
        ctx_val = c2[ctx_key]
        cases.append(
            {
                "id": f"ctx_{i:02d}",
                "category": "context_coexistence",
                "facts_sequence": [
                    {
                        "text": f"{subj} uses {v1}",
                        "source": "Terraform Config",
                        "source_kind": "config",
                        "context": c1,
                        "observed_at": iso(0),
                    },
                    {
                        "text": f"{subj} uses {v2}",
                        "source": "Terraform Config",
                        "source_kind": "config",
                        "context": c2,
                        "observed_at": iso(1),
                    },
                ],
                "expected_decisions": ["CREATE", "COEXIST"],
                "query": f"What is {subj} running?",
                "query_context": c2,
                "expected_answer": v2,
                "expected_stale_count": 0,
                "expected_contradiction": False,
                "note": f"Context split on {ctx_key}={ctx_val}",
            }
        )

    # 4. Source-trust conflicts / reject (8 cases)
    rej_pairs = [
        ("Prod Server", "3.12", "3.9"),
        ("Payments DB", "PostgreSQL 16", "PostgreSQL 12"),
        ("Edge Proxy", "TLS 1.3", "TLS 1.0"),
        ("Search Index", "v3.4", "v1.0"),
        ("API Gateway", "v2.8", "v1.9"),
        ("Worker Host", "3.11", "3.7"),
        ("Auth Core", "v4.1", "v2.0"),
        ("Queue Node", "Redis 7.2", "Redis 5.0"),
    ]
    for i, (subj, strong_v, weak_v) in enumerate(rej_pairs, 1):
        cases.append(
            {
                "id": f"rej_{i:02d}",
                "category": "trust_reject",
                "facts_sequence": [
                    {
                        "text": f"{subj} uses {strong_v}",
                        "source": "Terraform Config",
                        "source_kind": "config",
                        "observed_at": iso(0),
                    },
                    {
                        "text": f"{subj} is on {weak_v}",
                        "source": "Slack #ops-random",
                        "source_kind": "chat",
                        "observed_at": iso(0, seconds=15),
                    },
                ],
                "expected_decisions": ["CREATE", "REJECT"],
                "query": f"What is {subj} running?",
                "expected_answer": strong_v,
                "expected_stale_count": 0,
                "expected_contradiction": False,
            }
        )

    # 5. Out-of-order timestamps (6 cases)
    ooo_pairs = [
        ("Legacy Host", "3.12", "3.8"),
        ("Archive DB", "PostgreSQL 16", "PostgreSQL 13"),
        ("Mail Relay", "TLS 1.3", "TLS 1.1"),
        ("ETL Runner", "v2.5", "v1.2"),
        ("Vault Node", "v1.15", "v1.8"),
        ("Sync Agent", "v3.2", "v2.0"),
    ]
    for i, (subj, current_v, past_v) in enumerate(ooo_pairs, 1):
        ask_now = i % 2 == 0
        cases.append(
            {
                "id": f"ooo_{i:02d}",
                "category": "out_of_order_timestamps",
                "facts_sequence": [
                    {
                        "text": f"{subj} uses {current_v}",
                        "source": "Fleet Monitor",
                        "source_kind": "monitoring",
                        "valid_from": iso(20),
                        "observed_at": iso(20),
                    },
                    {
                        "text": f"{subj} uses {past_v}",
                        "source": "Architecture Runbook",
                        "source_kind": "document",
                        "valid_from": iso(5),
                        "observed_at": iso(25),
                    },
                ],
                "expected_decisions": ["CREATE", "COEXIST"],
                "query": f"What is {subj} running now?" if ask_now else f"What was {subj} running as of {iso(10)[:10]}?",
                "as_of": None if ask_now else iso(10),
                "expected_answer": current_v if ask_now else past_v,
                "expected_stale_count": 0,
                "expected_contradiction": False,
                "is_time_travel": not ask_now,
            }
        )

    # 6. Ties / disputed (6 cases)
    tie_pairs = [
        ("Main DB", "PostgreSQL 15", "PostgreSQL 16"),
        ("Redis Cluster", "Redis 7.0", "Redis 7.2"),
        ("Token Service", "v2.1", "v2.2"),
        ("ML Worker", "3.10", "3.11"),
        ("Edge Ingress", "TLS 1.2", "TLS 1.3"),
        ("Billing DB", "MySQL 8.0", "MySQL 8.4"),
    ]
    for i, (subj, val_a, val_b) in enumerate(tie_pairs, 1):
        cases.append(
            {
                "id": f"tie_{i:02d}",
                "category": "ties_disputed",
                "facts_sequence": [
                    {
                        "text": f"{subj} uses {val_a}",
                        "source": "Alice",
                        "source_kind": "human",
                        "observed_at": iso(0),
                    },
                    {
                        "text": f"{subj} uses {val_b}",
                        "source": "Bob",
                        "source_kind": "human",
                        "observed_at": iso(0, seconds=20),
                    },
                ],
                "expected_decisions": ["CREATE", "DISPUTED"],
                "query": "What is disputed?",
                "expected_answer": subj,
                "expected_stale_count": 0,
                "expected_contradiction": True,
            }
        )

    # 7. Duplicates / corroboration (5 cases)
    dup_vals = [
        ("Node One", "3.12"),
        ("Node Two", "PostgreSQL 16"),
        ("Node Three", "TLS 1.3"),
        ("Node Four", "Redis 7.2"),
        ("Node Five", "v2.4"),
    ]
    for i, (subj, val) in enumerate(dup_vals, 1):
        cases.append(
            {
                "id": f"dup_{i:02d}",
                "category": "duplicates_corroboration",
                "facts_sequence": [
                    {
                        "text": f"{subj} uses {val}",
                        "source": "Alice",
                        "source_kind": "human",
                        "observed_at": iso(0),
                    },
                    {
                        "text": f"{subj} runs {val}",
                        "source": "Fleet Monitor",
                        "source_kind": "monitoring",
                        "observed_at": iso(1),
                    },
                ],
                "expected_decisions": ["CREATE", "MODIFY"],
                "query": f"What is {subj} running?",
                "expected_answer": val,
                "expected_stale_count": 0,
                "expected_contradiction": False,
            }
        )

    # 8. Dependency propagation chains, depth 1-3 (9 cases: 3 depth-1, 3 depth-2, 3 depth-3)
    for idx in range(1, 10):
        depth = ((idx - 1) % 3) + 1
        root = f"Core Runtime {idx}"
        facts: list[dict[str, Any]] = [
            {
                "text": f"{root} uses Python 3.10",
                "source": "Terraform Config",
                "source_kind": "config",
                "valid_from": iso(0),
                "observed_at": iso(0),
            }
        ]
        for hop in range(1, depth + 1):
            facts.append(
                {
                    "claim": {
                        "subject": f"Dependent Job {idx}_{hop}",
                        "attribute": "runtime_check",
                        "value": f"hop-{hop}-ok",
                    },
                    "source": "Architecture Runbook",
                    "source_kind": "document",
                    "valid_from": iso(0, seconds=hop * 10),
                    "observed_at": iso(0, seconds=hop * 10),
                    "depends_on_prev": True,
                }
            )
        facts.append(
            {
                "text": f"{root} migrated to Python 3.12",
                "source": "Fleet Monitor",
                "source_kind": "monitoring",
                "valid_from": iso(5),
                "observed_at": iso(5),
            }
        )
        expected_decs = ["CREATE"] * (depth + 1) + ["REPLACE"]
        cases.append(
            {
                "id": f"dep_{idx:02d}",
                "category": f"dependency_depth_{depth}",
                "facts_sequence": facts,
                "expected_decisions": expected_decs,
                "query": "What is stale?",
                "expected_answer": f"Dependent Job {idx}_1",
                "expected_stale_count": depth,
                "expected_contradiction": False,
            }
        )

    return cases


def write_cases_json(path: Path | None = None) -> Path:
    """Write the 60 benchmark cases to disk."""
    target = path or (Path(__file__).resolve().parent / "cases.json")
    cases = build_benchmark_cases()
    target.write_text(json.dumps(cases, indent=2), encoding="utf-8")
    return target


if __name__ == "__main__":
    out = write_cases_json()
    print(f"Wrote {len(build_benchmark_cases())} cases to {out}")
