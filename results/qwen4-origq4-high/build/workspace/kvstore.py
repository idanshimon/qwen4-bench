"""A tiny JSON-backed key/value store with atomic writes and TTL expiry."""

import json
import os
import tempfile
import time


class KVStore:
    """Persistent key/value store backed by a JSON file.

    - Values may be any JSON-serializable object.
    - Optional per-key TTL (``ttl`` in seconds, measured with the injected
      ``clock``). Expired keys behave as if they do not exist.
    - Data is flushed to ``path`` on every mutation.
    - Writes are atomic: data is written to a temp file in the same
      directory and then moved into place with os.replace.
    - A missing file is treated as an empty store.
    """

    def __init__(self, path, clock=time.time):
        self.path = path
        self.clock = clock
        self._data = {}
        self._load()

    # -- internals ---------------------------------------------------------

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
        except FileNotFoundError:
            loaded = None
        if isinstance(loaded, dict) and "_ts" in loaded and "data" in loaded:
            self._data = loaded["data"]
        elif loaded is not None:
            self._data = loaded
        else:
            self._data = {}

    def _flush(self):
        directory = os.path.dirname(os.path.abspath(self.path))
        fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"_ts": self.clock(), "data": self._data}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, self.path)
        except BaseException:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def _entry(self, key):
        """Return the stored entry for *key*, or None if absent/expired."""
        entry = self._data.get(key)
        if entry is None:
            return None
        exp = entry.get("e")
        if exp is not None and self.clock() >= exp:
            return None
        return entry

    # -- public API --------------------------------------------------------

    def set(self, key, value, ttl=None):
        """Store *value* under *key*; optional TTL in seconds."""
        expiry = self.clock() + ttl if ttl is not None else None
        self._data[key] = {"v": value, "e": expiry}
        self._flush()

    def get(self, key, default=None):
        entry = self._entry(key)
        if entry is None:
            return default
        return entry["v"]

    def delete(self, key):
        """Remove *key*; returns True if it existed (and was not expired)."""
        if self._entry(key) is not None:
            del self._data[key]
            self._flush()
            return True
        return False

    def keys(self, prefix=""):
        """Sorted list of non-expired keys starting with *prefix*."""
        now = self.clock()
        return sorted(
            k
            for k, entry in self._data.items()
            if k.startswith(prefix)
            and not (entry.get("e") is not None and now >= entry["e"])
        )

    def purge(self):
        """Physically remove expired keys, persist, and return the count."""
        now = self.clock()
        expired = [
            k
            for k, entry in self._data.items()
            if entry.get("e") is not None and now >= entry["e"]
        ]
        for k in expired:
            del self._data[k]
        if expired:
            self._flush()
        return len(expired)


# -- CLI ----------------------------------------------------------------------


def _parse_value(raw):
    """Parse VALUE as JSON if valid, else use the raw string (R10)."""
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return raw


def main(argv=None):
    """Command-line interface. Returns the process exit code."""
    import argparse
    import sys

    parser = argparse.ArgumentParser(prog="kvstore", description="JSON key/value store")
    parser.add_argument("--db", default="kv.json", metavar="PATH",
                        help="path to the JSON database file (default: kv.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_set = sub.add_parser("set", help="set a value")
    p_set.add_argument("key")
    p_set.add_argument("value")
    p_set.add_argument("--ttl", type=float, default=None, metavar="N")

    sub.add_parser("get", help="print a value as JSON").add_argument("key")
    sub.add_parser("del", help="delete a key").add_argument("key")
    p_keys = sub.add_parser("keys", help="list keys")
    p_keys.add_argument("prefix", nargs="?", default="")

    args = parser.parse_args(argv)
    store = KVStore(args.db)

    if args.command == "set":
        store.set(args.key, _parse_value(args.value), ttl=args.ttl)
        return 0
    if args.command == "get":
        _MISSING = object()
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
