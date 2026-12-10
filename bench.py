"""Clean-session coding benchmark harness.

One fresh workspace + one fresh message history per task. Identical system prompt,
tools, turn script and step cap for every model. Every request is logged with
wall time and the server-reported token usage.

Usage: python bench.py <model-key> [task ...]   (model keys in MODELS)
"""
import json, os, shutil, subprocess, sys, time, datetime, pathlib
import requests, yaml

ROOT = pathlib.Path(__file__).parent
VENV_BIN = str(ROOT / ".venv" / "bin")
MAX_STEPS = 40          # tool-loop cap per user turn
CMD_TIMEOUT = 120

SYSTEM = (
    "You are a coding agent working in a fresh, empty-ish project directory. "
    "Use the tools to read files, write files and run shell commands (python and pytest are on PATH). "
    "Work until the requested change is complete and its tests pass, then reply with a short summary and stop calling tools."
)

TOOLS = [
    {"type": "function", "function": {"name": "bash", "description": "Run a shell command in the project directory. Returns exit code, stdout and stderr (truncated).",
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}},
    {"type": "function", "function": {"name": "write_file", "description": "Create or overwrite a file (path relative to project dir).",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {"name": "read_file", "description": "Read a file (path relative to project dir).",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}}},
]


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


MODELS = {
    "qwen4-origq4-high": dict(
        label="Qwen4-35B-A3B Q4_K_M, original weights (ggml-org GGUF), llama.cpp on 1x A100 80GB spot",
        url=os.environ.get("QWEN_BASE_URL", "http://localhost:8080/v1") + "/chat/completions",
        model="qwen4-orig-q4",
        headers=lambda: {"Authorization": "Bearer " + sh(os.environ.get("QWEN_KEY_COMMAND", "echo none"))},
        extra={"max_tokens": 32000, "chat_template_kwargs": {"reasoning_effort": "high"}},
        pricing="gpu_hour",
        reasoning="high: chat_template_kwargs.reasoning_effort=high (template supports off/low/high/xhigh; high is also its default)",
    ),
    "opus55": dict(
        label="Claude Opus 5.5 (GitHub Copilot API)",
        url="https://api.githubcopilot.com/chat/completions",
        model="claude-opus-5.5",
        headers=lambda: {"Authorization": "Bearer " + sh("gh auth token"),
                         "Copilot-Integration-Id": "vscode-chat", "Editor-Version": "vscode/1.99"},
        extra={"max_tokens": 16384},
        pricing="copilot_aiu",
        reasoning="API default (no reasoning_effort / thinking param sent)",  # cost = server-reported total_nano_aiu
    ),
    "opus55-high": dict(
        label="Claude Opus 5.5, thinking budget 16k (GitHub Copilot API)",
        url="https://api.githubcopilot.com/chat/completions",
        model="claude-opus-5.5",
        headers=lambda: {"Authorization": "Bearer " + sh("gh auth token"),
                         "Copilot-Integration-Id": "vscode-chat", "Editor-Version": "vscode/1.99"},
        extra={"max_tokens": 32000, "thinking_budget": 16000},
        pricing="copilot_aiu",
        reasoning="high: thinking_budget=16000 (Copilot extended-thinking param)",
    ),
    "gpt62sol-high": dict(
        label="GPT-6.2 Sol, reasoning effort high (GitHub Copilot Responses API)",
        url="https://api.githubcopilot.com/responses",
        api="responses",
        model="gpt-6.2-sol",
        headers=lambda: {"Authorization": "Bearer " + sh("gh auth token"),
                         "Copilot-Integration-Id": "vscode-chat", "Editor-Version": "vscode/1.99"},
        extra={"reasoning": {"effort": "high"}, "max_output_tokens": 32000},
        pricing="copilot_aiu",
        reasoning="high: reasoning.effort=high",
    ),
    "neon-high": dict(
        label="Gemini 4 Neon, reasoning effort high (GitHub Copilot API)",
        url="https://api.githubcopilot.com/chat/completions",
        model="gemini-4-neon",
        headers=lambda: {"Authorization": "Bearer " + sh("gh auth token"),
                         "Copilot-Integration-Id": "vscode-chat", "Editor-Version": "vscode/1.99"},
        extra={"max_tokens": 32000, "reasoning_effort": "high"},
        pricing="copilot_aiu",
        reasoning="high: reasoning_effort=high",
    ),
    "neon-xhigh": dict(
        label="Gemini 4 Neon, reasoning effort xhigh (GitHub Copilot API)",
        url="https://api.githubcopilot.com/chat/completions",
        model="gemini-4-neon",
        headers=lambda: {"Authorization": "Bearer " + sh("gh auth token"),
                         "Copilot-Integration-Id": "vscode-chat", "Editor-Version": "vscode/1.99"},
        extra={"max_tokens": 32000, "reasoning_effort": "xhigh"},
        pricing="copilot_aiu",
        reasoning="xhigh: reasoning_effort=xhigh",
    ),
}


