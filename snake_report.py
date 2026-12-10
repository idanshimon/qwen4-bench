"""Build the 3D-snake comparison (markdown for README, HTML section for the article) from results/."""
import json, pathlib, html

ROOT = pathlib.Path(__file__).parent
SPOT = 1.030922
NAMES = {"qwen4-origq4-high": "Qwen4-35B-A3B Q4 · local A100 · high", "opus55": "Opus 5.5 · default", "opus55-high": "Opus 5.5 · high",
         "gpt62sol-high": "GPT-6.2 Sol · high", "neon-high": "Gemini 4 Neon · high", "neon-xhigh": "Gemini 4 Neon · xhigh"}
ORDER = ["qwen4-origq4-high", "opus55", "opus55-high", "gpt62sol-high", "neon-high", "neon-xhigh"]


def load(run):
    f = ROOT / "results" / run / "snake3d" / "run.json"
    return json.loads(f.read_text()) if f.exists() else None


def cost(run, d):
    t = d["turns"][0]
    if d.get("harness") == "github-copilot-cli":
        return t["wall_s"] / 3600 * SPOT if d.get("byok") else (t.get("nano_aiu") or 0) / 1e9 * 0.01
    if any(r.get("nano_aiu") is not None for r in t["req_log"]):
        return sum(r.get("nano_aiu") or 0 for r in t["req_log"]) / 1e9 * 0.01
    return t["wall_s"] / 3600 * SPOT


rows = []
for k in ORDER:
    for h in ("", "cp-"):
        d = load(h + k)
        if not d: continue
        t = d["turns"][0]; g = d["grade"]
        steps = None
        if "req_log" in t:
            steps = [{"s": r["wall_s"], "in": r["prompt_tokens"], "out": r["completion_tokens"],
                      "usd": (r["nano_aiu"] / 1e9 * 0.01) if r.get("nano_aiu") is not None else r["wall_s"] / 3600 * SPOT} for r in t["req_log"]]
        rows.append({"run": h + k, "model": NAMES[k], "harness": "Copilot CLI" if h else "minimal", "met": g.get("met", 0), "total": g.get("total", 9),
                     "failed": [r for r, ok in g.get("requirements", {}).items() if not ok], "wall_s": t["wall_s"], "usd": cost(h + k, d),
                     "requests": t.get("requests", t.get("model_calls")), "tools": t.get("tool_calls"),
                     "tokens_in": sum(x["in"] for x in steps) if steps else None, "tokens_out": sum(x["out"] for x in steps) if steps else None,
                     "steps": steps, "note": d.get("note"),
                     "img": f"docs/assets/snake/{h + k}.jpg" if (ROOT / f"docs/assets/snake/{h + k}.jpg").exists() else None})
(ROOT / "results" / "snake3d.json").write_text(json.dumps(rows, indent=1))

md = ["| | Model | Harness | Requirements | Time | Cost | Requests / tools | Tokens in / out |", "|---|---|---|---|---|---|---|---|"]
for r in rows:
    tok = f"{r['tokens_in']:,} / {r['tokens_out']:,}" if r["tokens_in"] is not None else "AI units only"
    req = f"{r['met']}/{r['total']}" + (f" (failed {', '.join(r['failed'])})" if r["failed"] else "")
    pic = f"<img src=\"{r['img']}\" width=\"220\">" if r["img"] else "no file written"
    md.append(f"| {pic} | {r['model']} | {r['harness']} | {req} | {r['wall_s']:.0f} s | ${r['usd']:.3f} | {r['requests']} / {r['tools']} | {tok} |")
(ROOT / "results" / "snake3d.md").write_text("\n".join(md) + "\n")

cards = []
for r in rows:
    ok = r["met"] == r["total"]
    steps = ""
    if r["steps"]:
        steps = "<details><summary>Cost per step</summary><ol>" + "".join(
            f"<li>{x['s']:.1f} s · {x['in']:,} in / {x['out']:,} out · ${x['usd']:.4f}</li>" for x in r["steps"]) + "</ol></details>"
    cards.append(f'''<figure class="snake-card{' warn' if not ok else ''}">
  {(f'<img src="snake/{r["run"]}.jpg" alt="3D snake built by ' + html.escape(r['model']) + ' (' + r['harness'] + ' harness)" decoding="async" width="960" height="720">') if r['img'] else '<div class="snake-empty">No game. The model spent its whole 32,000-token budget and never wrote index.html.</div>'}
  <figcaption><strong>{html.escape(r['model'])}</strong><span class="h">{r['harness']}</span>
  <span class="m"><b>{r['met']}/{r['total']}</b> requirements{(' · failed ' + ', '.join(r['failed'])) if r['failed'] else ''} · {r['wall_s']:.0f} s · ${r['usd']:.3f} · {r['requests']} requests</span>{steps}</figcaption>
</figure>''')
(ROOT / "results" / "snake3d-cards.html").write_text("\n".join(cards))
print("\n".join(md))
