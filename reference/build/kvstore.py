import argparse, json, os, sys, tempfile, time
class KVStore:
    def __init__(self, path, clock=time.time):
        self.path, self.clock = path, clock
        try:
            with open(path) as f: self.d = json.load(f)
        except FileNotFoundError: self.d = {}
    def _save(self):
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(self.path)))
        with os.fdopen(fd, "w") as f: json.dump(self.d, f)
        os.replace(tmp, self.path)
    def _live(self, k):
        e = self.d.get(k); return e is not None and (e[1] is None or e[1] > self.clock())
    def set(self, k, v, ttl=None):
        self.d[k] = [v, None if ttl is None else self.clock() + ttl]; self._save()
    def get(self, k, default=None): return self.d[k][0] if self._live(k) else default
    def delete(self, k):
        if not self._live(k): return False
        del self.d[k]; self._save(); return True
    def keys(self, prefix=""): return sorted(k for k in self.d if k.startswith(prefix) and self._live(k))
    def purge(self):
        dead = [k for k in self.d if not self._live(k)]
        for k in dead: del self.d[k]
        self._save(); return len(dead)
def main(argv=None):
    p = argparse.ArgumentParser(); p.add_argument("--db", default="kv.json"); s = p.add_subparsers(dest="c", required=True)
    a = s.add_parser("set"); a.add_argument("k"); a.add_argument("v"); a.add_argument("--ttl", type=float)
    s.add_parser("get").add_argument("k"); s.add_parser("del").add_argument("k"); s.add_parser("keys").add_argument("prefix", nargs="?", default="")
    n = p.parse_args(argv); st = KVStore(n.db)
    if n.c == "set":
        try: v = json.loads(n.v)
        except ValueError: v = n.v
        st.set(n.k, v, n.ttl); return 0
    if n.c == "get":
        m = object(); v = st.get(n.k, m)
        if v is m: return 1
        print(json.dumps(v)); return 0
    if n.c == "del": return 0 if st.delete(n.k) else 1
    for k in st.keys(n.prefix): print(k)
    return 0
if __name__ == "__main__": raise SystemExit(main())
