"""Parse CephCI run.py style logs and optional summary JSON / xUnit."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Set

from app.log_reader import find_named, load_json_if_present, pair_log_and_err, rel_path
from app.parsers.generic_parser import parse_generic_log
from app.schemas import FailureFact

# run.py logs: "Test <module 'pkg.mod' from '/path/file.py'> failed"
# also: "Test tests.rados.foo passed"
TEST_STATUS_RE = re.compile(
    r"Test\s+(?P<mod>.+?)\s+(?P<status>passed|failed|Skipped)\s*$",
    re.IGNORECASE,
)
# Explicit functional failure lines inside a TC module
TC_FAILED_RE = re.compile(
    r"(?i)\bERROR\b.*\bfailed:\s*(?P<msg>.+)$"
)
STATUS_LINE_RE = re.compile(
    r"(?P<name>.+?)\s+(?P<status>Pass|Failed|Skipped)\b"
)


def _traceback_near(lines: List[str], around: int, window: int = 120) -> str:
    start = max(0, around - window)
    chunk = lines[start : around + 1]
    for idx in range(len(chunk) - 1, -1, -1):
        if "Traceback (most recent call last)" in chunk[idx]:
            return "\n".join(chunk[idx:])
    return ""


def _error_message(lines: List[str], around: int) -> str:
    for j in range(around, max(-1, around - 40), -1):
        line = lines[j]
        if re.search(r"(?i)\b(ERROR|CRITICAL|Exception|Error:)\b", line):
            return line.strip()[:500]
    return lines[around].strip()[:500]


def parse_cephci_run_dir(
    input_dir: Path,
    context_before: int = 8,
    context_after: int = 12,
) -> List[FailureFact]:
    facts: List[FailureFact] = []
    seen: Set[str] = set()

    # 1) Layer A summary if present
    summary_path = find_named(input_dir, "post_test_triage_summary.json")
    summary = load_json_if_present(summary_path) if summary_path else None
    if isinstance(summary, dict):
        for item in summary.get("findings", summary.get("tests", [])):
            if not isinstance(item, dict):
                continue
            name = item.get("test_case") or item.get("name") or "unknown"
            msg = item.get("message") or item.get("err_msg") or str(item)
            key = f"summary:{name}:{msg[:80]}"
            if key in seen:
                continue
            seen.add(key)
            facts.append(
                FailureFact(
                    test_case=str(name),
                    status="Failed",
                    message=str(msg)[:500],
                    file=rel_path(summary_path, input_dir),
                    line=0,
                    stack_trace=str(item.get("detail", "")),
                    related_files=[rel_path(summary_path, input_dir)],
                    classification="product_critical"
                    if item.get("severity") == "critical"
                    or "post_test_triage" in str(item)
                    else None,
                    classification_source="rules"
                    if item.get("severity") == "critical"
                    else None,
                )
            )

    # 2) xUnit if present
    xunit = find_named(input_dir, "xunit.xml")
    if xunit:
        facts.extend(_parse_xunit(xunit, input_dir, seen))

    # 3) Per-test .log / .err pairs
    all_logs = [
        p
        for p in input_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".log", ".err"}
    ]
    pairs = pair_log_and_err(all_logs)
    for stem, (log_path, err_path) in pairs.items():
        primary = err_path or log_path
        if primary is None:
            continue
        # Prefer .log for CephCI (status + ERROR live there); fall back to .err
        scan_paths = [p for p in (log_path, err_path) if p is not None]
        failed_here = False
        for primary in scan_paths:
            lines = primary.read_text(encoding="utf-8", errors="replace").splitlines()
            for i, line in enumerate(lines):
                m = TEST_STATUS_RE.search(line.strip())
                if m and m.group("status").lower() == "failed":
                    failed_here = True
                    msg = _error_message(lines, i)
                    tb = _traceback_near(lines, i)
                    key = f"{stem}:status:{i}:{msg[:60]}"
                    if key in seen:
                        continue
                    seen.add(key)
                    facts.append(
                        FailureFact(
                            test_case=stem,
                            status="Failed",
                            message=msg,
                            file=rel_path(primary, input_dir),
                            line=i + 1,
                            stack_trace=tb,
                            context_before=lines[max(0, i - context_before) : i],
                            context_after=lines[i + 1 : i + 1 + context_after],
                            related_files=[
                                rel_path(p, input_dir) for p in scan_paths
                            ],
                        )
                    )
                tf = TC_FAILED_RE.search(line)
                if tf:
                    failed_here = True
                    msg = line.strip()[:500]
                    key = f"{stem}:tcfail:{i}:{msg[:60]}"
                    if key in seen:
                        continue
                    seen.add(key)
                    facts.append(
                        FailureFact(
                            test_case=stem,
                            status="Failed",
                            message=msg,
                            file=rel_path(primary, input_dir),
                            line=i + 1,
                            stack_trace=_traceback_near(lines, i),
                            context_before=lines[max(0, i - context_before) : i],
                            context_after=lines[i + 1 : i + 1 + context_after],
                            related_files=[
                                rel_path(p, input_dir) for p in scan_paths
                            ],
                        )
                    )
        # If .err has content but no explicit failure markers, treat ERROR/traceback
        if not failed_here and err_path is not None:
            for fact in parse_generic_log(
                err_path, input_dir, context_before, context_after
            ):
                fact.test_case = stem
                key = f"{fact.file}:{fact.line}:{fact.message[:60]}"
                if key in seen:
                    continue
                seen.add(key)
                facts.append(fact)

    # 4) Startup / console combined logs
    for name in ("startup.log", "run.log", "console.log", "jenkins.log"):
        path = find_named(input_dir, name)
        if not path:
            continue
        for fact in parse_generic_log(path, input_dir, context_before, context_after):
            key = f"{fact.file}:{fact.line}:{fact.message[:60]}"
            if key in seen:
                continue
            # Prefer status lines that mention Failed
            if not re.search(r"(?i)fail|error|traceback|exception|timeout", fact.message):
                continue
            seen.add(key)
            facts.append(fact)

    return facts


def _parse_xunit(path: Path, root: Path, seen: Set[str]) -> List[FailureFact]:
    facts: List[FailureFact] = []
    try:
        tree = ET.parse(path)
    except ET.ParseError:
        return facts
    rel = rel_path(path, root)
    for case in tree.iter("testcase"):
        name = case.attrib.get("name") or case.attrib.get("classname") or "unknown"
        failure = case.find("failure")
        error = case.find("error")
        node = failure if failure is not None else error
        if node is None:
            continue
        msg = node.attrib.get("message") or (node.text or "").strip().splitlines()[:1]
        if isinstance(msg, list):
            msg = msg[0] if msg else "failed"
        text = (node.text or "").strip()
        key = f"xunit:{name}:{str(msg)[:60]}"
        if key in seen:
            continue
        seen.add(key)
        facts.append(
            FailureFact(
                test_case=str(name),
                status="Failed",
                message=str(msg)[:500],
                file=rel,
                line=0,
                stack_trace=text[:4000],
                related_files=[rel],
            )
        )
    return facts


def parse_pytest_style(
    input_dir: Path,
    context_before: int = 8,
    context_after: int = 12,
) -> List[FailureFact]:
    """Lightweight pytest FAILED detection across .log/.txt files."""
    failed_re = re.compile(r"FAILED\s+(?P<nodeid>\S+)")
    facts: List[FailureFact] = []
    seen: Set[str] = set()
    for path in input_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {".log", ".txt", ".out"}:
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        rel = rel_path(path, input_dir)
        for i, line in enumerate(lines):
            m = failed_re.search(line)
            if not m:
                continue
            key = f"pytest:{m.group('nodeid')}:{i}"
            if key in seen:
                continue
            seen.add(key)
            facts.append(
                FailureFact(
                    test_case=m.group("nodeid"),
                    status="Failed",
                    message=line.strip()[:500],
                    file=rel,
                    line=i + 1,
                    stack_trace=_traceback_near(lines, i),
                    context_before=lines[max(0, i - context_before) : i],
                    context_after=lines[i + 1 : i + 1 + context_after],
                    related_files=[rel],
                )
            )
    return facts
