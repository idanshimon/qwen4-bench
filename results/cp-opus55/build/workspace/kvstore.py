"""A tiny persistent JSON-backed key-value store (stdlib only)."""

import argparse
import copy
import json
import numbers
import os
import tempfile
import time

_FORMAT = "kvstore/2"


class KVStore:
    def __init__(self, path, clock=time.time):
        self.path = os.fspath(path)
        self.clock = clock
        self._data, self._expires = self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            return {}, {}
        if not isinstance(raw, dict):
            raise ValueError(f"corrupt store file: {self.path!r}")
        if raw.get("format") != _FORMAT:
            # Legacy (pre-expiry) files are a flat {key: value} mapping.
            return raw, {}
        data, expires = raw.get("data"), raw.get("expires")
        if not isinstance(data, dict) or not isinstance(expires, dict):
            raise ValueError(f"corrupt store file: {self.path!r}")
        return data, {k: v for k, v in expires.items() if k in data}

    def _save(self):
        payload = {"format": _FORMAT, "data": self._data, "expires": self._expires}
        directory = os.path.dirname(os.path.abspath(self.path))
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".kvstore-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise

    def _commit(self, mutate):
        """Apply mutate() and persist; roll back in-memory state if saving fails."""
        data, expires = dict(self._data), dict(self._expires)
        result = mutate()
        try:
            self._save()
        except BaseException:
            self._data, self._expires = data, expires
            raise
        return result

    def _is_expired(self, key, now):
        exp = self._expires.get(key)
        return exp is not None and now >= exp

    def _live(self, key):
        return key in self._data and not self._is_expired(key, self.clock())

    def set(self, key, value, ttl=None):
        if not isinstance(key, str):
            raise TypeError("key must be a str")
        if ttl is not None:
            if isinstance(ttl, bool) or not isinstance(ttl, numbers.Real):
                raise TypeError("ttl must be a number of seconds or None")
            if not ttl > 0:
                raise ValueError("ttl must be positive")
        # Round-trip validates JSON-serializability and decouples from caller's object.
        encoded = json.loads(json.dumps(value))
        expires_at = None if ttl is None else self.clock() + ttl

        def mutate():
            self._data[key] = encoded
            if expires_at is None:
                self._expires.pop(key, None)
            else:
                self._expires[key] = expires_at

        self._commit(mutate)

    def get(self, key, default=None):
        if self._live(key):
            return copy.deepcopy(self._data[key])
        return default

    def delete(self, key):
        if not self._live(key):
            return False

        def mutate():
            del self._data[key]
            self._expires.pop(key, None)

        self._commit(mutate)
        return True

    def keys(self, prefix=""):
        now = self.clock()
        return sorted(
            k for k in self._data
            if k.startswith(prefix) and not self._is_expired(k, now)
        )

    def purge(self):
        now = self.clock()
        expired = [k for k in self._data if self._is_expired(k, now)]
        if not expired:
            return 0

        def mutate():
            for k in expired:
                del self._data[k]
                del self._expires[k]

        self._commit(mutate)
        return len(expired)


def _parse_value(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


def _build_parser():
    parser = argparse.ArgumentParser(prog="kvstore", description="JSON key-value store")
    parser.add_argument("--db", default="kv.json", metavar="PATH",
                        help="store file (default: kv.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("set", help="set KEY to VALUE (JSON if valid, else string)")
    p.add_argument("key")
    p.add_argument("value")
    p.add_argument("--ttl", type=float, default=None, help="expire after N seconds")

    p = sub.add_parser("get", help="print KEY's value as JSON")
    p.add_argument("key")

    p = sub.add_parser("del", help="delete KEY")
    p.add_argument("key")

    p = sub.add_parser("keys", help="list keys, optionally by prefix")
    p.add_argument("prefix", nargs="?", default="")
    return parser


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)
    store = KVStore(args.db)

    if args.command == "set":
        try:
            store.set(args.key, _parse_value(args.value), ttl=args.ttl)
        except (TypeError, ValueError) as e:
            parser.error(str(e))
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
    if args.command == "keys":
        for key in store.keys(args.prefix):
            print(key)
        return 0
    return 2  # unreachable: argparse enforces a known subcommand


if __name__ == "__main__":
    raise SystemExit(main())
