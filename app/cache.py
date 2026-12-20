"""Tiny disk cache so re-runs never pay twice for the same LLM call.

Keys include provider, model, prompt version and the exact inputs, so changing
any of them automatically misses the cache (no stale results).
"""
from __future__ import annotations

import hashlib
import json
import threading
from typing import Any

from .config import settings

_lock = threading.Lock()


def make_key(*parts: Any) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else json.dumps(p, sort_keys=True, default=str).encode())
        h.update(b"|")
    return h.hexdigest()


def get(namespace: str, key: str) -> Any | None:
    path = settings.cache_dir / namespace / f"{key}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def put(namespace: str, key: str, value: Any) -> None:
    folder = settings.cache_dir / namespace
    with _lock:
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"{key}.tmp"
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(folder / f"{key}.json")


def clear() -> int:
    count = 0
    if settings.cache_dir.exists():
        for f in settings.cache_dir.rglob("*.json"):
            f.unlink()
            count += 1
    return count
