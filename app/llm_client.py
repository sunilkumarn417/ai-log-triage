"""Ollama client — real inference only. No mock diagnoses."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

import requests
from jsonschema import ValidationError, validate

from app.schemas import (
    LLM_DIAGNOSIS_SCHEMA,
    Diagnosis,
    EvidenceLine,
    FailureFact,
    LikelyCause,
)

SYSTEM_PROMPT = """You are a test-log triage assistant for storage QE.
You receive OBSERVED FACTS extracted by deterministic parsers and YAML rules.
Respond with a single JSON object only (no markdown fences) matching this shape:
{
  "test_case": "...",
  "classification": "product_critical|product_defect|infrastructure|network|configuration|test_code|timeout|environment|unknown",
  "summary": "...",
  "likely_causes": [{"cause":"...","confidence":"low|medium|high","reason":"..."}],
  "evidence": [{"file":"...","line":0,"excerpt":"..."}],
  "recommended_checks": ["..."],
  "limitations": ["..."]
}
Rules:
- Distinguish observed facts from hypotheses.
- If rule_hits include severity critical, classification MUST remain product_critical
  (or the rule classification) — do not downgrade Critical to infrastructure/test_code.
- Do not invent log lines that were not provided.
- Prefer limitations when daemon/cluster logs are missing.
"""


class LLMUnavailableError(RuntimeError):
    """Raised when Ollama cannot be reached or the model is missing."""


def _ollama_host(cfg: Dict[str, Any]) -> str:
    env_key = cfg.get("host_env", "OLLAMA_HOST")
    return os.environ.get(env_key) or cfg.get("default_host", "http://127.0.0.1:11434")


def _ollama_model(cfg: Dict[str, Any]) -> str:
    env_key = cfg.get("model_env", "OLLAMA_MODEL")
    return os.environ.get(env_key) or cfg.get("default_model", "qwen2.5:0.5b")


def check_ollama(cfg: Dict[str, Any]) -> None:
    host = _ollama_host(cfg).rstrip("/")
    model = _ollama_model(cfg)
    try:
        tags = requests.get(f"{host}/api/tags", timeout=10)
        tags.raise_for_status()
    except requests.RequestException as exc:
        raise LLMUnavailableError(
            f"Cannot reach Ollama at {host}: {exc}. "
            "Start Ollama or pass --no-llm for facts+rules only."
        ) from exc
    names = {m.get("name") for m in tags.json().get("models", [])}
    # allow tag without digest; ollama may list "qwen2.5:0.5b"
    if model not in names and not any(str(n).startswith(model.split(":")[0]) for n in names):
        raise LLMUnavailableError(
            f"Model '{model}' not found in Ollama at {host}. "
            f"Available: {sorted(names) or 'none'}. "
            f"Run: ollama pull {model}"
        )


def _extract_json(text: str) -> Dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            raise
        return json.loads(m.group(0))


def _to_diagnosis(data: Dict[str, Any], fact: FailureFact) -> Diagnosis:
    causes = [
        LikelyCause(
            cause=str(c.get("cause", "")),
            confidence=str(c.get("confidence", "low")),
            reason=str(c.get("reason", "")),
        )
        for c in data.get("likely_causes", [])
        if isinstance(c, dict)
    ]
    evidence = [
        EvidenceLine(
            file=str(e.get("file", fact.file)),
            line=int(e.get("line", fact.line) or 0),
            excerpt=str(e.get("excerpt", ""))[:500],
        )
        for e in data.get("evidence", [])
        if isinstance(e, dict)
    ]
    classification = str(data.get("classification", "unknown"))
    # Critical rule hits cannot be downgraded by the model
    critical_hits = [h for h in fact.rule_hits if h.severity == "critical"]
    if critical_hits:
        classification = critical_hits[0].classification
    elif fact.classification and fact.classification_source == "rules":
        # Keep rule classification for high severity as well when model drifts
        if any(h.severity in {"critical", "high"} for h in fact.rule_hits):
            classification = fact.classification

    return Diagnosis(
        test_case=str(data.get("test_case") or fact.test_case),
        classification=classification,
        summary=str(data.get("summary", "")),
        likely_causes=causes,
        evidence=evidence or [
            EvidenceLine(file=fact.file, line=fact.line, excerpt=fact.message[:240])
        ],
        recommended_checks=[str(x) for x in data.get("recommended_checks", [])],
        limitations=[str(x) for x in data.get("limitations", [])],
        llm_status="ok",
        source="llm",
    )


def diagnose_failure(
    fact: FailureFact,
    evidence_payload: Dict[str, Any],
    cfg: Dict[str, Any],
) -> Diagnosis:
    host = _ollama_host(cfg).rstrip("/")
    model = _ollama_model(cfg)
    timeout = int(cfg.get("timeout_seconds", 180))
    temperature = float(cfg.get("temperature", 0.1))

    user_content = (
        "Diagnose this failure using only the evidence JSON below.\n"
        + json.dumps(evidence_payload, indent=2)
    )
    body = {
        "model": model,
        "stream": False,
        "format": "json",
        "options": {"temperature": temperature},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    }

    last_error: Optional[Exception] = None
    for attempt in range(2):
        try:
            resp = requests.post(
                f"{host}/api/chat", json=body, timeout=timeout
            )
            resp.raise_for_status()
            content = resp.json().get("message", {}).get("content", "")
            data = _extract_json(content)
            validate(instance=data, schema=LLM_DIAGNOSIS_SCHEMA)
            return _to_diagnosis(data, fact)
        except (requests.RequestException, json.JSONDecodeError, ValidationError, ValueError) as exc:
            last_error = exc
            # One repair pass: ask again with stricter reminder
            body["messages"] = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": user_content
                    + "\n\nPrevious response was invalid JSON/schema. "
                    "Return ONLY a valid JSON object.",
                },
            ]
            if attempt == 0:
                continue
            break

    return Diagnosis(
        test_case=fact.test_case,
        classification=fact.classification or "unknown",
        summary="LLM diagnosis failed; showing parser/rule facts only.",
        likely_causes=[],
        evidence=[
            EvidenceLine(file=fact.file, line=fact.line, excerpt=fact.message[:240])
        ],
        recommended_checks=[
            "Inspect the cited log file and line.",
            "Re-run with a larger model if diagnosis is needed.",
        ],
        limitations=[
            f"LLM error: {last_error}",
            "Do not treat this stub as a root-cause analysis.",
        ],
        llm_status="failed",
        source="llm",
    )


def rules_only_diagnosis(fact: FailureFact) -> Diagnosis:
    hits = fact.rule_hits
    summary = fact.message
    if hits:
        summary = (
            f"Rules matched: {', '.join(h.id for h in hits)}. "
            f"Observed: {fact.message}"
        )
    checks = [
        "Open the cited log file at the listed line.",
        "Confirm whether cluster/daemon logs were included in the input directory.",
    ]
    if any(h.severity == "critical" for h in hits):
        checks.insert(
            0,
            "Treat as product-critical until proven otherwise (crash/assert/coredump/OOM).",
        )
    return Diagnosis(
        test_case=fact.test_case,
        classification=fact.classification or "unknown",
        summary=summary[:500],
        likely_causes=[
            LikelyCause(
                cause=h.description or h.id,
                confidence="high" if h.severity == "critical" else "medium",
                reason=f"Rule {h.id} matched evidence.",
            )
            for h in hits[:5]
        ],
        evidence=[
            EvidenceLine(file=fact.file, line=fact.line, excerpt=fact.message[:240])
        ]
        + [h.evidence for h in hits[:3]],
        recommended_checks=checks,
        limitations=[
            "LLM skipped (--no-llm or unavailable). Classification from rules/parsers only."
        ],
        llm_status="skipped",
        source="rules_only",
    )
