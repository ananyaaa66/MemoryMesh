"""Tests for Milestone 10: 60-case benchmark suite, baselines, and benchmark API."""

from __future__ import annotations

from fastapi.testclient import TestClient

from benchmark.cases_builder import build_benchmark_cases
from benchmark.run import run_benchmark


def test_benchmark_has_60_cases_and_beats_baselines() -> None:
    cases = build_benchmark_cases()
    assert len(cases) == 60

    results = run_benchmark(use_mock=True, save=True)
    assert results["total_cases"] == 60

    systems = {s["system"]: s for s in results["systems"]}
    mm = systems["MemoryMesh"]
    b1 = systems["B1: Naive Append + Embedding"]
    b2 = systems["B2: Latest-Write-Wins"]

    assert mm["decision_accuracy"] >= 95.0
    assert mm["stale_answer_rate"] <= 5.0
    assert mm["dependency_staleness_recall"] >= 95.0
    assert mm["time_travel_accuracy"] >= 95.0
    assert mm["decision_accuracy"] > b1["decision_accuracy"]
    assert mm["decision_accuracy"] > b2["decision_accuracy"]


def test_benchmark_api_endpoints(client: TestClient) -> None:
    run_resp = client.post("/benchmark/run?use_mock=true")
    assert run_resp.status_code == 200
    assert run_resp.json()["total_cases"] == 60

    get_resp = client.get("/benchmark/results")
    assert get_resp.status_code == 200
    assert len(get_resp.json()["systems"]) == 3
