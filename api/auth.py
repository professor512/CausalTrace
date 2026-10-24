"""Minimal API-key auth (CT-1.4.6).

API_KEYS="alice:secret1,bob:secret2"  ->  header `X-API-Key: secret1`
The key *name* is stored as Run.created_by. Fail-closed: no keys configured
-> 503, never "open". Keys are read per request so tests can monkeypatch.
Not production-grade (scope doc §4): no rotation, hashing, or per-key scopes.
"""
import os
import secrets

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def load_keys() -> dict[str, str]:
    keys: dict[str, str] = {}
    for i, entry in enumerate(os.environ.get("API_KEYS", "").split(",")):
        entry = entry.strip()
        if not entry:
            continue
        name, sep, key = entry.partition(":")
        if not sep:  # bare key with no name
            name, key = f"key{i}", entry
        if name and key:
            keys[name] = key
    return keys


def require_api_key(api_key: str | None = Security(_header)) -> str:
    """Returns the matching key's name (used for Run.created_by)."""
    keys = load_keys()
    if not keys:
        raise HTTPException(503, "API authentication is not configured (set API_KEYS)")
    if not api_key:
        raise HTTPException(401, "Missing X-API-Key header", headers={"WWW-Authenticate": "ApiKey"})
    matched = None
    for name, key in keys.items():  # no early break: constant-ish time
        if secrets.compare_digest(api_key.encode(), key.encode()):
            matched = name
    if matched is None:
        raise HTTPException(401, "Invalid API key", headers={"WWW-Authenticate": "ApiKey"})
    return matched