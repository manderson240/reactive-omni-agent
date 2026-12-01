// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import "forge-std/Test.sol";
import "../src/OriginRiskEmitter.sol";
import "../src/ReactiveRiskSentinel.sol";
import "../src/DestinationLiquidatorGuard.sol";
import { AbstractPayer } from "reactive-lib-omni/base/AbstractPayer.sol";
import { AbstractCallback } from "reactive-lib-omni/base/AbstractCallback.sol";
import { ISystemContract } from "reactive-lib-omni/interfaces/ISystemContract.sol";
import { IReactive } from "reactive-lib-omni/interfaces/IReactive.sol";

contract MockSystemContract is ISystemContract {
    event MockSubscribed(
        uint256 chainId,
        address contractAddress,
        uint256 topic0,
        uint256 topic1,
        uint256 topic2,
        uint256 topic3
    );
    event MockCallbackRequested(uint256 chainId, address recipient, uint64 gasLimit, bytes payload);

    uint256 public subscriptionCount;
    ISystemContract.CallbackConfiguration_V_1_0 public lastCallback;

    receive() external payable {}

    function debt(address) external pure returns (uint256) {
        return 0;
    }

    function subscribe(
        uint256 chainId_,
        address contract_,
        uint256 topic0_,
        uint256 topic1_,
        uint256 topic2_,
        uint256 topic3_
    ) external {
        subscriptionCount++;
        emit MockSubscribed(chainId_, contract_, topic0_, topic1_, topic2_, topic3_);
    }

    function unsubscribe(uint256, address, uint256, uint256, uint256, uint256) external {}

    function requestCallback(CallbackVersion, bytes memory) external {}

    function requestCallbackV_1_0(CallbackConfiguration_V_1_0 memory config_) external {
        lastCallback = config_;
        emit MockCallbackRequested(config_.chainId, config_.recipient, config_.gasLimit, config_.payload);
    }

    function dispatchReact(address payable sentinel, IReactive.LogRecord calldata log_) external {
        IReactive(sentinel).react(log_);
    }
}

