"""Shared raw-JSON-RPC helpers (no web3 dependency — eth_account + eth_abi only)."""
import json
import os
import time
import urllib.request

from eth_account import Account
from eth_utils import keccak

BASE_RPC = "https://sepolia.base.org"
LASNA_RPC = "https://lasna-rpc.rnk.dev/"
BASE_CHAIN_ID = 84532
LASNA_CHAIN_ID = 5318007

KEY_PATH = os.path.expanduser("~/.config/beacon/aura-testnet.key")


def load_account():
    with open(KEY_PATH) as f:
        return Account.from_key(f.read().strip())


def rpc(url, method, params, retries=4):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=body, headers={
                "Content-Type": "application/json",
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
            })
            with urllib.request.urlopen(req, timeout=30) as resp:
                out = json.loads(resp.read())
            if "error" in out:
                raise RuntimeError(f"RPC error {method}: {out['error']}")
            return out["result"]
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"RPC {method} failed: {last}")


def selector(sig):
    return keccak(text=sig)[:4]


def call_uint(url, to, sig, arg_types=(), args=()):
    from eth_abi import decode, encode

    data = selector(sig) + (encode(list(arg_types), list(args)) if arg_types else b"")
    res = rpc(url, "eth_call", [{"to": to, "data": "0x" + data.hex()}, "latest"])
    return decode(["uint256"], bytes.fromhex(res[2:]))[0]


def call_addr(url, to, sig):
    from eth_abi import decode, encode  # noqa: F401

    data = selector(sig)
    res = rpc(url, "eth_call", [{"to": to, "data": "0x" + data.hex()}, "latest"])
    return "0x" + res[-40:]


def send_tx(acct, url, chain_id, to, sig, arg_types, args, value=0, gas=600_000):
    from eth_abi import encode

    data = selector(sig) + (encode(list(arg_types), list(args)) if arg_types else b"")
    nonce = int(rpc(url, "eth_getTransactionCount", [acct.address, "pending"]), 16)
    gas_price = int(rpc(url, "eth_gasPrice", []), 16)
    tx = {
        "chainId": chain_id,
        "nonce": nonce,
        "to": bytes.fromhex(to[2:]),
        "value": value,
        "gas": gas,
        "gasPrice": int(gas_price * 1.2) + 1,
        "data": data,
    }
    signed = acct.sign_transaction(tx)
    raw = signed.raw_transaction
    tx_hash = rpc(url, "eth_sendRawTransaction", ["0x" + raw.hex()])
    return tx_hash


def wait_receipt(url, tx_hash, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = rpc(url, "eth_getTransactionReceipt", [tx_hash])
        if r:
            return r
        time.sleep(3)
    raise TimeoutError(f"no receipt for {tx_hash}")


def block_ts(url, block_number):
    b = rpc(url, "eth_getBlockByNumber", [hex(block_number), False])
    return int(b["timestamp"], 16)


def get_logs(url, address, topic0, from_block, to_block="latest"):
    params = [{
        "address": address,
        "topics": ["0x" + topic0.hex() if isinstance(topic0, (bytes, bytearray)) else topic0],
        "fromBlock": hex(from_block) if isinstance(from_block, int) else from_block,
        "toBlock": to_block if isinstance(to_block, str) else hex(to_block),
    }]
    return rpc(url, "eth_getLogs", params)


def latest_block(url):
    return int(rpc(url, "eth_blockNumber", []), 16)
