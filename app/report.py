"""Write HTML + JSON triage reports."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.schemas import Diagnosis, FailureFact


def write_reports(
    output_dir: Path,
    input_dir: Path,
    facts: List[FailureFact],
    diagnoses: List[Diagnosis],
    correlations: Dict[str, List[str]],
    rule_counts: Dict[str, int],
    meta: Dict[str, Any],
    templates_dir: Path,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir = output_dir / "evidence"
    evidence_dir.mkdir(exist_ok=True)

    for idx, fact in enumerate(facts):
        (evidence_dir / f"{idx:03d}_{_safe(fact.test_case)}.json").write_text(
            json.dumps(fact.to_dict(), indent=2), encoding="utf-8"
        )

    report: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "input_dir": str(input_dir),
        "meta": meta,
        "summary": {
            "failure_count": len(facts),
            "critical_rule_hits": sum(
                1
                for f in facts
                for h in f.rule_hits
                if h.severity == "critical"
            ),
            "rule_counts": rule_counts,
            "llm_mode": meta.get("llm_mode"),
        },
        "correlations": correlations,
        "failures": [f.to_dict() for f in facts],
        "diagnoses": [d.to_dict() for d in diagnoses],
        "reading_order": [
            "1. Observed facts (parsers) — trust these first",
            "2. Rule hits — deterministic Critical/high tags",
            "3. AI diagnosis — advisory hypotheses only",
        ],
    }

    json_path = output_dir / "report.json"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    html = env.get_template("report.html.j2").render(report=report)
    html_path = output_dir / "report.html"
    html_path.write_text(html, encoding="utf-8")
    return html_path


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-._" else "_" for c in name)[:80]
