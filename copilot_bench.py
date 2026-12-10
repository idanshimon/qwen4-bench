"""Same benchmark, run through the real GitHub Copilot CLI agent harness.

Clean session per task: a brand-new empty COPILOT_HOME (no user config, MCP servers,
skills, plugins, memories, instructions), --no-custom-instructions,
--disable-builtin-mcps, memory off (prompt-mode default), fresh scratch workspace per task.
Feature turns of the build task continue the SAME Copilot session via --resume.

Usage: python copilot_bench.py <run-key> [task ...]
"""
import json, os, shutil, subprocess, sys, time, datetime, pathlib
import yaml

ROOT = pathlib.Path(__file__).parent
SCRATCH = pathlib.Path(os.environ.get("CP_SCRATCH", os.path.join(os.environ.get("TMPDIR", "/tmp"), "qwen4-bench-copilot")))
VENV_BIN = str(ROOT / ".venv" / "bin")

RUNS = {
    "cp-opus55":        dict(model="claude-opus-5.5", effort=None),
    "cp-opus55-high":   dict(model="claude-opus-5.5", effort="high"),
    "cp-gpt62sol-high": dict(model="gpt-6.2-sol", effort="high"),
    "cp-neon-high":     dict(model="gemini-4-neon", effort="high"),
    "cp-neon-xhigh":    dict(model="gemini-4-neon", effort="xhigh"),
    # BYOK: Copilot CLI driving our self-hosted llama-server (OpenAI-compatible)
    "cp-qwen4-origq4-high": dict(model="qwen4-orig-q4", effort="high", byok=True),
}


def events(path):
    out = []
    for l in open(path, errors="replace"):
        try: out.append(json.loads(l))
        except json.JSONDecodeError: pass
    return out


def run_turn(cfg, home, ws, prompt, session_id):
    env = dict(os.environ, COPILOT_HOME=str(home), PATH=VENV_BIN + ":" + os.environ["PATH"],
               COPILOT_DISABLE_LOGIN_SHELL_ENV="1", PYTHONDONTWRITEBYTECODE="1")
    for k in [k for k in env if k.startswith("COPILOT_PROVIDER")]: env.pop(k)
    if cfg.get("byok"):
        env["COPILOT_PROVIDER_BASE_URL"] = os.environ["QWEN_BASE_URL"]
        env["COPILOT_PROVIDER_TYPE"] = "openai"
        env["COPILOT_PROVIDER_API_KEY_COMMAND"] = os.environ["QWEN_KEY_COMMAND"]
    cmd = ["copilot", "-p", prompt, "--model", cfg["model"], "--allow-all-tools", "--no-custom-instructions",
           "--disable-builtin-mcps", "--no-ask-user", "--no-auto-update", "--output-format", "json"]
    if cfg.get("effort"): cmd += ["--reasoning-effort", cfg["effort"]]
    if session_id: cmd += ["--resume", session_id]
    log = ws.parent / f"turn-{int(time.time()*1000)}.jsonl"
    t0 = time.time()
    with open(log, "w") as f:
        r = subprocess.run(cmd, cwd=ws, env=env, stdout=f, stderr=subprocess.STDOUT, timeout=3600)
    wall = time.time() - t0
    ev = events(log)
    res = next((e for e in reversed(ev) if e.get("type") == "result"), {})
    chk = [e["data"] for e in ev if e.get("type") == "session.usage_checkpoint"]
    calls = sum(1 for e in ev if e.get("type") == "model.call_finished")
    tools = sum(1 for e in ev if e.get("type") == "tool.execution_complete")
    final = [e["data"].get("content", "") for e in ev if e.get("type") == "assistant.message"]
    return {"wall_s": round(wall, 2), "exit": r.returncode, "session_id": res.get("sessionId") or session_id,
            "usage": res.get("usage"), "nano_aiu_session_total": chk[-1]["totalNanoAiu"] if chk else None,
            "premium_requests_session_total": chk[-1].get("totalPremiumRequests") if chk else None,
            "model_calls": calls, "tool_calls": tools, "final": (final[-1] if final else "")[:1500],
            "events_file": log.name}


def run_task(key, task, turns):
    cfg = RUNS[key]
    base = SCRATCH / key / task
    if base.exists(): shutil.rmtree(base)
    home, ws = base / "copilot-home", base / "workspace"
    home.mkdir(parents=True)
    src = ROOT / "fixtures" / {"build": "", "fix": "fix", "test": "testme", "hard": "", "snake3d": ""}[task]
    if task in ("build", "hard", "snake3d"): ws.mkdir()
    else: shutil.copytree(src, ws)
    log = {"model": key, "harness": "github-copilot-cli", "cli_version": subprocess.run(["copilot", "--version"], capture_output=True, text=True).stdout.strip().splitlines()[0],
           "copilot_model": cfg["model"], "reasoning": cfg["effort"] or "CLI default (flag not set)", "byok": bool(cfg.get("byok")),
           "task": task, "started": datetime.datetime.now().isoformat(), "turns": []}
    sid, prev_aiu = None, 0
    for turn in turns:
        rec = run_turn(cfg, home, ws, turn["prompt"], sid)
        sid = rec["session_id"]
        tot = rec["nano_aiu_session_total"] or 0
        rec["nano_aiu"] = tot - prev_aiu if rec["nano_aiu_session_total"] is not None else None
        prev_aiu = tot or prev_aiu
        rec["id"] = turn["id"]
        log["turns"].append(rec)
        print(f"  [{key}] {turn['id']}: {rec['wall_s']}s exit={rec['exit']} calls={rec['model_calls']} tools={rec['tool_calls']} aiu={rec['nano_aiu'] and rec['nano_aiu']/1e9}", flush=True)
    log["finished"] = datetime.datetime.now().isoformat()
    g = subprocess.run([sys.executable, str(ROOT / "grader" / "grade.py"), task, str(ws)], capture_output=True, text=True)
    log["grade"] = json.loads(g.stdout) if g.returncode == 0 and g.stdout.strip() else {"error": g.stderr[-2000:]}
    out = ROOT / "results" / key / task
    if out.exists(): shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "run.json").write_text(json.dumps(log, indent=2))
    shutil.copytree(ws, out / "workspace", ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    for f in list(base.glob("turn-*.jsonl")) + list(base.glob("*.png")): shutil.copy(f, out / f.name)
    print(f"  [{key}] {task} grade: {json.dumps(log['grade'])}", flush=True)


if __name__ == "__main__":
    key = sys.argv[1]; tasks = sys.argv[2:] or ["build", "fix", "test"]
    spec = yaml.safe_load((ROOT / "tasks.yaml").read_text())
    for t in tasks:
        run_task(key, t, spec[t])
