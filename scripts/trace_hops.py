#!/usr/bin/env python3
"""Trace every committed loop hop by hop from public RPCs, with no key and no funds.

For each origin transaction on Base Sepolia this finds the Lasna transaction that Reactive ran for it
(the Lasna receipt's `refTx` field must equal the origin hash) and the destination callback block, then
writes docs/hop_trace.json. Base Sepolia makes one block every 200 ms, so block counts time the Base
side at 0.2 s. Block timestamps are whole seconds on both chains, so the split between the two legs
is only good to about a second.

    python3 scripts/trace_hops.py          # rewrite docs/hop_trace.json
    python3 scripts/trace_hops.py --check  # exit 1 if the chain no longer matches the committed file
"""

from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BASE_RPC = "https://sepolia.base.org"
LASNA_RPC = "https://lasna-rpc.rnk.dev/"
SYSTEM = "0x8888888888888888888888888888888888888888"
SENTINEL = "0x18e89df53AD83eC26bB918a2c2357a648326d72b"
# Callback(uint256 indexed chain_id, address indexed _contract, uint64 indexed gas_limit, bytes payload)
# as logged by the system contract on Lasna. Read from the receipt of 0x04c5fe4f...
CALLBACK_TOPIC = "0xef94dbc611c4b95bf4b8ba34b413972180c2faf26fbb480befacedd83e07b133"
BASE_BLOCK_SECONDS = 0.2
SEARCH_BLOCKS = 120  # about two minutes of Lasna blocks after the origin event
ANCHOR_BLOCK = 9702510  # the Lasna block of the first live loop, timestamp 1796136411


def rpc(url: str, method: str, params: list) -> Any:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(
        url, body, {"Content-Type": "application/json", "User-Agent": "reactive-sentinel/0.2"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        reply = json.load(resp)
    if "error" in reply:
        raise RuntimeError(f"{url} {method}: {reply['error']}")
    return reply["result"]


def block_time(url: str, number: int) -> int:
    return int(rpc(url, "eth_getBlockByNumber", [hex(number), False])["timestamp"], 16)


def first_lasna_block_at(ts: int) -> int:
    """Lowest Lasna block whose timestamp is at least ts.

    The public RPC drops old blocks, so instead of searching from block 1 this starts from a known
    block, steps by the gap in seconds (Lasna makes a block about every 1.09 s), then walks to the edge.
    """
    number = ANCHOR_BLOCK
    for _ in range(20):
        gap = ts - block_time(LASNA_RPC, number)
        if abs(gap) <= 3:
            break
        number += int(gap / 1.09)
    while block_time(LASNA_RPC, number) >= ts:
        number -= 1
    while block_time(LASNA_RPC, number) < ts:
        number += 1
    return number


def lasna_tx_for(origin_hash: str, origin_ts: int) -> dict | None:
    """The Lasna transaction whose receipt says it was triggered by origin_hash, or None."""
    start = first_lasna_block_at(origin_ts - 5)
    logs = rpc(
        LASNA_RPC,
        "eth_getLogs",
        [
            {
                "address": SYSTEM,
                "fromBlock": hex(start),
                "toBlock": hex(start + SEARCH_BLOCKS),
                "topics": [CALLBACK_TOPIC, None, "0x" + SENTINEL[2:].lower().rjust(64, "0")],
            }
        ],
    )
    for log in logs:
        receipt = rpc(LASNA_RPC, "eth_getTransactionReceipt", [log["transactionHash"]])
        if int(receipt["refTx"], 16) == int(origin_hash, 16):
            number = int(receipt["blockNumber"], 16)
            return {
                "lasna_tx_hash": log["transactionHash"],
                "lasna_block": number,
                "lasna_block_timestamp": block_time(LASNA_RPC, number),
                "ref_chain_id": int(receipt["refChainId"], 16),
                "ref_tx": "0x" + format(int(receipt["refTx"], 16), "064x"),
            }
    return None


def lasna_block_seconds(center: int, span: int = 20_000) -> float:
    """Mean Lasna block time over 2*span blocks around center, by block counting like the Base side."""
    a, b = center - span, center + span
    return round((block_time(LASNA_RPC, b) - block_time(LASNA_RPC, a)) / (b - a), 4)


def committed_loops() -> list[dict]:
    docs = ROOT / "docs"
    first = json.loads((docs / "live_loop_evidence.json").read_text())
    batch = json.loads((docs / "live_loop_batch.json").read_text())["runs"]
    run14519 = json.loads((docs / "live_loop_run_14519.json").read_text())
    keys = (
        "vault_id",
        "origin_tx_hash",
        "origin_block",
        "destination_tx_hash",
        "destination_block",
    )
    return [{k: r[k] for k in keys} for r in [first, run14519, *batch]]


def trace(loop: dict) -> dict:
    origin_ts = block_time(BASE_RPC, loop["origin_block"])
    row = {**loop, "origin_block_timestamp": origin_ts}
    hop = lasna_tx_for(loop["origin_tx_hash"], origin_ts)
    row.update(hop or {"lasna_tx_hash": None})
    if loop["destination_block"] is not None:
        row["destination_block_timestamp"] = block_time(BASE_RPC, loop["destination_block"])
        row["base_blocks"] = loop["destination_block"] - loop["origin_block"]
        row["loop_seconds_from_base_blocks"] = round(row["base_blocks"] * BASE_BLOCK_SECONDS, 1)
    if hop and loop["destination_block"] is not None:
        row["origin_to_lasna_seconds"] = hop["lasna_block_timestamp"] - origin_ts
        row["lasna_to_destination_seconds"] = (
            row["destination_block_timestamp"] - hop["lasna_block_timestamp"]
        )
    return row


def main() -> None:
    rows = [trace(loop) for loop in committed_loops()]
    lasna_blocks = [r["lasna_block"] for r in rows if r["lasna_tx_hash"]]
    lasna_seconds = lasna_block_seconds(sorted(lasna_blocks)[len(lasna_blocks) // 2])
    out = {
        "base_rpc": BASE_RPC,
        "lasna_rpc": LASNA_RPC,
        "base_block_seconds": BASE_BLOCK_SECONDS,
        "lasna_block_seconds": lasna_seconds,
        "note": "lasna_tx_hash is the Lasna transaction whose receipt refTx equals origin_tx_hash. "
        "Leg splits use whole second block timestamps. loop_seconds_from_base_blocks counts "
        "200 ms Base Sepolia blocks from the origin event to the callback. lasna_block_seconds "
        "is the mean over 40000 Lasna blocks around the median loop's Lasna block.",
        "loops": rows,
    }
    path = ROOT / "docs" / "hop_trace.json"
    if "--check" in sys.argv:
        same = json.loads(path.read_text()) == out
        print("hop_trace.json matches the chain" if same else "hop_trace.json differs from the chain")
        raise SystemExit(0 if same else 1)
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for r in rows:
        print(
            r["vault_id"],
            r.get("base_blocks"),
            r.get("loop_seconds_from_base_blocks"),
            r.get("origin_to_lasna_seconds"),
            r.get("lasna_to_destination_seconds"),
            r["lasna_tx_hash"],
        )


if __name__ == "__main__":
    main()
