# One-Second Stop-Loss — an AI-Gated Reactive Guardian

**Reactive Omni Buildathon · Track: Reactive Meets AI** (the same build also fits *Every Second Counts*: the full cross-chain loop is measured below at a **median of 1 second**).

A stop-loss / take-profit guardian for a DEX position that needs no bot, no keeper, and no one watching — and whose risk decisions are made by an AI model that lives **inside** the running system.

## The problem

A position on a DEX is unprotected the moment you look away. The usual fix — an off-chain bot — is a single point of failure: it sleeps, crashes, loses its keys, or gets front-run. A stop-loss should be as unstoppable as the chain itself.

## What this does

```
Base Sepolia (origin)              Lasna (Reactive)                 Base Sepolia (destination)
┌──────────────┐   PriceUpdated   ┌───────────────────────┐  callback  ┌────────────────┐
│  MockPair    │ ───────────────► │  AIStopLossReactive   │ ─────────► │  StopLossVault │
│  price feed  │   event          │  · threshold logic    │  via proxy │  · holds MPT   │
└──────────────┘                  │  · AI decision gate   │            │  · sells on    │
       ▲                          └───────────▲───────────┘            │    MockDEX     │
       │ setPrice (demo trigger)              │ postDecision           └────────────────┘
       │                          ┌───────────┴───────────┐
       └──────── watches ──────── │  AI agent (LLM)       │
                                  │  evaluates every move │
                                  └───────────────────────┘
```

1. `MockPair` emits `PriceUpdated(price, timestamp)` on Base Sepolia.
2. `AIStopLossReactive` (Lasna) is subscribed to that event through the Reactive system contract. On each event it checks the price against the effective stop-loss / take-profit thresholds.
3. On a cross, it requests a callback (`SYSTEM.requestCallbackV_1_0`) to `StopLossVault` on Base Sepolia, which sells the whole position on `MockDEX` at the triggered price and records an on-chain latency proof (origin timestamp vs. callback timestamp).

## Where the AI lives (the "Meets AI" part)

An off-chain agent watches the same price feed. On **every** price move it asks an LLM (Groq `gpt-oss-120b`, Gemini fallback) for a risk decision and posts it on-chain to the reactive contract via `postDecision(action, stopLoss, takeProfit, rationaleHash)`:

| Action | Effect in the reactive contract |
|---|---|
| `APPROVE` | Execute on the base thresholds (SL $900 / TP $1,100). |
| `ADJUST` | Execute on the AI's thresholds instead — the model owns the strategy. |
| `VETO` | Suppress execution for this tick (e.g. the move looks like a wick). |

Decisions are honoured only while fresh (≤ 600 s). A stale or missing decision falls back to the deterministic base thresholds (`FallbackUsed` is emitted), so the position is never left unprotected if the model goes silent. Every decision's `rationaleHash` is `keccak256` of the model's written rationale, published in [`agent/decisions.log`](agent/decisions.log) — anyone can re-hash a rationale and check it against the chain.

This is not AI-as-a-coding-tool: remove the model and the guardian's behaviour measurably changes (it vetoed a real stop-loss cross in the demo below, and widened a stop-loss to 84,000 on another tick because it judged a dip to be a liquidity sweep).

## Measured full-loop latency

Origin block timestamp → callback block timestamp, across four live triggered loops (raw data in [`evidence.json`](evidence.json)):

| # | Trigger | Origin tx (Base Sepolia) | Reactive tx (Lasna) | Callback tx (Base Sepolia) | Full loop |
|---|---|---|---|---|---|
| 1 | Stop-loss @ 88,000 | `0x5f63835e…f3ae028` | `0x0bc69c8a…9e0230` | `0xf2c89be7…81ea8` | **1 s** |
| 2 | Take-profit @ 112,000 | `0x02d1ab8d…5c277fd3` | `0x8a3e0837…617ea6` | `0xa62d364d…ccab9` | **1 s** |
| 3 | Stop-loss @ 87,000 | `0xf12b0cb6…397bba` | `0x4ccc9388…6c0d1` | `0x7cd001e8…76597` | **1 s** |
| 4 | Stop-loss @ 85,500 (after veto lifted) | `0xb2cf11fe…fb09c6` | `0xa2d52c2d…fb2cb4` | `0xc1366b5e…6a99f9` | **0 s** |

