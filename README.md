# Reactive Sentinel

A collateral guard on Base Sepolia. The callback block lands a median 1.4 s after the risk event block (five of six live loops, every hop linked on chain), with no keeper to run. Built on Reactive Network for the [Reactive Omni Buildathon on DoraHacks (#2472)](https://dorahacks.io/hackathon/reactive-omni-buildathon/detail) (track: *Every Second Counts*).

![Reactive Omni Sentinel Architecture](https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/architecture_diagram.png)

[Demo video (2m 24s)](https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/reactive_omni_pitch_demo.mp4)

An origin contract (`OriginRiskEmitter`, restricted with `onlyGuardian`) emits `CollateralRatioAlert`. A Reactive Omni contract (`ReactiveRiskSentinel`, built on `reactive-lib-omni` with `SYSTEM = 0x8888...` and `onlySystem`) checks `currentRatio < minRatio`, enforces per-vault `block.timestamp` cooldowns, increments a monotonic `callbackNonce`, and calls `SYSTEM.requestCallbackV_1_0` targeting `executeDefensiveActionWithNonce` on `DestinationLiquidatorGuard` (`onlyServiceProvider` + `onlyCallbackSender` + `processedActionIds` replay protection). Off-chain, `reactive_sentinel` runs AI triage (`--live-ai`) gated by a deterministic invariant checker (`verify_risk_event`) and turnkey cross-chain deployment + chunked latency measurement scripts (`scripts/deploy_and_verify.sh`, `scripts/measure_loop_latency.py`).

---

## Quickstart

```bash
git clone --recurse-submodules https://github.com/manderson240/reactive-omni-agent.git
cd reactive-omni-agent

# Contracts (needs Foundry)
forge test -vv

# Python tests (invariant checks + mocked live AI triage)
uv sync --extra dev
uv run pytest -q

# Deterministic CLI demo
uv run sentinel

# Live AI triage CLI (Ollama OpenAI-compatible server, invariant-gated)
REACTIVE_MODEL=deepseek-v4.1-flash:cloud uv run sentinel --live-ai
```

### Verified test and live AI CLI outputs from my run

![Reactive Omni Sentinel Verification Output](https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/verification_screenshot.png)

```text
$ forge test -vv
Ran 16 tests for test/ReactiveRiskSentinel.t.sol:ReactiveRiskSentinelTest
[PASS] test_constructor_subscribes_on_omni_system()
[PASS] test_destination_guard_executes_callback_from_authorized_sender()
[PASS] test_destination_guard_nonce_path_rejects_unauthorized_caller()
[PASS] test_destination_guard_rejects_unauthorized_caller_with_correct_sender()
[PASS] test_destination_guard_rejects_unauthorized_reactive_sender()
[PASS] test_destination_guard_replay_protection_blocks_duplicate_nonce()
[PASS] test_end_to_end_reactive_payload_executes_and_blocks_replay_on_guard()
[PASS] test_fuzz_risk_ratio_evaluation(uint256,uint256) (runs: 256)
[PASS] test_origin_emitter_rejects_non_guardian()
[PASS] test_react_ignores_safe_ratio()
[PASS] test_react_ignores_unrelated_event_topics()
[PASS] test_react_rejects_non_system_caller()
[PASS] test_react_triggers_callback_when_ratio_under_threshold()
[PASS] test_reactive_sentinel_increments_callback_nonce()
[PASS] test_reactive_sentinel_rejects_non_deployer_cooldown()
[PASS] test_reactive_sentinel_timestamp_cooldown_blocks_burst_and_allows_after_expiry()
Suite result: ok. 16 passed, 0 failed, 0 skipped

$ uv run pytest -q
28 passed

$ REACTIVE_MODEL=deepseek-v4.1-flash:cloud uv run sentinel --live-ai
[2] Ingesting Risk Event: 'evt-vault-101-margin-call'
    - Vault ID: 101 | Collateral Ratio: 110% | Min Ratio: 125%
    - Invariant Status: DEFICIT DETECTED (Ratio < Threshold)
    - Model (deepseek-v4.1-flash:cloud): action=2 (SupplyCollateral), used=True, overridden=False
    - Rationale: The vault ratio is below the minimum, so supplying collateral is needed to restore it.
    [OK] Invariant Check:   PASSED (0.00ms)
    [OK] Callback Path:     executeDefensiveActionWithNonce(vault=101, action=2)
    [OK] Attestation Sig:   cb9aec2e5fcbba35323eda06...
SENTINEL COMPLETE: checks finished in 10963.13ms
```

---

## How it works

### Contracts

1. [`src/OriginRiskEmitter.sol`](src/OriginRiskEmitter.sol): `onlyGuardian` `emitRiskAlert(vaultId, owner, currentRatio, minRatio, recommendedAction)` emits `CollateralRatioAlert`.
2. [`src/ReactiveRiskSentinel.sol`](src/ReactiveRiskSentinel.sol): extends `reactive-lib-omni`'s `AbstractReactive` (`SYSTEM = 0x8888888888888888888888888888888888888888`). Constructor subscribes directly via `SYSTEM.subscribe(...)` (no `vm` branch). `react(LogRecord)` is guarded with `onlySystem`, enforces `block.timestamp` per-vault cooldowns (`cooldownSeconds`), increments `callbackNonce`, and calls `SYSTEM.requestCallbackV_1_0` encoding `executeDefensiveActionWithNonce(address,uint256,address,uint256,uint256)` with `address(0)` reserved for callback sender injection.
3. [`src/DestinationLiquidatorGuard.sol`](src/DestinationLiquidatorGuard.sol): extends `reactive-lib-omni`'s `AbstractCallback`. Guards `executeDefensiveActionWithNonce` with `onlyServiceProvider`, `onlyCallbackSender(_reactiveSender)` (verifying the injected Reactive contract address), and `processedActionIds[actionId]` replay protection.

### Python package (`src/reactive_sentinel/`)

1. [`verifier.py`](src/reactive_sentinel/verifier.py): `verify_risk_event()` enforces positive IDs/ratios, `action_code in {1, 2, 3}`, and `current_ratio < min_ratio` in <0.1ms.
2. [`model_triage.py`](src/reactive_sentinel/model_triage.py): `triage_risk_event_with_model()` queries any OpenAI-compatible `/v1/chat/completions` endpoint (`REACTIVE_MODEL` / `REACTIVE_BASE_URL`) to classify remediation action (RepayDebt vs SupplyCollateral) and rationale, then gates the response through `verify_risk_event()` so a hallucinated or malformed model output cannot suppress a deficit callback.
3. [`agent.py`](src/reactive_sentinel/agent.py) and [`attestation.py`](src/reactive_sentinel/attestation.py): orchestrate deterministic and live-AI paths and sign HMAC-SHA256 receipts.
4. [`scripts/measure_loop_latency.py`](scripts/measure_loop_latency.py) and [`scripts/deploy_and_verify.sh`](scripts/deploy_and_verify.sh): deploy and verify the deterministic CREATE-addressed Omni pair on Lasna + Base Sepolia, chunk `eth_getLogs` into 150-block windows (respecting Base Sepolia's 200-block RPC cap), and record end-to-end callback latency to `docs/live_loop_evidence.json`.

---

## Live Reactive Omni Deployment & Verified 3-Hop Loop (`84532` <-> `5318007`)

Both chains are deployed and verified on-chain using [`reactive-lib-omni`](lib/reactive-lib-omni), with zero reverts and full 3-hop execution receipts committed in [`docs/live_loop_evidence.json`](docs/live_loop_evidence.json) (`tests/test_receipts.py` checks these match the broadcast receipts).

### Deployed Contracts

| Role | Network (Chain ID) | Address | Deploy tx |
|---|---|---|---|
| `OriginRiskEmitter` | Base Sepolia (`84532`) | [`0x70531feea78c72b49f9c7cc593c78cbff84ad40b`](https://sepolia.basescan.org/address/0x70531feea78c72b49f9c7cc593c78cbff84ad40b) | `0x6122ab84c983b760b4a639392c8398baa803570cc95c00d18cb80a271e4ed434` |
| `ReactiveRiskSentinel` (Omni) | Reactive Lasna (`5318007`) | [`0x18e89df53AD83eC26bB918a2c2357a648326d72b`](https://lasna.reactscan.net/address/0x18e89df53ad83ec26bb918a2c2357a648326d72b) | `0x032ce83680fff037ad1ea208e20b7b1e0ecf13359830a97876f61880c47bfb11` |
| `DestinationLiquidatorGuard` (Omni) | Base Sepolia (`84532`) | [`0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90`](https://sepolia.basescan.org/address/0x80b6b15189fee9015cb1395f7c6448b6a9661e90) | `0x436f03549ecb9d5eacd20858c14e2debcb4200d00030d0740a4c617ed94f54ec` |

*(Initial legacy `reactive-lib` pre-Omni deployment records on Base Sepolia guard `0xcb5f879b266c8ad4b6cbc79608801d4249554d97` tx `0x01da6c566e036598ccb4b2b97d4f2226f0cf4899964813493e9e002803457e81` and Lasna sentinel `0x683f503060578716023d4fd44f82616434c6fc4a` are preserved in [`docs/reactive_omni_feedback_report.md`](docs/reactive_omni_feedback_report.md).)*

### End-to-End 3-Hop Live Callback Evidence (`vault_id: 36410`, **`2.387 s` full loop**)

| Hop | Step | Network | Block | Verified Transaction |
|---|---|---|---|---|
| 1 | Origin `emitRiskAlert` (`110% < 125%`) | Base Sepolia (`84532`) | `66072712` (`0.142 s` confirm) | [`0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed`](https://sepolia.basescan.org/tx/0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed) |
| 2 | Omni `SYSTEM.trigger` -> `requestCallbackV_1_0` | Reactive Lasna (`5318007`) | Confirmed | [`0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4`](https://lasna.reactscan.net/tx/0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4) |
| 3 | Destination `RebalanceExecuted` callback | Base Sepolia (`84532`) | `66072721` (`2.387 s` total loop) | [`0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9`](https://sepolia.basescan.org/tx/0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9) |

The callback landed 9 blocks after the origin event, 2 s apart by block timestamps (`1796136411` and `1796136413`). The 2.387 s figure is wall clock time from sending the origin transaction, measured by a script that polled every 2 s, so it is an upper bound. The script now polls every 0.25 s and records `onchain_blocks` and `onchain_seconds` as well.

Repeat runs on 2026-12-03 with the 0.25 s polling (`uv run python scripts/measure_loop_latency.py --runs 20`, raw results in [`docs/live_loop_batch.json`](docs/live_loop_batch.json)). Vault `14519` ran in an earlier batch whose record file was overwritten, so [`docs/live_loop_run_14519.json`](docs/live_loop_run_14519.json) holds only what the chain shows and has no wall clock figure:

| Vault | Blocks | On chain | Wall clock |
|---|---|---|---|
| `14519` | 7 | 2 s | not recorded (origin `0x6c81eaaea251d65f6aa89eb4a4d9c49a5fe5b711701c66cc63ff1f44861d25c9`, callback `0xdd46a64e5fb9a526f1c313fb1a6c60d696fab800fa19d26bcc78cca59e919e08`) |
| `15326` | 4 | 1 s | 1.300 s |
| `15327` | 7 | 2 s | 1.952 s |
| `15328` | 5 | 1 s | 1.791 s |
| `15329` | missed | missed | missed |

Vault `15329` is a miss. The callback was not called because the sentinel's Lasna execution debt exceeded its balance, see Limits. The batch stopped there.

Across the five loops with a callback, the callback landed 4 to 9 blocks (median 7) and 1 to 2 s by block timestamps after the origin event. Wall clock is on record for four of them (36410, 15326, 15327, 15328): 1.300 to 2.387 s, median 1.871 s, n=4, and the 2.387 s figure is an upper bound because that run polled every 2 s.

### Every hop on chain, all five loops ([`scripts/trace_hops.py`](scripts/trace_hops.py))

Base Sepolia makes a block every 200 ms (3000 blocks in 600 s), so counting blocks times the loop more finely than whole second timestamps or my polling. `trace_hops.py` reads public RPCs with no key, finds the Lasna transaction for each origin event, and keeps it only if the Lasna receipt's `refTx` field equals the origin hash, so each row below is linked by the chain itself. Output: [`docs/hop_trace.json`](docs/hop_trace.json).

| Vault | Origin (Base Sepolia) | Reactive (Lasna) | Callback (Base Sepolia) | Base blocks | Loop |
|---|---|---|---|---|---|
| `36410` | [`0x7a12a51a`](https://sepolia.basescan.org/tx/0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed) | [`0x04c5fe4f`](https://lasna.reactscan.net/tx/0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4) | [`0x316563c1`](https://sepolia.basescan.org/tx/0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9) | 9 | 1.8 s |
| `14519` | [`0x6c81eaae`](https://sepolia.basescan.org/tx/0x6c81eaaea251d65f6aa89eb4a4d9c49a5fe5b711701c66cc63ff1f44861d25c9) | [`0xcb079734`](https://lasna.reactscan.net/tx/0xcb079734ad9cb6485f55653b7996e5882e0689823bb0cb15e9d5407bddfea1c2) | [`0xdd46a64e`](https://sepolia.basescan.org/tx/0xdd46a64e5fb9a526f1c313fb1a6c60d696fab800fa19d26bcc78cca59e919e08) | 7 | 1.4 s |
| `15326` | [`0x553b2e8f`](https://sepolia.basescan.org/tx/0x553b2e8f683b1f70850d16c8652bbd5a9369cffb75fa4cbc683b9093c004d39b) | [`0x87ed8b9d`](https://lasna.reactscan.net/tx/0x87ed8b9d1fdeff4469723b3f0c3ace53b3dd41f8b290caac9f7cc0c0f3eaf9a0) | [`0xb443f219`](https://sepolia.basescan.org/tx/0xb443f219ccab13356985d1747b35d62310b5c750e9a058cefb3eb2fedcd52765) | 4 | 0.8 s |
| `15327` | [`0x810aeb2e`](https://sepolia.basescan.org/tx/0x810aeb2e106486a146333186f1b7c4c012698bcba37f8dfe5d6bc3f4c8d506ff) | [`0xa0957b73`](https://lasna.reactscan.net/tx/0xa0957b736f5a0eb04ca869a9bf33e77deed9df8194af2e3f46eee4c239b3cbf4) | [`0x6c7073a9`](https://sepolia.basescan.org/tx/0x6c7073a90948cd00f5c7227e795d0c54023ff252df7f703991b540b929f306ac) | 7 | 1.4 s |
| `15328` | [`0x69d58148`](https://sepolia.basescan.org/tx/0x69d58148c3cd010da12609f23eccac05dc90b1c6b16f92e60ddf321394abffe5) | [`0x2c64c2b1`](https://lasna.reactscan.net/tx/0x2c64c2b134d818c1e368e9543ed1b01f03d050b5aa62e58387bc26ae14e34e68) | [`0x2f904789`](https://sepolia.basescan.org/tx/0x2f904789ca8a90d8d75f0dc00a1b72a07cf6eff5a6d032c0c8294055a178c634) | 5 | 1.0 s |

The callback landed 0.8 to 1.8 s after the origin event, median 1.4 s (n=5), at 0.2 s resolution. This is my headline latency. It runs from the block that holds the origin event to the block that holds the callback, so it leaves out the time to submit the origin transaction and is a floor, which is why the wall clock figures in the batch section run higher. For vault `15329` the trace finds no Callback log from the system contract for the origin event, which matches the debt stop in Limits. With five loops the range 0.8 to 1.8 s is also a 94% confidence interval for the median of landed callbacks (the chance that all five land on one side of the true median is 2 x 0.5^5 = 6.25%). That holds if the loops are independent and alike, which they only roughly are, since three of them ran within 11 s of each other. The sixth loop missed and is not counted. I report no p95 at n=5, since it would just be the slowest loop.

I compared the median with the floor the two chains allow. I assume Reactive acts in the next Lasna block after the origin event, and the callback then needs at least one 200 ms Base block. The whole second timestamps cannot confirm the first part. I measured Lasna at 1.0884 s per block over 40000 blocks, so the wait for the next Lasna block averages half of that. The two chains alone therefore cost 0.74 s on average and 1.29 s when a full Lasna slot passes. My median sits 0.66 s above the average floor, and the fastest loop (0.8 s) sits 0.06 s above it. I have not measured what makes up the rest. It includes up to 0.2 s of Base block rounding and whatever Reactive spends observing the event and relaying the callback.

Run `python3 scripts/trace_hops.py --check` to rederive every row and the Lasna block time from the public RPCs. It exits 1 if anything differs from the committed JSON. The tests only check that this README matches the committed JSON. I do not split the time between the two legs. Lasna stamps two of the reactive transactions one second earlier than the origin block, so the two chains' whole second clocks disagree by up to a second, which is as large as the legs themselves.

Prior warm-up callback proof (`callbackNonce: 1`): Lasna `0x4a93ad5a5c9fca76fc25bf5aa76c5aa71c5595aa9776335c9ce4868d928de27f` -> Base Sepolia block `66072443` `0xf5954b572f4154e429acee282cc1da0a03750650c6b82eba713d461412da4e73`. On-chain counters match `alertsProcessed = 2`, `callbacksTriggered = 2`, and `totalRebalances = 2`.

```bash
bash scripts/deploy_and_verify.sh
```

---

## Tests

```bash
~/.foundry/bin/forge test      # 16 Foundry Omni tests, 256 fuzz runs
uv run pytest -q               # 28 passed
```

Foundry covers `onlySystem` enforcement, `SYSTEM.subscribe`, `requestCallbackV_1_0` payload checks, cooldowns, nonces, access control, and `onlyServiceProvider` + `onlyCallbackSender` guard replay rejection using a mock `0x8888...` system contract. Pytest covers the invariant checker, the model gate with a mocked endpoint, attestation signing with no key in the source, and the receipt + live loop checks above.

---

## Limits

- Each loop costs the sentinel about 0.0165 REACT of Lasna execution debt (each loop charged exactly 0.0164878 REACT, traced block by block on Lasna in `docs/lasna_debt_read_20261203.json`: two loops were paid from the 0.0354 REACT left after `coverDebt()`, and the third left 0.0164878 owed against 0.0024 remaining). When the debt is larger than the contract's balance the system stops calling `react()`, so the alert waits until someone funds the contract and calls `coverDebt()`. `--runs` now reads the contract's balance and debt on Lasna before each run and stops before a loop it cannot pay for (`loops_affordable` in `scripts/measure_loop_latency.py`), and it still stops at the first missed callback. The fifth loop of the 2026-12-03 batch (vault `15329`) was that miss.
- Cooldown enforcement inside `ReactiveRiskSentinel` is verified with Foundry `vm.warp` (`test_reactive_sentinel_timestamp_cooldown_blocks_burst_and_allows_after_expiry`). Live Lasna tests exercised distinct vaults without hitting a burst cooldown.
- `executeDefensiveAction` (no nonce) remains callable by the proxy under `onlyServiceProvider` and `onlyCallbackSender`, while `ReactiveRiskSentinel` emits only the nonce-protected `executeDefensiveActionWithNonce` path.
- The HMAC receipt is a shared secret signature made off-chain, not an on-chain proof. The key comes from `SENTINEL_HMAC_KEY`, or a random key per run.
- Live AI triage needs an OpenAI-compatible endpoint. If it fails, the deterministic invariant result is used.

---

## Future roadmap

1. **Unichain Sepolia Hook Integration**: Wire `DestinationLiquidatorGuard` callbacks into a Unichain Sepolia hook for automated pool-level protective actions when collateral ratios breach thresholds.
2. **Multi-Vault Circuit-Breaker Telemetry**: Export per-vault cooldown triggers, replay rejection events, and signed HMAC attestation receipts into an operator telemetry stream.
3. **Production Keeper Funding Monitor**: Alert operators whenever `0x8888...` reserves drop below 5 callbacks worth of gas.

---

## Hackathon deliverables

- Logo (`1024x1024`): [`docs/reactive_omni_logo.png`](docs/reactive_omni_logo.png)
- Architecture diagram (`2560x1440`): [`docs/architecture_diagram.png`](docs/architecture_diagram.png)
- Verification output screenshot (`1600x900`): [`docs/verification_screenshot.png`](docs/verification_screenshot.png)
- Feedback report: [`docs/reactive_omni_feedback_report.md`](docs/reactive_omni_feedback_report.md)
- Pitch walkthrough video (`143.8 s` (2m 24s), `2560x1440` H.264/AAC, under the 3 minute limit): [`docs/reactive_omni_pitch_demo.mp4`](https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/reactive_omni_pitch_demo.mp4)
- Built during the event: the buildathon started 2026-11-05 and the first commit is 2026-11-26 (`git log --reverse`). All code is from that window.
- Submission form text: [`BUIDL_SUBMISSION.md`](BUIDL_SUBMISSION.md)

## License

MIT
