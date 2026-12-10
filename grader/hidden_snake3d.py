"""Hidden grader for snake3d: drives window.game in headless Chromium (Playwright)."""
import json, os, sys, pathlib
from playwright.sync_api import sync_playwright

def grade(ws):
    f = pathlib.Path(ws) / "index.html"
    res = {"requirements": {}, "errors": [], "requests": []}
    if not f.exists():
        return {"requirements": {f"R{i}": False for i in range(1, 10)}, "met": 0, "total": 9, "note": "no index.html"}
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        pg = b.new_page(viewport={"width": 1000, "height": 750})
        pg.on("console", lambda m: res["errors"].append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: res["errors"].append(str(e)))
        pg.on("request", lambda r: res["requests"].append(r.url) if not r.url.startswith(("file:", "data:", "blob:", "about:")) else None)
        pg.goto(f.resolve().as_uri()); pg.wait_for_timeout(1500)
        R = res["requirements"]
        def ev(x):
            try: return pg.evaluate(x)
            except Exception as e: res["errors"].append("eval: " + str(e)[:200]); return None
        has = ev("typeof window.game==='object' && ['reset','step','setDir','state','start'].every(k=>typeof game[k]==='function')")
        R["R8"] = bool(has)
        if has:
            s = ev("(game.reset(1), game.state())")
            # R1 grid size, R2 length 3
            R["R1"] = bool(s) and s.get("n") == 10 and all(0 <= c <= 9 for seg in s["snake"] for c in seg)
            R["R2"] = bool(s) and len(s["snake"]) == 3 and s["alive"]
            # paused after reset
            s2 = ev("new Promise(r=>setTimeout(()=>r(game.state()),700))")
            paused = s2 and s2["snake"] == s["snake"]
            # moves one cell per step along dir
            ok_step = True
            for _ in range(2):
                a = ev("game.state()"); ev("game.step()"); c = ev("game.state()")
                d = a["dir"]; exp = [a["snake"][0][i] + d[i] for i in range(3)]
                if c["snake"][0] != exp or len(c["snake"]) != len(a["snake"]): ok_step = False
            R["R2"] = R["R2"] and ok_step and paused
            # R3 reverse ignored + vertical works via setDir and keys
            ev("game.reset(2)"); st = ev("game.state()"); d = st["dir"]
            ev(f"game.setDir({-d[0]},{-d[1]},{-d[2]})"); ev("game.step()"); st2 = ev("game.state()")
            rev_ignored = st2["alive"] and st2["dir"] == d
            ev("game.reset(3)"); pg.keyboard.press("w"); ev("game.step()"); up = ev("game.state()")
            ev("game.reset(3)"); st0 = ev("game.state()"); key = "ArrowLeft" if st0["dir"][0] == 0 else "ArrowUp"
            pg.keyboard.press(key); ev("game.step()"); h = ev("game.state()")
            R["R3"] = bool(rev_ignored and up["dir"] == [0, 1, 0] and h["dir"][1] == 0 and h["dir"] != st0["dir"])
            # R4 eat food: steer to food via setDir greedily
            ev("game.reset(4)")
            ate = False; nospawn = True
            for _ in range(60):
                s = ev("game.state()"); hd, fd = s["snake"][0], s["food"]
                for i in range(3):
                    if hd[i] != fd[i]:
                        dv = [0, 0, 0]; dv[i] = 1 if fd[i] > hd[i] else -1
                        if dv != [-x for x in s["dir"]]:
                            ev(f"game.setDir({dv[0]},{dv[1]},{dv[2]})"); break
                ev("game.step()"); t = ev("game.state()")
                if not t["alive"]: break
                if t["score"] == s["score"] + 1:
                    ate = len(t["snake"]) == len(s["snake"]) + 1
                    nospawn = t["food"] not in t["snake"]
                    break
            R["R4"] = bool(ate and nospawn)
            # determinism
            f1 = ev("(game.reset(7), game.state().food)"); f2 = ev("(game.reset(7), game.state().food)")
            R["R8"] = R["R8"] and f1 == f2 and paused
            # R5 wall death + restart via key
            ev("game.reset(5)"); dead = False
            for _ in range(15):
                ev("game.step()")
                if not ev("game.state().alive"): dead = True; break
            pg.keyboard.press("r"); pg.wait_for_timeout(100); after = ev("game.state()")
            R["R5"] = bool(dead and after["alive"] and len(after["snake"]) == 3)
            # R6 score + game over visible text
            ev("game.reset(5)")
            for _ in range(15): ev("game.step()")
            pg.wait_for_timeout(200)
            txt = (ev("document.body.innerText") or "").lower()
            R["R6"] = ("score" in txt) and any(w in txt for w in ["game over", "gameover", "you died", "crashed"])
        else:
            for k in ["R1", "R2", "R3", "R4", "R5", "R6"]: R[k] = False
        # R7/R9 rendering: webgl context + non-blank + drag changes pixels
        ev("game && game.reset && (game.reset(1), game.start && game.start())")
        info = ev("""(()=>{const c=[...document.querySelectorAll('canvas')].sort((a,b)=>b.width*b.height-a.width*a.height)[0];
          if(!c) return null; const r=c.getBoundingClientRect(); return {x:r.x,y:r.y,w:r.width,h:r.height,
          gl: !!(c.getContext('webgl2')||c.getContext('webgl')) || c.__gl===true}})()""")
        shots = pathlib.Path(ws).parent
        if info and info["w"] > 50:
            ev("game.reset(1)"); pg.wait_for_timeout(300)
            a = pg.screenshot(path=str(shots / "snake3d-a.png"))
            cx, cy = info["x"] + info["w"] / 2, info["y"] + info["h"] / 2
            pg.mouse.move(cx, cy); pg.mouse.down(); pg.mouse.move(cx + 220, cy + 60, steps=12); pg.mouse.up(); pg.wait_for_timeout(300)
            bshot = pg.screenshot(path=str(shots / "snake3d-b.png"))
            from hashlib import md5
            # non-blank: count distinct colors in a canvas grab
            from PIL import Image; import io
            im = Image.open(io.BytesIO(a)).convert("RGB").crop((int(info["x"]), int(info["y"]), int(info["x"] + info["w"]), int(info["y"] + info["h"]))).resize((64, 48))
            nonblank = len({(r >> 4, g >> 4, bb >> 4) for r, g, bb in im.getdata()})
            R["R7"] = md5(a).hexdigest() != md5(bshot).hexdigest()
            R["R9"] = bool(info["gl"]) and (nonblank or 0) > 3 and not res["errors"] and not res["requests"]
            res["distinct_colors"] = nonblank
        else:
            R["R7"] = False; R["R9"] = False
        b.close()
    R = {k: bool(R.get(k)) for k in [f"R{i}" for i in range(1, 10)]}
    return {"requirements": R, "met": sum(R.values()), "total": 9, "console_errors": res["errors"][:5], "external_requests": res["requests"][:5],
            "distinct_colors": res.get("distinct_colors")}

if __name__ == "__main__":
    print(json.dumps(grade(sys.argv[1])))
