"""Persistent key-value store backed by an atomically written JSON file."""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import tempfile
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Callable


class KVStore:
    """Simple JSON-backed key-value store with atomic file writes and optional TTL."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._path = Path(path)
        self._clock = clock
        self._lock = threading.RLock()
        self._data: dict[str, dict[str, Any]] = self._load()

    @property
    def path(self) -> Path:
        return self._path

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            raw = self._path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        loaded = json.loads(raw)
        if not isinstance(loaded, dict):
            raise ValueError(
                f"Expected JSON object in store file {self._path}, got {type(loaded).__name__}"
            )
        entries: dict[str, dict[str, Any]] = {}
        for key, entry in loaded.items():
            if (
                not isinstance(entry, dict)
                or "value" not in entry
                or "expires_at" not in entry
            ):
                raise ValueError(
                    f"Invalid entry format for key {key!r} in store file {self._path}"
                )
            expires_at = entry["expires_at"]
            if expires_at is not None:
                if (
                    isinstance(expires_at, bool)
                    or not isinstance(expires_at, (int, float))
                    or not math.isfinite(expires_at)
                ):
                    raise ValueError(
                        f"Invalid expires_at for key {key!r} in store file {self._path}"
                    )
                expires_at = float(expires_at)
            entries[key] = {"value": entry["value"], "expires_at": expires_at}
        return entries

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        parent = self._path.parent
        parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(data, sort_keys=True, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(parent),
            prefix=f".{self._path.name}.",
            suffix=".tmp",
        )
        closed = False
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                closed = True
                handle.write(serialized)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, str(self._path))
        except BaseException:
            if not closed:
                os.close(fd)
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def set(self, key: str, value: Any, ttl: float | None = None) -> None:
        if not isinstance(key, str):
            raise TypeError(f"Key must be a str, got {type(key).__name__}")
        if ttl is not None:
            if isinstance(ttl, bool) or not isinstance(ttl, (int, float)):
                raise TypeError(
                    f"ttl must be a real number or None, got {type(ttl).__name__}"
                )
            if not math.isfinite(ttl):
                raise ValueError("ttl must be finite")
        normalized = json.loads(json.dumps(value))
        with self._lock:
            expires_at = None if ttl is None else float(self._clock()) + float(ttl)
            new_data = dict(self._data)
            new_data[key] = {"value": normalized, "expires_at": expires_at}
            self._save(new_data)
            self._data = new_data

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return default
            expires_at = entry["expires_at"]
            if expires_at is not None and float(self._clock()) >= expires_at:
                return default
            return copy.deepcopy(entry["value"])

    def delete(self, key: str) -> bool:
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return False
            expires_at = entry["expires_at"]
            if expires_at is not None and float(self._clock()) >= expires_at:
                return False
            new_data = dict(self._data)
            del new_data[key]
            self._save(new_data)
            self._data = new_data
            return True

    def keys(self, prefix: str = "") -> list[str]:
        if not isinstance(prefix, str):
            raise TypeError(f"Prefix must be a str, got {type(prefix).__name__}")
        with self._lock:
            matching = [
                (k, entry) for k, entry in self._data.items() if k.startswith(prefix)
            ]
            if not matching:
                return []
            now: float | None = None
            result: list[str] = []
            for k, entry in matching:
                expires_at = entry["expires_at"]
                if expires_at is not None:
                    if now is None:
                        now = float(self._clock())
                    if now >= expires_at:
                        continue
                result.append(k)
            return sorted(result)

    def purge(self) -> int:
        with self._lock:
            now: float | None = None
            expired_keys: set[str] = set()
            for k, entry in self._data.items():
                expires_at = entry["expires_at"]
                if expires_at is not None:
                    if now is None:
                        now = float(self._clock())
                    if now >= expires_at:
                        expired_keys.add(k)
            if not expired_keys:
                return 0
            new_data = {
                k: v for k, v in self._data.items() if k not in expired_keys
            }
            self._save(new_data)
            self._data = new_data
            return len(expired_keys)


_MISSING = object()


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Invalid JSON constant: {token}")


def _parse_cli_value(raw: str) -> Any:
    try:
        return json.loads(raw, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError):
        return raw


def _parse_ttl(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ttl value: {raw!r}") from exc
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError(f"ttl must be finite: {raw!r}")
    return value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kvstore",
        description="JSON-backed key-value store CLI.",
    )
    parser.add_argument(
        "--db",
        default="kv.json",
        help="Path to the JSON store file (default: kv.json).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    set_parser = subparsers.add_parser("set", help="Set a key to a value.")
    set_parser.add_argument("key", help="Key name.")
    set_parser.add_argument(
        "value",
        help="Value (parsed as JSON if valid, otherwise stored as a string).",
    )
    set_parser.add_argument(
        "--ttl",
        type=_parse_ttl,
        default=None,
        help="Optional time-to-live in seconds.",
    )

    get_parser = subparsers.add_parser("get", help="Get a key's value as JSON.")
    get_parser.add_argument("key", help="Key name.")

    del_parser = subparsers.add_parser("del", help="Delete a key.")
    del_parser.add_argument("key", help="Key name.")

    keys_parser = subparsers.add_parser("keys", help="List keys matching prefix.")
    keys_parser.add_argument(
        "prefix",
        nargs="?",
        default="",
        help="Optional key prefix filter.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    store = KVStore(args.db, clock=time.time)

    if args.command == "set":
        store.set(args.key, _parse_cli_value(args.value), ttl=args.ttl)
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

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
