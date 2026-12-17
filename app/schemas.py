"""Shared data shapes for triage facts, rule hits, and LLM diagnoses."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


@dataclass
class EvidenceLine:
    file: str
    line: int
    excerpt: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RuleHit:
    id: str
    severity: str
    classification: str
    description: str
    evidence: EvidenceLine

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "severity": self.severity,
            "classification": self.classification,
            "description": self.description,
            "evidence": self.evidence.to_dict(),
        }


@dataclass
class FailureFact:
    test_case: str
    status: str
    message: str
    file: str
    line: int
    stack_trace: str = ""
    context_before: List[str] = field(default_factory=list)
    context_after: List[str] = field(default_factory=list)
    related_files: List[str] = field(default_factory=list)
    rule_hits: List[RuleHit] = field(default_factory=list)
    classification: Optional[str] = None
    classification_source: Optional[str] = None  # rules | llm | none

    def to_dict(self) -> Dict[str, Any]:
        return {
            "test_case": self.test_case,
            "status": self.status,
            "message": self.message,
            "file": self.file,
            "line": self.line,
            "stack_trace": self.stack_trace,
            "context_before": self.context_before,
            "context_after": self.context_after,
            "related_files": self.related_files,
            "rule_hits": [h.to_dict() for h in self.rule_hits],
            "classification": self.classification,
            "classification_source": self.classification_source,
        }


@dataclass
class LikelyCause:
    cause: str
    confidence: str
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Diagnosis:
    test_case: str
    classification: str
    summary: str
    likely_causes: List[LikelyCause] = field(default_factory=list)
    evidence: List[EvidenceLine] = field(default_factory=list)
    recommended_checks: List[str] = field(default_factory=list)
    limitations: List[str] = field(default_factory=list)
    llm_status: str = "ok"  # ok | skipped | failed
    source: str = "llm"  # llm | rules_only

    def to_dict(self) -> Dict[str, Any]:
        return {
            "test_case": self.test_case,
            "classification": self.classification,
            "summary": self.summary,
            "likely_causes": [c.to_dict() for c in self.likely_causes],
            "evidence": [e.to_dict() for e in self.evidence],
            "recommended_checks": self.recommended_checks,
            "limitations": self.limitations,
            "llm_status": self.llm_status,
            "source": self.source,
        }


LLM_DIAGNOSIS_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "required": [
        "test_case",
        "classification",
        "summary",
        "likely_causes",
        "evidence",
        "recommended_checks",
        "limitations",
    ],
    "properties": {
        "test_case": {"type": "string"},
        "classification": {"type": "string"},
        "summary": {"type": "string"},
        "likely_causes": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["cause", "confidence", "reason"],
                "properties": {
                    "cause": {"type": "string"},
                    "confidence": {"type": "string"},
                    "reason": {"type": "string"},
                },
            },
        },
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["file", "line", "excerpt"],
                "properties": {
                    "file": {"type": "string"},
                    "line": {"type": "integer"},
                    "excerpt": {"type": "string"},
                },
            },
        },
        "recommended_checks": {"type": "array", "items": {"type": "string"}},
        "limitations": {"type": "array", "items": {"type": "string"}},
    },
    "additionalProperties": True,
}
