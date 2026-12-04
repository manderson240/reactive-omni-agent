"""Every latency number on the README page must be recomputable from the committed JSON files."""

from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
BUIDL = (ROOT / "BUIDL_SUBMISSION.md").read_text(encoding="utf-8")
FIRST = json.loads((ROOT / "docs" / "live_loop_evidence.json").read_text())
BATCH = json.loads((ROOT / "docs" / "live_loop_batch.json").read_text())
RUN14519 = json.loads((ROOT / "docs" / "live_loop_run_14519.json").read_text())
HASH = re.compile(r"^0x[0-9a-f]{64}$")


def _row(vault: int) -> list[str]:
    lines = [l for l in README.splitlines() if l.startswith(f"| `{vault}` |") and not l.startswith(f"| `{vault}` | [")]
    assert len(lines) == 1, f"README needs exactly one table row for vault {vault}"
    return [c.strip() for c in lines[0].strip("|").split("|")]


def test_hashes_carry_the_0x_prefix() -> None:
    for run in BATCH["runs"]:
        assert HASH.match(run["origin_tx_hash"]), run["origin_tx_hash"]
        assert run["destination_tx_hash"] is None or HASH.match(run["destination_tx_hash"])
    for key in ("origin_tx_hash", "destination_tx_hash"):
        assert HASH.match(RUN14519[key])
    assert not HASH.match("6c81eaaea251d65f6aa89eb4a4d9c49a5fe5b711701c66cc63ff1f44861d25c9")


def test_batch_table_rows_match_the_json() -> None:
    for run in BATCH["runs"]:
        cells = _row(run["vault_id"])
        if run["callback_observed"]:
            assert cells[1:4] == [str(run["onchain_blocks"]), f"{run['onchain_seconds']} s",
                                  f"{run['full_loop_latency_seconds']:.3f} s"]
        else:
            assert cells[1:4] == ["missed"] * 3


def test_run_14519_row_matches_its_chain_record() -> None:
    cells = _row(14519)
    assert cells[1] == str(RUN14519["onchain_blocks"]) and cells[2] == f"{RUN14519['onchain_seconds']} s"
    assert RUN14519["full_loop_latency_seconds"] is None and cells[3].startswith("not recorded")
    assert RUN14519["origin_tx_hash"] in cells[3] and RUN14519["destination_tx_hash"] in cells[3]
    assert RUN14519["destination_block"] - RUN14519["origin_block"] == RUN14519["onchain_blocks"]
    assert RUN14519["destination_block_timestamp"] - RUN14519["origin_block_timestamp"] == RUN14519["onchain_seconds"]


def test_stated_wall_clock_and_chain_summary_recompute() -> None:
    walls = [FIRST["full_loop_latency_seconds"]] + [
        r["full_loop_latency_seconds"] for r in BATCH["runs"] if r["callback_observed"]
    ]
    assert len(walls) == 4
    blocks = [FIRST["onchain_blocks"], RUN14519["onchain_blocks"]] + [
        r["onchain_blocks"] for r in BATCH["runs"] if r["callback_observed"]
    ]
    secs = [FIRST["onchain_seconds"], RUN14519["onchain_seconds"]] + [
        r["onchain_seconds"] for r in BATCH["runs"] if r["callback_observed"]
    ]
    median = f"{round(statistics.median(walls), 3):.3f}"
    wall_text = f"{min(walls):.3f} to {max(walls):.3f} s"
    chain_text = f"{min(blocks)} to {max(blocks)} blocks (median {statistics.median(blocks):g})"
    sec_text = f"{min(secs)} to {max(secs)} s"
    assert median == "1.871"
    for page in (README, BUIDL):
        assert f"median {median} s" in page or f"median is {median} s" in page
        assert wall_text in page and chain_text in page and sec_text in page
        assert "1.924" not in page and "Both batches" not in page


def test_every_stated_median_and_n_match_and_the_batch_list_is_exact() -> None:
    for page in (README, BUIDL):
        assert re.findall(r"median (\d+)\)", page) and set(re.findall(r"median (\d+)\)", page)) == {"7"}
        assert set(re.findall(r"median (?:is )?(\d\.\d+) s", page)) == {"1.871", "1.4"}
        assert set(re.findall(r"\bn=(\d+)", page)) == {"4", "5"}
    observed = [f"{r['full_loop_latency_seconds']:.3f}" for r in BATCH["runs"] if r["callback_observed"]]
    assert f"wall clocks of {', '.join(observed[:-1])} and {observed[-1]} s" in BUIDL


def test_per_loop_cost_recomputes_from_the_debt_read() -> None:
    d = json.loads((ROOT / "docs" / "lasna_debt_read_20261203.json").read_text())
    trace = d["block_trace"]
    blocks = [t["block"] for t in trace]
    assert blocks == sorted(blocks) and all("--block" in c for c in d["commands"])
    funded = next(t for t in trace if t["debt_wei"] == 0)["balance_wei"]
    assert funded == d["funded_balance_before_batch_wei"]
    paid = [a["balance_wei"] - b["balance_wei"] for a, b in zip(trace, trace[1:]) if b["debt_wei"] == 0 and a["debt_wei"] == 0]
    owed = trace[-1]["debt_wei"]
    assert len(paid) + 1 == d["callbacks_since_funding"] and set(paid) == {owed}
    assert trace[-1]["balance_wei"] == d["balance_wei"] and owed == d["debt_wei"]
    assert f"{owed / 1e18:.7f}" == "0.0164878"
    for page in (README, BUIDL):
        assert "about 0.0165 REACT" in page and "lasna_debt_read_20261203.json" in page
