"""CLI entrypoint for the AI log triage container/service."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import click
import yaml

from app.correlation import correlate
from app.evidence import build_evidence_list
from app.llm_client import (
    LLMUnavailableError,
    check_ollama,
    diagnose_failure,
    rules_only_diagnosis,
)
from app.parsers.cephci_parser import parse_cephci_run_dir, parse_pytest_style
from app.parsers.generic_parser import parse_generic_log
from app.report import write_reports
from app.rules_engine import apply_rules, load_rules, rules_summary
from app.schemas import Diagnosis, FailureFact


def _app_root() -> Path:
    return Path(__file__).resolve().parent.parent


def load_config(config_path: Optional[Path]) -> Dict[str, Any]:
    path = config_path or Path(
        __import__("os").environ.get("TRIAGE_CONFIG", _app_root() / "config" / "triage.yaml")
    )
    if not path.is_file():
        raise click.ClickException(f"Config not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    data["_config_path"] = str(path)
    data["_config_dir"] = str(path.parent)
    return data


def collect_facts(
    input_dir: Path,
    framework: str,
    cfg: Dict[str, Any],
) -> List[FailureFact]:
    before = int(cfg.get("context_before", 8))
    after = int(cfg.get("context_after", 12))
    facts: List[FailureFact] = []

    if framework in {"cephci", "auto"}:
        facts.extend(parse_cephci_run_dir(input_dir, before, after))
    if framework in {"pytest", "auto"}:
        facts.extend(parse_pytest_style(input_dir, before, after))
    if framework == "generic":
        for path in sorted(input_dir.rglob("*")):
            if path.is_file() and path.suffix.lower() in {".log", ".err", ".txt", ".out"}:
                facts.extend(parse_generic_log(path, input_dir, before, after))

    # Deduplicate by file:line:message prefix
    seen = set()
    unique: List[FailureFact] = []
    for fact in facts:
        key = (fact.file, fact.line, fact.message[:120], fact.test_case)
        if key in seen:
            continue
        seen.add(key)
        unique.append(fact)
    return unique


@click.group()
def cli() -> None:
    """CephCI / generic test log triage (rules + optional local LLM)."""


@cli.command("triage")
@click.option(
    "--input",
    "input_dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    required=True,
    help="Directory containing real test logs (CephCI run_dir, etc.).",
)
@click.option(
    "--output",
    "output_dir",
    type=click.Path(file_okay=False, path_type=Path),
    required=True,
    help="Directory for report.html / report.json / evidence/.",
)
@click.option(
    "--framework",
    type=click.Choice(["cephci", "pytest", "generic", "auto"], case_sensitive=False),
    default="cephci",
    show_default=True,
)
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    default=None,
)
@click.option(
    "--no-llm",
    is_flag=True,
    default=False,
    help="Facts + YAML rules only (no Ollama). Useful to validate rules on real logs.",
)
@click.option(
    "--rules-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=None,
    help="Override rules directory (default: config/rules).",
)
def triage_cmd(
    input_dir: Path,
    output_dir: Path,
    framework: str,
    config_path: Optional[Path],
    no_llm: bool,
    rules_dir: Optional[Path],
) -> None:
    """Parse logs, apply rules, optionally call Ollama, write HTML+JSON report."""
    cfg = load_config(config_path)
    config_dir = Path(cfg["_config_dir"])
    rdir = rules_dir or (config_dir / cfg.get("rules_dir", "rules"))
    templates_dir = _app_root() / "templates"

    click.echo(f"Input:  {input_dir}")
    click.echo(f"Output: {output_dir}")
    click.echo(f"Rules:  {rdir}")
    click.echo(f"Framework: {framework}")

    facts = collect_facts(input_dir, framework.lower(), cfg)
    rules = load_rules(rdir)
    facts = apply_rules(facts, rules)
    correlations = correlate(facts)
    rule_counts = rules_summary(facts)

    click.echo(f"Failures extracted: {len(facts)}")
    click.echo(f"Rules loaded: {len(rules)}")
    if rule_counts:
        click.echo(f"Rule hits: {rule_counts}")

    ollama_cfg = cfg.get("ollama", {})
    diagnoses: List[Diagnosis] = []
    llm_mode = "disabled"

    if no_llm:
        llm_mode = "no-llm"
        diagnoses = [rules_only_diagnosis(f) for f in facts]
    else:
        try:
            check_ollama(ollama_cfg)
            llm_mode = "ollama"
            payloads = build_evidence_list(
                facts,
                max_chars=int(cfg.get("max_evidence_chars", 3500)),
                limit=int(cfg.get("max_failures_for_llm", 25)),
            )
            for fact, payload in zip(facts, payloads):
                click.echo(f"LLM diagnose: {fact.test_case}")
                diagnoses.append(diagnose_failure(fact, payload, ollama_cfg))
            # If more facts than LLM limit, rules-only for the rest
            for fact in facts[len(payloads) :]:
                diagnoses.append(rules_only_diagnosis(fact))
        except LLMUnavailableError as exc:
            raise click.ClickException(str(exc)) from exc

    html_path = write_reports(
        output_dir=output_dir,
        input_dir=input_dir,
        facts=facts,
        diagnoses=diagnoses,
        correlations=correlations,
        rule_counts=rule_counts,
        meta={
            "framework": framework,
            "llm_mode": llm_mode,
            "config": cfg.get("_config_path"),
            "rules_dir": str(rdir),
        },
        templates_dir=templates_dir,
    )
    click.echo(f"Wrote {html_path}")
    click.echo(f"Wrote {output_dir / 'report.json'}")


@cli.command("version")
def version_cmd() -> None:
    click.echo("cephci-ai-log-triage 0.1.0-poc")


def main(argv: Optional[List[str]] = None) -> None:
    cli.main(args=argv, prog_name="ai-log-triage")


if __name__ == "__main__":
    main()
