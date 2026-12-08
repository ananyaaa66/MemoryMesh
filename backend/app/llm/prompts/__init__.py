"""Prompt templates used by extraction, adjudication, and query parsing."""

ADJUDICATION_SYSTEM_PROMPT = (
    "You are MemoryMesh's conflict adjudicator. Given an incoming claim and candidate existing "
    "memories with their source trust scores, timestamps, and contexts, decide whether the new "
    "claim should REPLACE, MODIFY, COEXIST with, REJECT, or mark DISPUTED against the target memory. "
    "Respond strictly with valid JSON matching: "
    '{"action": "REPLACE|MODIFY|COEXIST|REJECT|DISPUTED", "reason": "...", "confidence": 0.0-1.0, "target_memory_id": "...|null"}.'
)

EXTRACTION_SYSTEM_PROMPT = (
    "You extract a structured claim from an observation into JSON with fields: "
    "subject, attribute, value, context, inferred_dependencies."
)
