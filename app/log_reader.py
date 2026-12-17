"""Discover and read log files from a run directory."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

LOG_SUFFIXES = {".log", ".err", ".txt", ".out"}
SKIP_DIR_NAMES = {".git", "__pycache__", "sosreports", "ceph_coredumps"}


def iter_log_files(input_dir: Path) -> List[Path]:
    files: List[Path] = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIR_NAMES for part in path.parts):
            continue
        if path.suffix.lower() in LOG_SUFFIXES or path.name in {
            "xunit.xml",
            "run_summary.json",
            "post_test_triage_summary.json",
        }:
            files.append(path)
    return files


def read_text_lines(path: Path, max_bytes: int = 50_000_000) -> List[str]:
    data = path.read_bytes()
    if len(data) > max_bytes:
        data = data[-max_bytes:]
    text = data.decode("utf-8", errors="replace")
    return text.splitlines()


def rel_path(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def load_json_if_present(path: Path) -> Optional[Dict]:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def find_named(input_dir: Path, name: str) -> Optional[Path]:
    direct = input_dir / name
    if direct.is_file():
        return direct
    matches = list(input_dir.rglob(name))
    return matches[0] if matches else None


def pair_log_and_err(files: Iterable[Path]) -> Dict[str, Tuple[Optional[Path], Optional[Path]]]:
    """Group basename -> (.log, .err) when present."""
    grouped: Dict[str, Dict[str, Path]] = {}
    for path in files:
        if path.suffix.lower() not in {".log", ".err"}:
            continue
        stem = path.stem
        grouped.setdefault(stem, {})[path.suffix.lower()] = path
    result: Dict[str, Tuple[Optional[Path], Optional[Path]]] = {}
    for stem, parts in grouped.items():
        result[stem] = (parts.get(".log"), parts.get(".err"))
    return result
