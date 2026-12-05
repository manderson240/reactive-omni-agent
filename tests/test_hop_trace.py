"""The per hop trace must link every loop on chain and back every number the pages state."""

from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from loop_ledger import load_loops  # noqa: E402

TRACE = json.loads((ROOT / "docs" / "hop_trace.json").read_text())
README = (ROOT / "README.md").read_text(encoding="utf-8")
BATCH = "live_loop_batch_20261205"


def test_trace_covers_every_loop_in_the_ledger() -> None:
    assert [(r["vault_id"], r["origin_tx_hash"]) for r in TRACE["loops"]] == [
        (r["vault_id"], r["origin_tx_hash"]) for r in load_loops()
    ]


def test_every_callback_is_linked_to_its_origin_by_ref_tx() -> None:
    for r in TRACE["loops"]:
        if r["destination_tx_hash"] is None:
            assert r["lasna_tx_hash"] is None  # a missed loop left no Callback log on Lasna
            continue
        assert r["ref_tx"] == r["origin_tx_hash"] and r["ref_chain_id"] == 84532
        assert r["base_blocks"] == r["destination_block"] - r["origin_block"]
        assert r["loop_seconds_from_base_blocks"] == round(r["base_blocks"] * TRACE["base_block_seconds"], 1)
        row = [line for line in README.splitlines() if line.startswith(f"| `{r['vault_id']}` | [")]
        assert len(row) == 1
        for h in (r["origin_tx_hash"], r["lasna_tx_hash"], r["destination_tx_hash"]):
            assert h in row[0]
        assert row[0].endswith(f"| {r['base_blocks']} | {r['loop_seconds_from_base_blocks']:.1f} s |")
    # the first loop's Lasna hash is the one already on the README as hop 2
    first = json.loads((ROOT / "docs" / "live_loop_evidence.json").read_text())
    assert TRACE["loops"][0]["lasna_tx_hash"] == first["reactive_trigger_tx_hash"]


def test_loop_totals_recompute() -> None:
    landed = [r for r in TRACE["loops"] if r["lasna_tx_hash"]]
    missed = [r["vault_id"] for r in TRACE["loops"] if not r["destination_tx_hash"]]
    assert f"Over all {len(TRACE['loops'])} latency loops I ran, {len(landed)} callbacks landed." in README
    assert missed == [15329] and "The one miss is vault `15329`." in README
    assert f"all {len(landed)} landed latency loops" in README


def test_floor_paragraph_recomputes() -> None:
    lasna, base = TRACE["lasna_block_seconds"], TRACE["base_block_seconds"]
    landed = [r for r in TRACE["loops"] if r["lasna_tx_hash"]]
    secs = [r["loop_seconds_from_base_blocks"] for r in landed if r["batch"] == BATCH]
    average_floor, worst_floor = lasna / 2 + base, lasna + base
    assert (
        f"I measured Lasna at {lasna} s per block over the 40000 blocks ending at block "
        f"{TRACE['lasna_window_end_block']}" in README
    )
    assert f"cost {average_floor:.2f} s on average and {worst_floor:.2f} s when a full Lasna slot passes" in README
    assert f"The batch median sits {statistics.median(secs) - average_floor:.2f} s above the average floor" in README
    fastest = sum(1 for s in secs if s == min(secs))
    assert f"{['One', 'Two', 'Three', 'Four', 'Five', 'Six'][fastest - 1]} loops took {min(secs)} s" in README
    neg = sum(1 for r in landed if r.get("origin_to_lasna_seconds") == -1)
    assert f"Lasna stamps {neg} of the {len(landed)} reactive transactions" in README