contract ReactiveRiskSentinelTest is Test {
    address public constant SYSTEM_ADDR = 0x8888888888888888888888888888888888888888;
    address public constant CALLBACK_PROXY = address(0xCAFE);
    address public constant VAULT_OWNER = address(0xBEEF);
    uint256 public constant ORIGIN_CHAIN_ID = 84532;
    uint256 public constant DEST_CHAIN_ID = 84532;

    OriginRiskEmitter public originEmitter;
    ReactiveRiskSentinel public sentinel;
    DestinationLiquidatorGuard public guard;
    MockSystemContract public mockSystem;

    function setUp() public {
        MockSystemContract impl = new MockSystemContract();
        vm.etch(SYSTEM_ADDR, address(impl).code);
        mockSystem = MockSystemContract(payable(SYSTEM_ADDR));

        originEmitter = new OriginRiskEmitter();

        uint64 currentNonce = vm.getNonce(address(this));
        address predictedGuard = vm.computeCreateAddress(address(this), currentNonce + 1);

        sentinel = new ReactiveRiskSentinel(
            ORIGIN_CHAIN_ID,
            address(originEmitter),
            DEST_CHAIN_ID,
            predictedGuard
        );

        guard = new DestinationLiquidatorGuard(CALLBACK_PROXY, address(sentinel));
        assertEq(address(guard), predictedGuard);
    }

    function _makeAlertRecord(
        uint256 vaultId,
        uint256 currentRatio,
        uint256 minRatio,
        uint256 actionCode
    ) internal view returns (IReactive.LogRecord memory) {
        return IReactive.LogRecord({
            chainId: ORIGIN_CHAIN_ID,
            contractAddress: address(originEmitter),
            topic0: uint256(sentinel.ALERT_TOPIC_0()),
            topic1: vaultId,
            topic2: uint256(uint160(VAULT_OWNER)),
            topic3: 0,
            data: abi.encode(currentRatio, minRatio, actionCode),
            blockNumber: 1000,
            opCode: 0,
            blockHash: 0,
            txHash: 0,
            logIndex: 0
        });
    }

    function test_constructor_subscribes_on_omni_system() public view {
        assertEq(mockSystem.subscriptionCount(), 1);
    }

    function test_react_triggers_callback_when_ratio_under_threshold() public {
        uint256 vaultId = 101;
        uint256 actionCode = 1;
        IReactive.LogRecord memory record = _makeAlertRecord(vaultId, 11000, 12500, actionCode);

        mockSystem.dispatchReact(payable(address(sentinel)), record);

        assertEq(sentinel.alertsProcessed(), 1);
        assertEq(sentinel.callbacksTriggered(), 1);
        assertEq(sentinel.callbackNonce(), 1);

        (uint256 cid, address recipient, uint64 gl, bytes memory payload) = mockSystem.lastCallback();
        assertEq(cid, DEST_CHAIN_ID);
        assertEq(recipient, address(guard));
        assertEq(gl, sentinel.CALLBACK_GAS_LIMIT());
        assertEq(
            payload,
            abi.encodeWithSignature(
                "executeDefensiveActionWithNonce(address,uint256,address,uint256,uint256)",
                address(0),
                vaultId,
                VAULT_OWNER,
                actionCode,
                uint256(1)
            )
        );
    }

    function test_react_ignores_safe_ratio() public {
        IReactive.LogRecord memory record = _makeAlertRecord(102, 15000, 12500, 1);
        mockSystem.dispatchReact(payable(address(sentinel)), record);

        assertEq(sentinel.alertsProcessed(), 1);
        assertEq(sentinel.callbacksTriggered(), 0);
        assertEq(sentinel.callbackNonce(), 0);
    }

    function test_react_ignores_unrelated_event_topics() public {
        IReactive.LogRecord memory record = IReactive.LogRecord({
            chainId: ORIGIN_CHAIN_ID,
            contractAddress: address(originEmitter),
            topic0: uint256(keccak256("DummyEvent(uint256)")),
            topic1: 0,
            topic2: 0,
            topic3: 0,
            data: "",
            blockNumber: 1002,
            opCode: 0,
            blockHash: 0,
            txHash: 0,
            logIndex: 0
        });

        mockSystem.dispatchReact(payable(address(sentinel)), record);

        assertEq(sentinel.alertsProcessed(), 0);
        assertEq(sentinel.callbacksTriggered(), 0);
    }

    function test_react_rejects_non_system_caller() public {
        IReactive.LogRecord memory record = _makeAlertRecord(101, 11000, 12500, 1);
        vm.prank(address(0xBAD));
        vm.expectRevert(
            abi.encodeWithSelector(AbstractPayer.NotAuthorized.selector, address(0xBAD), SYSTEM_ADDR)
        );
        sentinel.react(record);
    }

    function test_origin_emitter_rejects_non_guardian() public {
        vm.prank(address(0xBAD));
        vm.expectRevert("Only guardian");
        originEmitter.emitRiskAlert(101, VAULT_OWNER, 11000, 12500, 1);
    }

    function test_reactive_sentinel_rejects_non_deployer_cooldown() public {
        vm.prank(address(0xBAD));
        vm.expectRevert("Only deployer");
        sentinel.setCooldownSeconds(30);
    }

    function test_reactive_sentinel_increments_callback_nonce() public {
        IReactive.LogRecord memory record = _makeAlertRecord(101, 11000, 12500, 1);
        mockSystem.dispatchReact(payable(address(sentinel)), record);
        mockSystem.dispatchReact(payable(address(sentinel)), record);

        assertEq(sentinel.callbackNonce(), 2);
        assertEq(sentinel.callbacksTriggered(), 2);
    }

    function test_reactive_sentinel_timestamp_cooldown_blocks_burst_and_allows_after_expiry() public {
        vm.warp(1_700_000_000);
        sentinel.setCooldownSeconds(60);

        IReactive.LogRecord memory record = _makeAlertRecord(101, 11000, 12500, 1);
        mockSystem.dispatchReact(payable(address(sentinel)), record);
        assertEq(sentinel.callbacksTriggered(), 1);

        vm.warp(1_700_000_030);
        mockSystem.dispatchReact(payable(address(sentinel)), record);
        assertEq(sentinel.alertsProcessed(), 2);
        assertEq(sentinel.callbacksTriggered(), 1);

        vm.warp(1_700_000_060);
        mockSystem.dispatchReact(payable(address(sentinel)), record);
        assertEq(sentinel.callbacksTriggered(), 2);
        assertEq(sentinel.callbackNonce(), 2);
    }

    function test_end_to_end_reactive_payload_executes_and_blocks_replay_on_guard() public {
        IReactive.LogRecord memory record = _makeAlertRecord(303, 10800, 12500, 2);
        mockSystem.dispatchReact(payable(address(sentinel)), record);

        (,,, bytes memory rawPayload) = mockSystem.lastCallback();
        assertTrue(rawPayload.length > 0);

        // Omni Callback Proxy injects the sending Reactive contract address in the first address slot
        bytes memory relayerPayload = rawPayload;
        address reactiveAddr = address(sentinel);
        assembly {
            mstore(add(relayerPayload, 36), reactiveAddr)
        }

        vm.prank(CALLBACK_PROXY);
        (bool ok1,) = address(guard).call(relayerPayload);
        assertTrue(ok1);
        assertEq(guard.totalRebalances(), 1);

        vm.prank(CALLBACK_PROXY);
        (bool ok2,) = address(guard).call(relayerPayload);
        assertFalse(ok2);
        assertEq(guard.totalRebalances(), 1);
    }

    function test_destination_guard_executes_callback_from_authorized_sender() public {
        vm.prank(CALLBACK_PROXY);
        guard.executeDefensiveAction(address(sentinel), 101, VAULT_OWNER, 2);
        assertEq(guard.totalRebalances(), 1);
    }

    function test_destination_guard_rejects_unauthorized_reactive_sender() public {
        vm.prank(CALLBACK_PROXY);
        vm.expectRevert(
            abi.encodeWithSelector(
                AbstractCallback.CallbackNotAuthorized.selector,
                address(0xDEAD),
                address(sentinel)
            )
        );
        guard.executeDefensiveAction(address(0xDEAD), 101, VAULT_OWNER, 2);
        assertEq(guard.totalRebalances(), 0);
    }

    function test_destination_guard_rejects_unauthorized_caller_with_correct_sender() public {
        vm.prank(address(0xBAD));
        vm.expectRevert(
            abi.encodeWithSelector(AbstractPayer.NotAuthorized.selector, address(0xBAD), CALLBACK_PROXY)
        );
        guard.executeDefensiveAction(address(sentinel), 101, VAULT_OWNER, 1);
        assertEq(guard.totalRebalances(), 0);
    }

    function test_destination_guard_nonce_path_rejects_unauthorized_caller() public {
        vm.prank(address(0xBAD));
        vm.expectRevert(
            abi.encodeWithSelector(AbstractPayer.NotAuthorized.selector, address(0xBAD), CALLBACK_PROXY)
        );
        guard.executeDefensiveActionWithNonce(address(sentinel), 101, VAULT_OWNER, 1, 7);
        assertEq(guard.totalRebalances(), 0);
    }

    function test_destination_guard_replay_protection_blocks_duplicate_nonce() public {
        vm.startPrank(CALLBACK_PROXY);
        guard.executeDefensiveActionWithNonce(address(sentinel), 101, VAULT_OWNER, 1, 42);
        assertEq(guard.totalRebalances(), 1);

        vm.expectRevert("Action already executed");
        guard.executeDefensiveActionWithNonce(address(sentinel), 101, VAULT_OWNER, 1, 42);
        vm.stopPrank();

        assertEq(guard.totalRebalances(), 1);
    }

    function test_fuzz_risk_ratio_evaluation(uint256 currentRatio, uint256 minRatio) public {
        currentRatio = bound(currentRatio, 1, 100000);
        minRatio = bound(minRatio, 1000, 50000);

        IReactive.LogRecord memory record = _makeAlertRecord(1, currentRatio, minRatio, 1);
        mockSystem.dispatchReact(payable(address(sentinel)), record);

        if (currentRatio < minRatio) {
            assertEq(sentinel.callbacksTriggered(), 1);
        } else {
            assertEq(sentinel.callbacksTriggered(), 0);
        }
    }
}
