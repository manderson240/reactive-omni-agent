#!/usr/bin/env python3
"""Check the latency goals I had in mind for the Every Second Counts track against the committed records.

The goals were first committed together with the 2026-12-05 results, so they are not pre-registered.
There is no latency threshold, since one picked after seeing the numbers would prove nothing.

    python3 scripts/check_goals.py   # prints the README table, exits 1 if a goal is missed
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
from loop_ledger import DOCS, load_loops


BATCH = "live_loop_batch_20261205"
BURST = DOCS / "cooldown_burst_20261205.json"


def nearest_rank(values: list[float], pct: float) -> float:
    values = sorted(values)
    return values[max(1, math.ceil(len(values) * pct / 100)) - 1]


def goals() -> list[tuple[str, str, bool]]:
    """(goal, measured, met) for each goal."""
    batch = [r for r in load_loops() if r["batch"] == BATCH]
    landed = [r for r in batch if r["destination_tx_hash"]]
    trace = json.loads((DOCS / "hop_trace.json").read_text(encoding="utf-8"))["loops"]
    traced = [r for r in trace if r["destination_tx_hash"]]
    linked = [r for r in traced if r["lasna_tx_hash"] and r["ref_tx"] == r["origin_tx_hash"]]
    secs = [r["loop_seconds_from_base_blocks"] for r in traced if r["batch"] == BATCH]
    burst = json.loads(BURST.read_text(encoding="utf-8"))
    a, skip, c = (burst["alerts"][k] for k in ("A_first", "B_inside_cooldown", "C_after_cooldown"))
    burst_ok = (
        burst["alerts_processed_delta"] == 3
        and burst["callbacks_triggered_delta"] == 2
        and bool(a["destination_tx_hash"])
        and skip["destination_tx_hash"] is None
        and bool(c["destination_tx_hash"])
    )
    return [
        (
            "At least 20 landed loops in one batch, median and p95 reported",
            f"{len(landed)} of {len(batch)}, median {statistics.median(secs):.1f} s, p95 {nearest_rank(secs, 95):.1f} s",
            len(landed) >= 20 and len(secs) == len(landed),
        ),
        ("No missed callback in that batch", f"{len(batch) - len(landed)} missed", len(batch) == len(landed)),
        ("Every landed latency loop linked to its Lasna tx by refTx", f"{len(linked)} of {len(traced)}", linked == traced),
        (
            "Cooldown shown on live Lasna blocks",
            f"{burst['alerts_processed_delta']} alerts, {burst['callbacks_triggered_delta']} callbacks, second alert skipped",
            burst_ok,
        ),
    ]

def table() -> str:
    rows = ["| Goal | Measured | Met |", "| --- | --- | --- |"]
    rows += [f"| {g} | {m} | {'yes' if ok else 'no'} |" for g, m, ok in goals()]
    return "\n".join(rows)


if __name__ == "__main__":
    print(table())
    raise SystemExit(0 if all(ok for _, _, ok in goals()) else 1)
