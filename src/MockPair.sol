// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

/// @title MockPair — a deterministic price source on the origin chain (Base Sepolia).
/// @notice Emits `PriceUpdated` on every price move; the reactive contract on Lasna
///         subscribes to this event. Prices are USD * 100 (e.g. 100000 = $1,000.00).
contract MockPair {
    address public owner;
    uint256 public price;

    /// @notice The event the reactive contract subscribes to. Both parameters are
    ///         non-indexed, so they arrive in `LogRecord.data` in declaration order.
    event PriceUpdated(uint256 price, uint256 timestamp);

    constructor(uint256 initialPrice_) {
        owner = msg.sender;
        price = initialPrice_;
        emit PriceUpdated(initialPrice_, block.timestamp);
    }

    /// @notice Move the price (demo trigger). Emits `PriceUpdated` in the same tx.
    function setPrice(uint256 newPrice_) external {
        require(msg.sender == owner, "not owner");
        price = newPrice_;
        emit PriceUpdated(newPrice_, block.timestamp);
    }

    function getPrice() external view returns (uint256) {
        return price;
    }
}
