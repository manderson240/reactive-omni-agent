# Reactive Omni Sentinel: DoraHacks BUIDL submission

**Hackathon**: [Reactive Omni Buildathon (DoraHacks #2472)](https://dorahacks.io/hackathon/reactive-omni-buildathon/detail)  
**Track**: Every Second Counts (Base Sepolia origin and destination, full loop latency measured)  
**Deadline**: December 5, 2026, 20:00 UTC (2026-12-05T20:00Z)  
**Repository**: https://github.com/manderson240/reactive-omni-agent  

---

## Form fields

### Name
```text
Reactive Omni Sentinel
```

### Brief description (125 characters)
```text
A collateral guard on Base Sepolia. Callback a median 0.9 s (p95 1.6 s) after the risk event, 20 of 20 live loops. No keeper.
```

### Tags
```text
Crypto / Web3, DeFi, Base
```

### Team
```text
Mike Anderson
```

### Links
- GitHub: https://github.com/manderson240/reactive-omni-agent
- Logo (`1024x1024`): https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/reactive_omni_logo.png
- Demo video (2m 38s, 157.9 s, under 3m limit): https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/reactive_omni_pitch_demo.mp4
- Feedback report: https://github.com/manderson240/reactive-omni-agent/blob/main/docs/reactive_omni_feedback_report.md

### Contact
- Telegram: `manderson240`
- Discord: `miked238725`

---

## Description

# Reactive Omni Sentinel

![Reactive Omni Sentinel Architecture](https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/architecture_diagram.png)

### Why I built this
Lending risk monitoring across chains requires low-latency automated triggers when collateral ratios drop below threshold, paired with strict replay protection and deterministic safety checks if an AI agent is used to classify remediation actions.

### How it works
1. **`OriginRiskEmitter.sol`**: Restricted by `onlyGuardian`, emits `CollateralRatioAlert(vaultId, owner, currentRatio, minRatio, recommendedAction)` on Base Sepolia (`0x70531feea78c72b49f9c7cc593c78cbff84ad40b`).
2. **`ReactiveRiskSentinel.sol` (Reactive Omni `reactive-lib-omni`)**: Subscribes directly on `SYSTEM = 0x8888888888888888888888888888888888888888`. `react(LogRecord)` is guarded with `onlySystem` (replacing legacy `vmOnly`), checks `block.timestamp` per-vault cooldowns, increments `callbackNonce`, and calls `SYSTEM.requestCallbackV_1_0` encoding `executeDefensiveActionWithNonce(address,uint256,address,uint256,uint256)` (`0x18e89df53AD83eC26bB918a2c2357a648326d72b`).
3. **`DestinationLiquidatorGuard.sol`**: Protected by `onlyServiceProvider`, `onlyCallbackSender` (validating the injected `ReactiveRiskSentinel` address), and `processedActionIds` duplicate-nonce rejection on Base Sepolia (`0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90`).
4. **AI Triage Helper (`src/reactive_sentinel/model_triage.py`, `--live-ai`)**: Queries an OpenAI-compatible model (`deepseek-v4.1-flash:cloud`) to choose defensive action and rationale, then gates the output through deterministic `verify_risk_event()` so a wrong or unreachable model cannot suppress a required liquidation protection callback.
5. **Latency Measurement (`scripts/deploy_and_verify.sh`, `scripts/measure_loop_latency.py`)**: Deploys deterministically across Base Sepolia + Lasna, chunks `eth_getLogs` into 150-block windows (handling Base Sepolia's 200-block RPC limit on 200ms Flashblocks), and records end-to-end callback latency for each loop (the 20 loop batch is in `docs/live_loop_batch_20261205.json`).

### Track selection note
I am entering Every Second Counts. Both ends of the loop are on Base Sepolia. My headline number comes from a 20 loop batch on 2026-12-05 in which all 20 callbacks landed: counted in 200 ms Base Sepolia blocks from the origin event's block to the callback's block, the loop took a median 0.9 s (p95 1.6 s), with a range of 0.6 to 1.8 s. The p95 is by nearest rank. This leaves out submit time, so it is a floor. Wall clock from sending the origin transaction, which includes submitting and polling, was median 1.418 s and p95 2.097 s. Lasna makes a block every 1.0872 s (measured over 40000 blocks), so if Reactive acts in the next Lasna block the two chains alone cost 0.74 s on average. The batch median sits 0.16 s above that floor. With the previous Reactive version's 7 s blocks, the same arithmetic gives an average floor of 3.7 s, above every loop in my batch. That is an estimate from block times, since I did not run a loop on the old version. My goals for the batch were at least 20 landed loops with a median and p95, no misses, every hop linked and a live cooldown test. They were first committed with the results, so they are not pre-registered. `scripts/check_goals.py` checks all four against the committed JSON, and they are all met. The cooldown was tested live: with a 30 s cooldown, three alerts on one vault gave two callbacks, and the sentinel's counters on Lasna show it saw the second alert and skipped it. `scripts/trace_hops.py` links all 25 landed latency loops I have run (the 2 cooldown test callbacks are not counted) to their Lasna transactions through the receipt's `refTx` field (`docs/hop_trace.json`). One earlier loop (vault 15329) missed its callback because the sentinel ran out of REACT, and the trace finds no Callback log for it. The AI triage is an off chain helper that a deterministic check overrides, so it does not meet the Reactive Meets AI requirement of a neural network inside the running system, and I do not claim that track.

### Quickstart

```bash
git clone --recurse-submodules https://github.com/manderson240/reactive-omni-agent.git
cd reactive-omni-agent
forge test -vv
uv sync --extra dev && uv run pytest -q
uv run sentinel
# Live AI triage CLI (Ollama OpenAI-compatible server, invariant-gated)
REACTIVE_MODEL=deepseek-v4.1-flash:cloud uv run sentinel --live-ai
```

### Built during the event
The buildathon started 2026-11-05. The first commit is 2026-11-26 (`git log --reverse`), and all code is from the event window.

### Verification

![Reactive Omni Sentinel Verification Output](https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/verification_screenshot.png)

- `forge test -vv`: **16 Foundry Omni tests passed** (256 fuzz runs, mock `0x8888...` `SYSTEM` dispatch + `onlySystem` revert, `requestCallbackV_1_0` payload injection and replay rejection on `DestinationLiquidatorGuard`, `onlyGuardian` access control, and `vm.warp` timestamp cooldowns).
- `uv run pytest -q`: **35 passed** (the per hop trace linked by `refTx`, the funding preflight, the latency floor, invariant checks, mocked live AI triage overrides, offline fallback, the HMAC key coming from the environment and never the source, and verification that all committed Foundry broadcast receipts and `docs/live_loop_evidence.json` hashes match `README.md`, the batch latency summary counting a missed callback as a miss, and every latency number in the README recomputing from the committed JSON).
- `REACTIVE_MODEL=deepseek-v4.1-flash:cloud uv run sentinel --live-ai`: real model triage completed end to end in `10963.13 ms` (`action=2 (SupplyCollateral)`, `used=True`, `overridden=False`).
- First live 3-hop loop, 2026-12-03 (`vault_id: 36410`, `2.387 s` wall clock with 2 s polling, `docs/live_loop_evidence.json`):
  - `OriginRiskEmitter` (Base Sepolia `84532`): `0x70531feea78c72b49f9c7cc593c78cbff84ad40b`, deploy tx `0x6122ab84c983b760b4a639392c8398baa803570cc95c00d18cb80a271e4ed434`
  - `ReactiveRiskSentinel` (Reactive Lasna `5318007`): `0x18e89df53AD83eC26bB918a2c2357a648326d72b`, deploy tx `0x032ce83680fff037ad1ea208e20b7b1e0ecf13359830a97876f61880c47bfb11`
  - `DestinationLiquidatorGuard` (Base Sepolia `84532`): `0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90`, deploy tx `0x436f03549ecb9d5eacd20858c14e2debcb4200d00030d0740a4c617ed94f54ec`
  - **Hop 1 (Origin `emitRiskAlert`, block `66072712`, `0.142 s`)**: `0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed`
  - **Hop 2 (Lasna Omni `SYSTEM.trigger` -> `requestCallbackV_1_0`)**: `0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4`
  - **Hop 3 (Destination `RebalanceExecuted` callback, block `66072721`, `2.387 s` total)**: `0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9`

### Answers for DoraHacks Submission Form Questions
- **Deployed contracts & network**: Base Sepolia (`84532`): `OriginRiskEmitter` `0x70531feea78c72b49f9c7cc593c78cbff84ad40b`, `DestinationLiquidatorGuard` `0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90`. Reactive Lasna (`5318007`): `ReactiveRiskSentinel` `0x18e89df53AD83eC26bB918a2c2357a648326d72b`. All three are source verified on Sourcify (https://repo.sourcify.dev/84532/0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90, https://repo.sourcify.dev/5318007/0x18e89df53AD83eC26bB918a2c2357a648326d72b, https://repo.sourcify.dev/84532/0x70531FEeA78c72B49f9C7CC593c78cbff84AD40b).
- **Full-loop tx hashes**: Origin `0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed` -> Reactive Lasna `0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4` -> Destination Callback `0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9`.
- **Measured latency (Every Second Counts)**: the 2026-12-05 batch of 20 loops, all landed, gave a block counted median of 0.9 s and p95 of 1.6 s, and a wall clock median of 1.418 s and p95 of 2.097 s (`docs/live_loop_batch_20261205.json`). Earlier, the first loop took `2.387 s` wall clock (`origin_confirm_seconds: 0.142 s`) from `emitRiskAlert` on Base Sepolia (block `66072712`) to the `RebalanceExecuted` callback on Base Sepolia (block `66072721`, 9 blocks and 2 s later by block timestamps), measured with `scripts/measure_loop_latency.py` and committed in `docs/live_loop_evidence.json`. That run polled every 2 s, so 2.387 s is an upper bound. A batch on 2026-12-03, polled every 0.25 s, gave wall clocks of 1.300, 1.952 and 1.791 s (4 to 7 blocks, 1 to 2 s on chain) in `docs/live_loop_batch.json`, and a fourth run in that batch (vault 15329) missed its callback because the sentinel's Lasna execution debt exceeded its balance. Over the four committed wall clocks the range is 1.300 to 2.387 s and the median is 1.871 s (n=4). An earlier loop, vault 14519, is on chain at 7 blocks and 2 s (`docs/live_loop_run_14519.json`), but its wall clock was not kept. Over all five loops with a callback the chain shows 4 to 9 blocks (median 7) and 1 to 2 s.

### Limits
- The live cooldown test is one run of three alerts on one vault (`docs/cooldown_burst_20261205.json`). Foundry `vm.warp` tests cover the same logic across more cases.
- Each loop costs the sentinel about 0.0165 REACT of Lasna execution debt (read on chain after the batch, `docs/lasna_debt_read_20261203.json`). REACT sent with `depositTo` on the system contract goes into the sentinel's reserves and pays the debt. When the debt exceeds what it has, the system stops calling `react()` until it is funded, which is why my 2026-12-03 batch stopped at a missed callback on its fourth run. The batch script now checks the balance, the reserves and the debt before each run and stops before a loop it cannot pay for.
- `executeDefensiveAction` (no nonce) remains callable by the proxy under `onlyServiceProvider` and `onlyCallbackSender`, and `ReactiveRiskSentinel` only emits the nonce path.
- The HMAC receipt is signed off-chain and is not an on-chain proof.
- The guard records each defensive action and emits `RebalanceExecuted`. It does not move collateral in a lending protocol yet. A repay adapter for a testnet lending pool is the next step, and the latency numbers stop at the callback.

### Future roadmap
1. **Unichain Sepolia Hook Integration**: Connect `DestinationLiquidatorGuard` callbacks to a Unichain Sepolia hook so cross-chain collateral alerts can trigger atomic liquidity rebalancing or swap-pause guards.
2. **Multi-Vault Circuit-Breaker Telemetry**: Aggregate per-vault cooldown hits, replay rejection counters, and signed HMAC attestation receipts into an alerting feed for protocol operators.
