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
    """A persistent JSON-backed key-value store with atomic writes and TTL expiry."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._path = Path(path)
        self._clock = clock
        self._data: dict[str, dict[str, Any]] = {}
        self._load()

    def _load(self) -> None:
        try:
            with self._path.open("r", encoding="utf-8") as f:
                loaded = json.load(f)
        except FileNotFoundError:
            self._data = {}
            return

        if not isinstance(loaded, dict):
            raise ValueError(
                f"Expected JSON object in {self._path}, got {type(loaded).__name__}"
            )

        validated: dict[str, dict[str, Any]] = {}
        for k, entry in loaded.items():
            if (
                not isinstance(entry, dict)
                or "value" not in entry
                or "expires_at" not in entry
            ):
                raise ValueError(f"Invalid entry format for key {k!r} in {self._path}")
            expires_at = entry["expires_at"]
            if expires_at is not None and (
                isinstance(expires_at, bool)
                or not isinstance(expires_at, (int, float))
                or not math.isfinite(expires_at)
            ):
                raise ValueError(
                    f"Invalid expires_at for key {k!r} in {self._path}"
                )
            validated[k] = {
                "value": entry["value"],
                "expires_at": None if expires_at is None else float(expires_at),
            }
        self._data = validated

    def _save(self) -> None:
        payload = json.dumps(self._data, sort_keys=True)
        parent = self._path.parent
        parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=parent,
            prefix=f".{self._path.name}.",
            suffix=".tmp",
        )
        try:
            f = os.fdopen(fd, "w", encoding="utf-8")
        except BaseException:
            os.close(fd)
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

        try:
            with f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, self._path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def set(self, key: str, value: Any, ttl: float | None = None) -> None:
        if not isinstance(key, str):
            raise TypeError(f"Key must be a str, got {type(key).__name__}")
        if ttl is not None:
            if isinstance(ttl, bool) or not isinstance(ttl, (int, float)):
                raise TypeError(
                    f"ttl must be a number or None, got {type(ttl).__name__}"
                )
            if not math.isfinite(ttl):
                raise ValueError("ttl must be finite")

        normalized = json.loads(json.dumps(value))
        expires_at = None if ttl is None else float(self._clock()) + float(ttl)

        had_key = key in self._data
        old_entry = self._data.get(key)
        self._data[key] = {"value": normalized, "expires_at": expires_at}
        try:
            self._save()
        except BaseException:
            if had_key and old_entry is not None:
                self._data[key] = old_entry
            else:
                self._data.pop(key, None)
            raise

    def get(self, key: str, default: Any = None) -> Any:
        entry = self._data.get(key)
        if entry is None:
            return default
        expires_at = entry["expires_at"]
        if expires_at is not None and self._clock() >= expires_at:
            return default
        return copy.deepcopy(entry["value"])

    def delete(self, key: str) -> bool:
        entry = self._data.get(key)
        if entry is None:
            return False
        expires_at = entry["expires_at"]
        if expires_at is not None and self._clock() >= expires_at:
            return False
        old_entry = self._data.pop(key)
        try:
            self._save()
        except BaseException:
            self._data[key] = old_entry
            raise
        return True

    def keys(self, prefix: str = "") -> list[str]:
        if not isinstance(prefix, str):
            raise TypeError(f"Prefix must be a str, got {type(prefix).__name__}")
        now: float | None = None
        result: list[str] = []
        for k, entry in self._data.items():
            if not k.startswith(prefix):
                continue
            expires_at = entry["expires_at"]
            if expires_at is not None:
                if now is None:
                    now = self._clock()
                if now >= expires_at:
                    continue
            result.append(k)
        result.sort()
        return result

    def purge(self) -> int:
        now: float | None = None
        expired_keys: list[str] = []
        for k, entry in self._data.items():
            expires_at = entry["expires_at"]
            if expires_at is not None:
                if now is None:
                    now = self._clock()
                if now >= expires_at:
                    expired_keys.append(k)
        if not expired_keys:
            return 0
        removed_entries = {k: self._data.pop(k) for k in expired_keys}
        try:
            self._save()
        except BaseException:
            self._data.update(removed_entries)
            raise
        return len(removed_entries)


def _parse_ttl(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid ttl value: {raw!r}") from exc
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError(f"ttl must be finite: {raw!r}")
    return value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kvstore")
    parser.add_argument(
        "--db",
        default="kv.json",
        help="Path to the KV store JSON file (default: kv.json)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    set_parser = subparsers.add_parser("set", help="Set a key to a value")
    set_parser.add_argument("key")
    set_parser.add_argument("value")
    set_parser.add_argument("--ttl", type=_parse_ttl, default=None)

    get_parser = subparsers.add_parser("get", help="Get the value of a key as JSON")
    get_parser.add_argument("key")

    del_parser = subparsers.add_parser("del", help="Delete a key")
    del_parser.add_argument("key")

    keys_parser = subparsers.add_parser(
        "keys", help="List keys matching optional prefix"
    )
    keys_parser.add_argument("prefix", nargs="?", default="")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    store = KVStore(args.db, clock=time.time)

    if args.command == "set":
        try:
            parsed_value = json.loads(args.value)
        except json.JSONDecodeError:
            parsed_value = args.value
        store.set(args.key, parsed_value, ttl=args.ttl)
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

    return 2  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
