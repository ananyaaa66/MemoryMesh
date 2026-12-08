"""Tests for Milestone 7: Full FastAPI API surface and SSE event streaming."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app.core.sse import sse_broadcaster


def test_full_api_lifecycle_graph_inspector_dependencies_and_demo(client: TestClient) -> None:
    # 1. Load demo data
    load_resp = client.post("/demo/load")
    assert load_resp.status_code == 200
    assert load_resp.json()["status"] == "loaded"

    # 2. Fetch graph
    graph_resp = client.get("/graph")
    assert graph_resp.status_code == 200
    graph = graph_resp.json()
    assert len(graph["nodes"]) >= 10
    assert len(graph["edges"]) >= 8
    assert graph["timeline_bounds"]["min_at"] is not None

    # 3. Filter graph by status=stale
    stale_graph = client.get("/graph", params={"status": "stale"}).json()
    stale_mem_nodes = [n for n in stale_graph["nodes"] if n["node_type"] == "memory"]
    assert len(stale_mem_nodes) == 1
    assert stale_mem_nodes[0]["status"] == "stale"

    # 4. Inspector detail & decision trace
    mem_id = stale_mem_nodes[0]["id"]
    detail_resp = client.get(f"/memories/{mem_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["memory"]["id"] == mem_id
    assert detail["decision"] is not None

    dec_id = detail["decision"]["id"]
    trace_resp = client.get(f"/decisions/{dec_id}/trace")
    assert trace_resp.status_code == 200
    assert trace_resp.json()["id"] == dec_id

    # 5. Reverify stale memory
    rev_resp = client.post(f"/memories/{mem_id}/reverify")
    assert rev_resp.status_code == 200
    assert rev_resp.json()["status"] == "current"

    # 6. POST /query
    q_resp = client.post("/query", json={"question": "What is Server A running in prod?"})
    assert q_resp.status_code == 200
    assert "3.12" in q_resp.json()["answer"]

    # 7. Explicit dependency creation + confirm/dismiss
    m1 = client.post(
        "/ingest",
        json={"text": "Cache Node uses Redis 7.0", "source": "Terraform Config", "source_kind": "config"},
    ).json()["primary_memory"]["id"]
    m2 = client.post(
        "/ingest",
        json={"text": "Session Worker uses Redis 7.0", "source": "Runbook", "source_kind": "document"},
    ).json()["primary_memory"]["id"]

    dep_resp = client.post(
        "/dependencies",
        json={"from_memory_id": m1, "to_memory_id": m2, "kind": "requires", "strength": 0.9},
    )
    assert dep_resp.status_code == 200
    dep_id = dep_resp.json()["id"]

    conf_resp = client.post(f"/dependencies/{dep_id}/confirm")
    assert conf_resp.status_code == 200
    assert conf_resp.json()["status"] == "confirmed"

    dis_resp = client.post(f"/dependencies/{dep_id}/dismiss")
    assert dis_resp.status_code == 200
    assert dis_resp.json()["status"] == "dismissed"

    # 8. Decisions list & events list
    decs = client.get("/decisions").json()
    assert len(decs) >= 2
    evts = client.get("/events").json()
    assert len(evts) >= 5

    # 9. Demo reset
    reset_resp = client.post("/demo/reset")
    assert reset_resp.status_code == 200
    health_after = client.get("/health").json()
    assert health_after["counts"]["memories"] == 0


def test_sse_broadcaster_formats_and_streams_events() -> None:
    async def _run() -> list[str]:
        stream = sse_broadcaster.stream(
            initial_events=[{"id": "evt_1", "seq": 1, "type": "MEMORY_CREATED", "payload": {"x": 1}}]
        )
        frame1 = await anext(stream)
        sse_broadcaster._on_event({"id": "evt_2", "seq": 2, "type": "DECISION_MADE", "payload": {"y": 2}})
        frame2 = await anext(stream)
        await stream.aclose()
        return [frame1, frame2]

    frames = asyncio.run(_run())
    assert "event: MEMORY_CREATED" in frames[0]
    assert "id: 1" in frames[0]
    assert "event: DECISION_MADE" in frames[1]
    assert "id: 2" in frames[1]