**Median full-loop latency: 1 second.** (Per-leg reactive timestamps can read −1 s against the origin because the two chains' block clocks skew by ±1 s; the full-loop figure compares two timestamps from the destination chain's own clock domain via the origin timestamp recorded on-chain, and is the honest headline number.)

### The veto demo (AI gate proven on-chain)

With a fresh AI `VETO` posted on-chain, the price was dropped to 86,000 — straight through the 90,000 stop-loss. The reactive contract emitted `ExecutionVetoed` (Lasna tx `0xb6c1e9d2…bd799`) and the vault did **not** execute (execution count stayed at 3). The agent's next model decision (`APPROVE` — "sustained breakdown… trend reversal") lifted the veto, and loop #4 above then executed normally.

## Deployed contracts

| Contract | Chain | Address |
|---|---|---|
| MockPair (price feed) | Base Sepolia (84532) | `0x574D028707f46a7b3309283A6E205Cf0385DDcc5` |
| MockERC20 "MPT" (position) | Base Sepolia | `0xa830b28B78f05fe6f289FEc9821aBB3D9593f988` |
| MockERC20 "MUSD" (quote) | Base Sepolia | `0x94E99Db729257114D026e2f5002BeE44f1b63B97` |
| MockDEX | Base Sepolia | `0x9351A09e19e4A62118Bb1CE0185036469Aac3A17` |
| StopLossVault | Base Sepolia | `0x054D60332e2bF157D2eFf710AC2479a43A7dC232` |
| AIStopLossReactive | Lasna (5318007) | `0x06cC69204fFAf25c73583A373de255be2A1B2B19` |
| Callback proxy (protocol) | Base Sepolia | `0x476F44b11F5C942c58f4c8E3d0300E5710743585` |

Explorers: Base Sepolia — https://sepolia.basescan.org · Lasna — https://lasna.reactscan.net
lREACT was obtained through the official faucet swap (0.1 Sepolia ETH → 10 lREACT, tx `0x953c3c75…a99553` on Ethereum Sepolia).
Source verification: Sourcify jobs submitted for `AIStopLossReactive` and `StopLossVault`.

## Repository layout

- `src/` — MockERC20, MockPair, MockDEX, AIStopLossReactive, StopLossVault (Solidity 0.8.29, Foundry). The reactive/callback bases come from the official `reactive-lib-omni` (vendored under `lib/`).
- `agent/ai_agent.py` — the AI risk agent (raw JSON-RPC via `eth_account`/`eth_abi`, no web3 dependency). `agent/decisions.log` — its full decision journal.
- `tools/run_loops.py` — triggers price moves and collects the 3-transaction loop evidence into `evidence.json`. `tools/veto_demo.py` — the veto-path proof. `tools/chain.py` — shared RPC helpers.
- `deployments.json` — all addresses. `demo.mp4` — demo video (< 3 min).

## Reproduce

```bash
forge build
# 1. Deploy base contracts (Base Sepolia), then the reactive contract (Lasna),
#    then the vault (Base Sepolia) — see deployments.json for the live set.
# 2. Run the AI agent (needs an LLM key for Groq or Gemini):
~/.local/aura-venv/bin/python agent/ai_agent.py
# 3. Trigger loops and collect evidence:
~/.local/aura-venv/bin/python tools/run_loops.py 1
~/.local/aura-venv/bin/python tools/veto_demo.py
```

Prices are USD×100 (100000 = $1,000.00). Base thresholds: stop-loss 90,000, take-profit 110,000; execution cooldown 15 s (timestamp-based, per the Base Sepolia guidance). The vault's demo position is 10 MPT; the runner re-funds it automatically between loops.

## Notes on design choices

- **Own mock pair/DEX** so any judge can reproduce the loop deterministically — no dependence on testnet liquidity.
- **Cooldown + freshness in timestamps, not block numbers**, per the track guidance for Base Sepolia's 200 ms blocks.
- **The reactive contract never reverts on non-matching logs** — it returns silently, per the Reactive docs' billing guidance.
- Built entirely during the buildathon window (5 Nov – 5 Dec 2026) on testnets only.
