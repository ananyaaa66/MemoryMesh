"""Conflict resolver executing Stage A rules (R1-R7) and Stage B LLM adjudication (R8)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.events import EventType, append_event
from app.db.models import (
    Contradiction,
    Decision,
    DecisionAction,
    Entity,
    Memory,
    MemoryStatus,
    RulePath,
    Source,
)
from app.engine.candidates import find_candidates
from app.engine.confidence import compute_contradiction_penalty, compute_corroboration
from app.engine.rules import RuleEvaluation, evaluate_rules
from app.llm.base import BaseLLMProvider, LLMProviderError
from app.llm.prompts import ADJUDICATION_SYSTEM_PROMPT
from app.schemas import AdjudicationOutput, Claim


@dataclass
class ResolutionResult:
    """Result of resolving an incoming claim against existing memories."""

    decision: Decision
    primary_memory: Memory | None
    affected_memories: list[Memory] = field(default_factory=list)
    changed_source_memory: Memory | None = None
    change_summary: str | None = None


def _adjudicate_with_llm(
    claim: Claim,
    source: Source,
    candidates: list[Memory],
    evaluation: RuleEvaluation,
    llm: BaseLLMProvider | None,
) -> tuple[str, str, float, str | None, str | None, str | None]:
    """Run Stage B LLM adjudication for ambiguous R8 cases.

    Returns `(action, reason, confidence, target_memory_id, prompt, raw_response)`.
    Falls back to DISPUTED on missing provider or schema validation failure after retry.
    """
    cand_payload = [
        {
            "id": m.id,
            "entity": m.entity.name,
            "attribute": m.attribute,
            "value": m.value_text,
            "status": m.status,
            "context": m.context,
            "valid_from": m.valid_from.isoformat(),
            "source": m.source.name,
            "source_kind": m.source.kind,
            "source_trust": m.source.trust,
            "confidence": m.confidence,
        }
        for m in candidates
    ]
    prompt = (
        "Adjudicate an ambiguous memory conflict.\n"
        f"Incoming claim: {json.dumps(claim.model_dump(mode='json'))}\n"
        f"Incoming source trust: {source.trust}\n"
        f"Candidate existing memories: {json.dumps(cand_payload)}\n"
        "Allowed actions: REPLACE, MODIFY, COEXIST, REJECT, DISPUTED."
    )

    if llm is None:
        return (
            DecisionAction.DISPUTED,
            "Ambiguous conflict with no LLM provider configured; marked DISPUTED.",
            min(source.trust, 0.65),
            candidates[0].id if candidates else None,
            prompt,
            None,
        )

    try:
        output, used_prompt, raw_resp = llm.complete_structured(
            prompt=prompt,
            response_model=AdjudicationOutput,
            system=ADJUDICATION_SYSTEM_PROMPT,
            temperature=0.0,
            max_retries=1,
        )
        return (
            output.action,
            output.reason,
            output.confidence,
            output.target_memory_id or (candidates[0].id if candidates else None),
            used_prompt,
            raw_resp,
        )
    except LLMProviderError as exc:
        return (
            DecisionAction.DISPUTED,
            f"LLM adjudication failed validation/request ({exc}); fell back to DISPUTED.",
            min(source.trust, 0.55),
            candidates[0].id if candidates else None,
            getattr(exc, "prompt", prompt),
            getattr(exc, "last_response", None),
        )


def resolve_claim(
    session: Session,
    entity: Entity,
    source: Source,
    claim: Claim,
    now: datetime,
    llm: BaseLLMProvider | None = None,
    publish_events: bool = True,
) -> ResolutionResult:
    """Find candidates, run rules R1-R8, mutate memory graph, and emit audit events."""
    candidates = find_candidates(session, entity.id, claim)

    # Prefer compatible active memory; prioritize `current` over `stale`/`disputed`
    priority = {MemoryStatus.CURRENT: 0, MemoryStatus.STALE: 1, MemoryStatus.DISPUTED: 2}
    compatible_sorted = sorted(
        candidates.compatible_active,
        key=lambda m: (priority.get(m.status, 3), -m.recorded_at.timestamp()),
    )
    compatible_target = compatible_sorted[0] if compatible_sorted else None
    split_candidate = candidates.context_split_active[0] if candidates.context_split_active else None

    incoming_valid_from = claim.valid_from or now
    if incoming_valid_from.tzinfo is None:
        incoming_valid_from = incoming_valid_from.replace(tzinfo=timezone.utc)

    evaluation = evaluate_rules(
        claim=claim,
        incoming_trust=source.trust,
        incoming_valid_from=incoming_valid_from,
        compatible_target=compatible_target,
        context_split_candidate=split_candidate,
    )

    rule_path = RulePath.RULE
    llm_prompt: str | None = None
    llm_response: str | None = None
    action = evaluation.action
    reason = evaluation.reason
    target_mem = evaluation.target_memory
    score_breakdown = dict(evaluation.score_breakdown)
    rule_trace = list(evaluation.rule_trace)
    llm_confidence: float | None = None

    if action is None:
        rule_path = RulePath.LLM
        all_cands = compatible_sorted or ([split_candidate[0]] if split_candidate else [])
        (
            action,
            reason,
            llm_confidence,
            selected_target_id,
            llm_prompt,
            llm_response,
        ) = _adjudicate_with_llm(claim, source, all_cands, evaluation, llm)

        if selected_target_id:
            for cand in all_cands:
                if cand.id == selected_target_id:
                    target_mem = cand
                    break

        rule_trace.append(
            {
                "rule_id": "R8",
                "name": "LLM adjudicator",
                "passed": True,
                "detail": f"LLM returned {action}: {reason}",
            }
        )
        score_breakdown["llm_confidence"] = llm_confidence

    decision = Decision(
        incoming_claim=claim.model_dump(mode="json"),
        action=action,
        reason=reason,
        rule_id=evaluation.rule_id,
        rule_path=rule_path,
        score_breakdown=score_breakdown,
        rule_trace=rule_trace,
        llm_prompt=llm_prompt,
        llm_response=llm_response,
        target_memory_id=target_mem.id if target_mem else None,
        created_at=now,
    )
    session.add(decision)
    session.flush()

    val_text = claim.value_text if claim.value_text is not None else str(claim.value)
    affected: list[Memory] = []
    primary_memory: Memory | None = None
    changed_source_memory: Memory | None = None
    change_summary: str | None = None

    if action == DecisionAction.CREATE or (action == DecisionAction.COEXIST and evaluation.rule_id in ("R0", "R2")):
        new_mem = Memory(
            entity_id=entity.id,
            attribute=claim.attribute,
            value=claim.value,
            value_text=val_text,
            valid_from=incoming_valid_from,
            valid_to=None,
            recorded_at=now,
            superseded_at=None,
            status=MemoryStatus.CURRENT,
            confidence=llm_confidence if llm_confidence is not None else source.trust,
            confidence_breakdown={"base": source.trust, "source": source.name},
            context=claim.context,
            source_id=source.id,
            decision_id=decision.id,
        )
        session.add(new_mem)
        session.flush()
        decision.target_memory_id = new_mem.id
        primary_memory = new_mem
        affected.append(new_mem)
        append_event(
            session,
            EventType.MEMORY_CREATED,
            {
                "memory_id": new_mem.id,
                "entity_id": entity.id,
                "attribute": new_mem.attribute,
                "value": new_mem.value,
                "action": action,
            },
            at=now,
            publish=publish_events,
        )

    elif action == DecisionAction.COEXIST and evaluation.rule_id == "R4" and target_mem is not None:
        # Older evidence: insert as historical with valid_to = existing.valid_from
        hist_mem = Memory(
            entity_id=entity.id,
            attribute=claim.attribute,
            value=claim.value,
            value_text=val_text,
            valid_from=incoming_valid_from,
            valid_to=target_mem.valid_from,
            recorded_at=now,
            superseded_at=now,
            status=MemoryStatus.HISTORICAL,
            confidence=source.trust,
            confidence_breakdown={"base": source.trust, "source": source.name, "note": "historical backfill"},
            context=claim.context,
            source_id=source.id,
            decision_id=decision.id,
        )
        session.add(hist_mem)
        session.flush()
        primary_memory = hist_mem
        affected.append(hist_mem)
        append_event(
            session,
            EventType.MEMORY_CREATED,
            {
                "memory_id": hist_mem.id,
                "entity_id": entity.id,
                "attribute": hist_mem.attribute,
                "value": hist_mem.value,
                "status": MemoryStatus.HISTORICAL,
            },
            at=now,
            publish=publish_events,
        )

    elif action == DecisionAction.MODIFY and evaluation.rule_id == "R1" and target_mem is not None:
        # Corroborate existing memory; re-verify if it was stale
        was_stale = target_mem.status == MemoryStatus.STALE
        new_conf, corrob_math = compute_corroboration(target_mem.confidence, source.trust)
        breakdown = dict(target_mem.confidence_breakdown or {})
        corroborations = list(breakdown.get("corroborations", []))
        corroborations.append({"source": source.name, **corrob_math})
        breakdown["corroborations"] = corroborations
        breakdown["final"] = new_conf

        target_mem.confidence = new_conf
        target_mem.confidence_breakdown = breakdown
        if was_stale:
            target_mem.status = MemoryStatus.CURRENT
            target_mem.stale_reason = None
            append_event(
                session,
                EventType.MEMORY_REVERIFIED,
                {"memory_id": target_mem.id, "by_source": source.name, "confidence": new_conf},
                at=now,
                publish=publish_events,
            )
        else:
            append_event(
                session,
                EventType.MEMORY_UPDATED,
                {"memory_id": target_mem.id, "corroborated_by": source.name, "confidence": new_conf},
                at=now,
                publish=publish_events,
            )
        decision.score_breakdown["confidence_math"] = corrob_math
        primary_memory = target_mem
        affected.append(target_mem)

    elif action == DecisionAction.MODIFY and target_mem is not None:
        # R6 refinement or LLM MODIFY: preserve old in history, create refined current memory
        old_val = target_mem.value_text
        target_mem.valid_to = now
        target_mem.superseded_at = now
        target_mem.status = MemoryStatus.HISTORICAL

        refined_mem = Memory(
            entity_id=entity.id,
            attribute=claim.attribute,
            value=claim.value,
            value_text=val_text,
            valid_from=incoming_valid_from,
            valid_to=None,
            recorded_at=now,
            superseded_at=None,
            status=MemoryStatus.CURRENT,
            confidence=max(source.trust, target_mem.confidence),
            confidence_breakdown={"base": source.trust, "refined_from": target_mem.id},
            context=claim.context or target_mem.context,
            source_id=source.id,
            supersedes_id=target_mem.id,
            decision_id=decision.id,
        )
        session.add(refined_mem)
        session.flush()
        primary_memory = refined_mem
        affected.extend([refined_mem, target_mem])
        changed_source_memory = target_mem
        change_summary = f"refined from '{old_val}' to '{val_text}'"
        append_event(
            session,
            EventType.MEMORY_UPDATED,
            {
                "old_memory_id": target_mem.id,
                "new_memory_id": refined_mem.id,
                "old_value": old_val,
                "new_value": val_text,
            },
            at=now,
            publish=publish_events,
        )

    elif action == DecisionAction.REPLACE and target_mem is not None:
        old_val = target_mem.value_text
        target_mem.valid_to = incoming_valid_from
        target_mem.superseded_at = now
        target_mem.status = MemoryStatus.HISTORICAL

        new_mem = Memory(
            entity_id=entity.id,
            attribute=claim.attribute,
            value=claim.value,
            value_text=val_text,
            valid_from=incoming_valid_from,
            valid_to=None,
            recorded_at=now,
            superseded_at=None,
            status=MemoryStatus.CURRENT,
            confidence=llm_confidence if llm_confidence is not None else source.trust,
            confidence_breakdown={"base": source.trust, "supersedes": target_mem.id},
            context=claim.context or target_mem.context,
            source_id=source.id,
            supersedes_id=target_mem.id,
            decision_id=decision.id,
        )
        session.add(new_mem)
        session.flush()
        primary_memory = new_mem
        affected.extend([new_mem, target_mem])
        changed_source_memory = target_mem
        change_summary = f"changed from '{old_val}' to '{val_text}'"
        append_event(
            session,
            EventType.MEMORY_SUPERSEDED,
            {
                "old_memory_id": target_mem.id,
                "new_memory_id": new_mem.id,
                "entity": entity.name,
                "attribute": claim.attribute,
                "old_value": old_val,
                "new_value": val_text,
            },
            at=now,
            publish=publish_events,
        )

    elif action == DecisionAction.REJECT:
        rejected_mem = Memory(
            entity_id=entity.id,
            attribute=claim.attribute,
            value=claim.value,
            value_text=val_text,
            valid_from=incoming_valid_from,
            valid_to=None,
            recorded_at=now,
            superseded_at=now,
            status=MemoryStatus.REJECTED,
            confidence=source.trust,
            confidence_breakdown={"base": source.trust, "rejected_by": evaluation.rule_id},
            context=claim.context,
            source_id=source.id,
            decision_id=decision.id,
        )
        session.add(rejected_mem)
        session.flush()
        primary_memory = rejected_mem
        affected.append(rejected_mem)
        append_event(
            session,
            EventType.MEMORY_REJECTED,
            {
                "memory_id": rejected_mem.id,
                "target_memory_id": target_mem.id if target_mem else None,
                "reason": reason,
            },
            at=now,
            publish=publish_events,
        )

    elif action == DecisionAction.DISPUTED:
        if target_mem is not None:
            old_c, old_penalty = compute_contradiction_penalty(
                target_mem.confidence,
                float(target_mem.source.trust),
                float(source.trust),
            )
            target_mem.status = MemoryStatus.DISPUTED
            target_mem.confidence = old_c
            b1 = dict(target_mem.confidence_breakdown or {})
            b1["contradiction"] = old_penalty
            target_mem.confidence_breakdown = b1

            new_c, new_penalty = compute_contradiction_penalty(
                source.trust,
                float(source.trust),
                float(target_mem.source.trust),
            )
        else:
            new_c = source.trust
            new_penalty = {"base": source.trust}

        disputed_mem = Memory(
            entity_id=entity.id,
            attribute=claim.attribute,
            value=claim.value,
            value_text=val_text,
            valid_from=incoming_valid_from,
            valid_to=None,
            recorded_at=now,
            superseded_at=None,
            status=MemoryStatus.DISPUTED,
            confidence=new_c,
            confidence_breakdown={"base": source.trust, "contradiction": new_penalty},
            context=claim.context,
            source_id=source.id,
            decision_id=decision.id,
        )
        session.add(disputed_mem)
        session.flush()
        primary_memory = disputed_mem
        affected.append(disputed_mem)
        if target_mem is not None:
            affected.append(target_mem)
            ctr = Contradiction(
                memory_a=target_mem.id,
                memory_b=disputed_mem.id,
                reason=reason,
                resolved=False,
                created_at=now,
            )
            session.add(ctr)
            session.flush()
            append_event(
                session,
                EventType.CONTRADICTION_RECORDED,
                {
                    "contradiction_id": ctr.id,
                    "memory_a": target_mem.id,
                    "memory_b": disputed_mem.id,
                    "reason": reason,
                },
                at=now,
                publish=publish_events,
            )
        append_event(
            session,
            EventType.MEMORY_DISPUTED,
            {
                "memory_id": disputed_mem.id,
                "target_memory_id": target_mem.id if target_mem else None,
                "reason": reason,
            },
            at=now,
            publish=publish_events,
        )

    append_event(
        session,
        EventType.DECISION_MADE,
        {
            "decision_id": decision.id,
            "action": decision.action,
            "rule_id": decision.rule_id,
            "rule_path": decision.rule_path,
            "memory_id": primary_memory.id if primary_memory else None,
            "reason": decision.reason,
        },
        at=now,
        publish=publish_events,
    )

    return ResolutionResult(
        decision=decision,
        primary_memory=primary_memory,
        affected_memories=affected,
        changed_source_memory=changed_source_memory,
        change_summary=change_summary,
    )
