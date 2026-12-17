"""Pytest-oriented parser wrapper."""

from __future__ import annotations

from pathlib import Path
from typing import List

from app.parsers.cephci_parser import parse_pytest_style
from app.schemas import FailureFact


def parse_pytest_dir(
    input_dir: Path,
    context_before: int = 8,
    context_after: int = 12,
) -> List[FailureFact]:
    return parse_pytest_style(input_dir, context_before, context_after)
