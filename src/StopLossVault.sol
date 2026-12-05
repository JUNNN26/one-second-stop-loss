// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import { IPayable } from "@reactive/src/interfaces/IPayable.sol";
import { AbstractCallback } from "@reactive/src/base/AbstractCallback.sol";
import { MockERC20 } from "./MockERC20.sol";
import { MockDEX } from "./MockDEX.sol";

/// @title StopLossVault — destination-side vault on Base Sepolia.
/// @notice Holds a demo position (MockERC20). When the reactive contract on Lasna
///         decides a stop-loss / take-profit trigger fired, the callback proxy calls
///         `executeProtection`, which sells the entire position on MockDEX at the
///         triggered price and records an on-chain latency proof: the origin event's
///         timestamp (passed through the reactive contract) vs. this callback's
///         block timestamp.
contract StopLossVault is AbstractCallback {
    MockERC20 public immutable positionToken;
    MockERC20 public immutable quoteToken;
    MockDEX public immutable dex;
    address public owner;

    uint256 public lastOriginTimestamp;
    uint256 public lastCallbackTimestamp;
    uint256 public lastExecutedPrice;
    uint256 public lastQuoteReceived;
    uint8 public lastKind;
    uint256 public executionCount;

    event ProtectionExecuted(
        address indexed reactive,
        uint8 kind,
        uint256 price,
        uint256 amountIn,
        uint256 quoteOut,
        uint256 originTimestamp,
        uint256 callbackTimestamp,
        uint256 aiActionUsed
    );

    constructor(
        IPayable callbackProxy_,
        address reactiveSender_,
        MockERC20 positionToken_,
        MockERC20 quoteToken_,
        MockDEX dex_
    ) payable AbstractCallback(callbackProxy_, reactiveSender_) {
        positionToken = positionToken_;
        quoteToken = quoteToken_;
        dex = dex_;
        owner = msg.sender;
    }

    /// @notice Callback entry point. The first argument is injected by the network
    ///         (the reactive contract's address); both guards are required:
    ///         `onlyServiceProvider` (caller is the callback proxy) and
    ///         `onlyCallbackSender` (injected sender is our reactive contract).
    function executeProtection(
        address reactive_,
        uint8 kind_,
        uint256 price_,
        uint256 originTimestamp_,
        uint256 aiActionUsed_
    ) external onlyServiceProvider onlyCallbackSender(reactive_) {
        uint256 amount = positionToken.balanceOf(address(this));
        require(amount > 0, "no position");

        positionToken.approve(address(dex), amount);
        uint256 quoteOut = dex.swap(amount, price_);

        lastOriginTimestamp = originTimestamp_;
        lastCallbackTimestamp = block.timestamp;
        lastExecutedPrice = price_;
        lastQuoteReceived = quoteOut;
        lastKind = kind_;
        executionCount++;

        emit ProtectionExecuted(
            reactive_, kind_, price_, amount, quoteOut, originTimestamp_, block.timestamp, aiActionUsed_
        );
    }

    /// @notice Settles any outstanding debt to the callback proxy from this contract's balance.
    function coverDebt() external {
        _coverDebt();
    }
}
