"""Generic ERROR / exception extraction from plain text logs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import List

from app.log_reader import rel_path
from app.schemas import FailureFact

ERROR_RE = re.compile(
    r"(?i)\b(ERROR|CRITICAL|FATAL|Exception|Traceback \(most recent call last\))\b"
)
TIMEOUT_RE = re.compile(r"(?i)timed?\s*out|TimeoutError")


def _extract_traceback(lines: List[str], start: int) -> str:
    buf = [lines[start]]
    i = start + 1
    while i < len(lines) and (
        lines[i].startswith(" ")
        or lines[i].startswith("\t")
        or lines[i].startswith("File ")
        or re.match(r"^\w+(Error|Exception|Exit):", lines[i])
    ):
        buf.append(lines[i])
        i += 1
        if i - start > 80:
            break
    return "\n".join(buf)


def parse_generic_log(
    path: Path,
    root: Path,
    context_before: int = 8,
    context_after: int = 12,
) -> List[FailureFact]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    rel = rel_path(path, root)
    facts: List[FailureFact] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if "Traceback (most recent call last)" in line:
            tb = _extract_traceback(lines, i)
            end = i + tb.count("\n")
            msg = lines[end] if end < len(lines) else line
            facts.append(
                FailureFact(
                    test_case=path.stem,
                    status="Failed",
                    message=msg.strip()[:500],
                    file=rel,
                    line=i + 1,
                    stack_trace=tb,
                    context_before=lines[max(0, i - context_before) : i],
                    context_after=lines[end + 1 : end + 1 + context_after],
                    related_files=[rel],
                )
            )
            i = end + 1
            continue
        if ERROR_RE.search(line) or TIMEOUT_RE.search(line):
            # Skip noisy DEBUG lines that only mention the word error in passing
            if re.search(r"(?i)^\s*DEBUG\b", line) and "Traceback" not in line:
                i += 1
                continue
            facts.append(
                FailureFact(
                    test_case=path.stem,
                    status="Failed",
                    message=line.strip()[:500],
                    file=rel,
                    line=i + 1,
                    stack_trace="",
                    context_before=lines[max(0, i - context_before) : i],
                    context_after=lines[i + 1 : i + 1 + context_after],
                    related_files=[rel],
                )
            )
        i += 1
    return facts
