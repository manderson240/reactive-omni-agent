#!/usr/bin/env python3
"""Trigger an origin CollateralRatioAlert and measure full Reactive callback loop latency.

Sends `emitRiskAlert` on the origin chain, waits for receipt confirmation, then
polls `DestinationLiquidatorGuard` on the destination chain for the matching
`RebalanceExecuted` log and records wall-clock + block latency to
`docs/live_loop_evidence.json`.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from web3 import Web3


ORIGIN_ABI = [
    {
        "type": "function",
        "name": "emitRiskAlert",
        "stateMutability": "nonpayable",
        "inputs": [
            {"name": "vaultId", "type": "uint256"},
            {"name": "owner", "type": "address"},
            {"name": "currentRatio", "type": "uint256"},
            {"name": "minRatio", "type": "uint256"},
            {"name": "recommendedAction", "type": "uint256"},
        ],
        "outputs": [],
    }
]

GUARD_ABI = [
    {
        "type": "event",
        "name": "RebalanceExecuted",
        "anonymous": False,
        "inputs": [
            {"name": "vaultId", "type": "uint256", "indexed": True},
            {"name": "owner", "type": "address", "indexed": True},
            {"name": "actionCode", "type": "uint256", "indexed": False},
            {"name": "timestamp", "type": "uint256", "indexed": False},
        ],
    },
    {
        "type": "function",
        "name": "totalRebalances",
        "stateMutability": "view",
        "inputs": [],
        "outputs": [{"type": "uint256"}],
    },
]


def measure_live_loop(
    *,
    origin_rpc: str,
    dest_rpc: str,
    origin_addr: str,
    dest_addr: str,
    private_key: str,
    vault_id: int,
    current_ratio: int,
    min_ratio: int,
    action_code: int,
    timeout_seconds: float,
    output_path: Path | None,
) -> dict[str, object]:
    """Send origin alert tx and poll destination guard until callback lands."""
    w3_origin = Web3(Web3.HTTPProvider(origin_rpc))
    w3_dest = Web3(Web3.HTTPProvider(dest_rpc))
    acct = w3_origin.eth.account.from_key(private_key)

    origin = w3_origin.eth.contract(address=Web3.to_checksum_address(origin_addr), abi=ORIGIN_ABI)
    guard = w3_dest.eth.contract(address=Web3.to_checksum_address(dest_addr), abi=GUARD_ABI)

    dest_start_block = w3_dest.eth.block_number
    nonce = w3_origin.eth.get_transaction_count(acct.address)
    tx = origin.functions.emitRiskAlert(
        vault_id,
        acct.address,
        current_ratio,
        min_ratio,
        action_code,
    ).build_transaction(
        {
            "from": acct.address,
            "nonce": nonce,
            "chainId": w3_origin.eth.chain_id,
            "gas": 150000,
        }
    )
    signed = acct.sign_transaction(tx)
    t_send = time.perf_counter()
    origin_tx_hash = w3_origin.eth.send_raw_transaction(signed.raw_transaction).to_0x_hex()
    origin_receipt = w3_origin.eth.wait_for_transaction_receipt(origin_tx_hash, timeout=120)
    origin_confirmed_s = time.perf_counter() - t_send

    deadline = time.perf_counter() + timeout_seconds
    callback_event = None
    dest_tx_hash = None
    dest_block = None
    cursor = dest_start_block

    while time.perf_counter() < deadline:
        latest_block = w3_dest.eth.block_number
        while cursor <= latest_block:
            chunk_end = min(cursor + 150, latest_block)
            events = guard.events.RebalanceExecuted.get_logs(
                from_block=cursor,
                to_block=chunk_end,
                argument_filters={"vaultId": vault_id},
            )
            if events:
                callback_event = events[-1]
                dest_tx_hash = callback_event["transactionHash"].to_0x_hex()
                dest_block = callback_event["blockNumber"]
                break
            cursor = chunk_end + 1
        if dest_tx_hash is not None:
            break
        time.sleep(0.25)

    total_latency_s = time.perf_counter() - t_send
    result = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "origin_chain_id": w3_origin.eth.chain_id,
        "destination_chain_id": w3_dest.eth.chain_id,
        "origin_contract": Web3.to_checksum_address(origin_addr),
        "destination_contract": Web3.to_checksum_address(dest_addr),
        "vault_id": vault_id,
        "origin_tx_hash": origin_tx_hash,
        "origin_block": origin_receipt["blockNumber"],
        "origin_confirm_seconds": round(origin_confirmed_s, 3),
        "destination_tx_hash": dest_tx_hash,
        "destination_block": dest_block,
        "full_loop_latency_seconds": round(total_latency_s, 3) if dest_tx_hash else None,
        "onchain_blocks": dest_block - origin_receipt["blockNumber"] if dest_tx_hash else None,
        "onchain_seconds": (
            w3_dest.eth.get_block(dest_block)["timestamp"]
            - w3_origin.eth.get_block(origin_receipt["blockNumber"])["timestamp"]
            if dest_tx_hash
            else None
        ),
        "callback_observed": dest_tx_hash is not None,
    }
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


SYSTEM_CONTRACT = "0x8888888888888888888888888888888888888888"
# Lasna execution debt charged per loop, read on chain in docs/lasna_debt_read_20261203.json.
LOOP_COST_WEI = 16_487_800_000_000_000
DEBT_ABI = [{"type": "function", "name": n, "stateMutability": "view",
             "inputs": [{"name": "_contract", "type": "address"}], "outputs": [{"type": "uint256"}]}
            for n in ("debt", "reserves")]


def loops_affordable(balance_wei: int, debt_wei: int, cost_wei: int = LOOP_COST_WEI) -> int:
    """How many more loops the reactive contract can pay for after settling what it already owes."""
    return max(0, (balance_wei - debt_wei) // cost_wei)


def reactive_funding(rpc: str, contract: str) -> tuple[int, int]:
    """(funds, debt) in wei of the reactive contract on Lasna.

    Funds are the contract's own balance plus what `depositTo` left with the system contract
    (`reserves`), since the system can charge either.
    """
    w3 = Web3(Web3.HTTPProvider(rpc))
    addr = Web3.to_checksum_address(contract)
    system = w3.eth.contract(address=Web3.to_checksum_address(SYSTEM_CONTRACT), abi=DEBT_ABI)
    funds = w3.eth.get_balance(addr) + system.functions.reserves(addr).call()
    return funds, system.functions.debt(addr).call()


def _nearest_rank(sorted_values: list[float], pct: float) -> float:
    """Nearest rank percentile: the smallest sample with at least pct percent of samples at or below it."""
    rank = max(1, -(-len(sorted_values) * pct // 100))
    return sorted_values[int(rank) - 1]


def summarize_runs(runs: list[dict[str, object]]) -> dict[str, object]:
    """Median, p95, min and max over the runs whose callback was observed. Missed callbacks are counted, not dropped."""
    summary: dict[str, object] = {
        "runs": len(runs),
        "callbacks_observed": sum(1 for r in runs if r.get("callback_observed")),
    }
    for key in ("full_loop_latency_seconds", "onchain_seconds", "onchain_blocks"):
        values = sorted(float(r[key]) for r in runs if r.get("callback_observed") and r.get(key) is not None)
        if not values:
            summary[key] = None
            continue
        mid = len(values) // 2
        median = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
        summary[key] = {
            "median": round(median, 3),
            "p95": round(_nearest_rank(values, 95), 3),
            "min": round(values[0], 3),
            "max": round(values[-1], 3),
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure origin -> Reactive -> destination callback latency")
    parser.add_argument("--vault-id", type=int, default=int(time.time()) % 100000)
    parser.add_argument("--current-ratio", type=int, default=11000)
    parser.add_argument("--min-ratio", type=int, default=12500)
    parser.add_argument("--action-code", type=int, default=1)
    parser.add_argument("--timeout-seconds", type=float, default=180.0)
    parser.add_argument("--output", type=Path, default=None,
                        help="default docs/live_loop_evidence.json, or docs/live_loop_batch.json with --runs > 1")
    parser.add_argument("--runs", type=int, default=1, help="sequential runs, each on its own vault id")
    parser.add_argument("--gap-seconds", type=float, default=3.0, help="pause between runs")
    args = parser.parse_args()

    required = ["PRIVATE_KEY", "ORIGIN_RPC_URL", "DEST_RPC_URL", "ORIGIN_CONTRACT", "DESTINATION_CONTRACT"]
    missing = [k for k in required if not os.getenv(k)]
    if missing:
        raise SystemExit(
            f"Missing required environment variables: {', '.join(missing)}. "
            "Populate .env from .env.example after funding your burner testnet wallet."
        )

    def run_once(vault_id: int, output_path: Path | None) -> dict[str, object]:
        return measure_live_loop(
            origin_rpc=os.environ["ORIGIN_RPC_URL"],
            dest_rpc=os.environ["DEST_RPC_URL"],
            origin_addr=os.environ["ORIGIN_CONTRACT"],
            dest_addr=os.environ["DESTINATION_CONTRACT"],
            private_key=os.environ["PRIVATE_KEY"],
            vault_id=vault_id,
            current_ratio=args.current_ratio,
            min_ratio=args.min_ratio,
            action_code=args.action_code,
            timeout_seconds=args.timeout_seconds,
            output_path=output_path,
        )

    if args.runs <= 1:
        res = run_once(args.vault_id, args.output or Path("docs/live_loop_evidence.json"))
        print(json.dumps(res, indent=2))
        return 0 if res["callback_observed"] else 1

    output = args.output or Path("docs/live_loop_batch.json")
    runs: list[dict[str, object]] = []
    lasna_rpc, reactive = os.getenv("REACTIVE_LASNA_RPC_URL"), os.getenv("REACTIVE_CONTRACT")
    if not (lasna_rpc and reactive):
        print("warning: REACTIVE_LASNA_RPC_URL or REACTIVE_CONTRACT is not set, so the funding check is off "
              "and a run the contract cannot pay for will show up as a missed callback.")
    for i in range(args.runs):
        if lasna_rpc and reactive:
            balance, debt = reactive_funding(lasna_rpc, reactive)
            if loops_affordable(balance, debt) < 1:
                # without this check the next run would only show up as a missed callback
                print(f"stopping before run {i + 1}: the reactive contract has {balance / 1e18:.4f} REACT "
                      f"and owes {debt / 1e18:.4f}, short of one loop ({LOOP_COST_WEI / 1e18:.4f}). "
                      "Fund it with depositTo(contract) on the system contract first.")
                break
        res = run_once(args.vault_id + i, None)  # own vault id per run, so the per-vault cooldown never fires
        runs.append(res)
        print(f"run {i + 1}/{args.runs}: vault {res['vault_id']} "
              f"wall {res['full_loop_latency_seconds']} s, on chain {res['onchain_seconds']} s "
              f"({res['onchain_blocks']} blocks)", flush=True)
        batch = {"summary": summarize_runs(runs), "runs": runs}
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(batch, indent=2) + "\n", encoding="utf-8")  # rewritten after each run
        if not res["callback_observed"]:
            # a miss means the loop itself is down (e.g. the reactive contract is paused for unpaid debt),
            # so more runs only spend origin gas on timeouts
            print("callback not observed: stopping the batch. Check the reactive contract's debt and balance on Lasna.")
            break
        if i + 1 < args.runs:
            time.sleep(args.gap_seconds)
    if not runs:
        return 1
    print(json.dumps(batch["summary"], indent=2))
    return 0 if batch["summary"]["callbacks_observed"] == args.runs else 1

if __name__ == "__main__":
    raise SystemExit(main())
