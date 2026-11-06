# caveman-plugin — DEPRECATED (2026-11-06)

This repository is retired. It is kept public as a tombstone so anyone who pinned or
copied it can see why, what replaced it, and what the measurements actually said.

**Do not install it as a Hermes plugin entry.** Nothing here is maintained.

## Why it was retired

Four independent reasons, each one sufficient on its own:

| # | Defect | Detail |
|---|---|---|
| 1 | Committed bytecode | Three `__pycache__/*.pyc` files were tracked in git. Install scanners reject committed Python bytecode outright — a checksum inside the same commit cannot prove where bytecode came from. |
| 2 | Native binary with no provenance | The plugin is a thin wrapper around `~/.local/bin/caveman-rs`, a Rust binary it neither builds nor verifies. Catalog rules require a native component to be built by the repository's own public CI and carry a build attestation, or be fetched from the upstream tool's official source pinned by checksum — this repo documents neither. |
| 3 | Wrong attribution | `plugin.yaml` declared `author: "Nous Research"`. It is not a Nous Research plugin. |
| 4 | Stale | One commit, 2026-05-13. The Rust binary it targets is v0.1.0. |

## The measurement that decided it

The compressor's only function is deleting 46 stop words (`the`, `and`, `is`, `this`, …).
Before deciding whether to rebuild it as a pure-Python plugin, the saving was measured on
real text, against a rule written down before the run (`measurement.py`, reproducible):

> rebuild if mean saving ≥ 10% on prose AND ≥ 5% on tool output; otherwise retire.

Result on this host, 2026-11-06:

```
mean saving — tool output: 15.8%   prose: 9.7%
pre-registered rule (prose>=10% and tool>=5%) -> RETIRE

real corpus (last 500 tool messages in state.db): weighted saving 7.6%,
median 3.6%, 37% of messages under 2%
```

The synthetic rows overstate it: on the corpus that matters — 500 real tool messages that
actually entered this host's context windows (≈377k tokens) — stripping stop words saves
**7.6% weighted**, with a **3.6% median** and **37% of messages saving under 2%**. Both
figures sit below the bar — and the deeper disqualifier is what the saving *is*. The words
deleted are the ones that carry meaning in
the text an agent actually reads: on Python source the same rule "saves" 16.5% by removing
`is`, `and`, `or`, `this` — operators and keywords. A token reduction that has to break the
syntax to reach its number is not compression, and a wrapper around a 1.1 MB binary is not
worth re-earning a build attestation for.

## What to use instead

- **Tool-output compaction** — structural compaction (per-tool rules, JSON/log aware) is the
  safe form of this idea and is what the local stack uses; a stop-word filter is strictly
  worse than a formatter-aware one.
- **Prose compression** — `ether-btc/hermes-lcm-aak-contribution` (AAAK compression provider
  for hermes-lcm: deterministic, model-free, Apache-2.0) is the maintained descendant of this
  line of work.

## Provenance note

The plugin was built in May 2026 as a stop-gap while the Rust compressor was being developed.
It served that purpose; it should not have been published under a third party's name and it
should never have committed `__pycache__`.

The code stays in the history for the record. If you are reading this to reuse the pattern:
copy the two-tool registration shape, not the compressor.
