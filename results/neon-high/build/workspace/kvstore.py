"""Simple persistent JSON key-value store with atomic writes, TTL expiry, and CLI."""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import tempfile
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Callable

_MISSING = object()


class KVStore:
    """A persistent JSON-backed key-value store with optional key expiry."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._path = Path(path)
        self._clock = clock
        self._data: dict[str, dict[str, Any]] = self._load()

    @property
    def path(self) -> Path:
        return self._path

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            with self._path.open("r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            return {}
        if not isinstance(raw, dict):
            raise ValueError(f"Expected JSON object in {self._path}, got {type(raw).__name__}")

        data: dict[str, dict[str, Any]] = {}
        for key, entry in raw.items():
            if not isinstance(entry, dict) or "value" not in entry or "expires_at" not in entry:
                raise ValueError(f"Invalid entry format for key {key!r} in {self._path}")
            expires_at = entry["expires_at"]
            if expires_at is not None and (
                isinstance(expires_at, bool) or not isinstance(expires_at, (int, float))
            ):
                raise ValueError(f"Invalid expires_at for key {key!r} in {self._path}")
            data[key] = {
                "value": entry["value"],
                "expires_at": float(expires_at) if expires_at is not None else None,
            }
        return data

    def _persist(self, data: dict[str, dict[str, Any]]) -> None:
        payload = json.dumps(data, sort_keys=True, indent=2)
        parent = self._path.parent
        parent.mkdir(parents=True, exist_ok=True)

        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=os.fspath(parent),
                prefix=f".{self._path.name}.",
                suffix=".tmp",
                delete=False,
            ) as f:
                tmp_path = f.name
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self._path)
            tmp_path = None
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def _is_expired(self, entry: dict[str, Any], now: float | None = None) -> bool:
        expires_at = entry["expires_at"]
        if expires_at is None:
            return False
        if now is None:
            now = self._clock()
        return now >= expires_at

    def set(self, key: str, value: Any, ttl: float | None = None) -> None:
        """Store a JSON-serializable value under key with optional ttl in seconds."""
        if not isinstance(key, str):
            raise TypeError(f"key must be a str, got {type(key).__name__}")

        if ttl is not None:
            if isinstance(ttl, bool) or not isinstance(ttl, (int, float)):
                raise TypeError(f"ttl must be a number or None, got {type(ttl).__name__}")
            if math.isnan(ttl):
                raise ValueError("ttl must not be NaN")
            expires_at: float | None = float(self._clock()) + float(ttl)
        else:
            expires_at = None

        new_data = dict(self._data)
        new_data[key] = {
            "value": copy.deepcopy(value),
            "expires_at": expires_at,
        }
        self._persist(new_data)
        self._data = new_data

    def get(self, key: str, default: Any = None) -> Any:
        """Return the value for key if present and not expired, else default."""
        entry = self._data.get(key)
        if entry is None or self._is_expired(entry):
            return default
        return copy.deepcopy(entry["value"])

    def delete(self, key: str) -> bool:
        """Delete key if present and not expired. Return True if it existed, else False."""
        entry = self._data.get(key)
        if entry is None or self._is_expired(entry):
            return False
        new_data = dict(self._data)
        del new_data[key]
        self._persist(new_data)
        self._data = new_data
        return True

    def keys(self, prefix: str = "") -> list[str]:
        """Return a sorted list of non-expired keys starting with prefix."""
        now: float | None = None
        result: list[str] = []
        for k, entry in self._data.items():
            if not k.startswith(prefix):
                continue
            if entry["expires_at"] is not None:
                if now is None:
                    now = self._clock()
                if now >= entry["expires_at"]:
                    continue
            result.append(k)
        result.sort()
        return result

    def purge(self) -> int:
        """Physically remove expired keys, persist changes, and return count removed."""
        now: float | None = None
        new_data: dict[str, dict[str, Any]] = {}
        removed = 0
        for k, entry in self._data.items():
            if entry["expires_at"] is not None:
                if now is None:
                    now = self._clock()
                if now >= entry["expires_at"]:
                    removed += 1
                    continue
            new_data[k] = entry

        if removed > 0:
            self._persist(new_data)
            self._data = new_data
        return removed


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kvstore")
    parser.add_argument(
        "--db",
        default="kv.json",
        help="Path to the JSON database file (default: kv.json)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_set = subparsers.add_parser("set", help="Set a key to a value")
    p_set.add_argument("key")
    p_set.add_argument("value")
    p_set.add_argument("--ttl", type=float, default=None, help="TTL in seconds")

    p_get = subparsers.add_parser("get", help="Get the value for a key as JSON")
    p_get.add_argument("key")

    p_del = subparsers.add_parser("del", help="Delete a key")
    p_del.add_argument("key")

    p_keys = subparsers.add_parser("keys", help="List keys matching optional prefix")
    p_keys.add_argument("prefix", nargs="?", default="")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for kvstore."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    store = KVStore(args.db)

    if args.command == "set":
        try:
            value = json.loads(args.value)
        except json.JSONDecodeError:
            value = args.value
        store.set(args.key, value, ttl=args.ttl)
        return 0

    if args.command == "get":
        value = store.get(args.key, _MISSING)
        if value is _MISSING:
            return 1
        print(json.dumps(value))
        return 0

    if args.command == "del":
        return 0 if store.delete(args.key) else 1

    if args.command == "keys":
        for key in store.keys(args.prefix):
            print(key)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
