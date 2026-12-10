import os, sys, importlib, pytest
sys.path.insert(0, os.environ["WS"])
t = importlib.import_module("textutils")
def test_slug(): assert t.slugify("  Hello, World!  ") == "hello-world"
def test_slug_collapse(): assert t.slugify("--A  --  b__C!!") == "a-b-c"
def test_wrap_exact(): assert t.wrap("aaa bbb", 7) == ["aaa bbb"]
def test_wrap_tail(): assert t.wrap("one two three", 7) == ["one two", "three"]
def test_wrap_long_word(): assert t.wrap("a supercalifragilistic b", 5) == ["a", "supercalifragilistic", "b"]
def test_wrap_empty(): assert t.wrap("", 5) == []
def test_dur(): assert t.parse_duration("1h5m10s") == 3910
def test_dur_s(): assert t.parse_duration("45s") == 45
@pytest.mark.parametrize("bad", ["", "  ", "5x", "h"])
def test_dur_bad(bad):
    with pytest.raises(ValueError): t.parse_duration(bad)
