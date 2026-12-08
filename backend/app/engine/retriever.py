"""Time-aware, context-aware hybrid retriever with warnings and provenance explanations."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db.models import Dependency, DependencyStatus, Entity, Memory, MemoryStatus
from app.engine.embeddings import cosine_similarity, embed_text
from app.engine.entities import normalize_token
from app.engine.ingest import serialize_memory
from app.engine.temporal import project_memory_state
from app.llm.base import BaseLLMProvider, LLMStructuredOutputError
from app.schemas import QueryIntent, QueryRequest, QueryResponse, WhyChainItem

_STATUS_RANK = {
    MemoryStatus.CURRENT: 4,
    MemoryStatus.STALE: 3,
    MemoryStatus.DISPUTED: 2,
    MemoryStatus.HISTORICAL: 1,
    MemoryStatus.REJECTED: 0,
}

_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?Z?)\b")
_ENV_HINT_RE = re.compile(r"\b(prod|production|staging|dev|development|qa)\b", re.IGNORECASE)
_REGION_HINT_RE = re.compile(r"\bregion\s*[:=]?\s*(eu|us|us-east|us-west)\b", re.IGNORECASE)


def parse_query_intent(
    session: Session,
    req: QueryRequest,
    llm: BaseLLMProvider | None = None,
) -> QueryIntent:
    """Parse a natural-language question into structured QueryIntent."""
    q = req.question.strip()
    low = q.lower()

    query_kind = "current_value"
    if "stale" in low or "outdated" in low:
        query_kind = "stale"
    elif "disput" in low or "contradict" in low or "conflict" in low:
        query_kind = "disputed"
    elif "history" in low or "timeline" in low or "changed" in low or "previously" in low:
        query_kind = "history"
    elif low.startswith("why") or "why do we believe" in low or "how do we know" in low:
        query_kind = "why"
    elif req.as_of is not None or "as of" in low or "on 20" in low or "was " in low:
        query_kind = "as_of_value"

    # Extract inline date if req.as_of wasn't given
    parsed_as_of = req.as_of
    if parsed_as_of is None:
        d_match = _DATE_RE.search(q)
        if d_match:
            iso = d_match.group(1).replace(" ", "T")
            if iso.endswith("Z"):
                iso = iso[:-1] + "+00:00"
            try:
                dt = datetime.fromisoformat(iso)
                parsed_as_of = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except ValueError:
                pass

    # Extract inline context hints
    ctx = dict(req.context or {})
    if "env" not in ctx:
        env_m = _ENV_HINT_RE.search(q)
        if env_m:
            val = env_m.group(1).lower()
            ctx["env"] = "prod" if val == "production" else ("dev" if val == "development" else val)
    if "region" not in ctx:
        reg_m = _REGION_HINT_RE.search(q)
        if reg_m:
            reg = reg_m.group(1).lower()
            ctx["region"] = reg.upper() if len(reg) == 2 else reg

    # Match entity by canonical name or alias inside question
    matched_entity: str | None = None
    entities = list(session.scalars(select(Entity)).all())
    norm_q = normalize_token(q)
    best_len = 0
    for ent in entities:
        candidates = [ent.name] + list(ent.aliases or [])
        for cand in candidates:
            cn = normalize_token(str(cand))
            if cn and cn in norm_q and len(cn) > best_len:
                matched_entity = ent.name
                best_len = len(cn)

    # Infer attribute keyword
    matched_attr: str | None = None
    if "python" in low:
        matched_attr = "python_requirement" if "require" in low or "deploy" in low else "python_version"
    elif "postgres" in low or "database" in low or "engine" in low or "db" in low:
        matched_attr = "engine_version"
    elif "tls" in low:
        matched_attr = "tls_mode"
    elif "version" in low:
        matched_attr = "version"

    if matched_entity is None and query_kind in ("current_value", "as_of_value", "why") and llm is not None:
        # Optional structured LLM fallback only if entity wasn't matched deterministically
        # and provider is non-mock or explicitly requested; keep deterministic fast path!
        if llm.name != "mock":
            try:
                parsed_llm, _, _ = llm.complete_structured(
                    prompt=f"Parse this query into entity, attribute, context, query_kind: {q}",
                    response_model=QueryIntent,
                    temperature=0.0,
                    max_retries=1,
                )
                matched_entity = parsed_llm.entity
                matched_attr = matched_attr or parsed_llm.attribute
            except LLMStructuredOutputError:
                pass

    return QueryIntent(
        entity=matched_entity,
        attribute=matched_attr,
        as_of=parsed_as_of,
        known_at=req.known_at,
        context=ctx,
        query_kind=query_kind,  # type: ignore[arg-type]
    )


def _score_memory(mem: Memory, projected_status: str, semantic_sim: float = 0.0) -> tuple[int, float, float, float, float]:
    """Ranking tuple: status priority > semantic match > confidence > source trust > recency."""
    rec_ts = mem.valid_from.timestamp() if mem.valid_from else 0.0
    return (
        _STATUS_RANK.get(projected_status, 0),
        round(semantic_sim, 4),
        float(mem.confidence),
        float(mem.source.trust),
        rec_ts,
    )


def answer_query(
    session: Session,
    req: QueryRequest,
    llm: BaseLLMProvider | None = None,
) -> QueryResponse:
    """Answer a question over MemoryMesh with bi-temporal projection, warnings, and why-chain."""
    intent = parse_query_intent(session, req, llm=llm)

    stmt = select(Memory).options(
        joinedload(Memory.entity),
        joinedload(Memory.source),
        joinedload(Memory.decision),
    )
    all_memories = list(session.scalars(stmt).all())

    projected: list[tuple[Memory, str]] = []
    for mem in all_memories:
        if mem.status == MemoryStatus.REJECTED:
            continue
        visible, proj_status = project_memory_state(
            mem,
            as_of=intent.as_of,
            known_at=intent.known_at,
        )
        if visible:
            projected.append((mem, proj_status))

    retrieval_method = "exact"
    filtered: list[tuple[Memory, str, float]] = []

    if intent.query_kind == "stale":
        retrieval_method = "status_filter"
        filtered = [(m, st, 1.0) for m, st in projected if st == MemoryStatus.STALE]
    elif intent.query_kind == "disputed":
        retrieval_method = "status_filter"
        filtered = [(m, st, 1.0) for m, st in projected if st == MemoryStatus.DISPUTED]
    else:
        if intent.entity or intent.attribute:
            for mem, st in projected:
                if intent.entity and mem.entity.name.lower() != intent.entity.lower():
                    continue
                if intent.attribute and mem.attribute != intent.attribute:
                    # Allow partial attribute match if exact entity matched
                    if intent.attribute not in mem.attribute and mem.attribute not in intent.attribute:
                        continue
                if intent.context:
                    m_ctx = mem.context or {}
                    if any(str(m_ctx.get(k, "")).lower() != str(v).lower() for k, v in intent.context.items()):
                        continue
                if intent.query_kind != "history" and st == MemoryStatus.HISTORICAL and intent.as_of is None:
                    # For "what is true now", skip superseded historical memories unless only history exists
                    continue
                filtered.append((mem, st, 1.0))

        # Relax attribute filter if entity matched but attribute didn't
        if not filtered and intent.entity:
            for mem, st in projected:
                if mem.entity.name.lower() != intent.entity.lower():
                    continue
                if intent.context:
                    m_ctx = mem.context or {}
                    if any(str(m_ctx.get(k, "")).lower() != str(v).lower() for k, v in intent.context.items()):
                        continue
                if intent.query_kind != "history" and st == MemoryStatus.HISTORICAL and intent.as_of is None:
                    continue
                filtered.append((mem, st, 0.8))

        # Hybrid semantic fallback if exact match found nothing
        if not filtered and projected:
            retrieval_method = "hybrid_semantic"
            q_vec = embed_text(req.question)
            for mem, st in projected:
                if intent.query_kind != "history" and st == MemoryStatus.HISTORICAL and intent.as_of is None:
                    continue
                raw_hint = (mem.decision.incoming_claim or {}).get("raw_text", "") if mem.decision else ""
                m_vec = embed_text(f"{mem.entity.name} {mem.attribute} {mem.value_text} {raw_hint} {mem.context}")
                sim = cosine_similarity(q_vec, m_vec)
                if sim > 0.05:
                    filtered.append((mem, st, sim))

    if intent.query_kind == "history":
        filtered.sort(key=lambda item: item[0].valid_from)
    else:
        filtered.sort(key=lambda item: _score_memory(item[0], item[1], item[2]), reverse=True)

    top_items = filtered[:8]
    warnings: list[str] = []
    why_chain: list[WhyChainItem] = []
    supporting_summaries = []

    # Check outgoing dependencies for staleness warnings
    active_deps = list(
        session.scalars(
            select(Dependency).where(Dependency.status != DependencyStatus.DISMISSED)
        ).all()
    )
    mem_by_id = {m.id: m for m in all_memories}

    for mem, proj_status, _sim in top_items:
        summary = serialize_memory(mem)
        summary.status = proj_status  # type: ignore[assignment]
        supporting_summaries.append(summary)

        if proj_status == MemoryStatus.STALE:
            warnings.append(
                f"Stale memory ({mem.entity.name} {mem.attribute}={mem.value_text}): "
                f"{mem.stale_reason or 'Upstream dependency changed.'}"
            )
        elif proj_status == MemoryStatus.DISPUTED:
            warnings.append(
                f"Disputed fact ({mem.entity.name} {mem.attribute}={mem.value_text}) "
                f"from {mem.source.name} has an unresolved contradiction."
            )
        elif mem.confidence < 0.65:
            warnings.append(
                f"Low confidence ({mem.confidence:.2f}) on {mem.entity.name} {mem.attribute}={mem.value_text}."
            )

        # Surface downstream stale dependents when asking about an upstream fact
        for dep in active_deps:
            if dep.from_memory_id == mem.id:
                downstream = mem_by_id.get(dep.to_memory_id)
                if downstream and downstream.status == MemoryStatus.STALE:
                    warnings.append(
                        f"Downstream dependency '{downstream.entity.name}' ({downstream.value_text}) is STALE "
                        f"because {mem.entity.name} changed."
                    )

        why_chain.append(
            WhyChainItem(
                memory_id=mem.id,
                entity_name=mem.entity.name,
                attribute=mem.attribute,
                value_text=mem.value_text,
                source_name=mem.source.name,
                source_trust=round(float(mem.source.trust), 4),
                decision_id=mem.decision.id if mem.decision else None,
                action=mem.decision.action if mem.decision else None,
                rule_id=mem.decision.rule_id if mem.decision else None,
                rule_path=mem.decision.rule_path if mem.decision else None,
                reason=mem.decision.reason if mem.decision else None,
            )
        )

    # Deduplicate warnings preserving order
    dedup_warnings = list(dict.fromkeys(warnings))

    # Construct grounded answer text
    if not top_items:
        answer = "No matching memories found for that query."
    elif intent.query_kind == "stale":
        items_str = "; ".join(f"{m.entity.name} ({m.attribute}={m.value_text})" for m, _, _ in top_items)
        answer = f"Found {len(top_items)} stale memory item(s): {items_str}."
    elif intent.query_kind == "disputed":
        items_str = "; ".join(
            f"{m.entity.name} {m.attribute}={m.value_text} ({m.source.name})" for m, _, _ in top_items
        )
        answer = f"Found {len(top_items)} disputed memory item(s): {items_str}."
    elif intent.query_kind == "history":
        chain_str = " -> ".join(f"{m.value_text} ({st}, {m.valid_from.date().isoformat()})" for m, st, _ in top_items)
        answer = f"History for {top_items[0][0].entity.name} {top_items[0][0].attribute}: {chain_str}."
    elif intent.query_kind == "why":
        top_m, top_st, _ = top_items[0]
        dec_reason = top_m.decision.reason if top_m.decision else "Recorded directly."
        rule_tag = f"{top_m.decision.rule_id}/{top_m.decision.rule_path}" if top_m.decision else "direct"
        answer = (
            f"We believe {top_m.entity.name} {top_m.attribute} is '{top_m.value_text}' "
            f"(status={top_st}, confidence={top_m.confidence:.2f}) based on {top_m.source.name} "
            f"(trust={top_m.source.trust:.2f}) via {rule_tag}: {dec_reason}"
        )
    else:
        top_m, top_st, _ = top_items[0]
        ctx_label = f" [{', '.join(f'{k}={v}' for k, v in (top_m.context or {}).items())}]" if top_m.context else ""
        if intent.as_of:
            answer = (
                f"As of {intent.as_of.date().isoformat()}, {top_m.entity.name} {top_m.attribute}"
                f"{ctx_label} was '{top_m.value_text}' (status={top_st}, confidence={top_m.confidence:.2f})."
            )
        else:
            answer = (
                f"{top_m.entity.name} {top_m.attribute}{ctx_label} is '{top_m.value_text}' "
                f"(status={top_st}, confidence={top_m.confidence:.2f}, source={top_m.source.name})."
            )

    return QueryResponse(
        question=req.question,
        intent=intent,
        answer=answer,
        supporting_memory_ids=[s.id for s in supporting_summaries],
        supporting_memories=supporting_summaries,
        warnings=dedup_warnings,
        why_chain=why_chain,
        retrieval_method=retrieval_method,  # type: ignore[arg-type]
    )
