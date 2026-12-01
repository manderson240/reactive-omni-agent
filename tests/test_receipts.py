"""The deployment evidence and live loop receipts README cites must match committed JSON artifacts."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORIGIN_RECEIPT = ROOT / "broadcast" / "DeployOriginAndDestination.s.sol" / "84532" / "run-latest.json"
LASNA_RECEIPT = ROOT / "broadcast" / "DeployReactiveSentinel.s.sol" / "5318007" / "run-latest.json"
DEST_RECEIPT = ROOT / "broadcast" / "DeployDestinationGuard.s.sol" / "84532" / "run-latest.json"
LOOP_EVIDENCE = ROOT / "docs" / "live_loop_evidence.json"
README = (ROOT / "README.md").read_text(encoding="utf-8")


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_receipts_record_all_three_omni_contracts() -> None:
    origin_names = {t["contractName"]: t["contractAddress"] for t in _load(ORIGIN_RECEIPT)["transactions"]}
    assert "OriginRiskEmitter" in origin_names

    lasna_data = _load(LASNA_RECEIPT)
    lasna_names = {t["contractName"]: t["contractAddress"] for t in lasna_data["transactions"]}
    assert "ReactiveRiskSentinel" in lasna_names
    assert lasna_data["chain"] == 5318007

    dest_data = _load(DEST_RECEIPT)
    dest_names = {t["contractName"]: t["contractAddress"] for t in dest_data["transactions"]}
    assert "DestinationLiquidatorGuard" in dest_names
    assert dest_data["chain"] == 84532


def test_every_deploy_succeeded_on_chain() -> None:
    for path in (ORIGIN_RECEIPT, LASNA_RECEIPT, DEST_RECEIPT):
        data = _load(path)
        hashes = {t["hash"] for t in data["transactions"]}
        assert hashes == {r["transactionHash"] for r in data["receipts"]}
        assert all(r["status"] == "0x1" for r in data["receipts"])


def test_live_loop_evidence_and_readme_match() -> None:
    ev = _load(LOOP_EVIDENCE)
    assert ev["callback_observed"] is True
    assert ev["full_loop_latency_seconds"] > 0

    for key in (
        "origin_contract",
        "reactive_contract",
        "destination_contract",
        "origin_tx_hash",
        "reactive_trigger_tx_hash",
        "destination_tx_hash",
        "reactive_deploy_tx_hash",
        "destination_deploy_tx_hash",
    ):
        assert ev[key].lower() in README.lower(), f"Missing {key} in README"
