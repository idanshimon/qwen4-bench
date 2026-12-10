"""Same-procedure gameplay screenshot for every model's 3D snake (docs/assets/snake/<run>.jpg).

For each results/<run>/snake3d/workspace/index.html: load headless Chromium (SwiftShader WebGL),
game.reset(4), steer greedily with game.setDir to eat up to 3 foods (game.step), then capture.
If the test API is missing the page is captured as loaded.
"""
import io, json, pathlib
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).parent
OUT = ROOT / "docs" / "assets" / "snake"; OUT.mkdir(parents=True, exist_ok=True)
meta = {}
with sync_playwright() as p:
    b = p.chromium.launch(args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
    for f in sorted(ROOT.glob("results/*/snake3d/workspace/index.html")):
        run = f.parts[-4]
        if run.startswith("_"): continue
        pg = b.new_page(viewport={"width": 960, "height": 720})
        pg.goto(f.resolve().as_uri()); pg.wait_for_timeout(1200)
        eaten = 0
        try:
            pg.evaluate("game.reset(4)")
            for _ in range(120):
                s = pg.evaluate("game.state()")
                if not s["alive"] or eaten >= 3: break
                hd, fd = s["snake"][0], s["food"]
                for i in range(3):
                    if hd[i] != fd[i]:
                        dv = [0, 0, 0]; dv[i] = 1 if fd[i] > hd[i] else -1
                        if dv != [-x for x in s["dir"]]:
                            pg.evaluate(f"game.setDir({dv[0]},{dv[1]},{dv[2]})"); break
                pg.evaluate("game.step()")
                if pg.evaluate("game.state().score") > s["score"]: eaten += 1
            pg.wait_for_timeout(400)
        except Exception as e:
            meta[run + "_error"] = str(e)[:120]
        png = pg.screenshot()
        Image.open(io.BytesIO(png)).convert("RGB").save(OUT / f"{run}.jpg", quality=82)
        meta[run] = {"eaten": eaten}
        pg.close()
    b.close()
(OUT / "gallery.json").write_text(json.dumps(meta, indent=1))
print(json.dumps(meta))
