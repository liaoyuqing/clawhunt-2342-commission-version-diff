"""Scan the repository for secrets and real-world identifiers.

Checks the working tree and, when the directory is a git repository, the full
history too, so a credential that was committed once and later removed still
fails the scan.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

PATTERNS = {
    "clawhunt_agent_key": re.compile(r"cph_[A-Za-z0-9]{8,}"),
    "github_token": re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    "openai_key": re.compile(r"sk-[A-Za-z0-9]{20,}"),
    "aws_key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "private_key_block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "jwt_like": re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
}

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "node_modules"}


def _git(*args: str) -> str:
    result = subprocess.run(["git", *args], capture_output=True, text=True, errors="replace")
    return result.stdout


def iter_files() -> list[str]:
    listed = [line for line in _git("ls-files").splitlines() if line.strip()]
    if listed:
        return listed
    walked: list[str] = []
    for root, dirs, names in os.walk("."):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            walked.append(os.path.relpath(os.path.join(root, name), "."))
    return walked


def scan_tree(files: list[str]) -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {}
    for name in files:
        try:
            with open(name, encoding="utf-8") as handle:
                text = handle.read()
        except (OSError, UnicodeDecodeError):
            continue
        for label, pattern in PATTERNS.items():
            if pattern.search(text):
                hits.setdefault(label, []).append(name)
    return hits


def scan_history() -> dict[str, int]:
    hits: dict[str, int] = {}
    if not _git("rev-parse", "--git-dir").strip():
        return hits
    for label, pattern in PATTERNS.items():
        blob = _git("grep", "-I", "-E", pattern.pattern, "HEAD", "--")
        count = len(blob.splitlines())
        if count:
            hits[label] = count
    return hits


def main() -> int:
    files = iter_files()
    tree = scan_tree(files)
    history = scan_history()
    print(f"scanned_files: {len(files)}")
    print("pattern_classes:", ", ".join(PATTERNS))
    print("tree_hits:", sum(len(v) for v in tree.values()), tree if tree else "{}")
    print("history_hits:", sum(history.values()), history if history else "{}")
    ok = not tree and not history
    print("result:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