def run_tool(ws, name, args):
    try:
        if name == "bash":
            env = dict(os.environ, PATH=VENV_BIN + ":" + os.environ["PATH"], PYTHONDONTWRITEBYTECODE="1")
            r = subprocess.run(args["command"], shell=True, cwd=ws, capture_output=True, text=True, timeout=CMD_TIMEOUT, env=env)
            out = f"exit={r.returncode}\n--stdout--\n{r.stdout[-6000:]}\n--stderr--\n{r.stderr[-3000:]}"
        elif name == "write_file":
            p = (ws / args["path"]).resolve(); assert str(p).startswith(str(ws.resolve()))
            p.parent.mkdir(parents=True, exist_ok=True); p.write_text(args["content"]); out = f"wrote {len(args['content'])} chars to {args['path']}"
        elif name == "read_file":
            p = (ws / args["path"]).resolve(); assert str(p).startswith(str(ws.resolve()))
            out = p.read_text()[:20000]
        else:
            out = f"unknown tool {name}"
    except Exception as e:
        out = f"ERROR: {type(e).__name__}: {e}"
    return out


KEEP = ("reasoning_opaque", "reasoning_text")  # echoed back so thinking models keep their chain across tool steps


def to_responses(messages):
    instr, items = None, []
    for m in messages:
        if m["role"] == "system": instr = m["content"]
        elif m["role"] == "user": items.append({"role": "user", "content": m["content"]})
        elif m["role"] == "assistant": items.extend(m.get("_r_items") or [{"role": "assistant", "content": m["content"]}])
        elif m["role"] == "tool": items.append({"type": "function_call_output", "call_id": m["tool_call_id"], "output": m["content"]})
    return instr, items


def from_responses(d):
    text, calls = [], []
    for o in d.get("output", []):
        if o.get("type") == "message":
            text += [c.get("text", "") for c in o.get("content", []) if c.get("type") in ("output_text", "text")]
        elif o.get("type") == "function_call":
            calls.append({"id": o["call_id"], "type": "function", "function": {"name": o["name"], "arguments": o.get("arguments", "")}})
    u = d.get("usage") or {}
    usage = {"prompt_tokens": u.get("input_tokens", 0), "completion_tokens": u.get("output_tokens", 0),
             "prompt_tokens_details": {"cached_tokens": (u.get("input_tokens_details") or {}).get("cached_tokens", 0)},
             "completion_tokens_details": {"reasoning_tokens": (u.get("output_tokens_details") or {}).get("reasoning_tokens")}}
    msg = {"content": "\n".join(text), "tool_calls": calls or None, "_r_items": d.get("output", [])}
    return {"choices": [{"message": msg}], "usage": usage, "copilot_usage": d.get("copilot_usage")}


