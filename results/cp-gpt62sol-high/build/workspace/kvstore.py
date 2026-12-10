import argparse
import json
import os
from pathlib import Path
import tempfile
import time


class KVStore:
    """A JSON-backed store for string keys."""

    def __init__(self, path, clock=time.time):
        self._path = Path(path)
        self._clock = clock

    def set(self, key, value, ttl=None):
        data, expirations = self._read()
        data[key] = value
        if ttl is None:
            expirations.pop(key, None)
        else:
            expirations[key] = self._clock() + ttl
        self._write(data, expirations)

    def get(self, key, default=None):
        data, expirations = self._read()
        if key in self._expired_keys(expirations):
            return default
        return data.get(key, default)

    def delete(self, key):
        data, expirations = self._read()
        if key not in data or key in self._expired_keys(expirations):
            return False
        del data[key]
        expirations.pop(key, None)
        self._write(data, expirations)
        return True

    def keys(self, prefix=""):
        data, expirations = self._read()
        expired = self._expired_keys(expirations)
        return sorted(key for key in data if key.startswith(prefix) and key not in expired)

    def purge(self):
        data, expirations = self._read()
        expired = self._expired_keys(expirations)
        for key in expired:
            del data[key]
            del expirations[key]
        if expired:
            self._write(data, expirations)
        return len(expired)

    def _expired_keys(self, expirations):
        if not expirations:
            return set()
        now = self._clock()
        return {key for key, deadline in expirations.items() if deadline <= now}

    def _read(self):
        try:
            with self._path.open(encoding="utf-8") as file:
                payload = json.load(file)
        except FileNotFoundError:
            return {}, {}
        if isinstance(payload, dict):
            return payload, {}
        data, expirations = payload
        return data, expirations

    def _write(self, data, expirations):
        # An array separates expiry metadata from the original key/value object.
        payload = [data, expirations] if expirations else data
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self._path.parent, delete=False
            ) as file:
                temp_path = Path(file.name)
                json.dump(payload, file)
            os.replace(temp_path, self._path)
            temp_path = None
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)


def _reject_json_constant(constant):
    raise json.JSONDecodeError("Invalid JSON constant", constant, 0)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Manage a JSON key-value store.")
    parser.add_argument("--db", default="kv.json", metavar="PATH")
    commands = parser.add_subparsers(dest="command", required=True)

    set_command = commands.add_parser("set", help="Store a value.")
    set_command.add_argument("key", metavar="KEY")
    set_command.add_argument("value", metavar="VALUE")
    set_command.add_argument("--ttl", type=float, metavar="N", help="Expiry in seconds.")
    commands.add_parser("get", help="Print a value as JSON.").add_argument(
        "key", metavar="KEY"
    )
    commands.add_parser("del", help="Delete a key.").add_argument("key", metavar="KEY")
    commands.add_parser("keys", help="List keys.").add_argument(
        "prefix", nargs="?", default="", metavar="PREFIX"
    )

    args = parser.parse_args(argv)
    store = KVStore(args.db)
    if args.command == "set":
        try:
            value = json.loads(args.value, parse_constant=_reject_json_constant)
        except json.JSONDecodeError:
            value = args.value
        store.set(args.key, value, ttl=args.ttl)
    elif args.command == "get":
        missing = object()
        value = store.get(args.key, missing)
        if value is missing:
            return 1
        print(json.dumps(value))
    elif args.command == "del":
        return 0 if store.delete(args.key) else 1
    else:
        for key in store.keys(args.prefix):
            print(key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
