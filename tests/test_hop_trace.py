"""The per hop trace must link every loop on chain and back every number the pages state."""

from __future__ import annotations

import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACE = json.loads((ROOT / "docs" / "hop_trace.json").read_text())
README = (ROOT / "README.md").read_text(encoding="utf-8")
BUIDL = (ROOT / "BUIDL_SUBMISSION.md").read_text(encoding="utf-8")
BATCH = json.loads((ROOT / "docs" / "live_loop_batch.json").read_text())


def test_every_callback_is_linked_to_its_origin_by_ref_tx() -> None:
    loops = TRACE["loops"]
    assert [r["vault_id"] for r in loops] == [36410, 14519, 15326, 15327, 15328, 15329]
    for r in loops:
        if r["destination_tx_hash"] is None:
            assert r["lasna_tx_hash"] is None  # the missed loop left no Callback log on Lasna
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
    assert loops[0]["lasna_tx_hash"] == json.loads((ROOT / "docs" / "live_loop_evidence.json").read_text())[
        "reactive_trigger_tx_hash"
    ]
    missed = [r for r in BATCH["runs"] if not r["callback_observed"]]
    assert [r["vault_id"] for r in missed] == [15329]


def test_stated_block_timed_loop_recomputes() -> None:
    secs = [r["loop_seconds_from_base_blocks"] for r in TRACE["loops"] if r["destination_tx_hash"]]
    assert len(secs) == 5
    text = f"{min(secs):.1f} to {max(secs):.1f} s"
    med = f"median {statistics.median(secs):.1f} s (n=5)"
    assert (text, med) == ("0.8 to 1.8 s", "median 1.4 s (n=5)")
    for page in (README, BUIDL):
        assert text in page and med in page and "refTx" in page


def test_floor_and_median_interval_recompute() -> None:
    loops = sorted(r["loop_seconds_from_base_blocks"] for r in TRACE["loops"] if r["lasna_tx_hash"])
    n, lasna, base = len(loops), TRACE["lasna_block_seconds"], TRACE["base_block_seconds"]
    coverage = 1 - 2 * 0.5**n
    average_floor, worst_floor = lasna / 2 + base, lasna + base
    sentence = (
        f"the range {loops[0]} to {loops[-1]} s is also a {coverage:.0%} confidence interval for the median"
    )
    assert sentence in README
    assert f"I measured Lasna at {lasna} s per block" in README
    assert f"cost {average_floor:.2f} s on average and {worst_floor:.2f} s when a full Lasna slot passes" in README
    assert f"My median sits {loops[n // 2] - average_floor:.2f} s above the average floor" in README
    assert f"the fastest loop ({loops[0]} s) sits {loops[0] - average_floor:.2f} s above it" in README
