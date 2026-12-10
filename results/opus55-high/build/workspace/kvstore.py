"""Simple persistent JSON key-value store (stdlib only)."""
import argparse
import json
import os
import tempfile
import time


class KVStore:
    def __init__(self, path, clock=time.time):
        self.path = os.fspath(path)
        self.clock = clock
        self._data = {}
        self._expires = {}  # key -> absolute expiry timestamp (clock units)
        if os.path.exists(self.path):
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict) and raw.get("__kvstore_version__") == 2:
                self._data = raw["data"]
                self._expires = raw["expires"]
            else:  # legacy format: plain {key: value} mapping
                self._data = raw

    def _expired(self, key, now=None):
        exp = self._expires.get(key)
        if exp is None:
            return False
        return (self.clock() if now is None else now) >= exp

    def _live(self, key):
        return key in self._data and not self._expired(key)

    def _save(self):
        d = os.path.dirname(os.path.abspath(self.path))
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".kvstore-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"__kvstore_version__": 2, "data": self._data,
                           "expires": self._expires}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def set(self, key, value, ttl=None):
        json.dumps(value)  # validate serializable before mutating
        self._data[key] = value
        if ttl is None:
            self._expires.pop(key, None)
        else:
            self._expires[key] = self.clock() + ttl
        self._save()

    def get(self, key, default=None):
        return self._data[key] if self._live(key) else default

    def delete(self, key):
        live = self._live(key)
        if key in self._data:
            del self._data[key]
            self._expires.pop(key, None)
            self._save()
        return live

    def keys(self, prefix=""):
        now = self.clock()
        return sorted(k for k in self._data
                      if k.startswith(prefix) and not self._expired(k, now))

    def purge(self):
        now = self.clock()
        dead = [k for k in self._data if self._expired(k, now)]
        for k in dead:
            del self._data[k]
            self._expires.pop(k, None)
        if dead:
            self._save()
        return len(dead)


_MISSING = object()


def _parse_value(text):
    try:
        return json.loads(text)
    except ValueError:
        return text


def main(argv=None):
    parser = argparse.ArgumentParser(prog="kvstore")
    parser.add_argument("--db", default="kv.json", help="path to JSON store")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("set")
    p.add_argument("key")
    p.add_argument("value")
    p.add_argument("--ttl", type=float, default=None)
    sub.add_parser("get").add_argument("key")
    sub.add_parser("del").add_argument("key")
    sub.add_parser("keys").add_argument("prefix", nargs="?", default="")
    args = parser.parse_args(argv)

    store = KVStore(args.db)
    if args.cmd == "set":
        store.set(args.key, _parse_value(args.value), ttl=args.ttl)
        return 0
    if args.cmd == "get":
        value = store.get(args.key, _MISSING)
        if value is _MISSING:
            return 1
        print(json.dumps(value))
        return 0
    if args.cmd == "del":
        return 0 if store.delete(args.key) else 1
    if args.cmd == "keys":
        for k in store.keys(args.prefix):
            print(k)
        return 0
    return 2  # unreachable: argparse enforces a subcommand


if __name__ == "__main__":
    raise SystemExit(main())
