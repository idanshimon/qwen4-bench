"""Render README charts (light + dark SVG) deterministically from results/summary.json."""
import json, pathlib, html

ROOT = pathlib.Path(__file__).parent
S = json.loads((ROOT / "results" / "summary.json").read_text())["runs"]
OUT = ROOT / "docs" / "assets"; OUT.mkdir(parents=True, exist_ok=True)

NAMES = {"qwen4-origq4-high": "Qwen4-35B-A3B Q4 (local A100)", "opus55": "Opus 5.5 (default)", "opus55-high": "Opus 5.5 high",
         "gpt62sol-high": "GPT-6.2 Sol high", "neon-high": "Gemini 4 Neon high", "neon-xhigh": "Gemini 4 Neon xhigh"}
ORDER = ["qwen4-origq4-high", "opus55", "opus55-high", "gpt62sol-high", "neon-high", "neon-xhigh"]
THEMES = {"light": dict(bg="#fafafa", fg="#1a1a1a", mut="#666", grid="#e5e5e5", a="#2d6a3e", b="#9ecbb0", warn="#b4532a"),
          "dark": dict(bg="#0f1412", fg="#e8ece9", mut="#9aa59f", grid="#26302b", a="#6fcf97", b="#2f5a43", warn="#f0a070")}


def bars(metric, title, fmt, fname):
    for th, c in THEMES.items():
        W, rowh, left, top = 900, 30, 250, 70
        rows = [(k, h) for k in ORDER for h in ("", "cp-")]
        H = top + len(rows) * rowh + 6 * 8 + 90
        vmax = max(S[h + k][metric] for k, h in rows)
        o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="-apple-system,Inter,Helvetica,Arial,sans-serif">',
             f'<rect width="{W}" height="{H}" rx="12" fill="{c["bg"]}"/>',
             f'<text x="24" y="36" font-size="20" font-weight="700" fill="{c["fg"]}">{html.escape(title)}</text>',
             f'<rect x="{W-330}" y="22" width="14" height="14" rx="3" fill="{c["a"]}"/><text x="{W-310}" y="34" font-size="13" fill="{c["mut"]}">minimal harness</text>',
             f'<rect x="{W-185}" y="22" width="14" height="14" rx="3" fill="{c["b"]}"/><text x="{W-165}" y="34" font-size="13" fill="{c["mut"]}">Copilot CLI</text>']
        y = top
        for i, (k, h) in enumerate(rows):
            r = S[h + k]; v = r[metric]; w = (W - left - 110) * v / vmax
            if not h:
                o.append(f'<text x="{left-12}" y="{y+rowh+4}" font-size="14" text-anchor="end" fill="{c["fg"]}">{html.escape(NAMES[k])}</text>')
            col = c["a"] if not h else c["b"]
            o.append(f'<rect x="{left}" y="{y+4}" width="{max(w,1):.1f}" height="{rowh-10}" rx="4" fill="{col}"/>')
            q = r["mean_quality"]
            lab = fmt(v) + ("" if q == 1 else f"  ·  quality {q*100:.0f}%")
            o.append(f'<text x="{left+max(w,1)+8:.1f}" y="{y+rowh-9}" font-size="13" fill="{c["warn"] if q < 1 else c["mut"]}">{lab}</text>')
            y += rowh
            if h: y += 8
        o.append(f'<text x="24" y="{H-40}" font-size="13" fill="{c["mut"]}">One run per model per task (build, fix, test, hard). Orange = not every hidden test passed.</text>')
        o.append(f'<text x="24" y="{H-20}" font-size="13" fill="{c["mut"]}">Qwen cost = model-work seconds x A100 Spot $1.031/h. Frontier = Copilot AI units at $0.01.</text></svg>')
        (OUT / f"{fname}-{th}.svg").write_text("\n".join(o))


bars("total_wall_s", "Total time for 4 tasks (seconds, lower is better)", lambda v: f"{v:.0f} s", "time")
bars("total_cost_usd", "Total cost for 4 tasks (USD, lower is better)", lambda v: f"${v:.2f}", "cost")
print(sorted(p.name for p in OUT.glob("*.svg")))
