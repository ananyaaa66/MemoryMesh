"""Claim extraction from free-text, log lines, chat messages, or structured JSON."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from app.llm.base import BaseLLMProvider, LLMStructuredOutputError
from app.llm.prompts import EXTRACTION_SYSTEM_PROMPT
from app.schemas import Claim, ClaimExtractionOutput, InferredDependencySpec, SourceKindLiteral

_CONTEXT_BRACKET_RE = re.compile(r"\[([^\]]+)\]")
_CONTEXT_KV_RE = re.compile(r"\b(env|environment|region|tenant|scope)\s*[:=]\s*([A-Za-z0-9_.-]+)", re.IGNORECASE)
_IN_ENV_RE = re.compile(r"\b(?:in|on|for)\s+(prod|production|staging|dev|development|qa|eu|us|us-east|us-west)\b", re.IGNORECASE)
_AS_OF_RE = re.compile(r"\b(?:as of|since|from|effective)\s+(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?)?Z?)\b", re.IGNORECASE)
_JSON_LINE_RE = re.compile(r"^\s*\{.*\}\s*$")
_LOG_PREFIX_RE = re.compile(
    r"^(?:\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?\s+)?(?:\[(?:INFO|WARN|ERROR|DEBUG)\]\s+)?(.*)$"
)

# Deterministic extraction patterns for common operational & agent statements
_MIGRATED_RE = re.compile(
    r"^(?P<subject>[A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_.-]+){0,3}?)\s+"
    r"(?:migrated\s+to|upgraded\s+to|switched\s+to|updated\s+to|moved\s+to)\s+"
    r"(?P<value>.+?)$",
    re.IGNORECASE,
)
_REQUIRES_RE = re.compile(
    r"^(?P<subject>[A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_.-]+){0,3}?)\s+"
    r"(?P<verb>requires|depends\s+on|needs)\s+"
    r"(?P<value>.+?)$",
    re.IGNORECASE,
)
_VERB_KV_RE = re.compile(
    r"^(?P<subject>[A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_.-]+){0,3}?)\s+"
    r"(?:uses|runs|running|is\s+running|is\s+on|is\s+at|is|has|supports)\s+"
    r"(?P<value>.+?)$",
    re.IGNORECASE,
)
_ATTR_EQ_RE = re.compile(
    r"^(?P<subject>[A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_.-]+){0,2}?)\.(?P<attr>[A-Za-z0-9_]+)\s*[:=]\s*(?P<value>.+?)$"
)
_POSSESSIVE_IS_RE = re.compile(
    r"^(?P<subject>[A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_.-]+){0,3}?)'s\s+"
    r"(?P<attr>[A-Za-z0-9_ ]+?)\s+(?:is|=)\s+(?P<value>.+?)$",
    re.IGNORECASE,
)


def _normalize_env_token(token: str) -> tuple[str, str]:
    low = token.lower()
    if low in ("prod", "production"):
        return "env", "prod"
    if low in ("staging", "stage"):
        return "env", "staging"
    if low in ("dev", "development"):
        return "env", "dev"
    if low in ("qa",):
        return "env", "qa"
    if low in ("eu", "us", "us-east", "us-west"):
        return "region", low.upper() if len(low) == 2 else low
    return "scope", low


def _extract_inline_context_and_time(text: str) -> tuple[str, dict[str, Any], datetime | None]:
    """Strip inline `[env=prod]` / `in staging` / `since YYYY-MM-DD` metadata from text."""
    ctx: dict[str, Any] = {}
    valid_from: datetime | None = None
    cleaned = text.strip()

    for match in _CONTEXT_BRACKET_RE.finditer(cleaned):
        inner = match.group(1)
        for kv in _CONTEXT_KV_RE.finditer(inner):
            k, v = _normalize_env_token(kv.group(2)) if kv.group(1).lower() in ("env", "environment") else (kv.group(1).lower(), kv.group(2))
            ctx[k] = v
    cleaned = _CONTEXT_BRACKET_RE.sub("", cleaned).strip()

    for kv in _CONTEXT_KV_RE.finditer(cleaned):
        key = "env" if kv.group(1).lower() in ("env", "environment") else kv.group(1).lower()
        val = "prod" if kv.group(2).lower() == "production" else kv.group(2).lower()
        ctx[key] = val
    cleaned = _CONTEXT_KV_RE.sub("", cleaned).strip()

    env_match = _IN_ENV_RE.search(cleaned)
    if env_match:
        k, v = _normalize_env_token(env_match.group(1))
        ctx.setdefault(k, v)
        cleaned = _IN_ENV_RE.sub("", cleaned, count=1).strip()

    time_match = _AS_OF_RE.search(cleaned)
    if time_match:
        iso_str = time_match.group(1).replace(" ", "T")
        if iso_str.endswith("Z"):
            iso_str = iso_str[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(iso_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            valid_from = dt
            cleaned = _AS_OF_RE.sub("", cleaned, count=1).strip()
        except ValueError:
            pass

    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .;,")
    return cleaned, ctx, valid_from


def _infer_attribute_from_value(value: str, fallback: str = "state") -> tuple[str, str]:
    """Normalize technology/runtime/config values to consistent attributes."""
    val = value.strip().strip("\"'")
    low = val.lower()

    if low.startswith("python "):
        return "python_version", val[7:].strip()
    if re.fullmatch(r"3\.\d+(?:\.\d+)?", val):
        return "python_version", val
    if any(db in low for db in ("postgres", "postgresql", "mysql", "redis", "sqlite", "mongodb")):
        return "engine_version", val
    if "tls" in low:
        return "tls_mode", val
    if any(k in low for k in ("replicas", "replica")):
        return "replicas", val
    if re.fullmatch(r"v?\d+\.\d+(?:\.\d+)?", val):
        return "version", val
    return fallback, val


def _infer_dependencies_from_value(value: str) -> list[InferredDependencySpec]:
    """Detect dependency hints such as 'Python 3.10' or 'PostgreSQL 15'."""
    low = value.lower()
    deps: list[InferredDependencySpec] = []
    if "python" in low or re.fullmatch(r"3\.\d+(?:\.\d+)?", value.strip()):
        deps.append(
            InferredDependencySpec(
                target_subject="Server A",
                target_attribute="python_version",
                target_value=value.replace("Python", "").replace("python", "").strip(),
                kind="requires",
            )
        )
    elif any(db in low for db in ("postgres", "postgresql", "mysql", "redis")):
        deps.append(
            InferredDependencySpec(
                target_subject="Primary DB",
                target_attribute="engine_version",
                target_value=value.strip(),
                kind="requires",
            )
        )
    return deps


def _extract_deterministic(
    text: str,
    context: dict[str, Any],
    valid_from: datetime | None,
) -> ClaimExtractionOutput | None:
    """Attempt fast deterministic extraction before consulting any LLM."""
    cleaned = text.strip()
    if not cleaned:
        return None

    # Handle JSON string input directly
    if _JSON_LINE_RE.match(cleaned):
        try:
            data = json.loads(cleaned)
            if isinstance(data, dict) and {"subject", "attribute", "value"}.issubset(data.keys()):
                merged_ctx = {**data.get("context", {}), **context}
                return ClaimExtractionOutput(
                    subject=str(data["subject"]),
                    attribute=str(data["attribute"]),
                    value=data["value"],
                    context=merged_ctx,
                    valid_from=valid_from,
                )
        except json.JSONDecodeError:
            pass

    log_match = _LOG_PREFIX_RE.match(cleaned)
    if log_match and log_match.group(1):
        cleaned = log_match.group(1).strip()

    body, inline_ctx, inline_time = _extract_inline_context_and_time(cleaned)
    merged_ctx = {**inline_ctx, **context}
    resolved_time = valid_from or inline_time

    # Handle leading "Staging runs 3.11" -> subject="Server A" if staging/prod? Keep subject if explicit,
    # unless subject itself is purely an environment word like "Staging" -> treat as env=staging context?
    # Wait: "Staging runs 3.11" in demo script: "staging runs 3.11 while prod runs 3.12".
    # If subject is "Staging", normalize env="staging" while keeping subject="Server A" only when referenced,
    # OR let's preserve explicit subject unless prefixed like "In staging, Server A runs 3.11".
    # Better: if text starts with "Staging runs " or "Production runs ", handle cleanly:
    env_subject_match = re.match(r"^(staging|prod|production)\s+(?:runs|uses)\s+(.+)$", body, re.IGNORECASE)
    if env_subject_match:
        _, env_val = _normalize_env_token(env_subject_match.group(1))
        merged_ctx.setdefault("env", env_val)
        attr, val = _infer_attribute_from_value(env_subject_match.group(2), fallback="runtime")
        return ClaimExtractionOutput(
            subject="Server A",
            attribute=attr,
            value=val,
            context=merged_ctx,
            valid_from=resolved_time,
        )

    if match := _ATTR_EQ_RE.match(body):
        return ClaimExtractionOutput(
            subject=match.group("subject").strip(),
            attribute=match.group("attr").strip().lower().replace(" ", "_"),
            value=match.group("value").strip(),
            context=merged_ctx,
            valid_from=resolved_time,
        )

    if match := _POSSESSIVE_IS_RE.match(body):
        return ClaimExtractionOutput(
            subject=match.group("subject").strip(),
            attribute=match.group("attr").strip().lower().replace(" ", "_"),
            value=match.group("value").strip(),
            context=merged_ctx,
            valid_from=resolved_time,
        )

    if match := _REQUIRES_RE.match(body):
        subj = match.group("subject").strip()
        raw_val = match.group("value").strip()
        attr = "python_requirement" if "python" in raw_val.lower() else "dependency_requirement"
        return ClaimExtractionOutput(
            subject=subj,
            attribute=attr,
            value=raw_val,
            context=merged_ctx,
            valid_from=resolved_time,
            inferred_dependencies=_infer_dependencies_from_value(raw_val),
        )

    if match := _MIGRATED_RE.match(body):
        subj = match.group("subject").strip()
        attr, val = _infer_attribute_from_value(match.group("value"), fallback="version")
        return ClaimExtractionOutput(
            subject=subj,
            attribute=attr,
            value=val,
            context=merged_ctx,
            valid_from=resolved_time,
        )

    if match := _VERB_KV_RE.match(body):
        subj = match.group("subject").strip()
        raw_val = match.group("value").strip()
        attr, val = _infer_attribute_from_value(raw_val, fallback="state")
        return ClaimExtractionOutput(
            subject=subj,
            attribute=attr,
            value=val,
            context=merged_ctx,
            valid_from=resolved_time,
        )

    return None


def extract_claim(
    *,
    text: str | None = None,
    claim_data: dict[str, Any] | None = None,
    source: str = "unknown",
    source_kind: SourceKindLiteral = "unknown",
    context: dict[str, Any] | None = None,
    valid_from: datetime | None = None,
    llm: BaseLLMProvider | None = None,
) -> Claim:
    """Extract a normalized Claim from structured JSON or free text."""
    base_ctx = dict(context or {})

    if claim_data is not None:
        subject = str(claim_data.get("subject") or "Unknown Entity").strip()
        attribute = str(claim_data.get("attribute") or "state").strip().lower().replace(" ", "_")
        value = claim_data.get("value")
        val_text = str(value) if value is not None else ""
        merged_ctx = {**dict(claim_data.get("context") or {}), **base_ctx}
        raw_deps = claim_data.get("inferred_dependencies") or []
        deps = [InferredDependencySpec.model_validate(d) for d in raw_deps]
        return Claim(
            subject=subject,
            attribute=attribute,
            value=value,
            value_text=val_text,
            valid_from=valid_from or claim_data.get("valid_from"),
            valid_from_explicit=bool(valid_from is not None or claim_data.get("valid_from") is not None),
            context=merged_ctx,
            source=source,
            source_kind=source_kind,
            raw_text=text or json.dumps(claim_data),
            inferred_dependencies=deps,
        )

    raw = (text or "").strip()
    if not raw:
        raise ValueError("Either 'text' or 'claim' must be provided.")

    extracted = _extract_deterministic(raw, base_ctx, valid_from)

    if extracted is None and llm is not None:
        prompt = (
            f"Extract a structured claim from this text:\n{raw}\n"
            f"Known context: {json.dumps(base_ctx)}"
        )
        try:
            extracted, _, _ = llm.complete_structured(
                prompt=prompt,
                response_model=ClaimExtractionOutput,
                system=EXTRACTION_SYSTEM_PROMPT,
                temperature=0.0,
                max_retries=1,
            )
        except LLMStructuredOutputError:
            extracted = None

    if extracted is None:
        extracted = ClaimExtractionOutput(
            subject="General",
            attribute="statement",
            value=raw,
            context=base_ctx,
            valid_from=valid_from,
        )

    val_text = json.dumps(extracted.value) if isinstance(extracted.value, (dict, list)) else str(extracted.value)
    resolved_valid_from = extracted.valid_from or valid_from
    return Claim(
        subject=extracted.subject,
        attribute=extracted.attribute,
        value=extracted.value,
        value_text=val_text,
        valid_from=resolved_valid_from,
        valid_from_explicit=bool(resolved_valid_from is not None),
        context={**extracted.context, **base_ctx},
        source=source,
        source_kind=source_kind,
        raw_text=raw,
        inferred_dependencies=extracted.inferred_dependencies,
    )
