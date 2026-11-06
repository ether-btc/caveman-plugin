#!/usr/bin/env python3
"""Measure what the caveman stop-word compressor actually saves, before deciding its fate.

Pre-registered decision rule (written before the run):
  rebuild as a pure-Python plugin  if mean saving >= 10% on prose AND >= 5% on tool output
  retire                           otherwise

Token estimate: characters/4 (a consistent estimator, not a tokenizer claim).
Run: python3 measurement.py
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).parent
WIKI = pathlib.Path("/home/hermes-pi/wiki")

spec = importlib.util.spec_from_file_location("cav", HERE / "__init__.py")
assert spec is not None and spec.loader is not None
cav = importlib.util.module_from_spec(spec)
sys.modules["cav"] = cav
spec.loader.exec_module(cav)


def toks(s: str) -> int:
    return max(1, len(s) // 4)


def sh(*cmd: str) -> str:
    return subprocess.run(cmd, capture_output=True, text=True).stdout


def samples() -> dict[str, tuple[str, str]]:
    """name -> (class, text). class is 'tool' or 'prose'."""
    s: dict[str, tuple[str, str]] = {}
    s["ls -la ~/.hermes/plugins"] = ("tool", sh("ls", "-la", "/home/hermes-pi/.hermes/plugins"))
    s["git log --stat -5 (this repo)"] = ("tool", sh("git", "-C", str(HERE), "log", "--stat", "-5"))
    s["git status"] = ("tool", sh("git", "-C", str(HERE), "status"))
    s["pytest -q (this repo)"] = ("tool", sh("python3", "-m", "pytest", "-q", "--no-header", str(HERE)))
    s["JSON (install-metadata)"] = (
        "tool",
        json.dumps(json.load(open("/home/hermes-pi/.hermes/plugins/.install-metadata.json")), indent=1),
    )
    s["python source (plugin __init__)"] = ("tool", (HERE / "__init__.py").read_text())
    s["du -sh (tool output)"] = ("tool", sh("du", "-sh", "/home/hermes-pi/.hermes/plugins"))
    pages = sorted(WIKI.glob("entities/*.md"))[:3]
    for p in pages:
        s[f"prose: {p.name}"] = ("prose", p.read_text())
    return s


def real_corpus(db_path: pathlib.Path = pathlib.Path("/home/hermes-pi/.hermes/state.db"), n: int = 500):
    """The honest denominator: tool messages that actually entered a context window.

    Returns (count, weighted_saving_pct, median_saving_pct, share_under_2pct) or None.
    """
    import sqlite3

    if not db_path.exists():
        return None
    try:
        db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        rows = db.execute(
            "select content from messages where role='tool' and length(content)>200 "
            "order by id desc limit ?",
            (n,),
        ).fetchall()
    except Exception as exc:  # noqa: BLE001
        print(f"(real corpus unavailable: {exc})")
        return None
    texts = [r[0] for r in rows if r[0]]
    if not texts:
        return None
    orig = sum(toks(t) for t in texts)
    comp = sum(toks(cav._compress_text(t)) for t in texts)
    per = [100 * (toks(t) - toks(cav._compress_text(t))) / toks(t) for t in texts]
    return len(texts), 100 * (orig - comp) / orig, statistics.median(per), sum(1 for p in per if p < 2) / len(per)


def main() -> int:
    rows = []
    print(f"{'sample':44} {'class':6} {'orig':>7} {'comp':>7} {'saved':>7}")
    for name, (kind, text) in samples().items():
        if not text.strip():
            continue
        comp = cav._compress_text(text)
        a, b = toks(text), toks(comp)
        rows.append((kind, a, b))
        print(f"{name:44} {kind:6} {a:7} {b:7} {100 * (a - b) / a:6.1f}%")

    def mean(kind: str) -> float:
        xs = [100 * (a - b) / a for k, a, b in rows if k == kind]
        return statistics.mean(xs) if xs else 0.0

    tool, prose = mean("tool"), mean("prose")
    print(f"\nmean saving — tool output: {tool:.1f}%   prose: {prose:.1f}%")
    verdict = "REBUILD" if (prose >= 10 and tool >= 5) else "RETIRE"
    print(f"pre-registered rule (prose>=10% and tool>=5%) -> {verdict}")

    real = real_corpus()
    if real:
        count, weighted, median, under2 = real
        print(
            f"\nreal corpus (last {count} tool messages in state.db): "
            f"weighted saving {weighted:.1f}%, median {median:.1f}%, "
            f"{under2:.0%} of messages under 2%"
        )
    return 0 if verdict == "RETIRE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
