from __future__ import annotations

import argparse
import copy
import json
import math
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Sequence


_MISSING = object()


class KVStore:
    """Persistent JSON-backed key-value store with atomic writes and TTL expiry."""

    def __init__(
        self,
        path: str | os.PathLike[str],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._path = Path(path)
        self._clock = clock
        self._data: dict[str, dict[str, Any]] = self._load()

    @staticmethod
    def _is_record(value: Any) -> bool:
        return (
            isinstance(value, dict)
            and set(value.keys()) == {"value", "expires_at"}
            and (
                value["expires_at"] is None
                or (
                    isinstance(value["expires_at"], (int, float))
                    and not isinstance(value["expires_at"], bool)
                )
            )
        )

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            with self._path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict):
            raise ValueError(f"Expected JSON object in {self._path}, got {type(data).__name__}")
        entries: dict[str, dict[str, Any]] = {}
        for k, v in data.items():
            if self._is_record(v):
                entries[k] = {"value": v["value"], "expires_at": v["expires_at"]}
            else:
                entries[k] = {"value": v, "expires_at": None}
        return entries

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
        parent = self._path.parent
        parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            dir=parent,
            prefix=f".{self._path.name}.",
            suffix=".tmp",
        )
        try:
            try:
                f = os.fdopen(fd, "w", encoding="utf-8")
            except BaseException:
                os.close(fd)
                raise
            with f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self._path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def set(
        self,
        key: str,
        value: Any,
        ttl: int | float | None = None,
    ) -> None:
        if not isinstance(key, str):
            raise TypeError("key must be a str")
        expires_at: float | None = None
        if ttl is not None:
            if isinstance(ttl, bool) or not isinstance(ttl, (int, float)):
                raise TypeError("ttl must be a number or None")
            if not math.isfinite(ttl):
                raise ValueError("ttl must be a finite number")
            expires_at = float(self._clock()) + float(ttl)
        new_data = dict(self._data)
        new_data[key] = {
            "value": copy.deepcopy(value),
            "expires_at": expires_at,
        }
        self._save(new_data)
        self._data = new_data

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
        new_data = dict(self._data)
        del new_data[key]
        self._save(new_data)
        self._data = new_data
        return True

    def keys(self, prefix: str = "") -> list[str]:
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
        new_data: dict[str, dict[str, Any]] = {}
        removed = 0
        for k, entry in self._data.items():
            expires_at = entry["expires_at"]
            if expires_at is not None:
                if now is None:
                    now = self._clock()
                if now >= expires_at:
                    removed += 1
                    continue
            new_data[k] = entry
        if removed > 0:
            self._save(new_data)
            self._data = new_data
        return removed


def _parse_cli_value(raw: str) -> Any:
    def _reject_constant(token: str) -> Any:
        raise ValueError(f"Non-standard JSON constant: {token}")

    try:
        return json.loads(raw, parse_constant=_reject_constant)
    except ValueError:
        return raw


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kvstore")
    parser.add_argument("--db", default="kv.json", help="Path to JSON database file")

    subparsers = parser.add_subparsers(dest="command", required=True)

    set_parser = subparsers.add_parser("set", help="Set a key to a value")
    set_parser.add_argument("key")
    set_parser.add_argument("value")
    set_parser.add_argument("--ttl", type=float, default=None, help="Time to live in seconds")

    get_parser = subparsers.add_parser("get", help="Get a key's value as JSON")
    get_parser.add_argument("key")

    del_parser = subparsers.add_parser("del", help="Delete a key")
    del_parser.add_argument("key")

    keys_parser = subparsers.add_parser("keys", help="List keys matching optional prefix")
    keys_parser.add_argument("prefix", nargs="?", default="")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    store = KVStore(args.db, clock=time.time)

    if args.command == "set":
        store.set(args.key, _parse_cli_value(args.value), ttl=args.ttl)
        return 0

    if args.command == "get":
        value = store.get(args.key, default=_MISSING)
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
