from playwright.sync_api import sync_playwright
import os
with sync_playwright() as p:
    b=p.chromium.launch();pg=b.new_page();pg.goto("file://"+os.path.abspath("index.html"))
    print(pg.evaluate("""()=>{game.reset(7);let out=[];for(let k=0;k<3;k++){let s=game.state(),f=s.food,h=s.snake[0];
    for(let ax of [1,0,2]){while(game.state().snake[0][ax]!=f[ax]){let d=[0,0,0];d[ax]=f[ax]>game.state().snake[0][ax]?1:-1;game.setDir(...d);game.step();if(!game.state().alive)return 'died';}}
    let t=game.state();out.push([t.score,t.snake.length,t.snake.some(c=>c+''==t.food+'')]);}return out}"""))
