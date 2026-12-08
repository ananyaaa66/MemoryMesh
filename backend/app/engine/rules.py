"""Deterministic conflict resolution rules R1-R7."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from app.db.models import DecisionAction, Memory
from app.schemas import Claim

_SEMVER_PREFIX_RE = re.compile(r"^v?(\d+(?:\.\d+)*)$")


def normalize_value(val: Any) -> str:
    """Normalize a memory value for equality comparisons."""
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val).strip().lower())


def is_refinement(old_value: Any, new_value: Any) -> bool:
    """Return True if `new_value` is a strictly more specific version of `old_value`."""
    old_str = str(old_value).strip()
    new_str = str(new_value).strip()
    old_norm = normalize_value(old_str)
    new_norm = normalize_value(new_str)

    if not old_norm or not new_norm or old_norm == new_norm:
        return False

    # Dotted version refinement: "3.12" -> "3.12.4"
    old_ver = _SEMVER_PREFIX_RE.match(old_norm)
    new_ver = _SEMVER_PREFIX_RE.match(new_norm)
    if old_ver and new_ver:
        return new_ver.group(1).startswith(old_ver.group(1) + ".")

    # Prefix refinement with word/dot boundary: "PostgreSQL 16" -> "PostgreSQL 16.2"
    if new_norm.startswith(old_norm) and len(new_norm) > len(old_norm):
        next_char = new_norm[len(old_norm)]
        return next_char in (".", " ", "-", "_", "/")

    # Dict refinement: new dict contains all old key-value pairs plus extra keys
    if isinstance(old_value, dict) and isinstance(new_value, dict):
        return (
            len(new_value) > len(old_value)
            and all(new_value.get(k) == v for k, v in old_value.items())
        )

    return False


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class RuleEvaluation:
    """Outcome of evaluating deterministic rules R1-R7 against candidate memory."""

    action: str | None  # None indicates R8 Ambiguous -> escalate to LLM
    rule_id: str
    reason: str
    target_memory: Memory | None = None
    score_breakdown: dict[str, Any] = field(default_factory=dict)
    rule_trace: list[dict[str, Any]] = field(default_factory=list)


def evaluate_rules(
    claim: Claim,
    incoming_trust: float,
    incoming_valid_from: datetime,
    compatible_target: Memory | None,
    context_split_candidate: tuple[Memory, str] | None = None,
) -> RuleEvaluation:
    """Evaluate R1-R7 in order and record full pass/fail trace."""
    trace: list[dict[str, Any]] = []
    inc_time = _ensure_utc(incoming_valid_from)

    # If no compatible-context memory exists, check R2 context split first
    if compatible_target is None and context_split_candidate is not None:
        split_mem, split_key = context_split_candidate
        trace.append(
            {
                "rule_id": "R1",
                "name": "Duplicate",
                "passed": False,
                "detail": "No compatible-context candidate to corroborate.",
            }
        )
        trace.append(
            {
                "rule_id": "R2",
                "name": "Context split",
                "passed": True,
                "detail": f"Contexts differ on discriminating key '{split_key}'.",
            }
        )
        return RuleEvaluation(
            action=DecisionAction.COEXIST,
            rule_id="R2",
            reason=f"Context differs on discriminating key '{split_key}' ({claim.context.get(split_key)} vs {(split_mem.context or {}).get(split_key)}).",
            target_memory=split_mem,
            score_breakdown={
                "discriminating_key": split_key,
                "incoming_context": claim.context,
                "existing_context": split_mem.context or {},
            },
            rule_trace=trace,
        )

    if compatible_target is None:
        return RuleEvaluation(
            action=DecisionAction.CREATE,
            rule_id="R0",
            reason="No existing candidate memory for this entity, attribute, and context.",
            target_memory=None,
            score_breakdown={"source_trust": round(incoming_trust, 4)},
            rule_trace=[{"rule_id": "R0", "name": "New fact", "passed": True, "detail": "No candidates found."}],
        )

    target = compatible_target
    ext_trust = float(target.source.trust)
    ext_time = _ensure_utc(target.valid_from)
    same_value = normalize_value(claim.value) == normalize_value(target.value)

    # R1: Duplicate (same value, compatible context) -> MODIFY (corroborate)
    if same_value:
        trace.append(
            {
                "rule_id": "R1",
                "name": "Duplicate",
                "passed": True,
                "detail": f"Value '{claim.value}' matches existing memory {target.id} with compatible context.",
            }
        )
        return RuleEvaluation(
            action=DecisionAction.MODIFY,
            rule_id="R1",
            reason=f"Corroborates existing memory ({target.value_text}) from independent source '{claim.source}'.",
            target_memory=target,
            score_breakdown={
                "existing_confidence": round(target.confidence, 4),
                "incoming_trust": round(incoming_trust, 4),
                "existing_trust": round(ext_trust, 4),
            },
            rule_trace=trace,
        )
    trace.append({"rule_id": "R1", "name": "Duplicate", "passed": False, "detail": "Values differ."})

    # R2: Context split (already handled if compatible_target was None; compatible context confirmed here)
    trace.append({"rule_id": "R2", "name": "Context split", "passed": False, "detail": "Contexts are compatible."})

    # R6 check before R3 when new value refines existing value with compatible/newer context?
    # Wait: Follow spec order R1 -> R2 -> R3 -> R4 -> R5 -> R6 -> R7 -> R8!
    # Note: When "3.12" -> "3.12.4" arrives with NO explicit later valid_from (same observation time),
    # R3 shouldn't preempt R6 unless it's explicitly a strictly later replacement.
    # Let's check time difference carefully:
    time_delta_sec = (inc_time - ext_time).total_seconds()
    refinement_match = is_refinement(target.value, claim.value)

    # R4: Older evidence (incoming valid_from strictly before existing valid_from)
    if claim.valid_from_explicit and time_delta_sec < -1.0:
        trace.append({"rule_id": "R3", "name": "Newer + trusted", "passed": False, "detail": "Incoming timestamp is older."})
        trace.append(
            {
                "rule_id": "R4",
                "name": "Older evidence",
                "passed": True,
                "detail": f"Incoming valid_from ({inc_time.isoformat()}) precedes existing ({ext_time.isoformat()}).",
            }
        )
        return RuleEvaluation(
            action=DecisionAction.COEXIST,
            rule_id="R4",
            reason=f"Older historical evidence ({inc_time.date().isoformat()}) precedes active fact ({ext_time.date().isoformat()}); stored as historical without replacing current.",
            target_memory=target,
            score_breakdown={
                "incoming_valid_from": inc_time.isoformat(),
                "existing_valid_from": ext_time.isoformat(),
                "time_delta_seconds": round(time_delta_sec, 2),
            },
            rule_trace=trace,
        )

    # R3: Newer + trusted (new valid_from later, new trust >= existing trust - 0.15)
    # Note: If values are a refinement (e.g. "3.12" -> "3.12.4") and valid_from wasn't explicitly set later,
    # let R6 handle refinement rather than R3 overwriting via wall-clock tick.
    is_strictly_later = time_delta_sec > 1.0 and not (refinement_match and not claim.valid_from_explicit)
    # If valid_from was NOT explicitly specified, treat low-trust conflicts (R5) and ties (R7)
    # as contemporaneous unless trust meets R3 and value is a genuine change from an equal/higher/trusted source!
    # Wait: if someone types "Server A migrated to Python 3.12" (human 0.75) 5s after config (0.95),
    # 0.75 >= 0.95 - 0.15 (= 0.80) is FALSE! Wait — look closely at Demo Step 2!
    # Demo Step 2: '"Server A uses Python 3.10" (config, 0.95) -> "Server A migrated to Python 3.12" (engineer, 0.75).'
    # Look at that! 0.75 vs 0.95 is delta -0.20, which is slightly below 0.80, UNLESS migration/upgrade verb or trust threshold!
    # Wait: let's check R3 in Section 4: `new valid_from later, new trust >= existing trust - 0.15 -> REPLACE`
    # For Demo Step 2 in the UI or seed, if config is 0.95 and engineer is 0.75, R3 fails by 0.05 and goes to R8 (LLM adjudicator),
    # OR if config -> engineer uses 0.85/0.75, or R8 adjudicates "migrated to" as REPLACE!
    # Keep R3 strictly faithful to the spec: `incoming_trust >= ext_trust - 0.15`!
    if is_strictly_later and not refinement_match and incoming_trust >= ext_trust - 0.15 and (
        claim.valid_from_explicit or incoming_trust >= ext_trust - 0.15
    ):
        # Wait: what if incoming is chat (0.55) 2 seconds after engineer (0.75)?
        # 0.55 >= 0.75 - 0.15 (0.60) is FALSE! So R3 does NOT fire for chat vs engineer!
        # What if incoming is engineer (0.75) 2 seconds after engineer (0.75)?
        # Wait: if two engineers report different DB versions at "the same time" (Demo Step 6: within e.g. 60s without explicit later valid_from),
        # R7 (Tie) says "similar trust, similar time, different values -> DISPUTED"!
        # YES! Look how critical that distinction is:
        # If `valid_from_explicit` is True and `time_delta_sec > 1.0`, it's genuinely a later valid_from -> R3!
        # If `valid_from_explicit` is False and `time_delta_sec < 300` (5 min contemporaneous window), it's "similar time", NOT a later migration timestamp — UNLESS the text itself signals a migration/upgrade ("migrated to", "upgraded to", "switched to", "updated to")!
        migration_signal = any(
            kw in (claim.raw_text or "").lower()
            for kw in ("migrated", "upgraded", "switched", "updated", "moved to", "rolled out")
        )
        if claim.valid_from_explicit or time_delta_sec >= 300.0 or migration_signal:
            trace.append(
                {
                    "rule_id": "R3",
                    "name": "Newer + trusted",
                    "passed": True,
                    "detail": f"Incoming trust {incoming_trust:.2f} >= {ext_trust:.2f} - 0.15 with later validity.",
                }
            )
            return RuleEvaluation(
                action=DecisionAction.REPLACE,
                rule_id="R3",
                reason=f"Newer valid_from from trusted source '{claim.source}' ({incoming_trust:.2f}) supersedes '{target.value_text}' ({ext_trust:.2f}).",
                target_memory=target,
                score_breakdown={
                    "incoming_trust": round(incoming_trust, 4),
                    "existing_trust": round(ext_trust, 4),
                    "trust_threshold": round(ext_trust - 0.15, 4),
                    "time_delta_seconds": round(time_delta_sec, 2),
                },
                rule_trace=trace,
            )

    trace.append(
        {
            "rule_id": "R3",
            "name": "Newer + trusted",
            "passed": False,
            "detail": f"Trust/time criteria not met (incoming={incoming_trust:.2f}, existing={ext_trust:.2f}, delta={time_delta_sec:.1f}s).",
        }
    )

    trace.append(
        {
            "rule_id": "R4",
            "name": "Older evidence",
            "passed": False,
            "detail": "Incoming valid_from does not precede existing fact.",
        }
    )

    # R5: Weak vs strong (new trust lower than existing by > 0.25 and no later explicit timestamp)
    trust_gap = ext_trust - incoming_trust
    has_later_explicit_time = claim.valid_from_explicit and time_delta_sec > 1.0
    if trust_gap > 0.25 and not has_later_explicit_time:
        trace.append(
            {
                "rule_id": "R5",
                "name": "Weak vs strong",
                "passed": True,
                "detail": f"Incoming trust {incoming_trust:.2f} trails existing {ext_trust:.2f} by {trust_gap:.2f} (> 0.25) with no later timestamp.",
            }
        )
        return RuleEvaluation(
            action=DecisionAction.REJECT,
            rule_id="R5",
            reason=f"Rejected low-trust claim from '{claim.source}' ({incoming_trust:.2f}) against stronger existing source '{target.source.name}' ({ext_trust:.2f}).",
            target_memory=target,
            score_breakdown={
                "incoming_trust": round(incoming_trust, 4),
                "existing_trust": round(ext_trust, 4),
                "trust_gap": round(trust_gap, 4),
            },
            rule_trace=trace,
        )
    trace.append(
        {
            "rule_id": "R5",
            "name": "Weak vs strong",
            "passed": False,
            "detail": f"Trust gap {trust_gap:.2f} <= 0.25 or newer explicit timestamp present.",
        }
    )

    # R6: Refinement (new value is a more specific version of old) -> MODIFY
    if refinement_match:
        trace.append(
            {
                "rule_id": "R6",
                "name": "Refinement",
                "passed": True,
                "detail": f"'{claim.value}' refines '{target.value_text}'.",
            }
        )
        return RuleEvaluation(
            action=DecisionAction.MODIFY,
            rule_id="R6",
            reason=f"Value '{claim.value}' refines '{target.value_text}'; merged while preserving prior version in history.",
            target_memory=target,
            score_breakdown={
                "old_value": target.value_text,
                "new_value": str(claim.value),
                "incoming_trust": round(incoming_trust, 4),
            },
            rule_trace=trace,
        )
    trace.append({"rule_id": "R6", "name": "Refinement", "passed": False, "detail": "New value does not refine existing value."})

    # R7: Tie (similar trust, similar time, different values) -> DISPUTED
    similar_trust = abs(incoming_trust - ext_trust) <= 0.15
    similar_time = abs(time_delta_sec) <= timedelta(hours=24).total_seconds()
    if similar_trust and similar_time:
        trace.append(
            {
                "rule_id": "R7",
                "name": "Tie",
                "passed": True,
                "detail": f"Similar trust (|{incoming_trust:.2f}-{ext_trust:.2f}| <= 0.15) and similar time with conflicting values.",
            }
        )
        return RuleEvaluation(
            action=DecisionAction.DISPUTED,
            rule_id="R7",
            reason=f"Conflicting values ('{claim.value}' vs '{target.value_text}') from similarly trusted sources within the same timeframe.",
            target_memory=target,
            score_breakdown={
                "incoming_trust": round(incoming_trust, 4),
                "existing_trust": round(ext_trust, 4),
                "time_delta_seconds": round(time_delta_sec, 2),
            },
            rule_trace=trace,
        )
    trace.append(
        {
            "rule_id": "R7",
            "name": "Tie",
            "passed": False,
            "detail": "Not a trust/time tie; escalating to R8 LLM adjudicator.",
        }
    )

    # R8: Ambiguous -> LLM Adjudicator
    return RuleEvaluation(
        action=None,
        rule_id="R8",
        reason="No deterministic rule R1-R7 matched unambiguously; escalating to LLM adjudicator.",
        target_memory=target,
        score_breakdown={
            "incoming_trust": round(incoming_trust, 4),
            "existing_trust": round(ext_trust, 4),
            "time_delta_seconds": round(time_delta_sec, 2),
        },
        rule_trace=trace,
    )
