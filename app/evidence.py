"""Build bounded evidence payloads for the LLM — never whole multi-MB logs."""

from __future__ import annotations

from typing import Any, Dict, List

from app.schemas import FailureFact


def fact_to_evidence_payload(fact: FailureFact, max_chars: int = 3500) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "test_case": fact.test_case,
        "status": fact.status,
        "message": fact.message,
        "file": fact.file,
        "line": fact.line,
        "classification_from_rules": fact.classification,
        "rule_hits": [h.to_dict() for h in fact.rule_hits],
        "stack_trace": fact.stack_trace[-1500:] if fact.stack_trace else "",
        "context_before": fact.context_before[-8:],
        "context_after": fact.context_after[:12],
        "related_files": fact.related_files,
    }
    # Truncate serialized-ish representation
    text = str(payload)
    if len(text) > max_chars:
        payload["stack_trace"] = (payload.get("stack_trace") or "")[:800]
        payload["context_before"] = payload["context_before"][-4:]
        payload["context_after"] = payload["context_after"][:6]
        payload["_truncated"] = True
    return payload


def build_evidence_list(
    facts: List[FailureFact], max_chars: int = 3500, limit: int = 25
) -> List[Dict[str, Any]]:
    return [fact_to_evidence_payload(f, max_chars) for f in facts[:limit]]
