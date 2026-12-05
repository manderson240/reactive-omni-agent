"""Every live loop I ran, read from the committed docs/live_loop*.json files as one list.

A file holds either one run (live_loop_evidence.json, live_loop_run_14519.json) or a batch with
a "runs" list (live_loop_batch*.json). Each loop keeps the file it came from in "source" and the
batch it belongs to in "batch", so a summary can be taken over one batch or over all loops.
"""

from __future__ import annotations

import json
from pathlib import Path


DOCS = Path(__file__).resolve().parents[1] / "docs"
KEYS = (
    "vault_id",
    "origin_tx_hash",
    "origin_block",
    "destination_tx_hash",
    "destination_block",
    "full_loop_latency_seconds",
    "onchain_blocks",
    "onchain_seconds",
)


def load_loops(docs: Path = DOCS) -> list[dict]:
    """All loops, in origin block order, one entry per origin transaction."""
    loops: dict[str, dict] = {}
    for path in sorted(docs.glob("live_loop*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        runs = data["runs"] if "runs" in data else [data]
        for run in runs:
            loops[run["origin_tx_hash"]] = {
                **{k: run.get(k) for k in KEYS},
                "source": path.name,
                "batch": path.stem,
            }
    return sorted(loops.values(), key=lambda r: r["origin_block"])
