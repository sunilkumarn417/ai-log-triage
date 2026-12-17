"""Group failures that share symptoms (exception type, rule id, file stem)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Dict, List

from app.schemas import FailureFact


def _exception_key(message: str, stack: str) -> str:
    blob = f"{message}\n{stack}"
    m = re.search(r"([A-Za-z_][\w\.]*Error|[A-Za-z_][\w\.]*Exception)", blob)
    return m.group(1) if m else "unknown"


def correlate(facts: List[FailureFact]) -> Dict[str, List[str]]:
    """Return correlation_id -> list of test_case names."""
    groups: Dict[str, List[str]] = defaultdict(list)
    for fact in facts:
        if fact.rule_hits:
            key = f"rule:{fact.rule_hits[0].id}"
        else:
            key = f"exc:{_exception_key(fact.message, fact.stack_trace)}"
        if fact.test_case not in groups[key]:
            groups[key].append(fact.test_case)
    # Keep only groups with >1 member for report clarity; still return all
    return dict(groups)
