// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import "forge-std/Script.sol";
import "../src/DestinationLiquidatorGuard.sol";

contract DeployDestinationGuard is Script {
    function run() external {
        uint256 deployerPrivateKey = vm.envUint("PRIVATE_KEY");
        address callbackRelayer = vm.envAddress("CALLBACK_RELAYER");
        address reactiveSender = vm.envAddress("REACTIVE_CONTRACT");

        vm.startBroadcast(deployerPrivateKey);

        DestinationLiquidatorGuard guard = new DestinationLiquidatorGuard{value: 0.00005 ether}(
            callbackRelayer,
            reactiveSender
        );
        console.log("DestinationLiquidatorGuard deployed to:", address(guard));

        vm.stopBroadcast();
    }
}
