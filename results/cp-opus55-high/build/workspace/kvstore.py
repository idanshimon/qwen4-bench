"""A tiny persistent key-value store backed by a JSON file (stdlib only)."""

import json
import math
import numbers
import os
import tempfile
import time

_FORMAT_KEY = "__kvstore__"
_FORMAT_VERSION = 2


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
            raise ValueError(f"{self.path!r} does not contain a JSON object")
        if raw.get(_FORMAT_KEY) == _FORMAT_VERSION:
            return raw["data"], raw["expires"]
        # Version 1 files were a flat {key: value} object with no expiry.
        return raw, {}

    def _save(self, data, expires):
        payload = {_FORMAT_KEY: _FORMAT_VERSION, "data": data, "expires": expires}
        directory = os.path.dirname(os.path.abspath(self.path))
        fd, tmp = tempfile.mkstemp(
            dir=directory, prefix="." + os.path.basename(self.path) + ".", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, allow_nan=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            raise

    def _is_expired(self, key, now):
        expires_at = self._expires.get(key)
        return expires_at is not None and now >= expires_at

    def _live(self, key, now):
        return key in self._data and not self._is_expired(key, now)

    def set(self, key, value, ttl=None):
        if not isinstance(key, str):
            raise TypeError("key must be a str")
        if ttl is not None:
            if isinstance(ttl, bool) or not isinstance(ttl, numbers.Real):
                raise TypeError("ttl must be a number of seconds or None")
            if not math.isfinite(ttl) or ttl <= 0:
                raise ValueError("ttl must be a positive, finite number of seconds")
        # Round-trip so non-serializable values fail before touching state,
        # and stored values are decoupled from the caller's mutable objects.
        value = json.loads(json.dumps(value))
        new_data = dict(self._data)
        new_expires = dict(self._expires)
        new_data[key] = value
        if ttl is None:
            new_expires.pop(key, None)
        else:
            new_expires[key] = self.clock() + ttl
        self._save(new_data, new_expires)
        self._data, self._expires = new_data, new_expires

    def get(self, key, default=None):
        if not self._live(key, self.clock()):
            return default
        return json.loads(json.dumps(self._data[key]))

    def delete(self, key):
        if not self._live(key, self.clock()):
            return False
        new_data = dict(self._data)
        new_expires = dict(self._expires)
        del new_data[key]
        new_expires.pop(key, None)
        self._save(new_data, new_expires)
        self._data, self._expires = new_data, new_expires
        return True

    def keys(self, prefix=""):
        now = self.clock()
        return sorted(
            k for k in self._data if k.startswith(prefix) and not self._is_expired(k, now)
        )

    def purge(self):
        now = self.clock()
        expired = [k for k in self._data if self._is_expired(k, now)]
        if not expired:
            return 0
        new_data = dict(self._data)
        new_expires = dict(self._expires)
        for k in expired:
            del new_data[k]
            del new_expires[k]
        self._save(new_data, new_expires)
        self._data, self._expires = new_data, new_expires
        return len(expired)


def _parse_cli_value(text):
    def reject_constant(name):
        raise ValueError(name)

    # NaN/Infinity aren't valid JSON and can't be persisted, so keep them as strings.
    try:
        return json.loads(text, parse_constant=reject_constant)
    except ValueError:
        return text


def _build_parser():
    import argparse

    parser = argparse.ArgumentParser(prog="kvstore", description="JSON-file key-value store")
    parser.add_argument("--db", default="kv.json", metavar="PATH", help="store file (default: kv.json)")
    sub = parser.add_subparsers(dest="cmd", required=True, metavar="COMMAND")

    p = sub.add_parser("set", help="set KEY to VALUE (parsed as JSON if valid, else a string)")
    p.add_argument("key")
    p.add_argument("value")
    p.add_argument("--ttl", type=float, metavar="N", help="expire after N seconds")

    p = sub.add_parser("get", help="print KEY's value as JSON (exit 1 if missing)")
    p.add_argument("key")

    p = sub.add_parser("del", help="delete KEY (exit 1 if missing)")
    p.add_argument("key")

    p = sub.add_parser("keys", help="list keys, one per line")
    p.add_argument("prefix", nargs="?", default="")
    return parser


def main(argv=None):
    import sys

    try:
        args = _build_parser().parse_args(argv)
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 2

    try:
        store = KVStore(args.db)
        if args.cmd == "set":
            store.set(args.key, _parse_cli_value(args.value), ttl=args.ttl)
            return 0
        if args.cmd == "get":
            missing = object()
            value = store.get(args.key, missing)
            if value is missing:
                return 1
            print(json.dumps(value, ensure_ascii=False))
            return 0
        if args.cmd == "del":
            return 0 if store.delete(args.key) else 1
        if args.cmd == "keys":
            for key in store.keys(args.prefix):
                print(key)
            return 0
    except (OSError, ValueError, TypeError) as e:
        print(f"kvstore: error: {e}", file=sys.stderr)
        return 2
    raise AssertionError(f"unhandled command {args.cmd!r}")


if __name__ == "__main__":
    raise SystemExit(main())
