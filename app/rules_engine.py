"""Deterministic YAML rule matching. Critical hits own classification."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Pattern, Tuple

import yaml

from app.schemas import SEVERITY_ORDER, EvidenceLine, FailureFact, RuleHit


@dataclass
class CompiledRule:
    id: str
    severity: str
    classification: str
    description: str
    patterns: List[Pattern[str]]


def load_rules(rules_dir: Path) -> List[CompiledRule]:
    rules: List[CompiledRule] = []
    if not rules_dir.is_dir():
        return rules
    for path in sorted(rules_dir.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for raw in data.get("rules", []):
            patterns = [
                re.compile(p) for p in raw.get("patterns", []) if isinstance(p, str)
            ]
            if not patterns:
                continue
            rules.append(
                CompiledRule(
                    id=str(raw["id"]),
                    severity=str(raw.get("severity", "medium")).lower(),
                    classification=str(raw.get("classification", "unknown")),
                    description=str(raw.get("description", "")),
                    patterns=patterns,
                )
            )
    return rules


def _scan_text(text: str, rules: List[CompiledRule]) -> List[Tuple[CompiledRule, str]]:
    hits: List[Tuple[CompiledRule, str]] = []
    for rule in rules:
        for pattern in rule.patterns:
            m = pattern.search(text)
            if m:
                excerpt = m.group(0)
                # Prefer a wider line-ish excerpt
                start = max(0, m.start() - 40)
                end = min(len(text), m.end() + 80)
                excerpt = text[start:end].replace("\n", " ").strip()[:240]
                hits.append((rule, excerpt))
                break
    return hits


def apply_rules(facts: List[FailureFact], rules: List[CompiledRule]) -> List[FailureFact]:
    for fact in facts:
        blob_parts = [
            fact.message,
            fact.stack_trace,
            "\n".join(fact.context_before),
            "\n".join(fact.context_after),
        ]
        blob = "\n".join(p for p in blob_parts if p)
        matched = _scan_text(blob, rules)
        rule_hits: List[RuleHit] = []
        for rule, excerpt in matched:
            rule_hits.append(
                RuleHit(
                    id=rule.id,
                    severity=rule.severity,
                    classification=rule.classification,
                    description=rule.description,
                    evidence=EvidenceLine(
                        file=fact.file, line=fact.line, excerpt=excerpt
                    ),
                )
            )
        fact.rule_hits = rule_hits
        if rule_hits:
            # Strongest severity wins classification
            best = sorted(
                rule_hits, key=lambda h: SEVERITY_ORDER.get(h.severity, 99)
            )[0]
            fact.classification = best.classification
            fact.classification_source = "rules"
        elif not fact.classification:
            fact.classification_source = fact.classification_source or "none"
    return facts


def rules_summary(facts: List[FailureFact]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for fact in facts:
        for hit in fact.rule_hits:
            counts[hit.id] = counts.get(hit.id, 0) + 1
    return counts
