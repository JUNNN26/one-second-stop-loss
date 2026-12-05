#!/usr/bin/env python3
"""Trigger full stop-loss loops and collect cross-chain evidence.

For each scenario: move the MockPair price across a threshold on Base Sepolia,
then collect (a) the origin tx, (b) the reactive tx on Lasna (ProtectionTriggered
log), (c) the callback tx on Base Sepolia (ProtectionExecuted log), with block
timestamps on each chain, and write everything to evidence.json.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from chain import (  # noqa: E402
    BASE_CHAIN_ID,
    BASE_RPC,
    LASNA_RPC,
    block_ts,
    call_uint,
    get_logs,
    latest_block,
    load_account,
    send_tx,
    wait_receipt,
)
from eth_utils import keccak  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
DEPLOY = json.load(open(os.path.join(ROOT, "deployments.json")))
B = DEPLOY["baseSepolia"]
PAIR, MPT, VAULT = B["mockPair"], B["mockPositionToken"], B["stopLossVault"]
REACTIVE = DEPLOY["lasna"]["aiStopLossReactive"]

T_TRIGGERED = "0x" + keccak(text="ProtectionTriggered(uint8,uint256,uint256,uint8,bool,uint256)").hex()
T_EXECUTED = "0x" + keccak(
    text="ProtectionExecuted(address,uint8,uint256,uint256,uint256,uint256,uint256,uint256)"
).hex()
POSITION = 10 * 10**18


def find_log(url, address, topic0, from_block, timeout=300, label=""):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            logs = get_logs(url, address, topic0, from_block)
            if logs:
                return logs[0]
        except Exception as e:  # noqa: BLE001
            print(f"  log poll error ({label}): {e}", flush=True)
        time.sleep(5)
    raise TimeoutError(f"log {label} not found within {timeout}s")


def run_loop(acct, idx, target_price, kind_name):
    print(f"=== Loop {idx}: {kind_name} — setPrice({target_price}) ===", flush=True)
    bal = call_uint(BASE_RPC, MPT, "balanceOf(address)", ["address"], [VAULT])
    if bal == 0:
        tx = send_tx(acct, BASE_RPC, BASE_CHAIN_ID, MPT, "mint(address,uint256)",
                     ["address", "uint256"], [VAULT, POSITION], gas=120_000)
        wait_receipt(BASE_RPC, tx)
        print(f"  re-funded vault position (mint tx {tx})", flush=True)
    base_from = latest_block(BASE_RPC)
    lasna_from = latest_block(LASNA_RPC)
    origin_tx = send_tx(acct, BASE_RPC, BASE_CHAIN_ID, PAIR, "setPrice(uint256)",
                        ["uint256"], [target_price], gas=120_000)
    rcpt = wait_receipt(BASE_RPC, origin_tx)
    origin_ts = block_ts(BASE_RPC, int(rcpt["blockNumber"], 16))
    print(f"  origin tx {origin_tx} ts {origin_ts}", flush=True)

    rlog = find_log(LASNA_RPC, REACTIVE, T_TRIGGERED, lasna_from, label="reactive")
    reactive_tx = rlog["transactionHash"]
    reactive_ts = block_ts(LASNA_RPC, int(rlog["blockNumber"], 16))
    print(f"  reactive tx {reactive_tx} ts {reactive_ts} (+{reactive_ts - origin_ts}s)", flush=True)

    clog = find_log(BASE_RPC, VAULT, T_EXECUTED, base_from, label="callback")
    callback_tx = clog["transactionHash"]
    callback_ts = block_ts(BASE_RPC, int(clog["blockNumber"], 16))
    print(f"  callback tx {callback_tx} ts {callback_ts} (+{callback_ts - origin_ts}s total)", flush=True)

    return {
        "loop": idx, "kind": kind_name, "target_price": target_price,
        "origin_tx": origin_tx, "origin_ts": origin_ts,
        "reactive_tx": reactive_tx, "reactive_ts": reactive_ts,
        "callback_tx": callback_tx, "callback_ts": callback_ts,
        "latency_reactive_leg_s": reactive_ts - origin_ts,
        "latency_callback_leg_s": callback_ts - reactive_ts,
        "latency_full_loop_s": callback_ts - origin_ts,
    }


def main():
    scenarios = [(88000, "stop-loss"), (112000, "take-profit"), (87000, "stop-loss")]
    only = int(sys.argv[1]) if len(sys.argv) > 1 else None
    acct = load_account()
    results = []
    ev_path = os.path.join(ROOT, "evidence.json")
    if os.path.exists(ev_path):
        results = json.load(open(ev_path))
    for i, (price, kind) in enumerate(scenarios, start=1):
        if only and i != only:
            continue
        r = run_loop(acct, i, price, kind)
        results.append(r)
        json.dump(results, open(ev_path, "w"), indent=2)
        print(f"  loop {i} done: full-loop latency {r['latency_full_loop_s']}s", flush=True)
        if i < len(scenarios):
            print("  waiting 25s for cooldown + fresh AI decision...", flush=True)
            time.sleep(25)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
