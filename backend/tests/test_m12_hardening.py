"""Tests for Milestone 12: Offline hardening, full Demo Script E2E flow, and error handling."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient


def test_offline_demo_script_end_to_end_and_error_handling(client: TestClient) -> None:
    # Error handling: invalid /ingest payload -> 422
    bad_ingest = client.post("/ingest", json={"source": "Alice"})
    assert bad_ingest.status_code == 422

    # Error handling: missing memory / decision / dependency -> 404
    assert client.get("/memories/mem_nonexistent").status_code == 404
    assert client.post("/memories/mem_nonexistent/reverify").status_code == 404
    assert client.get("/decisions/dec_nonexistent/trace").status_code == 404
    assert client.post("/dependencies/dep_nonexistent/confirm").status_code == 404
    assert client.post("/dependencies/dep_nonexistent/dismiss").status_code == 404

    # Reset workspace
    assert client.post("/demo/reset").status_code == 200

    t_past = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    t_dep = (datetime.now(timezone.utc) - timedelta(days=25)).isoformat()

    # Step 1 & 5 prep: Base Python 3.10 + Deploy Script dependency
    r1 = client.post(
        "/ingest",
        json={
            "text": "Server A uses Python 3.10",
            "source": "Terraform Config",
            "source_kind": "config",
            "context": {"env": "prod"},
            "valid_from": t_past,
        },
    )
    assert r1.status_code == 200
    assert r1.json()["decision"]["action"] == "CREATE"

    r_dep = client.post(
        "/ingest",
        json={
            "text": "Deploy Script requires Python 3.10",
            "source": "Architecture Runbook",
            "source_kind": "document",
            "context": {"env": "prod"},
            "valid_from": t_dep,
        },
    )
    assert r_dep.status_code == 200
    assert len(r_dep.json()["inferred_dependencies_created"]) == 1

    # Step 2: Replace 3.10 -> 3.12 + Dependency Ripple
    r2 = client.post(
        "/ingest",
        json={
            "text": "Server A migrated to Python 3.12",
            "source": "Fleet Monitor",
            "source_kind": "monitoring",
            "context": {"env": "prod"},
        },
    )
    assert r2.status_code == 200
    assert r2.json()["decision"]["action"] == "REPLACE"
    assert len(r2.json()["stale_memories"]) == 1

    # Step 3: Trust conflict rejected (chat 3.9)
    r3 = client.post(
        "/ingest",
        json={
            "text": "Server A is on Python 3.9",
            "source": "Slack #ops-random",
            "source_kind": "chat",
            "context": {"env": "prod"},
        },
    )
    assert r3.status_code == 200
    assert r3.json()["decision"]["action"] == "REJECT"

    # Step 4: Context coexist (staging 3.11)
    r4 = client.post(
        "/ingest",
        json={
            "text": "Staging runs Python 3.11",
            "source": "Terraform Config",
            "source_kind": "config",
        },
    )
    assert r4.status_code == 200
    assert r4.json()["decision"]["action"] == "COEXIST"

    # Step 6: Concurrent dispute on Primary DB
    client.post(
        "/ingest",
        json={
            "text": "Primary DB uses PostgreSQL 15",
            "source": "Alice",
            "source_kind": "human",
            "context": {"env": "prod"},
        },
    )
    r6 = client.post(
        "/ingest",
        json={
            "text": "Primary DB uses PostgreSQL 16",
            "source": "Bob",
            "source_kind": "human",
            "context": {"env": "prod"},
        },
    )
    assert r6.status_code == 200
    assert r6.json()["decision"]["action"] == "DISPUTED"

    # Step 7: Time travel to 15 days ago
    t_mid = (datetime.now(timezone.utc) - timedelta(days=15)).isoformat()
    g_past = client.get("/graph", params={"as_of": t_mid}).json()
    past_py = [
        n for n in g_past["nodes"] if n.get("attribute") == "python_version" and n.get("status") == "current"
    ]
    assert len(past_py) == 1
    assert past_py[0]["value_text"] == "3.10"

    # Step 8: Ask + warnings
    q_res = client.post("/query", json={"question": "What is Server A running in prod and can I trust it?"}).json()
    assert "3.12" in q_res["answer"]
    assert any("stale" in w.lower() for w in q_res["warnings"])

    # Step 9: Health check reflects offline mock state cleanly
    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["llm_provider"] == "mock"
    assert health["counts"]["stale"] == 1
    assert health["counts"]["disputed"] == 2
