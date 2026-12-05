#!/usr/bin/env python3
"""AI risk agent for the One-Second Stop-Loss (Reactive Meets AI).

Watches MockPair prices on Base Sepolia. On every price move it asks an LLM
(Groq gpt-oss-120b primary, Gemini fallback) for a risk decision and posts it
on-chain to the AIStopLossReactive contract on Lasna via `postDecision`.
The reactive contract gates/adjusts its stop-loss / take-profit execution using
the freshest decision, so the model is part of the running system — not just a
build tool.

Every decision (model output, rationale, tx hash) is appended to
agent/decisions.log as JSON lines. The on-chain `rationaleHash` is
keccak256(rationale_text), so anyone can verify the posted hash against the
rationale published here.

Control file: if agent/force_action.txt exists and contains VETO / APPROVE /
ADJUST, the next decision uses that action (used to demo the veto path); the
file is consumed (deleted) after one use.
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from chain import (  # noqa: E402
    BASE_RPC,
    LASNA_CHAIN_ID,
    LASNA_RPC,
    call_uint,
    load_account,
    send_tx,
    wait_receipt,
)
from eth_utils import keccak  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
DEPLOY = json.load(open(os.path.join(ROOT, "deployments.json")))
PAIR = DEPLOY["baseSepolia"]["mockPair"]
REACTIVE = DEPLOY["lasna"]["aiStopLossReactive"]
LOG_PATH = os.path.join(os.path.dirname(__file__), "decisions.log")
FORCE_PATH = os.path.join(os.path.dirname(__file__), "force_action.txt")

BASE_SL, BASE_TP = 90_000, 110_000
ACTIONS = {"APPROVE": 1, "VETO": 2, "ADJUST": 3}
WS = os.path.expanduser("~/workspace")


def read_key(svc):
    with open(os.path.join(WS, svc, "api_key.txt")) as f:
        return f.read().strip()


def llm(prompt):
    """Return model text; try Groq, then Gemini. Raises on total failure."""
    body = json.dumps({
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 500,
    }).encode()
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions", data=body,
        headers={"Authorization": f"Bearer {read_key('groq')}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"], "groq/gpt-oss-120b"
    except Exception:  # noqa: BLE001
        pass
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3-flash-preview:generateContent",
        data=body,
        headers={"x-goog-api-key": read_key("gemini"), "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.loads(r.read())["candidates"][0]["content"]["parts"][0]["text"], "gemini/gemini-3-flash-preview"


def decide(price, history):
    hist = ", ".join(str(p) for p in history[-10:])
    prompt = (
        "You are the risk brain of an automated stop-loss guardian for a token position.\n"
        f"Prices are USD*100 (100000 = $1,000.00). Entry price: 100000. Current price: {price}.\n"
        f"Recent price history (oldest to newest): {hist}.\n"
        f"Base stop-loss: {BASE_SL}, base take-profit: {BASE_TP}.\n"
        "Decide what the guardian should do if the price crosses a threshold next:\n"
        "- APPROVE: act on the base thresholds.\n"
        "- ADJUST: act on your own stop_loss / take_profit instead (stop_loss < current price < take_profit unless a cross is imminent and intended).\n"
        "- VETO: suppress execution (only if the move looks like a manipulative wick or data anomaly).\n"
        'Reply with ONLY a JSON object: {"action":"APPROVE|VETO|ADJUST","stop_loss":int,"take_profit":int,"rationale":"one or two sentences"}'
    )
    text, model = llm(prompt)
    start, end = text.find("{"), text.rfind("}")
    d = json.loads(text[start:end + 1])
    action = str(d["action"]).upper()
    if action not in ACTIONS:
        raise ValueError(f"bad action {action}")
    sl = int(d.get("stop_loss", BASE_SL))
    tp = int(d.get("take_profit", BASE_TP))
    sl = min(max(sl, 50_000), 99_000)
    tp = min(max(tp, 101_000), 200_000)
    if sl >= tp:
        sl, tp = BASE_SL, BASE_TP
    return {"action": action, "stop_loss": sl, "take_profit": tp,
            "rationale": str(d.get("rationale", ""))[:400], "model": model}


def post(acct, decision):
    rationale_hash = keccak(text=decision["rationale"])
    tx = send_tx(
        acct, LASNA_RPC, LASNA_CHAIN_ID, REACTIVE,
        "postDecision(uint8,uint256,uint256,bytes32)",
        ["uint8", "uint256", "uint256", "bytes32"],
        [ACTIONS[decision["action"]], decision["stop_loss"], decision["take_profit"], rationale_hash],
        gas=300_000,
    )
    wait_receipt(LASNA_RPC, tx, timeout=120)
    return tx


def log(entry):
    entry["ts"] = int(time.time())
    with open(LOG_PATH, "a") as f:
        f.write(json.dumps(entry) + "\n")
    print(json.dumps(entry), flush=True)


def forced_action():
    if os.path.exists(FORCE_PATH):
        with open(FORCE_PATH) as f:
            a = f.read().strip().upper()
        os.remove(FORCE_PATH)
        if a in ACTIONS:
            return a
    return None


def main():
    acct = load_account()
    history = []
    last_price = None
    log({"event": "agent_start", "account": acct.address, "pair": PAIR, "reactive": REACTIVE})
    while True:
        try:
            price = call_uint(BASE_RPC, PAIR, "price()")
            if price != last_price:
                history.append(price)
                try:
                    decision = decide(price, history)
                except Exception as e:  # noqa: BLE001
                    decision = {"action": "APPROVE", "stop_loss": BASE_SL, "take_profit": BASE_TP,
                                "rationale": f"fallback: model unavailable ({type(e).__name__})",
                                "model": "fallback"}
                forced = forced_action()
                if forced:
                    decision["action"] = forced
                    decision["rationale"] += " [operator-forced action for veto-path demo]"
                tx = post(acct, decision)
                log({"event": "decision", "price": price, **decision, "tx": tx})
                last_price = price
        except Exception as e:  # noqa: BLE001
            log({"event": "loop_error", "error": f"{type(e).__name__}: {e}"})
        time.sleep(4)


if __name__ == "__main__":
    main()
