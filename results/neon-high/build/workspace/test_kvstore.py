"""Tests for kvstore.KVStore and its CLI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import kvstore
from kvstore import KVStore, main


class FakeClock:
    """Controllable clock for deterministic TTL tests."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSetAndGet:
    """R1: set(key, value) and get(key, default=None)."""

    @pytest.mark.parametrize(
        "key,value",
        [
            ("str", "hello world"),
            ("unicode", "héllo 🌍"),
            ("int", 42),
            ("neg_int", -7),
            ("float", 3.14159),
            ("bool_true", True),
            ("bool_false", False),
            ("none", None),
            ("list", [1, "two", [3, 4], {"five": 5}]),
            ("dict", {"a": 1, "nested": {"b": [True, None, "x"]}}),
            ("", "empty-key-value"),
        ],
    )
    def test_json_serializable_values(self, tmp_path: Path, key: str, value: object) -> None:
        store = KVStore(tmp_path / "store.json")
        store.set(key, value)
        assert store.get(key) == value

    def test_get_missing_default(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        assert store.get("missing") is None
        sentinel = object()
        assert store.get("missing", sentinel) is sentinel
        assert store.get("missing", "fallback") == "fallback"

    def test_get_stored_none_ignores_default(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        store.set("null_key", None)
        assert store.get("null_key", "fallback") is None

    def test_overwrite_existing_key(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        store.set("k", 1)
        store.set("k", {"updated": True})
        assert store.get("k") == {"updated": True}

    def test_mutation_isolation(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        original = {"items": [1, 2]}
        store.set("data", original)
        original["items"].append(3)
        assert store.get("data") == {"items": [1, 2]}

        fetched = store.get("data")
        fetched["items"].append(99)
        assert store.get("data") == {"items": [1, 2]}

    def test_non_json_serializable_raises_and_preserves_state(self, tmp_path: Path) -> None:
        path = tmp_path / "store.json"
        store = KVStore(path)
        store.set("good", "ok")

        with pytest.raises(TypeError):
            store.set("bad", {1, 2, 3})

        assert store.get("bad") is None
        assert store.get("good") == "ok"
        assert KVStore(path).get("good") == "ok"
        assert KVStore(path).get("bad") is None

    def test_non_string_key_raises(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        with pytest.raises(TypeError):
            store.set(123, "value")  # type: ignore[arg-type]


class TestDelete:
    """R2: delete(key) returns True if existed, else False."""

    def test_delete_existing_and_missing(self, tmp_path: Path) -> None:
        path = tmp_path / "store.json"
        store = KVStore(path)
        assert store.delete("nope") is False
        assert not path.exists()

        store.set("a", 1)
        store.set("b", 2)
        assert store.delete("a") is True
        assert store.get("a") is None
        assert store.get("b") == 2
        assert store.delete("a") is False

        reloaded = KVStore(path)
        assert reloaded.get("a") is None
        assert reloaded.get("b") == 2


class TestKeys:
    """R3: keys(prefix="") returns a sorted list of matching keys."""

    def test_keys_empty(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        assert store.keys() == []
        assert store.keys("user:") == []

    def test_keys_sorted_and_filtered(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        for k in ["user:zoe", "item:2", "user:alice", "item:10", "user:bob", "alpha"]:
            store.set(k, True)

        assert store.keys() == [
            "alpha",
            "item:10",
            "item:2",
            "user:alice",
            "user:bob",
            "user:zoe",
        ]
        assert store.keys("user:") == ["user:alice", "user:bob", "user:zoe"]
        assert store.keys("item:") == ["item:10", "item:2"]
        assert store.keys("missing:") == []


class TestPersistence:
    """R4: Persistence to JSON file; missing file = empty store."""

    def test_missing_file_is_empty_store(self, tmp_path: Path) -> None:
        path = tmp_path / "does_not_exist.json"
        store = KVStore(path)
        assert store.keys() == []
        assert store.get("anything") is None
        assert not path.exists()

    def test_persists_across_instances_str_and_path(self, tmp_path: Path) -> None:
        path = tmp_path / "nested" / "dir" / "kv.json"
        s1 = KVStore(str(path), clock=lambda: 1000.0)
        s1.set("k1", [1, 2, 3])
        s1.set("k2", {"nested": "value"})

        assert path.exists()
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert set(raw.keys()) == {"k1", "k2"}

        s2 = KVStore(path)
        assert s2.get("k1") == [1, 2, 3]
        assert s2.get("k2") == {"nested": "value"}
        assert s2.keys() == ["k1", "k2"]

    def test_invalid_root_json_type_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "bad.json"
        path.write_text("[1, 2, 3]", encoding="utf-8")
        with pytest.raises(ValueError):
            KVStore(path)

    def test_invalid_entry_format_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "bad_entry.json"
        path.write_text('{"k": "not-an-entry"}', encoding="utf-8")
        with pytest.raises(ValueError):
            KVStore(path)


class TestAtomicWrites:
    """R5: Writes use a temp file in the same directory then os.replace."""

    def test_atomic_write_uses_same_dir_temp_and_os_replace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "store.json"
        store = KVStore(path)
        store.set("v", 1)

        calls: list[tuple[Path, Path]] = []
        real_replace = os.replace

        def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
            src_path = Path(src)
            dst_path = Path(dst)
            calls.append((src_path, dst_path))
            # Temp file must live in the same directory as target
            assert src_path.parent == dst_path.parent == tmp_path
            assert src_path != dst_path
            assert src_path.exists()
            # Temp file already contains complete new JSON while target still has old JSON
            assert json.loads(src_path.read_text(encoding="utf-8"))["v"]["value"] == 2
            assert json.loads(dst_path.read_text(encoding="utf-8"))["v"]["value"] == 1
            real_replace(src, dst)

        monkeypatch.setattr(os, "replace", spy_replace)

        store.set("v", 2)

        assert len(calls) == 1
        assert calls[0][1] == path
        # No leftover temp files in directory
        assert list(tmp_path.iterdir()) == [path]
        assert json.loads(path.read_text(encoding="utf-8"))["v"]["value"] == 2

    def test_failed_replace_cleans_temp_and_preserves_original(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "store.json"
        store = KVStore(path)
        store.set("k", "original")

        def failing_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
            raise OSError("simulated replace failure")

        monkeypatch.setattr(os, "replace", failing_replace)

        with pytest.raises(OSError, match="simulated replace failure"):
            store.set("k", "new")

        # In-memory state and on-disk file remain intact, and no temp file leaked
        assert store.get("k") == "original"
        assert json.loads(path.read_text(encoding="utf-8"))["k"]["value"] == "original"
        assert list(tmp_path.iterdir()) == [path]


class TestExpiry:
    """R6, R7, R8: TTL expiry, injected clock, and purge()."""

    def test_ttl_expiry_get_keys_delete(self, tmp_path: Path) -> None:
        clock = FakeClock(start=1000.0)
        store = KVStore(tmp_path / "store.json", clock=clock)

        store.set("session:1", "alice", ttl=10)
        store.set("session:2", "bob", ttl=20)
        store.set("perm", "forever")

        # Just before first expiry
        clock.advance(9.999)
        assert store.get("session:1") == "alice"
        assert store.get("session:2") == "bob"
        assert store.get("perm") == "forever"
        assert store.keys() == ["perm", "session:1", "session:2"]
        assert store.keys("session:") == ["session:1", "session:2"]

        # Exact boundary of session:1 expiry (t = 1010.0)
        clock.advance(0.001)
        assert store.get("session:1") is None
        assert store.get("session:1", "missing") == "missing"
        assert store.keys() == ["perm", "session:2"]
        assert store.keys("session:") == ["session:2"]
        assert store.delete("session:1") is False

        # Non-expired keys still work normally
        assert store.get("session:2") == "bob"
        assert store.delete("session:2") is True
        assert store.get("session:2") is None

        # Permanent key never expires
        clock.advance(10_000_000)
        assert store.get("perm") == "forever"
        assert store.keys() == ["perm"]

    def test_expired_none_value_returns_default(self, tmp_path: Path) -> None:
        clock = FakeClock(start=500.0)
        store = KVStore(tmp_path / "store.json", clock=clock)
        store.set("nullable", None, ttl=5)

        assert store.get("nullable", "fallback") is None
        clock.advance(5)
        assert store.get("nullable", "fallback") == "fallback"

    def test_zero_and_negative_ttl_expire_immediately(self, tmp_path: Path) -> None:
        clock = FakeClock(start=100.0)
        store = KVStore(tmp_path / "store.json", clock=clock)
        store.set("zero", "v", ttl=0)
        store.set("neg", "v", ttl=-5)

        assert store.get("zero") is None
        assert store.get("neg") is None
        assert store.keys() == []
        assert store.delete("zero") is False
        assert store.purge() == 2

    def test_overwrite_refreshes_or_clears_ttl(self, tmp_path: Path) -> None:
        clock = FakeClock(start=100.0)
        store = KVStore(tmp_path / "store.json", clock=clock)

        store.set("k", "v1", ttl=10)
        clock.advance(15)
        assert store.get("k") is None

        # Re-setting an expired key revives it with a new TTL
        store.set("k", "v2", ttl=10)
        assert store.get("k") == "v2"

        # Overwriting with ttl=None removes expiry
        store.set("k", "v3", ttl=None)
        clock.advance(1000)
        assert store.get("k") == "v3"

    def test_invalid_ttl_raises_and_preserves_state(self, tmp_path: Path) -> None:
        clock = FakeClock(start=100.0)
        store = KVStore(tmp_path / "store.json", clock=clock)
        store.set("k", "good")

        with pytest.raises(TypeError):
            store.set("k", "bad", ttl="10")  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            store.set("k", "bad", ttl=True)
        with pytest.raises(ValueError):
            store.set("k", "bad", ttl=float("nan"))

        assert store.get("k") == "good"

    def test_expiry_persists_across_reload(self, tmp_path: Path) -> None:
        path = tmp_path / "store.json"
        clock = FakeClock(start=200.0)

        s1 = KVStore(path, clock=clock)
        s1.set("short", 1, ttl=10)
        s1.set("long", 2, ttl=50)

        clock.advance(5)
        s2 = KVStore(path, clock=clock)
        assert s2.get("short") == 1
        assert s2.get("long") == 2

        clock.advance(5)  # now 210: short expired, long still alive
        s3 = KVStore(path, clock=clock)
        assert s3.get("short") is None
        assert s3.get("long") == 2
        assert s3.keys() == ["long"]

    def test_never_calls_time_time_directly(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def forbidden_time() -> float:
            raise AssertionError("time.time() must not be called directly")

        monkeypatch.setattr(time, "time", forbidden_time)

        clock = FakeClock(start=500.0)
        path = tmp_path / "store.json"
        store = KVStore(path, clock=clock)
        store.set("a", 1, ttl=10)
        store.set("b", 2)
        assert store.get("a") == 1
        assert store.keys() == ["a", "b"]

        clock.advance(10)
        assert store.get("a") is None
        assert store.keys() == ["b"]
        assert store.delete("a") is False
        assert store.purge() == 1

        reloaded = KVStore(path, clock=clock)
        assert reloaded.keys() == ["b"]

    def test_purge_physically_removes_expired_and_persists(self, tmp_path: Path) -> None:
        path = tmp_path / "store.json"
        clock = FakeClock(start=100.0)
        store = KVStore(path, clock=clock)

        store.set("exp1", "x", ttl=5)
        store.set("exp2", "y", ttl=10)
        store.set("alive", "z", ttl=30)
        store.set("perm", "p")

        clock.advance(15)

        # Accessing expired keys via get/keys/delete treats them as missing
        # without physically removing them prior to purge()
        assert store.get("exp1") is None
        assert store.keys() == ["alive", "perm"]
        assert store.delete("exp2") is False

        raw_before = json.loads(path.read_text(encoding="utf-8"))
        assert set(raw_before.keys()) == {"exp1", "exp2", "alive", "perm"}

        removed = store.purge()
        assert removed == 2

        # Expired keys are physically gone from disk
        raw_after = json.loads(path.read_text(encoding="utf-8"))
        assert set(raw_after.keys()) == {"alive", "perm"}

        # Subsequent purge finds nothing to remove
        assert store.purge() == 0

        # Reloading confirms persistence
        reloaded = KVStore(path, clock=clock)
        assert reloaded.keys() == ["alive", "perm"]
        assert reloaded.get("alive") == "z"
        assert reloaded.get("perm") == "p"
        assert reloaded.purge() == 0

    def test_purge_on_empty_missing_store_does_not_create_file(self, tmp_path: Path) -> None:
        path = tmp_path / "empty.json"
        clock = FakeClock(start=100.0)
        store = KVStore(path, clock=clock)
        assert store.purge() == 0
        assert not path.exists()

    def test_purge_persists_atomically(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "store.json"
        clock = FakeClock(start=100.0)
        store = KVStore(path, clock=clock)
        store.set("temp", 1, ttl=5)
        store.set("keep", 2)
        clock.advance(10)

        replaced: list[tuple[Path, Path]] = []
        real_replace = os.replace

        def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
            replaced.append((Path(src), Path(dst)))
            assert Path(src).parent == tmp_path
            real_replace(src, dst)

        monkeypatch.setattr(os, "replace", spy_replace)
        assert store.purge() == 1
        assert len(replaced) == 1
        assert replaced[0][1] == path
        assert list(tmp_path.iterdir()) == [path]


class TestCLI:
    """R9, R10, R11, R12: CLI interface via main(argv=None) and __main__."""

    def test_default_db_uses_kv_json(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(tmp_path)
        rc = main(["set", "greeting", "hello"])
        assert rc == 0
        assert capsys.readouterr() == ("", "")
        assert (tmp_path / "kv.json").exists()

        rc = main(["get", "greeting"])
        assert rc == 0
        out, err = capsys.readouterr()
        assert err == ""
        assert json.loads(out) == "hello"

    @pytest.mark.parametrize(
        "raw_value,expected",
        [
            ("42", 42),
            ("-7", -7),
            ("3.14", 3.14),
            ("true", True),
            ("false", False),
            ("null", None),
            ("[1, 2, 3]", [1, 2, 3]),
            ('{"a": 1, "b": "two"}', {"a": 1, "b": "two"}),
            ('"42"', "42"),
            ("plain string", "plain string"),
            ("{not-valid-json", "{not-valid-json"),
            ("", ""),
        ],
    )
    def test_set_and_get_json_and_string_values(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        raw_value: str,
        expected: object,
    ) -> None:
        db = tmp_path / "custom.json"
        rc = main(["--db", str(db), "set", "k", raw_value])
        assert rc == 0
        assert capsys.readouterr() == ("", "")

        rc = main(["--db", str(db), "get", "k"])
        assert rc == 0
        out, err = capsys.readouterr()
        assert err == ""
        assert json.loads(out) == expected

    def test_get_missing_prints_nothing_and_returns_1(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        db = tmp_path / "custom.json"
        rc = main(["--db", str(db), "get", "does_not_exist"])
        assert rc == 1
        assert capsys.readouterr() == ("", "")

    def test_set_with_ttl(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        db = tmp_path / "ttl.json"

        rc = main(["--db", str(db), "set", "alive", "123", "--ttl", "60"])
        assert rc == 0
        assert capsys.readouterr() == ("", "")

        rc = main(["--db", str(db), "get", "alive"])
        assert rc == 0
        assert json.loads(capsys.readouterr().out) == 123

        rc = main(["--db", str(db), "set", "expired", "456", "--ttl", "0"])
        assert rc == 0
        assert capsys.readouterr() == ("", "")

        rc = main(["--db", str(db), "get", "expired"])
        assert rc == 1
        assert capsys.readouterr() == ("", "")

        rc = main(["--db", str(db), "del", "expired"])
        assert rc == 1
        assert capsys.readouterr() == ("", "")

    def test_del_and_keys(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        db = tmp_path / "ops.json"

        # Empty keys prints nothing and returns 0
        assert main(["--db", str(db), "keys"]) == 0
        assert capsys.readouterr() == ("", "")

        # Delete missing returns 1
        assert main(["--db", str(db), "del", "nope"]) == 1
        assert capsys.readouterr() == ("", "")

        # Populate several keys
        for k, v in [("user:zoe", "1"), ("user:alice", "2"), ("item:1", "3")]:
            assert main(["--db", str(db), "set", k, v]) == 0
            assert capsys.readouterr() == ("", "")

        # keys without prefix
        assert main(["--db", str(db), "keys"]) == 0
        out, err = capsys.readouterr()
        assert err == ""
        assert out.splitlines() == ["item:1", "user:alice", "user:zoe"]

        # keys with prefix
        assert main(["--db", str(db), "keys", "user:"]) == 0
        out, err = capsys.readouterr()
        assert err == ""
        assert out.splitlines() == ["user:alice", "user:zoe"]

        # keys with non-matching prefix
        assert main(["--db", str(db), "keys", "other:"]) == 0
        assert capsys.readouterr() == ("", "")

        # Delete existing key returns 0, second delete returns 1
        assert main(["--db", str(db), "del", "user:alice"]) == 0
        assert capsys.readouterr() == ("", "")
        assert main(["--db", str(db), "del", "user:alice"]) == 1
        assert capsys.readouterr() == ("", "")

        # Remaining keys
        assert main(["--db", str(db), "keys"]) == 0
        assert capsys.readouterr().out.splitlines() == ["item:1", "user:zoe"]

    def test_run_as_script_subprocess(self, tmp_path: Path) -> None:
        script = Path(kvstore.__file__).resolve()
        db = tmp_path / "sub.json"

        r_set = subprocess.run(
            [sys.executable, str(script), "--db", str(db), "set", "cfg", '{"debug": true}'],
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_set.returncode == 0
        assert r_set.stdout == ""
        assert r_set.stderr == ""

        r_get = subprocess.run(
            [sys.executable, str(script), "--db", str(db), "get", "cfg"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_get.returncode == 0
        assert json.loads(r_get.stdout) == {"debug": True}

        r_missing = subprocess.run(
            [sys.executable, str(script), "--db", str(db), "get", "missing"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_missing.returncode == 1
        assert r_missing.stdout == ""

        r_del = subprocess.run(
            [sys.executable, str(script), "--db", str(db), "del", "cfg"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_del.returncode == 0
        assert r_del.stdout == ""
