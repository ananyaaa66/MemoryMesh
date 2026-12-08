"""Entity alias resolution and provenance source lookup/creation."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SOURCE_TRUST_DEFAULTS, Entity, Source, SourceKind


def normalize_token(text: str) -> str:
    """Normalize an entity name or alias for fuzzy-exact matching."""
    return re.sub(r"[\s_\-]+", " ", text.strip().lower()).strip()


def infer_entity_type(name: str) -> str:
    """Heuristically infer an entity type from its name."""
    lower = name.lower()
    if any(k in lower for k in ("server", "host", "node", "vm", "cluster", "staging", "prod")):
        return "server"
    if any(k in lower for k in ("db", "database", "postgres", "mysql", "redis", "mongo")):
        return "database"
    if any(k in lower for k in ("script", "deploy", "pipeline", "job", "cron", "ci")):
        return "script"
    if any(k in lower for k in ("service", "api", "auth", "gateway", "worker")):
        return "service"
    return "concept"


def resolve_or_create_entity(
    session: Session,
    subject: str,
    entity_type: str | None = None,
) -> tuple[Entity, bool]:
    """Find an entity by canonical name or alias, or create a new one.

    Returns `(entity, created)`.
    """
    target_norm = normalize_token(subject)
    if not target_norm:
        target_norm = "unknown"

    entities = list(session.scalars(select(Entity)).all())
    for ent in entities:
        if normalize_token(ent.name) == target_norm:
            return ent, False
        for alias in ent.aliases or []:
            if normalize_token(str(alias)) == target_norm:
                return ent, False

    canonical_name = subject.strip() or "Unknown Entity"
    slug_alias = canonical_name.lower().replace(" ", "-")
    aliases = [slug_alias] if slug_alias != canonical_name.lower() else []

    entity = Entity(
        name=canonical_name,
        type=entity_type or infer_entity_type(canonical_name),
        aliases=aliases,
    )
    session.add(entity)
    session.flush()
    return entity, True


def infer_source_kind(source_name: str, explicit_kind: str | None = None) -> str:
    """Resolve source kind from explicit input or source name keywords."""
    if explicit_kind and explicit_kind in SOURCE_TRUST_DEFAULTS:
        return explicit_kind

    lower = source_name.strip().lower()
    if lower in SOURCE_TRUST_DEFAULTS:
        return lower
    if any(k in lower for k in ("monitor", "prometheus", "datadog", "telemetry", "agent", "alert")):
        return SourceKind.MONITORING
    if any(k in lower for k in ("config", "terraform", "ansible", "helm", "yaml", "iac", "manifest")):
        return SourceKind.CONFIG
    if any(k in lower for k in ("doc", "runbook", "wiki", "readme", "manual", "spec")):
        return SourceKind.DOCUMENT
    if any(k in lower for k in ("engineer", "sre", "lead", "alice", "bob", "human", "dev", "admin")):
        return SourceKind.HUMAN
    if any(k in lower for k in ("chat", "slack", "discord", "teams", "message", "dm")):
        return SourceKind.CHAT
    return SourceKind.UNKNOWN


def resolve_or_create_source(
    session: Session,
    source_name: str,
    source_kind: str | None = None,
    source_trust: float | None = None,
) -> Source:
    """Resolve an existing provenance source or create one with default trust."""
    clean_name = source_name.strip() or "unknown"
    existing = session.scalar(select(Source).where(Source.name == clean_name))
    if existing is not None:
        return existing

    # Also match case-insensitively across existing sources
    all_sources = list(session.scalars(select(Source)).all())
    lower_name = clean_name.lower()
    for src in all_sources:
        if src.name.lower() == lower_name:
            return src
        if source_kind and src.kind == source_kind and lower_name == source_kind:
            return src

    resolved_kind = infer_source_kind(clean_name, source_kind)
    trust = source_trust if source_trust is not None else SOURCE_TRUST_DEFAULTS.get(resolved_kind, 0.40)
    src = Source(
        name=clean_name,
        kind=resolved_kind,
        trust=max(0.0, min(1.0, float(trust))),
    )
    session.add(src)
    session.flush()
    return src
