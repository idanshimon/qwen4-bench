"""Tests for KVStore and CLI (requirements R1-R12)."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import kvstore
from kvstore import KVStore, main


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestSetAndGet:
    """R1: set(key, value) and get(key, default=None)."""

    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("str", "hello"),
            ("empty_str", ""),
            ("unicode", "héllo 🌍 日本語"),
            ("int", 42),
            ("zero", 0),
            ("float", 3.14),
            ("bool_true", True),
            ("bool_false", False),
            ("none", None),
            ("list", [1, "two", None, {"nested": [True, False]}]),
            ("empty_list", []),
            ("dict", {"a": 1, "b": {"c": [2, 3]}}),
            ("empty_dict", {}),
        ],
    )
    def test_stores_and_retrieves_json_serializable_values(
        self, tmp_path: Path, key: str, value: object
    ) -> None:
        store = KVStore(tmp_path / "store.json")
        store.set(key, value)
        assert store.get(key) == value

    def test_get_missing_key_returns_default(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        assert store.get("missing") is None
        sentinel = object()
        assert store.get("missing", sentinel) is sentinel
        assert store.get("missing", default="fallback") == "fallback"

    def test_get_returns_stored_falsy_values_instead_of_default(
        self, tmp_path: Path
    ) -> None:
        store = KVStore(tmp_path / "store.json")
        for key, value in [
            ("none", None),
            ("false", False),
            ("zero", 0),
            ("empty", ""),
            ("list", []),
            ("dict", {}),
        ]:
            store.set(key, value)
            assert store.get(key, "fallback") == value

    def test_overwrite_existing_key(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        store.set("k", "v1")
        store.set("k", {"v": 2})
        assert store.get("k") == {"v": 2}

    def test_non_json_serializable_value_raises_without_mutating_store(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "store.json"
        store = KVStore(path)
        store.set("good", "ok")

        with pytest.raises(TypeError):
            store.set("bad", {1, 2, 3})

        with pytest.raises(TypeError):
            store.set("good", object())

        assert store.get("good") == "ok"
        assert store.keys() == ["good"]
        assert KVStore(path).get("good") == "ok"

    def test_non_string_key_raises_type_error(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        with pytest.raises(TypeError):
            store.set(123, "value")  # type: ignore[arg-type]

    def test_stored_values_are_isolated_from_caller_mutation(
        self, tmp_path: Path
    ) -> None:
        store = KVStore(tmp_path / "store.json")
        payload = {"items": [1, 2]}
        store.set("data", payload)
        payload["items"].append(3)

        fetched = store.get("data")
        assert fetched == {"items": [1, 2]}

        fetched["items"].append(99)
        assert store.get("data") == {"items": [1, 2]}


class TestDelete:
    """R2: delete(key) returns True if key existed, else False."""

    def test_delete_existing_and_missing_keys(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        assert store.delete("nonexistent") is False

        store.set("a", 1)
        store.set("b", None)
        assert store.delete("a") is True
        assert store.get("a") is None
        assert store.delete("a") is False

        assert store.delete("b") is True
        assert store.delete("b") is False

    def test_delete_missing_key_does_not_create_file(self, tmp_path: Path) -> None:
        path = tmp_path / "missing.json"
        store = KVStore(path)
        assert store.delete("nope") is False
        assert not path.exists()


class TestKeys:
    """R3: keys(prefix="") returns sorted list of keys starting with prefix."""

    def test_keys_empty_store(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        assert store.keys() == []
        assert store.keys("any") == []

    def test_keys_sorted_and_filtered_by_prefix(self, tmp_path: Path) -> None:
        store = KVStore(tmp_path / "store.json")
        for key in ["user:2", "app:config", "user:10", "user:1", "app:name", "zeta"]:
            store.set(key, True)

        assert store.keys() == [
            "app:config",
            "app:name",
            "user:1",
            "user:10",
            "user:2",
            "zeta",
        ]
        assert store.keys("user:") == ["user:1", "user:10", "user:2"]
        assert store.keys("app:") == ["app:config", "app:name"]
        assert store.keys("zeta") == ["zeta"]
        assert store.keys("missing:") == []

        store.delete("user:10")
        assert store.keys("user:") == ["user:1", "user:2"]


class TestPersistence:
    """R4: persistence to JSON file at path; missing file = empty store."""

    def test_missing_file_starts_empty_and_persists_across_instances(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "nested" / "dir" / "kv.json"
        store1 = KVStore(str(path), clock=lambda: 1000.0)
        assert store1.keys() == []
        assert not path.exists()

        store1.set("alpha", [1, 2, 3])
        store1.set("beta", {"flag": True})
        store1.set("temp", "remove-me")
        store1.delete("temp")

        assert path.exists()
        raw = json.loads(path.read_text(encoding="utf-8"))
        assert raw == {
            "alpha": {"value": [1, 2, 3], "expires_at": None},
            "beta": {"value": {"flag": True}, "expires_at": None},
        }

        store2 = KVStore(path)
        assert store2.keys() == ["alpha", "beta"]
        assert store2.get("alpha") == [1, 2, 3]
        assert store2.get("beta") == {"flag": True}
        assert store2.get("temp") is None

    def test_invalid_json_or_non_object_file_raises(self, tmp_path: Path) -> None:
        corrupt = tmp_path / "corrupt.json"
        corrupt.write_text("{not valid json", encoding="utf-8")
        with pytest.raises(json.JSONDecodeError):
            KVStore(corrupt)

        non_obj = tmp_path / "list.json"
        non_obj.write_text("[1, 2, 3]", encoding="utf-8")
        with pytest.raises(ValueError):
            KVStore(non_obj)

        bad_entry = tmp_path / "bad_entry.json"
        bad_entry.write_text('{"k": "not-an-entry"}', encoding="utf-8")
        with pytest.raises(ValueError):
            KVStore(bad_entry)


class TestAtomicWrites:
    """R5: writes are atomic via temp file in same directory + os.replace."""

    def test_writes_use_same_dir_temp_file_and_os_replace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "store.json"
        store = KVStore(path)

        replace_calls: list[tuple[Path, Path, dict[str, object]]] = []
        real_replace = os.replace

        def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
            src_path = Path(src)
            dst_path = Path(dst)
            assert src_path != dst_path
            assert src_path.parent.resolve() == dst_path.parent.resolve()
            # Temp file must already contain complete valid JSON before replace.
            contents = json.loads(src_path.read_text(encoding="utf-8"))
            replace_calls.append((src_path, dst_path, contents))
            real_replace(src, dst)

        monkeypatch.setattr(os, "replace", spy_replace)

        store.set("k1", "v1")
        store.delete("k1")

        assert len(replace_calls) == 2
        assert replace_calls[0][1] == path
        assert replace_calls[0][2] == {"k1": {"value": "v1", "expires_at": None}}
        assert replace_calls[1][1] == path
        assert replace_calls[1][2] == {}
        # No leftover temp files in directory.
        assert list(tmp_path.iterdir()) == [path]

    def test_failed_replace_preserves_existing_file_and_cleans_up_temp(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "store.json"
        store = KVStore(path)
        store.set("existing", "safe")

        def failing_replace(
            src: str | os.PathLike[str], dst: str | os.PathLike[str]
        ) -> None:
            raise OSError("simulated replace failure")

        monkeypatch.setattr(os, "replace", failing_replace)

        with pytest.raises(OSError, match="simulated replace failure"):
            store.set("new", "should-not-persist")

        # In-memory state, on-disk file, and directory cleanliness all preserved.
        assert store.get("existing") == "safe"
        assert store.get("new") is None
        assert list(tmp_path.iterdir()) == [path]
        assert KVStore(path).get("existing") == "safe"
        assert KVStore(path).get("new") is None

    def test_atomic_write_with_relative_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)
        store = KVStore("relative.json")
        store.set("rel", 123)
        assert KVStore("relative.json").get("rel") == 123
        assert list(tmp_path.iterdir()) == [tmp_path / "relative.json"]


class TestExpiry:
    """R6 & R7: TTL expiry controlled by the injected clock."""

    def test_expired_keys_behave_as_missing_for_get_keys_delete(
        self, tmp_path: Path
    ) -> None:
        clock = FakeClock(1000.0)
        store = KVStore(tmp_path / "store.json", clock=clock)

        store.set("session:short", "val1", ttl=10)
        store.set("session:long", "val2", ttl=30)
        store.set("session:perm", "val3")
        store.set("other", None, ttl=10)

        # Just before expiry at t=1009.999
        clock.advance(9.999)
        assert store.get("session:short") == "val1"
        assert store.get("other", "fallback") is None
        assert store.keys("session:") == [
            "session:long",
            "session:perm",
            "session:short",
        ]
        assert store.keys() == ["other", "session:long", "session:perm", "session:short"]

        # Exactly at expiry boundary t=1010.0
        clock.now = 1010.0
        assert store.get("session:short") is None
        assert store.get("session:short", "default") == "default"
        assert store.get("other", "fallback") == "fallback"
        assert store.keys("session:") == ["session:long", "session:perm"]
        assert store.keys() == ["session:long", "session:perm"]
        assert store.delete("session:short") is False
        assert store.delete("other") is False

        # Live keys remain accessible and deletable
        assert store.get("session:long") == "val2"
        assert store.delete("session:long") is True
        assert store.delete("session:long") is False

        # Non-TTL key never expires even far in the future
        clock.advance(10_000_000)
        assert store.get("session:perm") == "val3"
        assert store.keys() == ["session:perm"]

    def test_expiry_persists_across_instances(self, tmp_path: Path) -> None:
        path = tmp_path / "store.json"
        clock = FakeClock(500.0)

        s1 = KVStore(path, clock=clock)
        s1.set("ephemeral", {"ok": True}, ttl=25.5)
        s1.set("forever", "stay")

        clock.advance(20.0)
        s2 = KVStore(path, clock=clock)
        assert s2.get("ephemeral") == {"ok": True}
        assert s2.keys() == ["ephemeral", "forever"]

        clock.advance(5.5)
        s3 = KVStore(path, clock=clock)
        assert s3.get("ephemeral") is None
        assert s3.keys() == ["forever"]
        assert s3.delete("ephemeral") is False

    def test_overwrite_updates_or_clears_ttl(self, tmp_path: Path) -> None:
        clock = FakeClock(100.0)
        store = KVStore(tmp_path / "store.json", clock=clock)

        store.set("k", "v1", ttl=5)
        clock.advance(10)
        assert store.get("k") is None

        # Re-setting an expired key with a new TTL revives it
        store.set("k", "v2", ttl=20)
        assert store.get("k") == "v2"
        clock.advance(15)
        assert store.get("k") == "v2"

        # Overwriting with ttl=None removes expiration
        store.set("k", "v3")
        clock.advance(1000)
        assert store.get("k") == "v3"
        assert store.keys() == ["k"]

    def test_zero_and_negative_ttl_expire_immediately(self, tmp_path: Path) -> None:
        clock = FakeClock(200.0)
        store = KVStore(tmp_path / "store.json", clock=clock)

        store.set("zero", 1, ttl=0)
        store.set("neg", 2, ttl=-5)

        assert store.get("zero") is None
        assert store.get("neg") is None
        assert store.keys() == []
        assert store.delete("zero") is False
        assert store.delete("neg") is False
        assert store.purge() == 2

    @pytest.mark.parametrize("bad_ttl", [True, False, "10", [5]])
    def test_invalid_ttl_type_raises_without_mutating(
        self, tmp_path: Path, bad_ttl: object
    ) -> None:
        store = KVStore(tmp_path / "store.json", clock=FakeClock())
        store.set("k", "orig")
        with pytest.raises(TypeError):
            store.set("k", "new", ttl=bad_ttl)  # type: ignore[arg-type]
        assert store.get("k") == "orig"

    @pytest.mark.parametrize("bad_ttl", [math.nan, math.inf, -math.inf])
    def test_non_finite_ttl_raises_without_mutating(
        self, tmp_path: Path, bad_ttl: float
    ) -> None:
        store = KVStore(tmp_path / "store.json", clock=FakeClock())
        store.set("k", "orig")
        with pytest.raises(ValueError):
            store.set("k", "new", ttl=bad_ttl)
        assert store.get("k") == "orig"

    def test_injected_clock_is_used_never_time_time(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def forbidden_time() -> float:
            raise AssertionError("time.time must not be called when clock is injected")

        monkeypatch.setattr(time, "time", forbidden_time)
        monkeypatch.setattr(kvstore.time, "time", forbidden_time)

        clock = FakeClock(10.0)
        path = tmp_path / "store.json"
        store = KVStore(path, clock=clock)
        store.set("a", 1, ttl=5)
        store.set("b", 2)
        assert store.get("a") == 1
        assert store.keys() == ["a", "b"]

        clock.advance(5)
        assert store.get("a") is None
        assert store.keys() == ["b"]
        assert store.delete("a") is False
        assert store.purge() == 1

        reloaded = KVStore(path, clock=clock)
        assert reloaded.keys() == ["b"]
        assert reloaded.get("b") == 2


class TestPurge:
    """R8: purge() physically removes expired keys, persists, and returns count."""

    def test_purge_physically_removes_expired_keys_and_persists(
        self, tmp_path: Path
    ) -> None:
        path = tmp_path / "store.json"
        clock = FakeClock(1000.0)
        store = KVStore(path, clock=clock)

        store.set("exp1", "a", ttl=10)
        store.set("exp2", "b", ttl=20)
        store.set("live_ttl", "c", ttl=50)
        store.set("live_perm", "d")

        clock.advance(25)

        # Reading/listing/deleting expired keys does not physically drop them before purge
        assert store.get("exp1") is None
        assert store.keys() == ["live_perm", "live_ttl"]
        assert store.delete("exp2") is False
        raw_before = json.loads(path.read_text(encoding="utf-8"))
        assert set(raw_before.keys()) == {"exp1", "exp2", "live_ttl", "live_perm"}

        removed = store.purge()
        assert removed == 2

        raw_after = json.loads(path.read_text(encoding="utf-8"))
        assert set(raw_after.keys()) == {"live_ttl", "live_perm"}
        assert store.keys() == ["live_perm", "live_ttl"]
        assert store.get("live_ttl") == "c"
        assert store.get("live_perm") == "d"

        # Second purge finds nothing left to remove
        assert store.purge() == 0

        # Even if a new instance opens with an earlier clock, purged keys are gone
        rewound = KVStore(path, clock=FakeClock(1000.0))
        assert rewound.keys() == ["live_perm", "live_ttl"]
        assert rewound.get("exp1") is None
        assert rewound.get("exp2") is None

    def test_purge_on_empty_or_unexpired_store(self, tmp_path: Path) -> None:
        path = tmp_path / "empty.json"
        clock = FakeClock(100.0)
        store = KVStore(path, clock=clock)

        assert store.purge() == 0
        assert not path.exists()

        store.set("k", "v", ttl=30)
        clock.advance(10)
        assert store.purge() == 0
        assert store.get("k") == "v"

    def test_purge_writes_atomically_and_rolls_back_on_save_failure(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = tmp_path / "store.json"
        clock = FakeClock(100.0)
        store = KVStore(path, clock=clock)
        store.set("exp", "bye", ttl=5)
        store.set("keep", "hi")
        clock.advance(10)

        def failing_replace(
            src: str | os.PathLike[str], dst: str | os.PathLike[str]
        ) -> None:
            raise OSError("disk full")

        monkeypatch.setattr(os, "replace", failing_replace)
        with pytest.raises(OSError, match="disk full"):
            store.purge()

        # On-disk file still intact, no temp files left, and retry succeeds
        assert list(tmp_path.iterdir()) == [path]
        assert set(json.loads(path.read_text(encoding="utf-8")).keys()) == {"exp", "keep"}

        monkeypatch.undo()
        replace_called = []
        real_replace = os.replace

        def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
            replace_called.append((Path(src), Path(dst)))
            real_replace(src, dst)

        monkeypatch.setattr(os, "replace", spy_replace)
        assert store.purge() == 1
        assert len(replace_called) == 1
        assert replace_called[0][0].parent.resolve() == path.parent.resolve()
        assert replace_called[0][1] == path
        assert list(tmp_path.iterdir()) == [path]
        assert set(json.loads(path.read_text(encoding="utf-8")).keys()) == {"keep"}


class TestCLI:
    """R9-R12: CLI commands via main(argv) and script entrypoint."""

    def test_default_db_path_is_kv_json_in_cwd(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.chdir(tmp_path)

        assert main(["set", "greeting", "hello"]) == 0
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == ""
        assert (tmp_path / "kv.json").exists()

        assert main(["get", "greeting"]) == 0
        captured = capsys.readouterr()
        assert captured.out == '"hello"\n'
        assert captured.err == ""

    def test_custom_db_option_before_subcommand(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        db = tmp_path / "custom" / "data.json"

        assert main(["--db", str(db), "set", "answer", "42"]) == 0
        assert capsys.readouterr().out == ""
        assert db.exists()

        assert main(["--db", str(db), "get", "answer"]) == 0
        assert capsys.readouterr().out == "42\n"

    @pytest.mark.parametrize(
        ("raw_value", "expected"),
        [
            ("42", 42),
            ("-7", -7),
            ("3.14", 3.14),
            ("true", True),
            ("false", False),
            ("null", None),
            ('"123"', "123"),
            ('""', ""),
            ("[1, 2, true]", [1, 2, True]),
            ('{"a": 1, "b": [null]}', {"a": 1, "b": [None]}),
            ("plain text", "plain text"),
            ("hello", "hello"),
            ("{not-json", "{not-json"),
            ("NaN", "NaN"),
            ("Infinity", "Infinity"),
        ],
    )
    def test_set_parses_valid_json_else_stores_string_and_get_prints_json(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        raw_value: str,
        expected: object,
    ) -> None:
        db = tmp_path / "store.json"

        assert main(["--db", str(db), "set", "k", raw_value]) == 0
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == ""

        assert main(["--db", str(db), "get", "k"]) == 0
        captured = capsys.readouterr()
        assert json.loads(captured.out) == expected
        assert captured.out.endswith("\n")
        assert captured.err == ""

    def test_set_leading_dash_non_json_value_with_separator(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        db = tmp_path / "store.json"

        assert main(["--db", str(db), "set", "--", "k", "-Infinity"]) == 0
        assert capsys.readouterr().out == ""

        assert main(["--db", str(db), "get", "k"]) == 0
        assert json.loads(capsys.readouterr().out) == "-Infinity"

    def test_get_missing_key_prints_nothing_and_returns_1(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        db = tmp_path / "store.json"
        assert main(["--db", str(db), "get", "missing"]) == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err == ""

    def test_set_with_ttl_and_expiry_via_cli(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        clock = FakeClock(5000.0)
        monkeypatch.setattr(kvstore.time, "time", clock)
        db = tmp_path / "ttl.json"

        assert main(["--db", str(db), "set", "ephemeral", '{"ok": true}', "--ttl", "15.5"]) == 0
        assert main(["--db", str(db), "set", "--ttl", "30", "longer", "stay"]) == 0
        assert main(["--db", str(db), "set", "perm", "forever"]) == 0
        assert capsys.readouterr().out == ""

        clock.advance(15.0)
        assert main(["--db", str(db), "get", "ephemeral"]) == 0
        assert json.loads(capsys.readouterr().out) == {"ok": True}

        clock.advance(0.5)
        # Expired key behaves as missing for get, keys, and del
        assert main(["--db", str(db), "get", "ephemeral"]) == 1
        assert capsys.readouterr().out == ""

        assert main(["--db", str(db), "del", "ephemeral"]) == 1
        assert capsys.readouterr().out == ""

        assert main(["--db", str(db), "keys"]) == 0
        assert capsys.readouterr().out == "longer\nperm\n"

    def test_del_returns_0_if_deleted_else_1(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        db = tmp_path / "del.json"
        assert main(["--db", str(db), "del", "nope"]) == 1
        assert capsys.readouterr().out == ""

        assert main(["--db", str(db), "set", "item", "null"]) == 0
        assert capsys.readouterr().out == ""

        assert main(["--db", str(db), "del", "item"]) == 0
        assert capsys.readouterr().out == ""

        assert main(["--db", str(db), "del", "item"]) == 1
        assert capsys.readouterr().out == ""

        assert main(["--db", str(db), "get", "item"]) == 1
        assert capsys.readouterr().out == ""

    def test_keys_lists_sorted_one_per_line_with_optional_prefix(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        db = tmp_path / "keys.json"

        assert main(["--db", str(db), "keys"]) == 0
        assert capsys.readouterr().out == ""

        for key in ["user:2", "cfg:mode", "user:10", "user:1", "cfg:debug"]:
            assert main(["--db", str(db), "set", key, "1"]) == 0
        assert capsys.readouterr().out == ""

        assert main(["--db", str(db), "keys"]) == 0
        assert capsys.readouterr().out == "cfg:debug\ncfg:mode\nuser:1\nuser:10\nuser:2\n"

        assert main(["--db", str(db), "keys", "user:"]) == 0
        assert capsys.readouterr().out == "user:1\nuser:10\nuser:2\n"

        assert main(["--db", str(db), "keys", "none:"]) == 0
        assert capsys.readouterr().out == ""

    def test_cli_invalid_ttl_exits_with_error(self, tmp_path: Path) -> None:
        db = tmp_path / "store.json"
        with pytest.raises(SystemExit) as exc_info:
            main(["--db", str(db), "set", "k", "v", "--ttl", "nan"])
        assert exc_info.value.code == 2

    def test_script_entrypoint_subprocess(self, tmp_path: Path) -> None:
        script = Path(kvstore.__file__).resolve()
        db = tmp_path / "cli_subproc.json"

        def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(script), *args],
                capture_output=True,
                text=True,
                check=False,
            )

        res = run_cli("--db", str(db), "set", "user:1", '{"name":"Ada"}')
        assert res.returncode == 0
        assert res.stdout == ""
        assert res.stderr == ""

        res = run_cli("--db", str(db), "set", "user:2", "Grace")
        assert res.returncode == 0
        assert res.stdout == ""

        res = run_cli("--db", str(db), "get", "user:1")
        assert res.returncode == 0
        assert json.loads(res.stdout) == {"name": "Ada"}

        res = run_cli("--db", str(db), "get", "missing")
        assert res.returncode == 1
        assert res.stdout == ""

        res = run_cli("--db", str(db), "keys", "user:")
        assert res.returncode == 0
        assert res.stdout == "user:1\nuser:2\n"

        res = run_cli("--db", str(db), "del", "user:2")
        assert res.returncode == 0
        assert res.stdout == ""

        res = run_cli("--db", str(db), "del", "user:2")
        assert res.returncode == 1
        assert res.stdout == ""
