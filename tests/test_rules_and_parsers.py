"""Unit tests for parsers and rules (no LLM)."""

from pathlib import Path

from app.parsers.cephci_parser import parse_cephci_run_dir
from app.rules_engine import apply_rules, load_rules
from app.schemas import FailureFact


def test_cephci_failed_line_and_crash_rule(tmp_path: Path):
    run = tmp_path / "run"
    run.mkdir()
    log = run / "test_osd_ops.log"
    log.write_text(
        "\n".join(
            [
                "INFO Starting test",
                "ERROR !!!ERROR: Crash exists in the cluster",
                "ERROR SIGSEGV in osd.0",
                "Test <module 'tests.rados.test_osd_ops' from '/tmp/test_osd_ops.py'> failed",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    facts = parse_cephci_run_dir(run)
    assert facts, "expected at least one failure fact"
    rules = load_rules(Path(__file__).resolve().parents[1] / "config" / "rules")
    facts = apply_rules(facts, rules)
    assert any(f.rule_hits for f in facts), facts
    assert any(
        h.severity == "critical" for f in facts for h in f.rule_hits
    ), [f.rule_hits for f in facts]


def test_critical_classification_from_rules():
    fact = FailureFact(
        test_case="t",
        status="Failed",
        message="ceph_assert failed in OSD",
        file="a.log",
        line=10,
    )
    rules = load_rules(Path(__file__).resolve().parents[1] / "config" / "rules")
    apply_rules([fact], rules)
    assert fact.classification == "product_critical"
    assert fact.classification_source == "rules"
