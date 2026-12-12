"""Deterministic serialization and content identities for local receipts."""

import json
from dataclasses import asdict, is_dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256


def _encode(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"Unsupported canonical value: {type(value).__name__}")


def json_bytes(value) -> bytes:
    return (json.dumps(value, default=_encode, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def digest(content: bytes) -> str:
    return sha256(content).hexdigest()
