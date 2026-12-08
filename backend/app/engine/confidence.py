"""Source-trust-weighted confidence math with corroboration, contradiction, and time decay."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

# Half-life in days for volatile attributes (None = non-decaying structural fact)
ATTRIBUTE_HALF_LIFE_DAYS: dict[str, float] = {
    "status": 7.0,
    "health": 7.0,
    "load": 1.0,
    "replicas": 30.0,
    "python_version": 180.0,
    "engine_version": 180.0,
    "version": 180.0,
    "state": 60.0,
}


def clamp_confidence(value: float) -> float:
    """Clamp confidence score into [0.0, 1.0]."""
    return round(max(0.0, min(1.0, float(value))), 4)


def compute_corroboration(current_confidence: float, source_trust: float) -> tuple[float, dict[str, Any]]:
    """Apply corroboration formula: c = 1 - (1 - c) * (1 - trust * 0.5)."""
    new_c = 1.0 - (1.0 - current_confidence) * (1.0 - source_trust * 0.5)
    clamped = clamp_confidence(new_c)
    delta = round(clamped - current_confidence, 4)
    return clamped, {
        "previous": round(current_confidence, 4),
        "corroborator_trust": round(source_trust, 4),
        "delta": delta,
        "result": clamped,
        "formula": "1 - (1 - c) * (1 - trust * 0.5)",
    }


def compute_contradiction_penalty(
    own_confidence: float,
    own_trust: float,
    other_trust: float,
) -> tuple[float, dict[str, Any]]:
    """Apply contradiction formula: c = c * (1 - 0.5 * (other_trust - own_trust + 0.5)) clamped 0..1."""
    factor = 1.0 - 0.5 * (other_trust - own_trust + 0.5)
    factor = max(0.0, min(1.0, factor))
    new_c = clamp_confidence(own_confidence * factor)
    delta = round(new_c - own_confidence, 4)
    return new_c, {
        "previous": round(own_confidence, 4),
        "own_trust": round(own_trust, 4),
        "other_trust": round(other_trust, 4),
        "factor": round(factor, 4),
        "delta": delta,
        "result": new_c,
        "formula": "c * (1 - 0.5 * (other_trust - own_trust + 0.5))",
    }


def compute_time_decay(
    confidence: float,
    attribute: str,
    recorded_at: datetime,
    as_of: datetime | None = None,
) -> tuple[float, dict[str, Any]]:
    """Apply configurable half-life decay for volatile attributes."""
    half_life = ATTRIBUTE_HALF_LIFE_DAYS.get(attribute.lower())
    if half_life is None:
        return clamp_confidence(confidence), {"decay_applied": False, "half_life_days": None}

    ref_time = as_of or datetime.now(timezone.utc)
    if ref_time.tzinfo is None:
        ref_time = ref_time.replace(tzinfo=timezone.utc)
    rec = recorded_at if recorded_at.tzinfo is not None else recorded_at.replace(tzinfo=timezone.utc)

    age_days = max(0.0, (ref_time - rec).total_seconds() / 86400.0)
    if age_days <= 0.0:
        return clamp_confidence(confidence), {
            "decay_applied": False,
            "age_days": 0.0,
            "half_life_days": half_life,
        }

    decay_factor = math.pow(0.5, age_days / half_life)
    decayed = clamp_confidence(confidence * decay_factor)
    return decayed, {
        "decay_applied": True,
        "age_days": round(age_days, 2),
        "half_life_days": half_life,
        "decay_factor": round(decay_factor, 4),
        "delta": round(decayed - confidence, 4),
        "result": decayed,
    }


def compute_effective_confidence(
    base_confidence: float,
    breakdown: dict[str, Any],
    attribute: str,
    recorded_at: datetime,
    source_name: str,
    as_of: datetime | None = None,
) -> tuple[float, dict[str, Any]]:
    """Compute effective confidence including time decay and return structured math steps."""
    steps: list[dict[str, Any]] = [
        {"label": f"Base trust ({source_name})", "value": round(float(breakdown.get("base", base_confidence)), 4)}
    ]
    for corr in breakdown.get("corroborations", []):
        steps.append(
            {
                "label": f"Corroboration ({corr.get('source', 'independent')})",
                "delta": round(float(corr.get("delta", 0.0)), 4),
                "value": round(float(corr.get("result", base_confidence)), 4),
            }
        )
    if "contradiction" in breakdown and isinstance(breakdown["contradiction"], dict):
        ctr = breakdown["contradiction"]
        steps.append(
            {
                "label": "Contradiction penalty",
                "delta": round(float(ctr.get("delta", 0.0)), 4),
                "value": round(float(ctr.get("result", base_confidence)), 4),
            }
        )

    effective, decay_info = compute_time_decay(base_confidence, attribute, recorded_at, as_of=as_of)
    if decay_info.get("decay_applied"):
        steps.append(
            {
                "label": f"Time decay ({decay_info['age_days']}d / {decay_info['half_life_days']}d half-life)",
                "delta": decay_info["delta"],
                "value": effective,
            }
        )

    return effective, {
        "stored_confidence": round(base_confidence, 4),
        "effective_confidence": effective,
        "decay": decay_info,
        "steps": steps,
    }
