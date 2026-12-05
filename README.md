# Reactive Omni Sentinel

A collateral guard on Base Sepolia. The callback block lands a median 0.9 s (p95 1.6 s) after the risk event block, counted in Base Sepolia block time (1.4 s median wall clock from sending the origin tx), over a 20 loop live batch where all 20 callbacks landed, every hop linked on chain, with no keeper to run. Built on Reactive Network for the [Reactive Omni Buildathon on DoraHacks (#2472)](https://dorahacks.io/hackathon/reactive-omni-buildathon/detail) (track: *Every Second Counts*).

![Reactive Omni Sentinel Architecture](https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/architecture_diagram.png)

[Demo video (2m 38s)](https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/reactive_omni_pitch_demo.mp4)

### For judges

| Criterion | Where the evidence is |
| --- | --- |
| Execution | Three contracts live, two on Base Sepolia and the sentinel on Lasna. 20 of 20 callbacks landed in one batch, see [the goals table](#goals-for-the-every-second-counts-track) and [every hop on chain](#every-hop-on-chain-all-25-landed-latency-loops-scriptstrace_hopspy). |
| Integration | `ReactiveRiskSentinel` uses `reactive-lib-omni`, `SYSTEM.subscribe` and `requestCallbackV_1_0`. The guard accepts only the callback proxy and the sentinel's RVM id. |
| Usefulness | Median 0.9 s (p95 1.6 s) from the alert block to the callback block by block time, 1.4 s median wall clock, with no keeper, and a per vault cooldown shown on live blocks. The guard records the defensive action and does not move collateral yet, see [Limits](#limits). |
| Craft | 16 Foundry tests, 35 pytest tests, and tests that re-read every latency number in this README from the committed records. All three contracts are source verified on Sourcify, see [Deployed Contracts](#deployed-contracts). |

Check it on chain in a minute, read only, with Foundry's `cast`:

```bash
# Lasna: alerts the sentinel handled and callbacks it sent (one alert was skipped by the cooldown)
cast call 0x18e89df53AD83eC26bB918a2c2357a648326d72b "alertsProcessed()(uint256)" --rpc-url https://lasna-rpc.rnk.dev/
cast call 0x18e89df53AD83eC26bB918a2c2357a648326d72b "callbacksTriggered()(uint256)" --rpc-url https://lasna-rpc.rnk.dev/
# Base Sepolia: actions the guard accepted, which should equal callbacksTriggered
cast call 0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90 "totalRebalances()(uint256)" --rpc-url https://sepolia.base.org
```

On 2026-12-05 these returned 29, 28 and 28. The numbers grow if I run more loops.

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

### Configuration

The offline tests and the CLI demo need no configuration. The live scripts read `.env`. Copy [`.env.example`](.env.example) and fill it in. `PRIVATE_KEY` is a burner testnet key. The RPC URLs are `ORIGIN_RPC_URL` and `DEST_RPC_URL` (both Base Sepolia) and `REACTIVE_LASNA_RPC_URL`. `ORIGIN_CONTRACT`, `DESTINATION_CONTRACT` and `REACTIVE_CONTRACT` are written by `scripts/deploy_and_verify.sh`. `REACTIVE_MODEL`, `REACTIVE_BASE_URL` and `REACTIVE_API_KEY` are only for `--live-ai`.

```bash
uv run python scripts/measure_loop_latency.py --runs 20 --output docs/my_batch.json  # live latency batch
python3 scripts/check_goals.py          # goals table, exits 1 if a goal is missed
python3 scripts/trace_hops.py --check   # rebuilds the hop trace from both chains and compares
```

### Verified outputs from my runs

The screenshot is the 2026-12-05 run of the tests, the goals check and the trace check. The text below is the test run and one live AI CLI run.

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
35 passed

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

The source of all three is verified on Sourcify: the guard ([exact match](https://repo.sourcify.dev/84532/0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90)) and the sentinel on Lasna ([exact match](https://repo.sourcify.dev/5318007/0x18e89df53AD83eC26bB918a2c2357a648326d72b)) match byte for byte, including metadata. The origin emitter ([match](https://repo.sourcify.dev/84532/0x70531FEeA78c72B49f9C7CC593c78cbff84AD40b)) matches its bytecode, but its metadata hash differs from my current build.

*(Initial legacy `reactive-lib` pre-Omni deployment records on Base Sepolia guard `0xcb5f879b266c8ad4b6cbc79608801d4249554d97` tx `0x01da6c566e036598ccb4b2b97d4f2226f0cf4899964813493e9e002803457e81` and Lasna sentinel `0x683f503060578716023d4fd44f82616434c6fc4a` are preserved in [`docs/reactive_omni_feedback_report.md`](docs/reactive_omni_feedback_report.md).)*

### First live loop, 2026-12-03 (`vault_id: 36410`, `2.387 s` wall clock with 2 s polling)

| Hop | Step | Network | Block | Verified Transaction |
|---|---|---|---|---|
| 1 | Origin `emitRiskAlert` (`110% < 125%`) | Base Sepolia (`84532`) | `66072712` (`0.142 s` confirm) | [`0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed`](https://sepolia.basescan.org/tx/0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed) |
| 2 | Omni `SYSTEM.trigger` -> `requestCallbackV_1_0` | Reactive Lasna (`5318007`) | `9702510` | [`0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4`](https://lasna.reactscan.net/tx/0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4) |
| 3 | Destination `RebalanceExecuted` callback | Base Sepolia (`84532`) | `66072721` (`2.387 s` total loop) | [`0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9`](https://sepolia.basescan.org/tx/0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9) |

The callback landed 9 blocks after the origin event, 2 s apart by block timestamps (`1796136411` and `1796136413`). The 2.387 s figure is wall clock time from sending the origin transaction, measured by a script that polled every 2 s, so it is an upper bound. The script now polls every 0.25 s and records `onchain_blocks` and `onchain_seconds` as well.

### Goals for the Every Second Counts track

These are the goals I had in mind for the batch. They were first committed together with its results, so they are not pre-registered. `python3 scripts/check_goals.py` recomputes the table from the committed JSON and exits 1 if a goal is missed. I set no latency threshold, because one picked after seeing the numbers would prove nothing.

| Goal | Measured | Met |
| --- | --- | --- |
| At least 20 landed loops in one batch, median and p95 reported | 20 of 20, median 0.9 s, p95 1.6 s | yes |
| No missed callback in that batch | 0 missed | yes |
| Every landed latency loop linked to its Lasna tx by refTx | 25 of 25 | yes |
| Cooldown shown on live Lasna blocks | 3 alerts, 2 callbacks, second alert skipped | yes |

### 20 loop batch, 2026-12-05

`uv run python scripts/measure_loop_latency.py --runs 20 --output docs/live_loop_batch_20261205.json` ran one vault per loop with a 3 s pause between loops, polling every 0.25 s. All 20 callbacks landed. Raw results are in [`docs/live_loop_batch_20261205.json`](docs/live_loop_batch_20261205.json).

| Measure (n=20) | Median | p95 | Min | Max |
|---|---|---|---|---|
| Base blocks from origin event to callback | 4.5 | 8 | 3 | 9 |
| Block counted loop (200 ms per block) | 0.9 s | 1.6 s | 0.6 s | 1.8 s |
| Wall clock from sending the origin tx | 1.418 s | 2.097 s | 0.990 s | 2.391 s |

The p95 is by nearest rank, the 19th of 20. The block counted loop is my headline. It runs from the block that holds the origin event to the block that holds the callback, so it leaves out the time to submit the origin transaction, which is why the wall clock runs higher. The 6th and 15th of the 20 sorted loops, 0.8 and 1.2 s, give a 96% confidence interval for the median by binomial order statistics. That assumes the loops are independent and alike. They ran 3 s apart on one sentinel, so it is an approximation.

### Cooldown on live Lasna blocks

`ReactiveRiskSentinel` skips a vault's callback while Lasna's `block.timestamp` is inside that vault's cooldown. On 2026-12-05 I called `setCooldownSeconds(30)`, ran [`scripts/cooldown_burst.py`](scripts/cooldown_burst.py), then set it back to 0. The script sends three alerts for one vault (`266664`) and reads the sentinel's counters on Lasna before and after. The record is [`docs/cooldown_burst_20261205.json`](docs/cooldown_burst_20261205.json), and its `counters_before` holds the `cooldownSeconds` value of 30 read on chain.

| Alert | Sent | Origin (Base Sepolia) | Callback (Base Sepolia) |
|---|---|---|---|
| A | first | [`0x5c92a17d`](https://sepolia.basescan.org/tx/0x5c92a17d75278355d4406bd1b570d330e0badffb61f64c31d8b791dd6bde2f1e) | [`0x3f694c4a`](https://sepolia.basescan.org/tx/0x3f694c4a48107617cdf35ee9b16ee1f99ee5ff0f2b0ecbfbf3502ba26d0d3b2c), 5 blocks |
| B | 26 s after A, inside the 30 s window | [`0xf368d3be`](https://sepolia.basescan.org/tx/0xf368d3be3e4585bb6df572d54fdcedb03aa00acb96a1b74b3d9c3e4def312916) | none |
| C | after waiting out the window | [`0x69f4d602`](https://sepolia.basescan.org/tx/0x69f4d60206dfc37ecbbe03a44205c4e15f9e9832e20d2bc407f1087a6a0678a0) | [`0x52811120`](https://sepolia.basescan.org/tx/0x528111202a86a40b32036082de1b123183f5ffba1629f8fe147b884857ae9285), 7 blocks |

`alertsProcessed` rose by 3 and `callbacksTriggered` by 2, so the sentinel saw alert B and chose not to call back.

### Earlier loops

Repeat runs on 2026-12-03 with the 0.25 s polling (`uv run python scripts/measure_loop_latency.py --runs 20`, raw results in [`docs/live_loop_batch.json`](docs/live_loop_batch.json)). Vault `14519` ran in an earlier batch whose record file was overwritten, so [`docs/live_loop_run_14519.json`](docs/live_loop_run_14519.json) holds only what the chain shows and has no wall clock figure:

| Vault | Blocks | On chain | Wall clock |
|---|---|---|---|
| `14519` | 7 | 2 s | not recorded (origin `0x6c81eaaea251d65f6aa89eb4a4d9c49a5fe5b711701c66cc63ff1f44861d25c9`, callback `0xdd46a64e5fb9a526f1c313fb1a6c60d696fab800fa19d26bcc78cca59e919e08`) |
| `15326` | 4 | 1 s | 1.300 s |
| `15327` | 7 | 2 s | 1.952 s |
| `15328` | 5 | 1 s | 1.791 s |
| `15329` | missed | missed | missed |

Vault `15329` is a miss. The callback was not called because the sentinel's Lasna execution debt exceeded its balance, see Limits. The batch stopped there.

Over all 26 latency loops I ran, 25 callbacks landed. The one miss is vault `15329`. The two landed callbacks of the cooldown test are not counted in the latency figures.

### Every hop on chain, all 25 landed latency loops ([`scripts/trace_hops.py`](scripts/trace_hops.py))

Base Sepolia makes a block every 200 ms (3000 blocks in 600 s), so counting blocks times the loop more finely than whole second timestamps or my polling. `trace_hops.py` reads public RPCs with no key, finds the Lasna transaction for each origin event, and keeps it only if the Lasna receipt's `refTx` field equals the origin hash, so each row below is linked by the chain itself. Output: [`docs/hop_trace.json`](docs/hop_trace.json).

| Vault | Origin (Base Sepolia) | Reactive (Lasna) | Callback (Base Sepolia) | Base blocks | Loop |
|---|---|---|---|---|---|
| `36410` | [`0x7a12a51a`](https://sepolia.basescan.org/tx/0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed) | [`0x04c5fe4f`](https://lasna.reactscan.net/tx/0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4) | [`0x316563c1`](https://sepolia.basescan.org/tx/0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9) | 9 | 1.8 s |
| `14519` | [`0x6c81eaae`](https://sepolia.basescan.org/tx/0x6c81eaaea251d65f6aa89eb4a4d9c49a5fe5b711701c66cc63ff1f44861d25c9) | [`0xcb079734`](https://lasna.reactscan.net/tx/0xcb079734ad9cb6485f55653b7996e5882e0689823bb0cb15e9d5407bddfea1c2) | [`0xdd46a64e`](https://sepolia.basescan.org/tx/0xdd46a64e5fb9a526f1c313fb1a6c60d696fab800fa19d26bcc78cca59e919e08) | 7 | 1.4 s |
| `15326` | [`0x553b2e8f`](https://sepolia.basescan.org/tx/0x553b2e8f683b1f70850d16c8652bbd5a9369cffb75fa4cbc683b9093c004d39b) | [`0x87ed8b9d`](https://lasna.reactscan.net/tx/0x87ed8b9d1fdeff4469723b3f0c3ace53b3dd41f8b290caac9f7cc0c0f3eaf9a0) | [`0xb443f219`](https://sepolia.basescan.org/tx/0xb443f219ccab13356985d1747b35d62310b5c750e9a058cefb3eb2fedcd52765) | 4 | 0.8 s |
| `15327` | [`0x810aeb2e`](https://sepolia.basescan.org/tx/0x810aeb2e106486a146333186f1b7c4c012698bcba37f8dfe5d6bc3f4c8d506ff) | [`0xa0957b73`](https://lasna.reactscan.net/tx/0xa0957b736f5a0eb04ca869a9bf33e77deed9df8194af2e3f46eee4c239b3cbf4) | [`0x6c7073a9`](https://sepolia.basescan.org/tx/0x6c7073a90948cd00f5c7227e795d0c54023ff252df7f703991b540b929f306ac) | 7 | 1.4 s |
| `15328` | [`0x69d58148`](https://sepolia.basescan.org/tx/0x69d58148c3cd010da12609f23eccac05dc90b1c6b16f92e60ddf321394abffe5) | [`0x2c64c2b1`](https://lasna.reactscan.net/tx/0x2c64c2b134d818c1e368e9543ed1b01f03d050b5aa62e58387bc26ae14e34e68) | [`0x2f904789`](https://sepolia.basescan.org/tx/0x2f904789ca8a90d8d75f0dc00a1b72a07cf6eff5a6d032c0c8294055a178c634) | 5 | 1.0 s |
| `49940` | [`0x92fe48a7`](https://sepolia.basescan.org/tx/0x92fe48a78f6db20bdee3c477af666cd84c05800b6d030e3b60c4a39041f1db5a) | [`0x1ba25a67`](https://lasna.reactscan.net/tx/0x1ba25a671fc9cc7eea1e41cad2f36c00b497275da2d6ef29db473bcae45b24ac) | [`0x08e7c2f8`](https://sepolia.basescan.org/tx/0x08e7c2f8df30e894f3a816f48970a33aa735f266b0c8729aa817b3f460e13854) | 6 | 1.2 s |
| `49941` | [`0x54fe7ae8`](https://sepolia.basescan.org/tx/0x54fe7ae8b2c8de23aec8c8e8e79f6ea04558f142dba5583137832fe4fe1eb69a) | [`0x0b5f4325`](https://lasna.reactscan.net/tx/0x0b5f432591c42815a378774c2462c7f9b32a5ec79298f16a1c0ff008237409a2) | [`0xe1504a6e`](https://sepolia.basescan.org/tx/0xe1504a6e3a04adbb05a0b5402bf0fae6f86728727f37243b2829f4c227db4086) | 4 | 0.8 s |
| `49942` | [`0x29207f91`](https://sepolia.basescan.org/tx/0x29207f9152a4f6f9064f247a89dcbc894e103151af9f2298d05fd37be74049d6) | [`0xe0c15761`](https://lasna.reactscan.net/tx/0xe0c1576190fcc17c7e8115f85c075a14e575b2cc62dd4f51df9cf475c0059de6) | [`0xd288bebf`](https://sepolia.basescan.org/tx/0xd288bebf9338c0456e8853e4240abdcba57d3cc6fe768439b53cb6c59c556b44) | 9 | 1.8 s |
| `49943` | [`0xf241864b`](https://sepolia.basescan.org/tx/0xf241864ba4ac20cc77c07882fec9ff62891ac8673edc7657e598e1e53c1abc10) | [`0xf51320a5`](https://lasna.reactscan.net/tx/0xf51320a553a4b9e7cb59a02c9388c4172bc3b43e356303db3ee3e99d53c1bfaf) | [`0x662ec57e`](https://sepolia.basescan.org/tx/0x662ec57e9798eb4b6dc845b525d321c8fcc96f52b356f737989a9be7358b5503) | 5 | 1.0 s |
| `49944` | [`0xa11de079`](https://sepolia.basescan.org/tx/0xa11de07989349f4ad28ba77afa6692b9081db510e87403ce8ea05fa39363b275) | [`0xec5c38eb`](https://lasna.reactscan.net/tx/0xec5c38ebc4eb80cfb2ffcd73c445cc08f80b06b438fdb1f26c061578922562b2) | [`0x93ff4b00`](https://sepolia.basescan.org/tx/0x93ff4b00dab1f8e2d5d82ceabb122e1fccece24af06f12abd36e17c6389a1a7c) | 4 | 0.8 s |
| `49945` | [`0xd70031c1`](https://sepolia.basescan.org/tx/0xd70031c1fb19627d51d9a62d519cb53ee7ad8db69771338fd602522f84984509) | [`0x587fd63e`](https://lasna.reactscan.net/tx/0x587fd63e49f05aaedbba0d9cfd3429b7969597ab35ae37f0f987ceecc170a476) | [`0x6353fdb0`](https://sepolia.basescan.org/tx/0x6353fdb0e108df690ddd4bc444c5a35ac537ecbffa85c8f92bbd0066e8f109a5) | 5 | 1.0 s |
| `49946` | [`0x760b7cc4`](https://sepolia.basescan.org/tx/0x760b7cc45f60053a3ec0c22436775e6da96fce38e8b9b207359188a09bb0a059) | [`0xb061916e`](https://lasna.reactscan.net/tx/0xb061916e581538e114c1bc1e0792daa008fdfdcd68f3187982de541fae7b1dd3) | [`0xed7491cd`](https://sepolia.basescan.org/tx/0xed7491cd2b555f75d179c335f0a60af660b9f395c894a6a050f505e0b4d94750) | 3 | 0.6 s |
| `49947` | [`0xbf2906e6`](https://sepolia.basescan.org/tx/0xbf2906e6610a7dd7fc0c329728157288205858cff0e674a9841596b039f357c9) | [`0x296e22e3`](https://lasna.reactscan.net/tx/0x296e22e34f0cc44d241c353902b18ae6070f6603a9dfecf90d8424457780a131) | [`0x33cde094`](https://sepolia.basescan.org/tx/0x33cde094e69c17e79f999740fdc2897f206c5165b1e9d5e0c732a3c05897593c) | 4 | 0.8 s |
| `49948` | [`0x4dbb6e8b`](https://sepolia.basescan.org/tx/0x4dbb6e8bec6cd09d080b2ed0aecaae59bb36433a00a815c814bf82a70ce972af) | [`0x07b4b68c`](https://lasna.reactscan.net/tx/0x07b4b68c68d67a89a1f4004c1371af56071004ada2d1a1d873e18508049d34f9) | [`0xee082c72`](https://sepolia.basescan.org/tx/0xee082c72e2d7f543f9b26123dfba5a37c1824396b08df2b6eaed31e71026dac0) | 5 | 1.0 s |
| `49949` | [`0x3134010f`](https://sepolia.basescan.org/tx/0x3134010fc6821c8ecfe6027e6633952335dca5aeed1fe279865f3ebee8da259c) | [`0x77b90a9e`](https://lasna.reactscan.net/tx/0x77b90a9eda735b6ac1fe1e148b7d323bdc50804b8f02b8bb8a340da1b7c32d6e) | [`0x2221c6b4`](https://sepolia.basescan.org/tx/0x2221c6b44ce56030bf812be7f5fe2990416bccf10a16c81d4cca66c39bfacbb2) | 5 | 1.0 s |
| `49950` | [`0x88c9af87`](https://sepolia.basescan.org/tx/0x88c9af8768448e50ceac28503a3bcac30d7a209b610f496f64f7028de8a7c438) | [`0x8c5c2501`](https://lasna.reactscan.net/tx/0x8c5c25011994dbf950c260c2ce3e66f5f78074f015c227f2d31ccbf6a9bd32f5) | [`0x46014563`](https://sepolia.basescan.org/tx/0x460145630feae42aaa3567c28f69fb70e02d7527a773ca8b307166e55e90fa84) | 8 | 1.6 s |
| `49951` | [`0x3433edb5`](https://sepolia.basescan.org/tx/0x3433edb5c1f8d922366782ce88230f9846a9f85ff3d2659f8f62e5c3c43384a0) | [`0x480b20a8`](https://lasna.reactscan.net/tx/0x480b20a8f3481a7964c46dbf34f0e4687b6a5b8ede68296999511b252447a26a) | [`0xa645fb3c`](https://sepolia.basescan.org/tx/0xa645fb3cdedfb34edd7721982dce01b93fa3964a8c67ee1b9893d13299158136) | 7 | 1.4 s |
| `49952` | [`0x2fe380e8`](https://sepolia.basescan.org/tx/0x2fe380e83009f1175226566b1997a58c7135cfbb1edbda27ada4ac94ca471fe2) | [`0x5e2b1ac9`](https://lasna.reactscan.net/tx/0x5e2b1ac9e160a13e8c2b17487ece4c3da4941dbc603b1f4a7948366addf31165) | [`0x218c58b4`](https://sepolia.basescan.org/tx/0x218c58b4665d29634841cb547b8bdfd15b4ea9d88d424565088067d2c440050d) | 4 | 0.8 s |
| `49953` | [`0x5d64e6a2`](https://sepolia.basescan.org/tx/0x5d64e6a2644af0267c86fab49d9a4826fbe2e6a7058f630d41ef35cb9456669c) | [`0x325aea7b`](https://lasna.reactscan.net/tx/0x325aea7b1bfe4948e9267b19b9b46d6809a7f79d66cc92fee84d32709e58fb69) | [`0x3c255007`](https://sepolia.basescan.org/tx/0x3c255007967894c32edcbe7267287d33df60a77cac015035ec43aad902451e7d) | 7 | 1.4 s |
| `49954` | [`0x655c8d27`](https://sepolia.basescan.org/tx/0x655c8d2720bfdfbd6f43d514d23a7bb209f0579a63032ed14278e31eb50fbdec) | [`0x2c47c888`](https://lasna.reactscan.net/tx/0x2c47c888fa7d54a69d92e0dae9dc301ec7f25b77162903f0073e2b2a58b6444f) | [`0xfb3b13c5`](https://sepolia.basescan.org/tx/0xfb3b13c5164c95c10fddf401178b6912faf54856ddf1c93f0804a39c773d3b71) | 3 | 0.6 s |
| `49955` | [`0x9866a6c5`](https://sepolia.basescan.org/tx/0x9866a6c5fcac1882522a41db54fd2504d54acd0e85a9e468b0a6332a605e606f) | [`0x227914af`](https://lasna.reactscan.net/tx/0x227914aff215786cbb28b1545b6fb6aaa61010c5eb4876a9c06a863d55fcacb4) | [`0x000c7fa9`](https://sepolia.basescan.org/tx/0x000c7fa9e6ea20f6ccf98a37ed53ab907826440e4f94a74d251ae8dc21ed0ba3) | 4 | 0.8 s |
| `49956` | [`0x7853de22`](https://sepolia.basescan.org/tx/0x7853de2275d9017307a944aede65af3bd1a782c9d7f56f8fa289d60cf6830a8f) | [`0x87186ce7`](https://lasna.reactscan.net/tx/0x87186ce708ee0d22549697b5652c0f441ddd608c169c9277e1ed076a4a7d60e8) | [`0x42e7dc55`](https://sepolia.basescan.org/tx/0x42e7dc554ad2fca03359be98fc8afc14f0fe300ebe80624e8e6c205b06e4d0f5) | 3 | 0.6 s |
| `49957` | [`0xee27b7e5`](https://sepolia.basescan.org/tx/0xee27b7e579abf722a2ce10378d132ee80accf90b1788b8488146f37f73031629) | [`0x7b8f20c9`](https://lasna.reactscan.net/tx/0x7b8f20c93d1cc21e9cc1124b49fbef48b7ba2c28746719d7a3086e5b96bba8f1) | [`0x18c46c16`](https://sepolia.basescan.org/tx/0x18c46c16100b21ef12a7763f37ecbaefc805b400b7eac8d06d63f9397fe6f7db) | 3 | 0.6 s |
| `49958` | [`0x256c54af`](https://sepolia.basescan.org/tx/0x256c54afc75d8294a8c98bf062ac6d778ea0976abbc12f9165a4bdddf1298546) | [`0xa92621f8`](https://lasna.reactscan.net/tx/0xa92621f8610a718d30946920e7197dc8dd6628452cefa1665eea9214cc7207b4) | [`0x5682133f`](https://sepolia.basescan.org/tx/0x5682133f78787e732cb214da63bace42a5ba3f1c968dc9a132eec62cc78411c2) | 8 | 1.6 s |
| `49959` | [`0x79b1e432`](https://sepolia.basescan.org/tx/0x79b1e4329c8c2c2f91a4ddabd29ba3ccb4620ffd61f4b1f8489f93e0231f2ab2) | [`0xbe39b961`](https://lasna.reactscan.net/tx/0xbe39b961f7f0fc3df3ee926a00dd25dcb9ce4825ae08b7077404a0b49f4178c7) | [`0x3fd6e57f`](https://sepolia.basescan.org/tx/0x3fd6e57fdfd8e0c868ee0dba9bf69372ce35d2eb3db43684f385958e7c491e48) | 3 | 0.6 s |

For vault `15329` the trace finds no Callback log from the system contract for the origin event, which matches the debt stop in Limits.

I compared the batch with the floor the two chains allow. I assume Reactive acts in the next Lasna block after the origin event, and the callback then needs at least one 200 ms Base block. The whole second timestamps cannot confirm the first part. I measured Lasna at 1.0872 s per block over the 40000 blocks ending at block 9991045, so the wait for the next Lasna block averages half of that. The two chains alone therefore cost 0.74 s on average and 1.29 s when a full Lasna slot passes. The batch median sits 0.16 s above the average floor. Five loops took 0.6 s, under the average floor, which happens when the next Lasna block comes soon after the event. The hard floor is one Base block, 0.2 s. I have not measured what makes up the rest. It includes up to 0.2 s of Base block rounding and whatever Reactive spends observing the event and relaying the callback.

### Why this needs Omni

The organizer's page says the previous Reactive version ran on about 7 s blocks. I did not run a loop on it, so this is the floor arithmetic above with 7 s in place of my measured 1.0872 s, an estimate and not a measurement. Waiting for the next 7 s block averages 3.5 s, so the two chains alone would cost 3.7 s on average and 7.2 s when a full slot passes. That average is 18.5 Base Sepolia blocks, where my batch took a median of 4.5 blocks and at most 9. All 20 loops in the batch, the slowest at 1.8 s, finished before that average floor. For a collateral guard each 200 ms Base block between the alert and the callback is a block in which the position can be liquidated first.

Run `python3 scripts/trace_hops.py --check` to rederive every row and the Lasna block time from the public RPCs. It exits 1 if anything differs from the committed JSON. The tests only check that this README matches the committed JSON. I do not split the time between the two legs. Lasna stamps 17 of the 25 reactive transactions one second earlier than the origin block, so the two chains' whole second clocks disagree by up to a second, which is as large as the legs themselves.

Prior warm-up callback proof (`callbackNonce: 1`): Lasna `0x4a93ad5a5c9fca76fc25bf5aa76c5aa71c5595aa9776335c9ce4868d928de27f` -> Base Sepolia block `66072443` `0xf5954b572f4154e429acee282cc1da0a03750650c6b82eba713d461412da4e73`. On-chain counters match `alertsProcessed = 2`, `callbacksTriggered = 2`, and `totalRebalances = 2`.

```bash
bash scripts/deploy_and_verify.sh
```

---

## Tests

```bash
~/.foundry/bin/forge test      # 16 Foundry Omni tests, 256 fuzz runs
uv run pytest -q               # 35 passed
```

Foundry covers `onlySystem` enforcement, `SYSTEM.subscribe`, `requestCallbackV_1_0` payload checks, cooldowns, nonces, access control, and `onlyServiceProvider` + `onlyCallbackSender` guard replay rejection using a mock `0x8888...` system contract. Pytest covers the invariant checker, the model gate with a mocked endpoint, attestation signing with no key in the source, and the receipt + live loop checks above.

---

## Limits

- Each loop costs the sentinel about 0.0165 REACT of Lasna execution debt (each loop charged exactly 0.0164878 REACT, traced block by block on Lasna in `docs/lasna_debt_read_20261203.json`). REACT sent with `depositTo` on the system contract `0x8888...` goes into its `reserves` for the sentinel, and debt is settled from there. Over the 2026-12-05 batch and burst (22 callbacks and one skipped alert) the reserves fell from 0.4235122 to 0.0503357 REACT (`docs/lasna_reserves_read_20261205.json`), about 0.0170 REACT per callback with the skipped alert folded in. I have not split that drop between the two. When the debt is larger than what the contract has, the system stops calling `react()` until someone funds it. `--runs` reads the balance, the reserves and the debt on Lasna before each run and stops before a loop it cannot pay for (`loops_affordable` in `scripts/measure_loop_latency.py`), and it still stops at the first missed callback. The fourth run of the 2026-12-03 batch (vault `15329`) was a miss of this kind, from before the check existed.
- The live cooldown burst is one run of three alerts on one vault. Foundry `vm.warp` tests cover the same logic across more cases.
- `executeDefensiveAction` (no nonce) remains callable by the proxy under `onlyServiceProvider` and `onlyCallbackSender`, while `ReactiveRiskSentinel` emits only the nonce-protected `executeDefensiveActionWithNonce` path.
- The HMAC receipt is a shared secret signature made off-chain, not an on-chain proof. The key comes from `SENTINEL_HMAC_KEY`, or a random key per run.
- The guard records each defensive action and emits `RebalanceExecuted`. It does not move collateral in a lending protocol yet. A repay adapter for a testnet lending pool is the next step, and the latency numbers above stop at the callback.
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
- Pitch walkthrough video (`157.9 s` (2m 38s), `2560x1440` H.264/AAC, under the 3 minute limit): [`docs/reactive_omni_pitch_demo.mp4`](https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/reactive_omni_pitch_demo.mp4)
- Built during the event: the buildathon started 2026-11-05 and the first commit is 2026-11-26 (`git log --reverse`). All code is from that window.
- Submission form text: [`BUIDL_SUBMISSION.md`](BUIDL_SUBMISSION.md)

## License

MIT
