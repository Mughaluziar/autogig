"""Test wallets with known keys, and linking them to banking with the signed-challenge proof."""
from eth_account import Account
from eth_account.messages import encode_defunct

_KEYS = {}


def wallet(seed: int) -> str:
    acct = Account.from_key(bytes([seed]) * 32)
    _KEYS[acct.address.lower()] = acct.key
    return acct.address


def sign(address: str, message: str) -> str:
    return Account.sign_message(encode_defunct(text=message), private_key=_KEYS[address.lower()]).signature.hex()


def link(client, headers, address: str, **body):
    """POST /api/banking/crypto/addresses after signing the challenge with the wallet's key."""
    challenge = client.post("/api/banking/crypto/addresses/challenge", headers=headers, json={"address": address})
    assert challenge.status_code == 200, challenge.text
    signature = sign(address, challenge.json()["message"])
    return client.post("/api/banking/crypto/addresses", headers=headers,
                       json={"address": address, "signature": signature, **body})
