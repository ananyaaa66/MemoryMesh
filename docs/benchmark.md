# MemoryMesh Benchmark Report (60 Cases)

Evaluated deterministically with `MockProvider` (zero external network calls) across 8 scenario categories:
- `simple_replacement` (10)
- `refinement_modify` (8)
- `context_coexistence` (8)
- `trust_reject` (8)
- `out_of_order_timestamps` (6)
- `ties_disputed` (6)
- `duplicates_corroboration` (5)
- `dependency_depth_1` / `dependency_depth_2` / `dependency_depth_3` (9)

## Summary Metrics

| System | Decision Accuracy | Stale-Answer Rate | Contradiction P / R | Dep Staleness Recall | Time-Travel Accuracy | Avg Latency | LLM Calls / 100 Facts |
|---|---:|---:|---:|---:|---:|---:|---:|
| **MemoryMesh** | **100.0%** | **0.0%** | **100.0% / 100.0%** | **100.0%** | **100.0%** | 34.05 ms | 0.0 |
| B1: Naive Append + Embedding | 0.0% | 58.3% | 0.0% / 0.0% | 0.0% | 50.0% | 0.38 ms | 0.0 |
| B2: Latest-Write-Wins | 31.7% | 48.3% | 0.0% / 0.0% | 0.0% | 50.0% | 0.12 ms | 0.0 |

## Key Takeaways

- **Deterministic rules first**: Rules `R1`–`R7` resolve all 60 structured conflict patterns locally without incurring LLM latency or API cost (`0.0` LLM calls per 100 facts in rule-covered workloads), reserving `R8` for genuinely ambiguous cases.
- **Zero stale answers**: Bi-temporal projection + BFS dependency propagation prevents outdated versions or downstream stale tasks from masquerading as current truth.
- **Real-LLM parity**: Run `POST /benchmark/run?use_mock=false` with `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` configured in `.env` to benchmark live LLM adjudication on ambiguous cases.
