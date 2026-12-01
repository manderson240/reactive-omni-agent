# Reactive Omni Buildathon: Developer Feedback Report
## What worked, what was confusing, and what I would change

**Hackathon**: [Reactive Omni Buildathon (DoraHacks)](https://dorahacks.io/hackathon/reactive-omni-buildathon/detail)  
**Project**: Reactive Omni Sentinel  
**Library used**: `reactive-lib-omni` (`lib/reactive-lib-omni`, migrated from legacy `reactive-lib` after live Lasna debugging), Foundry `forge 1.9.0`  
**Author**: Mike Anderson (`github.com/manderson240`), solo builder  
**Repository**: https://github.com/manderson240/reactive-omni-agent  

---

## 1. Summary

I built three contracts: an origin contract on Base Sepolia (`OriginRiskEmitter`, `0x70531feea78c72b49f9c7cc593c78cbff84ad40b`), a Reactive Omni contract on Lasna (`ReactiveRiskSentinel`, `0x18e89df53AD83eC26bB918a2c2357a648326d72b`), and a destination guard on Base Sepolia (`DestinationLiquidatorGuard`, `0x80B6B15189fEe9015Cb1395f7c6448B6a9661E90`). Initially I submoduled legacy `reactive-lib` and deployed `0x683f503060578716023d4fd44f82616434c6fc4a` on Lasna. Live Reactscan trace inspection proved Reactive Omni's `0x8888...` dispatcher rejected `react()` with `"VM only"`. Migrating to `reactive-lib-omni` (`onlySystem`, `SYSTEM.subscribe`, `SYSTEM.requestCallbackV_1_0`, and `AbstractCallback` `_CALLBACK_SENDER`) resolved it and completed live 3-hop callbacks in `2.387 s` (documented in `docs/live_loop_evidence.json`).

---

## 2. What worked

### A. Small base contracts
- `AbstractReactive` and `AbstractCallback` are short enough to read in full. Extending them gave me `service`, `vm`, `vmOnly`, `rvmIdOnly` and the payment plumbing without any other setup.
- `service.subscribe(chainId, contract, topic0, REACTIVE_IGNORE, REACTIVE_IGNORE, REACTIVE_IGNORE)` was clear once I saw `REACTIVE_IGNORE` used as the wildcard.

### B. `LogRecord` in `react`
- Getting the whole log as one `IReactive.LogRecord` struct made decoding simple: indexed fields come from `topic_1` and `topic_2`, the rest from `abi.decode(log.data, ...)`.
- Because `react` takes a plain struct, I could build a `LogRecord` by hand in a Foundry test and call `react()` directly. That covered the decode and threshold logic, including a 256-run fuzz test over the two ratios.

### C. The callback payload convention
- Emitting `Callback(chainId, contract, gasLimit, payload)` is a simple interface. Leaving the first address argument as `address(0)` for the relayer to fill with the RVM ID worked fine with `abi.encodeWithSignature`.

---

## 3. What was confusing

### A. Testing the subscription path locally
- **Issue**: `detectVm()` decides ReactVM vs top-level Reactive Network by checking for code at `0x...fffFfF`. In a plain Foundry test there is no code there, so every contract thinks it is inside a ReactVM, and the constructor branch that calls `service.subscribe(...)` never runs.
- **Impact**: my tests never exercise the subscription. The tests used a `setVmForTesting` setter that I had put in the production contract. I moved it into a test-only subclass in `test/ReactiveRiskSentinel.t.sol`, so `src/ReactiveRiskSentinel.sol` no longer has it.

### B. `rvmIdOnly` does not authenticate the caller
- **Issue**: `rvmIdOnly(_rvm_id)` checks that the `_rvm_id` argument matches the stored RVM ID (or that the stored ID is zero). It does not look at `msg.sender`. Caller authentication comes from a separate modifier, `authorizedSenderOnly` in `AbstractPayer`.
- **Impact**: I used only `rvmIdOnly` on my destination functions. A throwaway Foundry test confirmed that any address can call `executeDefensiveAction` by passing the deployer address as the first argument. My own "rejects unauthorized RVM" test did not catch this, because it only changes the argument. This was my bug, but the modifier name made it easy to think one check was enough. I fixed it by adding `authorizedSenderOnly` to both callback functions, and the tests now call them from an outside address with the correct RVM ID and expect a revert.

### C. Subscription funding
- **Issue**: I could not tell from the library how much native token a reactive contract needs at deploy time for its subscription and callbacks. My deploy script sends `0.05 ether` as a guess.

---

## 4. Recommendations

1. **A local test kit.** A Foundry helper that deploys a mock system contract at `0x...fffFfF` (so the top-level subscription branch runs) and a mock relayer that forwards an emitted `Callback` to the destination with the RVM ID filled in. That would let a full origin to reactive to destination round trip run in one `forge test`.
2. **A combined callback modifier.** Something like `callbackOnly(_rvm_id)` in `AbstractCallback` that applies both `authorizedSenderOnly` and the RVM ID check, plus a note in the docs that `rvmIdOnly` alone does not check the caller.
3. **Documented funding guidance.** A short table or formula for how much to send to a reactive contract at deploy time, and how `coverDebt()` fits in.

---

## 5. Status & Live Omni Migration Lessons

The contracts run on `reactive-lib-omni` with **16 of 16 Foundry Omni tests passing** (256 fuzz runs) and **12 of 12 Python tests passing**. Live Base Sepolia (`84532`) <-> Reactive Lasna (`5318007`) verification succeeded (`vault_id: 36410`):
- Origin Base Sepolia tx: `0x7a12a51aefbec22469d89ea566b3a50acf4a290962b5ad694bc4afccadca40ed` (`block 66072712`, `0.142 s`)
- Lasna Omni `SYSTEM.trigger` tx: `0x04c5fe4f2874d17c8e8bc2771c3b38780875491526482cde71dd8367fefdc0c4`
- Destination Base Sepolia callback tx: `0x316563c15d848217e515cde1b64cc228c39a88c3a40bf605ea653cd98ad36bf9` (`block 66072721`, `2.387 s` total wall-clock loop).

Three concrete findings from shipping live on Omni:
1. **`reactive-lib` vs `reactive-lib-omni` visibility**: Standard Foundry demos still reference legacy `reactive-lib` (`0x...fffFfF` + `vmOnly`). On Reactive Omni Lasna (`0x8888...`), legacy `vmOnly` reverts inside `trigger()` with `"VM only"` (`0x683f5030...`, tx `0xad5a7f97f32c15d8fee3f7f37549b3d2506915b31d99caf4e4eca5de0474e5e9`). Highlighting `reactive-lib-omni` prominently on `dev.reactive.network` saves builders this deploy loop.
2. **Base Sepolia `eth_getLogs` 200-block limit**: At Base Sepolia's 200ms Flashblock cadence (~5 blocks/sec), polling `eth_getLogs` from a fixed block to `"latest"` exceeds the 200-block RPC window (`HTTP 413`) after 40s, so listeners must chunk queries in 150-block slices.
3. **Reserves vs Contract Balance**: Even on Omni, funding `SYSTEM.depositTo(sentinel)` explicitly alongside `{value: ...}` ensures `debt == 0` and avoids silent subscription pauses.
