"""Every latency number on the README page must be recomputable from the committed JSON files."""

from __future__ import annotations

import importlib.util
import json
import math
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
BUIDL = (ROOT / "BUIDL_SUBMISSION.md").read_text(encoding="utf-8")
FIRST = json.loads((ROOT / "docs" / "live_loop_evidence.json").read_text())
BATCH = json.loads((ROOT / "docs" / "live_loop_batch.json").read_text())
RUN14519 = json.loads((ROOT / "docs" / "live_loop_run_14519.json").read_text())
NEW = json.loads((ROOT / "docs" / "live_loop_batch_20261205.json").read_text())
TRACE = json.loads((ROOT / "docs" / "hop_trace.json").read_text())
BATCH_NAME = "live_loop_batch_20261205"
HASH = re.compile(r"^0x[0-9a-f]{64}$")
sys.path.insert(0, str(ROOT / "scripts"))
import check_goals as CHECK  # noqa: E402

_spec = importlib.util.spec_from_file_location("measure_loop_latency", ROOT / "scripts" / "measure_loop_latency.py")
assert _spec is not None and _spec.loader is not None
MLL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(MLL)


def _row(vault: int) -> list[str]:
    lines = [l for l in README.splitlines() if l.startswith(f"| `{vault}` |") and not l.startswith(f"| `{vault}` | [")]
    assert len(lines) == 1, f"README needs exactly one table row for vault {vault}"
    return [c.strip() for c in lines[0].strip("|").split("|")]


def test_hashes_carry_the_0x_prefix() -> None:
    for run in BATCH["runs"] + NEW["runs"]:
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


def test_earlier_wall_clocks_recompute() -> None:
    walls = [FIRST["full_loop_latency_seconds"]] + [
        r["full_loop_latency_seconds"] for r in BATCH["runs"] if r["callback_observed"]
    ]
    observed = [f"{w:.3f}" for w in walls[1:]]
    assert f"wall clocks of {', '.join(observed[:-1])} and {observed[-1]} s" in BUIDL
    assert f"{min(walls):.3f} to {max(walls):.3f} s" in BUIDL


def test_new_batch_summary_recomputes_from_its_runs() -> None:
    assert MLL.summarize_runs(NEW["runs"]) == NEW["summary"]
    s = NEW["summary"]
    assert s["runs"] == s["callbacks_observed"] == 20
    w, k = s["full_loop_latency_seconds"], s["onchain_blocks"]
    assert (
        f"| Wall clock from sending the origin tx | {w['median']:.3f} s | {w['p95']:.3f} s | "
        f"{w['min']:.3f} s | {w['max']:.3f} s |" in README
    )
    assert f"| Base blocks from origin event to callback | {k['median']:g} | {k['p95']:g} | {k['min']:g} | {k['max']:g} |" in README


def test_block_counted_headline_recomputes() -> None:
    secs = sorted(
        r["loop_seconds_from_base_blocks"] for r in TRACE["loops"] if r["lasna_tx_hash"] and r["batch"] == BATCH_NAME
    )
    med, p95 = statistics.median(secs), MLL._nearest_rank(secs, 95)
    assert f"| Block counted loop (200 ms per block) | {med:.1f} s | {p95:.1f} s | {secs[0]:.1f} s | {secs[-1]:.1f} s |" in README
    for page in (README, BUIDL):
        assert f"median {med:.1f} s (p95 {p95:.1f} s)" in page
    # order statistics 6 and 15 of 20 bound the median with binomial coverage 1 - 2 P(X <= 5)
    coverage = 1 - 2 * sum(math.comb(20, i) for i in range(6)) / 2**20
    assert f"The 6th and 15th of the 20 sorted loops, {secs[5]} and {secs[14]} s, give a {coverage:.0%} confidence" in README


def test_goals_table_is_the_checker_output_and_every_goal_is_met() -> None:
    assert CHECK.table() in README
    assert all(ok for _, _, ok in CHECK.goals())


def test_cooldown_burst_claim_recomputes() -> None:
    b = json.loads((ROOT / "docs" / "cooldown_burst_20261205.json").read_text())
    a, skip, c = (b["alerts"][k] for k in ("A_first", "B_inside_cooldown", "C_after_cooldown"))
    assert b["counters_before"]["cooldownSeconds"] == b["cooldown_seconds"] == 30
    assert b["alerts_processed_delta"] == 3 and b["callbacks_triggered_delta"] == 2 and b["passed"]
    assert a["destination_tx_hash"] and c["destination_tx_hash"] and skip["destination_tx_hash"] is None
    assert {a["vault_id"], skip["vault_id"], c["vault_id"]} == {b["vault_id"]}
    for alert in (a, skip, c):
        assert alert["origin_tx_hash"] in README
    for alert in (a, c):
        assert alert["destination_tx_hash"] in README and f"{alert['onchain_blocks']} blocks" in README
    assert "`alertsProcessed` rose by 3 and `callbacksTriggered` by 2" in README


def test_reserves_drop_is_on_record() -> None:
    d = json.loads((ROOT / "docs" / "lasna_reserves_read_20261205.json").read_text())
    before, at_deposit, after = d["reads"]
    assert d["deposit_wei"] - at_deposit["reserves_wei"] == 16_487_800_000_000_000  # one loop's debt settled
    assert f"from {at_deposit['reserves_wei'] / 1e18:.7f} to {after['reserves_wei'] / 1e18:.7f} REACT" in README
    assert before["reserves_wei"] == 0 and after["block"] > at_deposit["block"]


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


def test_legacy_block_time_estimate_recomputes() -> None:
    legacy, base = 7.0, TRACE["base_block_seconds"]
    runs = NEW["runs"]
    blocks = sorted(r["onchain_blocks"] for r in runs)
    secs = [r["loop_seconds_from_base_blocks"] for r in TRACE["loops"] if r["lasna_tx_hash"] and r["batch"] == BATCH_NAME]
    avg, worst = legacy / 2 + base, legacy + base
    assert f"would cost {avg:.1f} s on average and {worst:.1f} s when a full slot passes" in README
    assert f"That average is {avg / base:.1f} Base Sepolia blocks" in README
    assert f"median of {statistics.median(blocks):g} blocks and at most {blocks[-1]}" in README
    assert max(secs) < avg and f"All {len(secs)} loops in the batch, the slowest at {max(secs):.1f} s" in README
    assert f"gives an average floor of {avg:.1f} s, above every loop in my batch" in BUIDL
