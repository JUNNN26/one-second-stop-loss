// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import { MockERC20 } from "./MockERC20.sol";

/// @title MockDEX — a minimal constant-price swap venue used by the vault to exit a position.
/// @notice Quote out = amountIn * price / 100 (price is USD * 100). The DEX is pre-funded
///         with quote tokens; it pulls the position token from the caller.
contract MockDEX {
    MockERC20 public immutable positionToken;
    MockERC20 public immutable quoteToken;

    event Swap(address indexed trader, uint256 amountIn, uint256 price, uint256 quoteOut);

    constructor(MockERC20 positionToken_, MockERC20 quoteToken_) {
        positionToken = positionToken_;
        quoteToken = quoteToken_;
    }

    function swap(uint256 amountIn_, uint256 price_) external returns (uint256 quoteOut) {
        quoteOut = (amountIn_ * price_) / 100;
        require(positionToken.transferFrom(msg.sender, address(this), amountIn_), "pull failed");
        require(quoteToken.transfer(msg.sender, quoteOut), "quote failed");
        emit Swap(msg.sender, amountIn_, price_, quoteOut);
    }
}
