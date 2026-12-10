from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(args=["--use-gl=swiftshader","--enable-unsafe-swiftshader"]);pg=b.new_page()
    errs=[];pg.on("console",lambda m: m.type=="error" and errs.append(m.text));pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("file://"+__import__("os").path.abspath("index.html"));pg.wait_for_timeout(500)
    r=pg.evaluate("""()=>{game.reset(5);let a=game.state();game.reset(5);let b=game.state();
    let s0=JSON.stringify(game.state());return new Promise(res=>setTimeout(()=>{let s1=JSON.stringify(game.state());
    game.setDir(-1,0,0);let d=game.state().dir;game.step();let st=game.state();
    for(let i=0;i<10;i++)game.step();let over=game.state().alive;
    // eat test
    game.reset(3);let f=game.state().food,h=game.state().snake[0];
    res({same:JSON.stringify(a)==JSON.stringify(b),frozen:s0==s1,d,head:st.snake[0],over,txt:document.body.innerText})},600))}""")
    print(r)
    px=pg.evaluate("()=>{let c=document.getElementById('c'),g=c.getContext('webgl'),a=new Uint8Array(4*c.width*c.height);g.readPixels(0,0,c.width,c.height,g.RGBA,g.UNSIGNED_BYTE,a);let s=new Set();for(let i=0;i<a.length;i+=400)s.add(a[i]+','+a[i+1]);return s.size}")
    pg.wait_for_timeout(300);print(pg.evaluate("()=>[document.getElementById('c').width]"));print("colors",px,"errs",errs)
