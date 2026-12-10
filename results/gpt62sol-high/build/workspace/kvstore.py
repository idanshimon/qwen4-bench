"""A small JSON-backed key-value store."""

import argparse
import json
import os
from pathlib import Path
import tempfile
import time


class KVStore:
    """Store JSON-serializable values under string keys, with optional expiry."""

    def __init__(self, path, clock=time.time):
        self._path = Path(path)
        self._clock = clock
        try:
            with self._path.open(encoding="utf-8") as source:
                stored = json.load(source)
        except FileNotFoundError:
            stored = {}

        # An array distinguishes expiry metadata from legacy JSON objects,
        # without reserving any user keys.
        if isinstance(stored, list):
            self._data, self._expires_at = stored
        else:
            self._data, self._expires_at = stored, {}

    def set(self, key: str, value, ttl=None) -> None:
        """Store a value, replacing any previous expiry with ttl seconds (or none)."""
        if not isinstance(key, str):
            raise TypeError("key must be a string")
        updated = self._data.copy()
        expires_at = self._expires_at.copy()
        updated[key] = value
        if ttl is None:
            expires_at.pop(key, None)
        else:
            expires_at[key] = self._clock() + ttl
        self._commit(updated, expires_at)

    def get(self, key: str, default=None):
        if self._is_expired(key):
            return default
        return self._data.get(key, default)

    def delete(self, key: str) -> bool:
        if key not in self._data or self._is_expired(key):
            return False
        updated = self._data.copy()
        expires_at = self._expires_at.copy()
        del updated[key]
        expires_at.pop(key, None)
        self._commit(updated, expires_at)
        return True

    def keys(self, prefix: str = "") -> list:
        expired = self._expired_keys()
        return sorted(
            key for key in self._data if key.startswith(prefix) and key not in expired
        )

    def purge(self) -> int:
        """Remove expired entries from memory and disk, and return their count."""
        expired = self._expired_keys()
        if not expired:
            return 0
        updated = self._data.copy()
        expires_at = self._expires_at.copy()
        for key in expired:
            del updated[key]
            del expires_at[key]
        self._commit(updated, expires_at)
        return len(expired)

    def _is_expired(self, key):
        deadline = self._expires_at.get(key)
        return deadline is not None and self._clock() >= deadline

    def _expired_keys(self):
        if not self._expires_at:
            return set()
        now = self._clock()
        return {key for key, deadline in self._expires_at.items() if now >= deadline}

    def _commit(self, updated, expires_at):
        stored = [updated, expires_at] if expires_at else updated
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self._path.parent, delete=False
            ) as temp:
                temp_path = temp.name
                json.dump(stored, temp)
            os.replace(temp_path, self._path)
        finally:
            if temp_path is not None:
                try:
                    os.unlink(temp_path)
                except FileNotFoundError:
                    pass
        self._data = updated
        self._expires_at = expires_at


def _reject_json_constant(token):
    # The stdlib decoder otherwise accepts NaN and Infinity as extensions.
    raise ValueError(f"{token} is not a JSON value")


def main(argv=None) -> int:
    """Run the command-line interface and return the command's exit status."""
    parser = argparse.ArgumentParser(description="Manage a JSON key-value store.")
    parser.add_argument("--db", default="kv.json", metavar="PATH", help="database file")
    commands = parser.add_subparsers(dest="command", required=True)

    set_parser = commands.add_parser("set", help="store a value")
    set_parser.add_argument("key")
    set_parser.add_argument("value")
    set_parser.add_argument("--ttl", type=float, metavar="N", help="expiry in seconds")
    commands.add_parser("get", help="print a value as JSON").add_argument("key")
    commands.add_parser("del", help="delete a key").add_argument("key")
    commands.add_parser("keys", help="list keys").add_argument("prefix", nargs="?", default="")

    args = parser.parse_args(argv)
    store = KVStore(args.db)

    if args.command == "set":
        try:
            value = json.loads(args.value, parse_constant=_reject_json_constant)
        except ValueError:
            value = args.value
        store.set(args.key, value, ttl=args.ttl)
        return 0

    if args.command == "get":
        missing = object()
        value = store.get(args.key, missing)
        if value is missing:
            return 1
        print(json.dumps(value))
        return 0

    if args.command == "del":
        return 0 if store.delete(args.key) else 1

    for key in store.keys(args.prefix):
        print(key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
