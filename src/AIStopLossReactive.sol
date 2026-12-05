// SPDX-License-Identifier: MIT
pragma solidity ^0.8.29;

import { ISystemContract } from "@reactive/src/interfaces/ISystemContract.sol";
import { IReactive } from "@reactive/src/interfaces/IReactive.sol";
import { AbstractReactive } from "@reactive/src/base/AbstractReactive.sol";

/// @title AIStopLossReactive — AI-gated reactive stop-loss / take-profit guardian (Lasna).
/// @notice Subscribes to `PriceUpdated(uint256,uint256)` from a MockPair on Base Sepolia.
///         On every price event it evaluates the price against stop-loss / take-profit
///         thresholds and, on a cross, requests a callback to the StopLossVault on
///         Base Sepolia which exits the position.
///
///         AI IN THE LOOP (this is what makes it "Reactive Meets AI"): an off-chain AI
///         agent evaluates every price move with an LLM and posts its decision on-chain
///         via `postDecision`. The decision is *state this contract acts on*:
///           - APPROVE — act on the base thresholds.
///           - ADJUST   — act on the AI-provided thresholds instead.
///           - VETO     — suppress execution for this tick (e.g. likely wick / anomaly).
///         Decisions are only honoured while fresh (<= AI_FRESHNESS seconds). A stale or
///         missing decision falls back to the deterministic base thresholds, so the
///         position is never left unprotected if the model or agent goes silent.
contract AIStopLossReactive is AbstractReactive {
    /// @notice AI decision actions. NONE = no opinion / fallback path taken.
    enum Action { NONE, APPROVE, VETO, ADJUST }

    uint256 public constant AI_FRESHNESS = 600; // seconds a decision stays authoritative
    uint64 public constant CALLBACK_GAS_LIMIT = 1_000_000;

    // --- configuration -------------------------------------------------------
    uint256 public immutable originChainId;
    address public immutable originContract;
    uint256 public immutable priceTopic0;
    uint256 public immutable destinationChainId;

    address public owner;
    address public aiAgent;
    address public recipient; // StopLossVault on the destination chain

    uint256 public stopLoss;   // USD * 100
    uint256 public takeProfit; // USD * 100
    uint256 public cooldown;   // seconds between executions (timestamp-based)

    // --- runtime state ---------------------------------------------------------
    uint256 public lastPrice;
    uint256 public lastExecutedAt;
    uint256 public executionCount;

    // --- latest AI decision ------------------------------------------------------
    Action public aiAction;
    uint256 public aiStopLoss;
    uint256 public aiTakeProfit;
    uint256 public aiUpdatedAt;
    bytes32 public aiRationaleHash;
    uint256 public aiDecisionCount;

    // --- events ------------------------------------------------------------------
    event RecipientSet(address recipient);
    event ThresholdsUpdated(uint256 stopLoss, uint256 takeProfit);
    event DecisionPosted(uint8 action, uint256 stopLoss, uint256 takeProfit, bytes32 rationaleHash, uint256 timestamp);
    event ProtectionTriggered(uint8 kind, uint256 price, uint256 originTimestamp, uint8 aiActionUsed, bool aiFresh, uint256 originTxHash);
    event ExecutionVetoed(uint256 price, uint256 originTimestamp, bytes32 rationaleHash);
    event FallbackUsed(uint256 price, uint256 originTimestamp);

    modifier onlyOwner() {
        require(msg.sender == owner, "not owner");
        _;
    }

    constructor(
        uint256 originChainId_,
        address originContract_,
        uint256 priceTopic0_,
        uint256 destinationChainId_,
        uint256 stopLoss_,
        uint256 takeProfit_,
        uint256 cooldown_,
        address aiAgent_
    ) payable {
        originChainId = originChainId_;
        originContract = originContract_;
        priceTopic0 = priceTopic0_;
        destinationChainId = destinationChainId_;
        stopLoss = stopLoss_;
        takeProfit = takeProfit_;
        cooldown = cooldown_;
        aiAgent = aiAgent_;
        owner = msg.sender;

        SYSTEM.subscribe(
            originChainId_,
            originContract_,
            priceTopic0_,
            REACTIVE_IGNORE,
            REACTIVE_IGNORE,
            REACTIVE_IGNORE
        );
    }

    // --- admin -------------------------------------------------------------------

    function setRecipient(address recipient_) external onlyOwner {
        recipient = recipient_;
        emit RecipientSet(recipient_);
    }

    function setThresholds(uint256 stopLoss_, uint256 takeProfit_) external onlyOwner {
        require(stopLoss_ < takeProfit_, "sl >= tp");
        stopLoss = stopLoss_;
        takeProfit = takeProfit_;
        emit ThresholdsUpdated(stopLoss_, takeProfit_);
    }

    function setAiAgent(address aiAgent_) external onlyOwner {
        aiAgent = aiAgent_;
    }

    /// @notice Settles any outstanding debt to the system contract from this contract's balance.
    function coverDebt() external {
        _coverDebt();
    }

    // --- AI decision intake --------------------------------------------------------

    /// @notice The AI agent posts its latest risk decision here. Only the designated
    ///         agent address may post. `rationaleHash_` is keccak256 of the model's
    ///         written rationale, which the agent publishes in its decision log so
    ///         anyone can verify the hash against the reasoning.
    function postDecision(uint8 action_, uint256 stopLoss_, uint256 takeProfit_, bytes32 rationaleHash_) external {
        require(msg.sender == aiAgent, "not ai agent");
        require(action_ <= uint8(Action.ADJUST), "bad action");
        aiAction = Action(action_);
        aiStopLoss = stopLoss_;
        aiTakeProfit = takeProfit_;
        aiRationaleHash = rationaleHash_;
        aiUpdatedAt = block.timestamp;
        aiDecisionCount++;
        emit DecisionPosted(action_, stopLoss_, takeProfit_, rationaleHash_, block.timestamp);
    }

    // --- reactive entry point ------------------------------------------------------

    /// @inheritdoc IReactive
    function react(LogRecord memory log_) external onlySystem {
        if (log_.topic0 != priceTopic0) return;
        if (log_.chainId != originChainId || log_.contractAddress != originContract) return;

        (uint256 price, uint256 originTimestamp) = abi.decode(log_.data, (uint256, uint256));
        lastPrice = price;

        bool aiFresh = aiUpdatedAt != 0 && (block.timestamp - aiUpdatedAt) <= AI_FRESHNESS;
        uint256 effStopLoss = stopLoss;
        uint256 effTakeProfit = takeProfit;
        Action used = Action.NONE;

        if (aiFresh) {
            used = aiAction;
            if (aiAction == Action.ADJUST) {
                effStopLoss = aiStopLoss;
                effTakeProfit = aiTakeProfit;
            }
        }

        uint8 kind; // 0 = stop-loss, 1 = take-profit, 2 = no cross
        if (price <= effStopLoss) {
            kind = 0;
        } else if (price >= effTakeProfit) {
            kind = 1;
        } else {
            return; // inside the band — nothing to do, costs nothing extra
        }

        if (aiFresh && aiAction == Action.VETO) {
            emit ExecutionVetoed(price, originTimestamp, aiRationaleHash);
            return;
        }
        if (!aiFresh) {
            emit FallbackUsed(price, originTimestamp);
        }
        if (recipient == address(0)) return;
        if (block.timestamp - lastExecutedAt < cooldown) return;

        lastExecutedAt = block.timestamp;
        executionCount++;

        bytes memory payload = abi.encodeWithSignature(
            "executeProtection(address,uint8,uint256,uint256,uint256)",
            address(0), // placeholder — the network injects this contract's address
            kind,
            price,
            originTimestamp,
            uint256(used)
        );

        SYSTEM.requestCallbackV_1_0(
            ISystemContract.CallbackConfiguration_V_1_0({
                chainId: destinationChainId,
                recipient: recipient,
                gasLimit: CALLBACK_GAS_LIMIT,
                payload: payload
            })
        );

        emit ProtectionTriggered(kind, price, originTimestamp, uint8(used), aiFresh, log_.txHash);
    }
}