def chat(cfg, messages):
    if cfg.get("api") == "responses":
        instr, items = to_responses(messages)
        body = {"model": cfg["model"], "instructions": instr, "input": items, "store": False,
                "include": ["reasoning.encrypted_content"],
                "tools": [{"type": "function", **t["function"]} for t in TOOLS], **cfg["extra"]}
    else:
        clean = [{k: v for k, v in m.items() if not k.startswith("_")} for m in messages]
        body = {"model": cfg["model"], "messages": clean, "tools": TOOLS, **cfg["extra"]}
    for attempt in range(4):
        t0 = time.time()
        try:
            r = requests.post(cfg["url"], headers={**cfg["headers"](), "Content-Type": "application/json"}, json=body, timeout=900)
            dt = time.time() - t0
            if r.status_code == 200:
                d = r.json()
                return (from_responses(d) if cfg.get("api") == "responses" else d), dt, attempt
            err = f"HTTP {r.status_code}: {r.text[:300]}"
        except requests.RequestException as e:
            dt, err = time.time() - t0, repr(e)
        print("  retry:", err, file=sys.stderr); time.sleep(5 * (attempt + 1))
    raise RuntimeError(err)


def run_task(key, task, turns, outdir):
    cfg = MODELS[key]
    ws = outdir / "workspace"
    if ws.exists(): shutil.rmtree(ws)
    src = ROOT / "fixtures" / {"build": "", "fix": "fix", "test": "testme", "hard": "", "snake3d": ""}[task]
    if task in ("build", "hard", "snake3d"): ws.mkdir(parents=True)
    else: shutil.copytree(src, ws)
    messages = [{"role": "system", "content": SYSTEM}]  # clean session: nothing else carried in
    log = {"model": key, "label": cfg["label"], "reasoning": cfg["reasoning"], "task": task, "started": datetime.datetime.now().isoformat(), "turns": []}
    for turn in turns:
        messages.append({"role": "user", "content": turn["prompt"]})
        t_turn = time.time(); reqs = []; steps = 0
        while True:
            resp, dt, retries = chat(cfg, messages)
            msg = resp["choices"][0]["message"]; u = resp.get("usage", {}) or {}
            reqs.append({"wall_s": round(dt, 3), "retries": retries,
                         "prompt_tokens": u.get("prompt_tokens", 0), "completion_tokens": u.get("completion_tokens", 0),
                         "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
                         "reasoning_chars": len(msg.get("reasoning_content") or msg.get("reasoning_text") or ""),
                         "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or u.get("reasoning_tokens"),
                         "nano_aiu": (resp.get("copilot_usage") or {}).get("total_nano_aiu"),
                         "timings": resp.get("timings")})
            m = {"role": "assistant", "content": msg.get("content") or ""}
            if msg.get("tool_calls"): m["tool_calls"] = msg["tool_calls"]
            for k in KEEP:
                if msg.get(k): m[k] = msg[k]
            if msg.get("_r_items"): m["_r_items"] = msg["_r_items"]
            messages.append(m)
            if not msg.get("tool_calls") or steps >= MAX_STEPS:
                break
            for tc in msg["tool_calls"]:
                steps += 1
                try: args = json.loads(tc["function"]["arguments"] or "{}")
                except json.JSONDecodeError: args = {}
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": run_tool(ws, tc["function"]["name"], args)})
        rec = {"id": turn["id"], "wall_s": round(time.time() - t_turn, 2), "requests": len(reqs), "tool_calls": steps,
               "hit_step_cap": steps >= MAX_STEPS, "final": (messages[-1].get("content") or "")[:1500], "req_log": reqs}
        log["turns"].append(rec)
        print(f"  [{key}] {turn['id']}: {rec['wall_s']}s, {len(reqs)} req, {steps} tools", flush=True)
    log["finished"] = datetime.datetime.now().isoformat()
    g = subprocess.run([sys.executable, str(ROOT / "grader" / "grade.py"), task, str(ws)], capture_output=True, text=True)
    log["grade"] = json.loads(g.stdout) if g.returncode == 0 and g.stdout.strip() else {"error": g.stderr[-2000:]}
    (outdir / "run.json").write_text(json.dumps(log, indent=2))
    (outdir / "transcript.json").write_text(json.dumps(messages, indent=2))
    print(f"  [{key}] {task} grade: {json.dumps(log['grade'])}", flush=True)


if __name__ == "__main__":
    key = sys.argv[1]; tasks = sys.argv[2:] or ["build", "fix", "test"]
    spec = yaml.safe_load((ROOT / "tasks.yaml").read_text())
    for t in tasks:
        run_task(key, t, spec[t], ROOT / "results" / key / t)
