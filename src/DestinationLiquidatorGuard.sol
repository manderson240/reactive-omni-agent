// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import { AbstractCallback } from "reactive-lib-omni/base/AbstractCallback.sol";
import { IPayable } from "reactive-lib-omni/interfaces/IPayable.sol";

/// @title DestinationLiquidatorGuard - Receives and executes authenticated Reactive Omni callbacks.
/// @notice Deployed on destination chains (e.g., Base Sepolia, Unichain Sepolia).
contract DestinationLiquidatorGuard is AbstractCallback {
    event RebalanceExecuted(
        uint256 indexed vaultId,
        address indexed owner,
        uint256 actionCode,
        uint256 timestamp
    );

    uint256 public totalRebalances;
    mapping(bytes32 => bool) public processedActionIds;

    constructor(address _callbackProxy, address _callbackSender)
        AbstractCallback(IPayable(payable(_callbackProxy)), _callbackSender)
        payable
    {}

    /// @notice Callback executed by the Reactive Omni callback proxy.
    /// @dev Requires msg.sender == callbackProxy (onlyServiceProvider) AND injected
    ///      _reactiveSender == _CALLBACK_SENDER (onlyCallbackSender).
    function executeDefensiveAction(
        address _reactiveSender,
        uint256 vaultId,
        address owner,
        uint256 actionCode
    ) external onlyServiceProvider onlyCallbackSender(_reactiveSender) {
        totalRebalances++;
        emit RebalanceExecuted(vaultId, owner, actionCode, block.timestamp);
    }

    /// @notice Callback executed with cryptographic nonce replay protection.
    function executeDefensiveActionWithNonce(
        address _reactiveSender,
        uint256 vaultId,
        address owner,
        uint256 actionCode,
        uint256 nonce
    ) external onlyServiceProvider onlyCallbackSender(_reactiveSender) {
        bytes32 actionId = keccak256(
            abi.encodePacked(_reactiveSender, vaultId, owner, actionCode, nonce)
        );
        require(!processedActionIds[actionId], "Action already executed");
        processedActionIds[actionId] = true;
        totalRebalances++;
        emit RebalanceExecuted(vaultId, owner, actionCode, block.timestamp);
    }

    /// @notice Settle any accumulated debt against the callback proxy from contract balance.
    function coverDebt() external {
        _coverDebt();
    }
}
