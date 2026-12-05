"""The batch summary must report what the runs measured: misses counted, percentiles by nearest rank."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "measure_loop_latency.py"
spec = importlib.util.spec_from_file_location("measure_loop_latency", SCRIPT)
assert spec is not None and spec.loader is not None
mll = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mll)


def _run(wall: float, onchain: int, blocks: int) -> dict:
    return {
        "callback_observed": True,
        "full_loop_latency_seconds": wall,
        "onchain_seconds": onchain,
        "onchain_blocks": blocks,
    }


def test_twenty_runs_median_and_p95_by_nearest_rank() -> None:
    runs = [_run(float(i), i, i) for i in range(1, 21)]  # 1..20
    s = mll.summarize_runs(runs)
    assert s["runs"] == 20 and s["callbacks_observed"] == 20
    assert s["full_loop_latency_seconds"] == {"median": 10.5, "p95": 19.0, "min": 1.0, "max": 20.0}


def test_odd_count_median_is_the_middle_sample() -> None:
    s = mll.summarize_runs([_run(3.0, 2, 9), _run(1.0, 1, 5), _run(2.0, 2, 7)])
    assert s["onchain_blocks"]["median"] == 7


def test_missed_callback_is_counted_and_kept_out_of_the_latency() -> None:
    missed = {
        "callback_observed": False,
        "full_loop_latency_seconds": None,
        "onchain_seconds": None,
        "onchain_blocks": None,
    }
    s = mll.summarize_runs([_run(2.0, 2, 9), missed])
    assert s["runs"] == 2 and s["callbacks_observed"] == 1
    assert s["full_loop_latency_seconds"]["max"] == 2.0


def test_all_missed_gives_no_latency_rather_than_zero() -> None:
    s = mll.summarize_runs([{"callback_observed": False}])
    assert s["callbacks_observed"] == 0 and s["full_loop_latency_seconds"] is None


def test_preflight_counts_loops_after_settling_the_debt() -> None:
    cost = mll.LOOP_COST_WEI
    # the state read after the 2026-12-03 batch: 0.002431 REACT held, one loop owed
    assert mll.loops_affordable(2_431_000_000_000_000, cost) == 0
    assert mll.loops_affordable(cost * 21, cost) == 20
    assert mll.loops_affordable(cost * 2 - 1, 0) == 1
    assert mll.loops_affordable(0, cost) == 0


def test_preflight_counts_reserves_left_by_deposit_to(monkeypatch) -> None:
    # depositTo credits the system contract's reserves, not the contract's own balance.
    # The 2026-12-05 state: 0.002431 REACT held, 0.4235122 REACT in reserves, no debt.
    class Call:
        def __init__(self, value: int) -> None:
            self.value = value

        def call(self) -> int:
            return self.value

    class Functions:
        def debt(self, _addr: str) -> Call:
            return Call(0)

        def reserves(self, _addr: str) -> Call:
            return Call(423_512_200_000_000_000)

    class Eth:
        def get_balance(self, _addr: str) -> int:
            return 2_431_000_000_000_000

        def contract(self, **_kw: object) -> object:
            return type("C", (), {"functions": Functions()})()

    class FakeWeb3:
        HTTPProvider = staticmethod(lambda _url: None)
        to_checksum_address = staticmethod(lambda a: a)

        def __init__(self, _provider: object) -> None:
            self.eth = Eth()

    monkeypatch.setattr(mll, "Web3", FakeWeb3)
    funds, debt = mll.reactive_funding("rpc", "0x18e89df53AD83eC26bB918a2c2357a648326d72b")
    assert (funds, debt) == (425_943_200_000_000_000, 0)
    assert mll.loops_affordable(funds, debt) == 25
