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

### Brief description (129 characters)
```text
A collateral guard on Base Sepolia. Median 1.4 s from risk event to callback block (5 of 6 loops). No keeper, every hop on chain.
```

### Tags
```text
DeFi, Reactive Network, Cross-chain, Base, Automation
```

### Team
```text
Mike Anderson
```

### Links
- GitHub: https://github.com/manderson240/reactive-omni-agent
- Logo (`1024x1024`): https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/reactive_omni_logo.png
- Demo video (2m 24s, 143.8 s, under 3m limit): https://raw.githubusercontent.com/manderson240/reactive-omni-agent/main/docs/reactive_omni_pitch_demo.mp4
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
5. **Latency Measurement (`scripts/deploy_and_verify.sh`, `scripts/measure_loop_latency.py`)**: Deploys deterministically across Base Sepolia + Lasna, chunks `eth_getLogs` into 150-block windows (handling Base Sepolia's 200-block RPC limit on 200ms Flashblocks), and records end-to-end callback latency (`2.387 s` on the first loop) to `docs/live_loop_evidence.json`.

### Track selection note
I am entering Every Second Counts. Both ends of the loop are on Base Sepolia. My headline number: across five live loops the callback landed 4 to 9 Base Sepolia blocks after the origin event (median 7), which at 200 ms per block is 0.8 to 1.8 s, median 1.4 s (n=5). That runs from the origin event's block to the callback's block, so it leaves out submit time and is a floor. With n=5 the range is roughly a 94% confidence interval for the median of landed callbacks. Lasna makes a block every 1.0884 s (measured over 40000 blocks), so if Reactive acts in the next Lasna block the two chains alone cost 0.74 s on average. My median sits 0.66 s above that floor, and I have not measured what makes up the gap. Four loops also have a wall clock record that includes submitting and polling, 1.300 to 2.387 s with a median of 1.871 s (n=4, and the 2.387 s figure is an upper bound). `scripts/trace_hops.py` links each loop to its Lasna transaction through the receipt's `refTx` field (`docs/hop_trace.json`). One more loop (vault 15329) missed its callback because the sentinel ran out of REACT, and the trace finds no Callback log for it. The AI triage is an off chain helper that a deterministic check overrides, so it does not meet the Reactive Meets AI requirement of a neural network inside the running system, and I do not claim that track.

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
- `uv run pytest -q`: **28 passed** (the per hop trace linked by `refTx`, the funding preflight, the latency floor, invariant checks, mocked live AI triage overrides, offline fallback, the HMAC key coming from the environment and never the source, and verification that all committed Foundry broadcast receipts and `docs/live_loop_evidence.json` hashes match `README.md`, the batch latency summary counting a missed callback as a miss, and every latency number in the README recomputing from the committed JSON).
- `REACTIVE_MODEL=deepseek-v4.1-flash:cloud uv run sentinel --live-ai`: real model triage completed end to end in `10963.13 ms` (`action=2 (SupplyCollateral)`, `used=True`, `overridden=False`).
- Live Reactive Omni Deployment + Verified 3-Hop Loop (`2.387 s` full loop, `vault_id: 36410`, `docs/live_loop_evidence.json`):
  - `OriginRiskEmitter` (Base Sepolia `84532`): `0x70531feea78c72b49f9c7cc593c78cbff84ad40b`, deploy tx `0x6122ab84c983b760b4a639392c8398baa803570cc95c00d18cb80a271e4ed434`
  - `ReactiveRiskSentinel` (Reactive Lasna `5318007`): `0x18e89df53AD83eC26bB918a2c2357a648326d72b`, deploy tx `0x032ce83680fff037ad1ea208e20b7b1e0ecf13359830a97876f61880c47bfb11`
  - `DestinationLiquidatorGuard` (Base Sepolia `84532`): `0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90`, deploy tx `0x436f03549ecb9d5eacd20858c14e2debcb4200d00030d0740a4c617ed94f54ec`
  - **Hop 1 (Origin `emitRiskAlert`, block `66072712`, `0.142 s`)**: `0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed`
  - **Hop 2 (Lasna Omni `SYSTEM.trigger` -> `requestCallbackV_1_0`)**: `0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4`
  - **Hop 3 (Destination `RebalanceExecuted` callback, block `66072721`, `2.387 s` total)**: `0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9`

### Answers for DoraHacks Submission Form Questions
- **Deployed contracts & network**: Base Sepolia (`84532`): `OriginRiskEmitter` `0x70531feea78c72b49f9c7cc593c78cbff84ad40b`, `DestinationLiquidatorGuard` `0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90`. Reactive Lasna (`5318007`): `ReactiveRiskSentinel` `0x18e89df53AD83eC26bB918a2c2357a648326d72b`.
- **Full-loop tx hashes**: Origin `0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed` -> Reactive Lasna `0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4` -> Destination Callback `0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9`.
- **Measured latency (Every Second Counts)**: the first loop took `2.387 s` wall clock (`origin_confirm_seconds: 0.142 s`) from `emitRiskAlert` on Base Sepolia (block `66072712`) to the `RebalanceExecuted` callback on Base Sepolia (block `66072721`, 9 blocks and 2 s later by block timestamps), measured with `scripts/measure_loop_latency.py` and committed in `docs/live_loop_evidence.json`. That run polled every 2 s, so 2.387 s is an upper bound. A batch on 2026-12-03, polled every 0.25 s, gave wall clocks of 1.300, 1.952 and 1.791 s (4 to 7 blocks, 1 to 2 s on chain) in `docs/live_loop_batch.json`, and a fourth run in that batch (vault 15329) missed its callback because the sentinel's Lasna execution debt exceeded its balance. Over the four committed wall clocks the range is 1.300 to 2.387 s and the median is 1.871 s (n=4). An earlier loop, vault 14519, is on chain at 7 blocks and 2 s (`docs/live_loop_run_14519.json`), but its wall clock was not kept. Over all five loops with a callback the chain shows 4 to 9 blocks (median 7) and 1 to 2 s.

### Limits
- Cooldowns are tested with `vm.warp`, not burst-tested on live Lasna blocks.
- Each loop costs the sentinel about 0.0165 REACT of Lasna execution debt (read on chain after the batch, `docs/lasna_debt_read_20261203.json`). When the debt exceeds its balance the system stops calling `react()` until the contract is funded and `coverDebt()` is called, which is why my last batch stopped at a missed callback on its fourth run. The batch script now checks the contract's balance and debt before each run and stops before a loop it cannot pay for.
- `executeDefensiveAction` (no nonce) remains callable by the proxy under `onlyServiceProvider` and `onlyCallbackSender`, and `ReactiveRiskSentinel` only emits the nonce path.
- The HMAC receipt is signed off-chain and is not an on-chain proof.

### Future roadmap
1. **Unichain Sepolia Hook Integration**: Connect `DestinationLiquidatorGuard` callbacks to a Unichain Sepolia hook so cross-chain collateral alerts can trigger atomic liquidity rebalancing or swap-pause guards.
2. **Multi-Vault Circuit-Breaker Telemetry**: Aggregate per-vault cooldown hits, replay rejection counters, and signed HMAC attestation receipts into an alerting feed for protocol operators.
