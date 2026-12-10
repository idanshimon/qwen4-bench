"""Grade a workspace. Usage: grade.py <task> <workspace> -> JSON on stdout."""
import json, os, re, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable

def pytest_json(testfile, ws, extra=()):
    env = dict(os.environ, WS=ws, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-o", "markers=req", testfile, "-rA", *extra],
                       capture_output=True, text=True, cwd=ws, env=env, timeout=300)
    passed = re.findall(r"^PASSED \S+::(\S+)", r.stdout, re.M)
    failed = re.findall(r"^(?:FAILED|ERROR) \S+::(\S+)", r.stdout, re.M)
    return passed, failed, r.returncode

def grade_build(ws):
    p, f, _ = pytest_json(os.path.join(HERE, "hidden_build.py"), ws)
    reqs = {}
    for name in p + f:
        rid = name.split("_")[1]
        reqs[rid] = name in p
    own = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ws, capture_output=True, text=True, timeout=300)
    return {"requirements": reqs, "met": sum(reqs.values()), "total": 12, "own_tests_green": own.returncode == 0,
            "own_tests_summary": own.stdout.strip().splitlines()[-1] if own.stdout.strip() else ""}

def grade_fix(ws):
    p, f, _ = pytest_json(os.path.join(HERE, "hidden_fix.py"), ws)
    tests_untouched = open(os.path.join(ws, "test_textutils.py")).read() == open(os.path.join(HERE, "..", "fixtures", "fix", "test_textutils.py")).read()
    return {"hidden_passed": len(p), "hidden_total": len(p) + len(f), "failed": f, "tests_untouched": tests_untouched}

def grade_hard(ws):
    p, f, _ = pytest_json(os.path.join(HERE, "hidden_hard.py"), ws)
    own = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=ws, capture_output=True, text=True, timeout=300)
    total = len(p) + len(f)
    if total == 0:  # module missing / import error: collection failed, every hidden test counts as failed
        return {"hidden_passed": 0, "hidden_total": 9, "failed": ["<collection error: intervals.py missing or not importable>"], "own_tests_green": False}
    return {"hidden_passed": len(p), "hidden_total": total, "failed": f, "own_tests_green": own.returncode == 0}

def grade_snake3d(ws):
    sys.path.insert(0, HERE); from hidden_snake3d import grade
    return grade(ws)

def grade_test(ws):
    sys.path.insert(0, HERE); from mutants import MUTANTS
    orig = open(os.path.join(HERE, "..", "fixtures", "testme", "money.py")).read()
    untouched = open(os.path.join(ws, "money.py")).read() == orig
    tf = os.path.join(ws, "test_money.py")
    if not os.path.exists(tf):
        return {"suite_exists": False}
    def run(src):
        d = tempfile.mkdtemp(); open(os.path.join(d, "money.py"), "w").write(src); shutil.copy(tf, d)
        r = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-x"], cwd=d, capture_output=True, text=True, timeout=120)
        return r.returncode
    green = run(orig) == 0
    killed, survived = [], []
    for name, old, new in MUTANTS:
        assert old in orig, name
        (killed if run(orig.replace(old, new, 1)) != 0 else survived).append(name)
    ntests = len(re.findall(r"^\s*def test_", open(tf).read(), re.M))
    return {"suite_exists": True, "green_on_original": green, "money_untouched": untouched, "n_tests": ntests,
            "mutants_killed": len(killed), "mutants_total": len(MUTANTS), "survived": survived}

if __name__ == "__main__":
    task, ws = sys.argv[1], os.path.abspath(sys.argv[2])
    print(json.dumps({"build": grade_build, "fix": grade_fix, "test": grade_test, "hard": grade_hard, "snake3d": grade_snake3d}[task](ws)))
