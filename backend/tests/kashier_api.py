"""A Kashier-shaped signer and webhook bodies for the Kashier payment tests (021-A6.3).

The signer follows Kashier's documentation (fact sheet section 1, item 2) and is written apart
from app.payments.kashier, so the two must agree:
- it takes the keys of data.signatureKeys once each, sorted;
- it writes one key=value pair for each key that data holds, joined with &;
- each value is the field's text, a JSON string as it is or a number as json.dumps writes it,
  the same text as the body;
- it encodes each UTF-8 byte outside the RFC 3986 unreserved set as %XX, byte by byte, without
  urllib;
- the signature is the hex HMAC-SHA256 under the Payment API Key.
Both are anchored by the documentation's printed example (test_kashier_contract).

The bodies follow the documented payload: a top-level event and data. Card, merchant and message
fields appear only so that the tests can show that Connect never keeps them. Synthetic values
only; nothing here contacts Kashier.
"""

import hashlib
import hmac
import json
from typing import Any

KEY = "kashier-synthetic-payment-key-0001"
NEW_KEY = "kashier-synthetic-payment-key-0002"
OTHER_KEY = "kashier-synthetic-payment-key-9999"
MERCHANT = "MID-12345-678"
# The signatureKeys of Kashier's documented examples.
SIGNED = (
    "amount",
    "channel",
    "currency",
    "kashierOrderId",
    "merchantOrderId",
    "method",
    "orderReference",
    "status",
    "transactionId",
    "transactionResponseCode",
)
UNRESERVED = frozenset(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def encode(text: str) -> str:
    return "".join(chr(byte) if byte in UNRESERVED else f"%{byte:02X}" for byte in text.encode())


def _text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value)


def message(data: dict[str, Any]) -> str:
    keys = sorted(set(data["signatureKeys"]))
    return "&".join(f"{key}={encode(_text(data[key]))}" for key in keys if key in data)


def signature(text: str, key: str = KEY) -> str:
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


def transaction(
    number: int,
    *,
    status: str = "SUCCESS",
    amount: Any = 123.45,
    currency: str = "EGP",
    signed: tuple[str, ...] = SIGNED,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "merchantOrderId": f"synthetic-order-{number}",
        "kashierOrderId": f"synthetic-kashier-order-{number}",
        "orderReference": f"TEST-ORD-{number:05d}",
        "transactionId": f"TX-{number:09d}",
        "status": status,
        "method": "card",
        "creationDate": "2026-12-05T10:50:54.261Z",
        "amount": amount,
        "currency": currency,
        "card": {
            "cardInfo": {
                "cardHolderName": "Synthetic Holder",
                "cardBrand": "Mastercard",
                "maskedCard": "512345******2346",
            },
            "merchant": {"merchantRedirectURL": "https://shop.example.test/callback"},
        },
        "metaData": {"time": "2026-12-05T10:50:52.562Z"},
        "transactionResponseCode": "00",
        "transactionResponseMessage": {"en": "Approved"},
        "channel": "online | e-commerce",
        "merchantDetails": {"businessEmail": "billing@example.test"},
        "signatureKeys": list(signed),
        "platform": {},
        **extra,
    }


def event(data: dict[str, Any], name: str = "pay") -> dict[str, Any]:
    return {"event": name, "data": data}


# The raw body and the x-kashier-signature header of one delivery.
def sign(body: dict[str, Any], key: str = KEY) -> tuple[bytes, dict[str, str]]:
    return json.dumps(body).encode(), {"x-kashier-signature": signature(message(body["data"]), key)}
