"""Simple JSON-backed key-value store with atomic writes."""

import argparse
import json
import os
import tempfile
import time


class KVStore:
    def __init__(self, path, clock=time.time):
        self.path = path
        self._clock = clock
        self._data = self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except FileNotFoundError:
            return {}
        if not isinstance(payload, dict):
            raise ValueError("KVStore file does not contain a JSON object")
        data = payload.get("data", {})
        # Normalize plain values (old format) to entry dicts.
        return {
            k: v if isinstance(v, dict) and "v" in v else {"v": v, "e": None}
            for k, v in data.items()
        }

    def _flush(self):
        directory = os.path.dirname(os.path.abspath(self.path))
        fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            payload = {"updated_at": self._clock(), "data": self._data}
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def _expired(self, key):
        entry = self._data.get(key)
        return entry is not None and entry["e"] is not None and entry["e"] <= self._clock()

    def set(self, key, value, ttl=None):
        expires_at = None
        if ttl is not None:
            expires_at = self._clock() + ttl
        self._data[key] = {"v": value, "e": expires_at}
        self._flush()

    def get(self, key, default=None):
        if self._expired(key):
            return default
        entry = self._data.get(key)
        return default if entry is None else entry["v"]

    def delete(self, key):
        if self._expired(key):
            return False
        if key in self._data:
            del self._data[key]
            self._flush()
            return True
        return False

    def keys(self, prefix=""):
        return sorted(
            k for k in self._data if k.startswith(prefix) and not self._expired(k)
        )

    def purge(self):
        expired = [k for k in self._data if self._expired(k)]
        for k in expired:
            del self._data[k]
        self._flush()
        return len(expired)


def _parse_value(raw):
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return raw


def main(argv=None):
    parser = argparse.ArgumentParser(prog="kvstore", description="Simple JSON key-value store.")
    parser.add_argument("--db", default="kv.json", help="path to the store file")
    sub = parser.add_subparsers(dest="command", required=True)

    p_set = sub.add_parser("set", help="store a value")
    p_set.add_argument("key")
    p_set.add_argument("value")
    p_set.add_argument("--ttl", type=float, default=None, help="time-to-live in seconds")

    p_get = sub.add_parser("get", help="print a value as JSON")
    p_get.add_argument("key")

    p_del = sub.add_parser("del", help="delete a key")
    p_del.add_argument("key")

    p_keys = sub.add_parser("keys", help="list keys, one per line")
    p_keys.add_argument("prefix", nargs="?", default="")

    args = parser.parse_args(argv)
    store = KVStore(args.db)

    if args.command == "set":
        store.set(args.key, _parse_value(args.value), ttl=args.ttl)
        return 0
    if args.command == "get":
        sentinel = object()
        value = store.get(args.key, sentinel)
        if value is sentinel:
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