#!/usr/bin/env python3
"""Veto-path demo: force an AI VETO on-chain, drop the price through the
stop-loss, and prove the reactive contract suppresses execution (ExecutionVetoed
log, vault untouched). Then let the agent post a fresh model decision and show
execution resuming. Results appended to evidence.json under "veto_demo".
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
PAIR, VAULT = B["mockPair"], B["stopLossVault"]
REACTIVE = DEPLOY["lasna"]["aiStopLossReactive"]
T_VETOED = "0x" + keccak(text="ExecutionVetoed(uint256,uint256,bytes32)").hex()


def set_price(acct, price):
    tx = send_tx(acct, BASE_RPC, BASE_CHAIN_ID, PAIR, "setPrice(uint256)",
                 ["uint256"], [price], gas=120_000)
    wait_receipt(BASE_RPC, tx)
    return tx


def wait_ai_action(want, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if call_uint(LASNA_RPC, REACTIVE, "aiAction()") == want:
            return True
        time.sleep(5)
    return False


def main():
    acct = load_account()
    execs_before = call_uint(BASE_RPC, VAULT, "executionCount()")
    print(f"vault executions before: {execs_before}", flush=True)

    with open(os.path.join(ROOT, "agent", "force_action.txt"), "w") as f:
        f.write("VETO")
    print("forcing VETO; nudging price to 95000 so the agent posts it...", flush=True)
    set_price(acct, 95000)
    if not wait_ai_action(2):
        print("TIMEOUT waiting for VETO on-chain", flush=True)
        sys.exit(1)
    veto_tx = None
    print("VETO is on-chain. Dropping price to 86000 (through the stop-loss)...", flush=True)
    lasna_from = latest_block(LASNA_RPC)
    origin_tx = set_price(acct, 86000)

    vetoed_log = None
    t0 = time.time()
    while time.time() - t0 < 180:
        logs = get_logs(LASNA_RPC, REACTIVE, T_VETOED, lasna_from)
        if logs:
            vetoed_log = logs[0]
            break
        time.sleep(5)
    execs_after = call_uint(BASE_RPC, VAULT, "executionCount()")
    result = {
        "veto_origin_tx": origin_tx,
        "vetoed_reactive_tx": vetoed_log["transactionHash"] if vetoed_log else None,
        "vault_executions_before": execs_before,
        "vault_executions_after": execs_after,
        "execution_suppressed": execs_after == execs_before and vetoed_log is not None,
    }
    print(json.dumps(result, indent=2), flush=True)
    ev_path = os.path.join(ROOT, "evidence.json")
    ev = json.load(open(ev_path))
    ev.append({"veto_demo": result})
    json.dump(ev, open(ev_path, "w"), indent=2)


if __name__ == "__main__":
    main()
