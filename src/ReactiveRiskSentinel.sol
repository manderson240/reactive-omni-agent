// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import { AbstractReactive } from "reactive-lib-omni/base/AbstractReactive.sol";
import { ISystemContract } from "reactive-lib-omni/interfaces/ISystemContract.sol";

/// @title ReactiveRiskSentinel - Autonomous Reactive Omni Contract on Lasna (CometBFT).
/// @notice Subscribes to origin chain risk alerts via SYSTEM (0x8888...), checks safety invariants,
///         and requests nonce-protected cross-chain callbacks via requestCallbackV_1_0.
contract ReactiveRiskSentinel is AbstractReactive {
    uint64 public constant CALLBACK_GAS_LIMIT = 250000;

    // CollateralRatioAlert(uint256,address,uint256,uint256,uint256)
    bytes32 public constant ALERT_TOPIC_0 =
        keccak256("CollateralRatioAlert(uint256,address,uint256,uint256,uint256)");

    uint256 public immutable originChainId;
    address public immutable originContract;
    uint256 public immutable destinationChainId;
    address public immutable destinationContract;
    address public immutable deployer;

    uint256 public alertsProcessed;
    uint256 public callbacksTriggered;
    uint256 public callbackNonce;
    uint256 public cooldownSeconds;
    mapping(uint256 => uint256) public lastCallbackTimestamp;

    modifier onlyDeployer() {
        require(msg.sender == deployer, "Only deployer");
        _;
    }

    constructor(
        uint256 _originChainId,
        address _originContract,
        uint256 _destinationChainId,
        address _destinationContract
    ) payable {
        deployer = msg.sender;
        originChainId = _originChainId;
        originContract = _originContract;
        destinationChainId = _destinationChainId;
        destinationContract = _destinationContract;

        SYSTEM.subscribe(
            _originChainId,
            _originContract,
            uint256(ALERT_TOPIC_0),
            REACTIVE_IGNORE,
            REACTIVE_IGNORE,
            REACTIVE_IGNORE
        );
    }

    /// @notice Process an incoming log record dispatched by Reactive Omni SYSTEM (0x8888...).
    function react(LogRecord calldata log) external onlySystem {
        if (log.topic0 != uint256(ALERT_TOPIC_0)) {
            return;
        }

        alertsProcessed++;

        // topic1: indexed vaultId, topic2: indexed owner
        uint256 vaultId = log.topic1;
        address owner = address(uint160(log.topic2));

        // data contains non-indexed parameters: currentRatio, minRatio, recommendedAction
        (uint256 currentRatio, uint256 minRatio, uint256 recommendedAction) =
            abi.decode(log.data, (uint256, uint256, uint256));

        // Invariant Safety Gate: only trigger if currentRatio is under threshold
        if (currentRatio < minRatio) {
            if (
                cooldownSeconds > 0
                    && lastCallbackTimestamp[vaultId] != 0
                    && block.timestamp < lastCallbackTimestamp[vaultId] + cooldownSeconds
            ) {
                return;
            }

            lastCallbackTimestamp[vaultId] = block.timestamp;
            uint256 nonce = ++callbackNonce;
            callbacksTriggered++;

            // First address slot is reserved for injection of this Reactive contract address by Callback Proxy
            bytes memory payload = abi.encodeWithSignature(
                "executeDefensiveActionWithNonce(address,uint256,address,uint256,uint256)",
                address(0),
                vaultId,
                owner,
                recommendedAction,
                nonce
            );

            SYSTEM.requestCallbackV_1_0(
                ISystemContract.CallbackConfiguration_V_1_0({
                    chainId: destinationChainId,
                    recipient: destinationContract,
                    gasLimit: CALLBACK_GAS_LIMIT,
                    payload: payload
                })
            );
        }
    }

    /// @notice Settle any accumulated execution debt against SYSTEM from contract balance.
    function coverDebt() external {
        _coverDebt();
    }

    /// @notice Configure per-vault cooldown window in seconds (timestamp-based for fast L2 origin chains).
    function setCooldownSeconds(uint256 _seconds) external onlyDeployer {
        cooldownSeconds = _seconds;
    }
}
