#!/usr/bin/env python3
"""Burst test the per-vault cooldown on live Lasna blocks.

With `cooldownSeconds` set on the sentinel, this sends three alerts for one vault:
A gets a callback, B (sent right after A's callback) must not, and C (sent after the
cooldown has passed) gets a callback again. The sentinel's counters are read on Lasna
before and after, so the skip is shown on chain and not only by a missing callback.

    uv run python scripts/cooldown_burst.py   # writes docs/cooldown_burst_20261205.json
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from measure_loop_latency import measure_live_loop
from web3 import Web3


COUNTER_ABI = [
    {
        "type": "function",
        "name": n,
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"type": "uint256"}],
    }
    for n in ("alertsProcessed", "callbacksTriggered", "cooldownSeconds")
]


def counters(w3: Web3, sentinel: str) -> dict[str, int]:
    c = w3.eth.contract(address=Web3.to_checksum_address(sentinel), abi=COUNTER_ABI)
    return {
        n: c.functions[n]().call()
        for n in ("alertsProcessed", "callbacksTriggered", "cooldownSeconds")
    }


def main() -> int:
    lasna = Web3(Web3.HTTPProvider(os.environ["REACTIVE_LASNA_RPC_URL"]))
    sentinel = os.environ["REACTIVE_CONTRACT"]
    before = counters(lasna, sentinel)
    cooldown = before["cooldownSeconds"]
    if cooldown == 0:
        raise SystemExit("cooldownSeconds is 0 on the sentinel. Call setCooldownSeconds first.")
    vault = int(time.time()) % 100000 + 200000  # outside the ids the latency batches use

    def alert(timeout: float) -> dict[str, object]:
        return measure_live_loop(
            origin_rpc=os.environ["ORIGIN_RPC_URL"],
            dest_rpc=os.environ["DEST_RPC_URL"],
            origin_addr=os.environ["ORIGIN_CONTRACT"],
            dest_addr=os.environ["DESTINATION_CONTRACT"],
            private_key=os.environ["PRIVATE_KEY"],
            vault_id=vault,
            current_ratio=11000,
            min_ratio=12500,
            action_code=1,
            timeout_seconds=timeout,
            output_path=None,
        )

    a = alert(60)
    b = alert(min(30, cooldown - 5))  # inside the window: no callback expected
    time.sleep(cooldown + 5)
    c = alert(60)
    time.sleep(5)  # let Lasna catch up before the final read
    after = counters(lasna, sentinel)
    out = {
        "sentinel": Web3.to_checksum_address(sentinel),
        "vault_id": vault,
        "cooldown_seconds": cooldown,
        "counters_before": before,
        "counters_after": after,
        "alerts_processed_delta": after["alertsProcessed"] - before["alertsProcessed"],
        "callbacks_triggered_delta": after["callbacksTriggered"] - before["callbacksTriggered"],
        "alerts": {"A_first": a, "B_inside_cooldown": b, "C_after_cooldown": c},
        "passed": bool(
            a["callback_observed"]
            and not b["callback_observed"]
            and c["callback_observed"]
            and after["callbacksTriggered"] - before["callbacksTriggered"] == 2
            and after["alertsProcessed"] - before["alertsProcessed"] == 3
        ),
    }
    path = Path("docs/cooldown_burst_20261205.json")
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                k: out[k]
                for k in (
                    "vault_id",
                    "cooldown_seconds",
                    "alerts_processed_delta",
                    "callbacks_triggered_delta",
                    "passed",
                )
            },
            indent=2,
        )
    )
    return 0 if out["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
