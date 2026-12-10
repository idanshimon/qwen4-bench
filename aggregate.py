"""Aggregate every results/<run>/<task>/run.json into results/summary.json + results/summary.md.

Cost rules (see openspec/specs/benchmark/spec.md R-COST):
- Copilot-served models: server-reported nano-AIU; 1 AIU = $0.01 (GitHub AI-credit list rate, assumption).
- Self-hosted Qwen: model-work wall seconds x Azure retail Spot rate for NC24ads_A100_v4 swedencentral.
"""
import json, pathlib

ROOT = pathlib.Path(__file__).parent
SPOT_PER_HOUR = 1.030922      # prices.azure.com, queried 2026-12-10, NC24ads_A100_v4 Spot, swedencentral
PAYG_PER_HOUR = 4.775
USD_PER_AIU = 0.01
TASKS = ["build", "fix", "test", "hard", "snake3d"]


def turn_cost(run, t):
    if run.get("harness") == "github-copilot-cli":
        if run.get("byok"):
            return t["wall_s"] / 3600 * SPOT_PER_HOUR
        return (t.get("nano_aiu") or 0) / 1e9 * USD_PER_AIU
    reqs = t["req_log"]
    if any(r.get("nano_aiu") is not None for r in reqs):
        return sum((r.get("nano_aiu") or 0) for r in reqs) / 1e9 * USD_PER_AIU
    return t["wall_s"] / 3600 * SPOT_PER_HOUR


def tokens(run, t):
    if "req_log" not in t:
        return None, None
    return sum(r["prompt_tokens"] for r in t["req_log"]), sum(r["completion_tokens"] for r in t["req_log"])


def quality(task, g):
    if "error" in g: return 0.0, "grader error"
    if task == "build": return g["met"] / g["total"], f"{g['met']}/{g['total']} req, own tests {'green' if g['own_tests_green'] else 'RED'}"
    if task == "fix": return g["hidden_passed"] / g["hidden_total"], f"{g['hidden_passed']}/{g['hidden_total']} hidden"
    if task == "test":
        if not g.get("suite_exists"): return 0.0, "no test suite written"
        return (g["mutants_killed"] / g["mutants_total"]) * (1 if g["green_on_original"] else 0), f"{g['n_tests']} tests, {g['mutants_killed']}/{g['mutants_total']} mutants"
    if task == "snake3d": return g["met"] / g["total"], f"{g['met']}/{g['total']} req"
    if task == "hard": return g["hidden_passed"] / max(1, g["hidden_total"]), f"{g['hidden_passed']}/{g['hidden_total']} hidden, own tests {'green' if g['own_tests_green'] else 'RED'}"


rows = []
for rj in sorted(ROOT.glob("results/*/*/run.json")):
    if rj.parts[-3].startswith("_"):
        continue  # incident evidence, not a scored run
    run = json.loads(rj.read_text())
    task = run["task"]
    harness = run.get("harness", "bench.py (minimal loop)")
    for t in run["turns"]:
        pin, pout = tokens(run, t)
        rows.append({"run": run["model"], "harness": harness, "task": task, "feature": t["id"],
                     "wall_s": t["wall_s"], "cost_usd": round(turn_cost(run, t), 4),
                     "prompt_tokens": pin, "completion_tokens": pout,
                     "requests": t.get("requests", t.get("model_calls")), "tool_calls": t.get("tool_calls"),
                     "reasoning": run.get("reasoning")})
    q, qtxt = quality(task, run["grade"])
    rows.append({"run": run["model"], "harness": harness, "task": task, "feature": "_TASK", "quality": q, "quality_note": qtxt})

summary = {}
for r in rows:
    s = summary.setdefault(r["run"], {"harness": r["harness"], "tasks": {}})
    tk = s["tasks"].setdefault(r["task"], {"wall_s": 0, "cost_usd": 0, "prompt_tokens": 0, "completion_tokens": 0, "features": {}})
    if r["feature"] == "_TASK":
        tk["quality"], tk["quality_note"] = r["quality"], r["quality_note"]; continue
    s["reasoning"] = r["reasoning"]
    tk["wall_s"] = round(tk["wall_s"] + r["wall_s"], 2); tk["cost_usd"] = round(tk["cost_usd"] + r["cost_usd"], 4)
    tk["prompt_tokens"] += r["prompt_tokens"] or 0; tk["completion_tokens"] += r["completion_tokens"] or 0
    tk["features"][r["feature"]] = {k: r[k] for k in ("wall_s", "cost_usd", "prompt_tokens", "completion_tokens", "requests", "tool_calls")}
for s in summary.values():
    s["total_wall_s"] = round(sum(t["wall_s"] for t in s["tasks"].values()), 1)
    s["total_cost_usd"] = round(sum(t["cost_usd"] for t in s["tasks"].values()), 4)
    s["mean_quality"] = round(sum(t.get("quality", 0) for t in s["tasks"].values()) / max(1, len(s["tasks"])), 3)
    s["tasks_done"] = sorted(s["tasks"])

(ROOT / "results" / "summary.json").write_text(json.dumps({"spot_per_hour": SPOT_PER_HOUR, "usd_per_aiu": USD_PER_AIU, "runs": summary, "rows": rows}, indent=2))
lines = ["| run | harness | reasoning | " + " | ".join(TASKS) + " | total time | total cost |", "|" + "---|" * (6 + len(TASKS))]
for k, s in sorted(summary.items(), key=lambda kv: (kv[1]["harness"], kv[0])):
    cells = []
    for t in TASKS:
        x = s["tasks"].get(t)
        cells.append(f"{x['quality_note']} · {x['wall_s']:.0f}s · ${x['cost_usd']:.3f}" if x else "—")
    lines.append(f"| {k} | {s['harness']} | {s.get('reasoning','')} | " + " | ".join(cells) + f" | {s['total_wall_s']:.0f}s | ${s['total_cost_usd']:.3f} |")
(ROOT / "results" / "summary.md").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
