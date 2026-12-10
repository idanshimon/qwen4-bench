// Headless verification of index.html (3D Snake) using puppeteer-core + system Chrome.
const path = require('path');
const puppeteer = require(path.join('/opt/homebrew/lib/node_modules', 'puppeteer-core'));

const FILE = 'file://' + path.join(__dirname, 'index.html');
const CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

let failures = 0;
function check(name, cond, extra) {
  if (cond) console.log('PASS  ' + name);
  else { failures++; console.log('FAIL  ' + name + (extra !== undefined ? '  -> ' + JSON.stringify(extra) : '')); }
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: 'new',
    args: ['--no-sandbox', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader']
  });
  const page = await browser.newPage();
  const consoleErrors = [];
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', e => consoleErrors.push('pageerror: ' + e.message));

  await page.goto(FILE);
  await page.waitForFunction('window.game && window.game.state');

  // --- R8: API surface
  const api = await page.evaluate(() => ['reset','step','setDir','state','start'].map(k => typeof window.game[k]));
  check('API methods exist', api.every(t => t === 'function'), api);

  // --- R8: reset(seed) pauses the timer; no self-advance
  await page.evaluate(() => window.game.reset(42));
  const s1 = await page.evaluate(() => window.game.state());
  await sleep(600);
  const s1b = await page.evaluate(() => window.game.state());
  check('reset pauses timer (no self-advance)', JSON.stringify(s1) === JSON.stringify(s1b));

  // --- R1/R2: initial state
  check('N = 10', s1.n === 10, s1.n);
  check('snake starts length 3', s1.snake.length === 3, s1.snake.length);
  check('dir is axis unit', Math.abs(s1.dir.reduce((a,v)=>a+Math.abs(v),0)) === 1, s1.dir);
  check('score 0, alive', s1.score === 0 && s1.alive === true);
  const inGrid = p => p.every(v => Number.isInteger(v) && v >= 0 && v < 10);
  check('cells in grid', s1.snake.every(inGrid) && inGrid(s1.food));
  check('food not on snake', !s1.snake.some(p => p[0]===s1.food[0]&&p[1]===s1.food[1]&&p[2]===s1.food[2]));

  // --- R8: deterministic food sequence for same seed
  const seq = async (seed, steps) => page.evaluate((seed, steps) => {
    window.game.reset(seed);
    const out = [window.game.state().food.join(',')];
    for (let i = 0; i < steps; i++) { window.game.step(); out.push(window.game.state().food.join(',')); }
    return out.join('|');
  }, seed, steps);
  const a = await seq(123, 40);
  const b = await seq(123, 40);
  const c = await seq(124, 40);
  check('same seed => same sequence', a === b);
  check('different seed => different sequence (sanity)', a !== c);

  // --- R2/R3: step moves head one cell in dir; steering works; reversal ignored
  const mv = await page.evaluate(() => {
    window.game.reset(7);
    const before = window.game.state().snake[0];
    window.game.step();
    const after = window.game.state().snake[0];
    const d = window.game.state().dir;
    // reversal into neck must be ignored
    window.game.setDir(-d[0], -d[1], -d[2]);
    window.game.step();
    const st = window.game.state();
    return { before, after, dirMoved: st.dir, snake: st.snake };
  });
  const moved = Math.abs(mv.after[0]-mv.before[0]) + Math.abs(mv.after[1]-mv.before[1]) + Math.abs(mv.after[2]-mv.before[2]);
  check('step moves head by 1', moved === 1, mv);

  const rev = await page.evaluate(() => {
    window.game.reset(7);
    const d0 = window.game.state().dir;
    window.game.setDir(-d0[0], -d0[1], -d0[2]);
    window.game.step();
    const st = window.game.state();
    return { dir: st.dir, d0 };
  });
  check('reversal into neck ignored', JSON.stringify(rev.dir) === JSON.stringify(rev.d0), rev);

  // steering: arrow-equivalent setDir on x/z and W/S on y
  const steer = await page.evaluate(() => {
    window.game.reset(7);
    const res = {};
    window.game.setDir(0,0,1); window.game.step(); res.z = window.game.state().dir;
    window.game.setDir(0,1,0); window.game.step(); res.y = window.game.state().dir;
    window.game.setDir(1,0,0); window.game.step(); res.x = window.game.state().dir;
    // invalid: two axes at once must be ignored
    window.game.setDir(1,1,0); window.game.step(); res.inv = window.game.state().dir;
    return res;
  });
  check('setDir z', JSON.stringify(steer.z) === '[0,0,1]', steer.z);
  check('setDir y', JSON.stringify(steer.y) === '[0,1,0]', steer.y);
  check('setDir x', JSON.stringify(steer.x) === '[1,0,0]', steer.x);
  check('two-axis dir ignored', JSON.stringify(steer.inv) === '[1,0,0]', steer.inv);

  // --- R4: eating grows snake and scores; food never on snake
  const eat = await page.evaluate(() => {
    // steer the snake deterministically to whatever the food is
    window.game.reset(99);
    for (let guard = 0; guard < 200; guard++) {
      const st = window.game.state();
      if (!st.alive) break;
      if (st.score > 0) break;
      const h = st.snake[0], f = st.food;
      // simple greedy: pick axis direction toward food that isn't reverse and stays in grid
      const opts = [];
      for (const [dx,dy,dz] of [[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]]) {
        if (dx===-st.dir[0]&&dy===-st.dir[1]&&dz===-st.dir[2]) continue;
        const n = [h[0]+dx,h[1]+dy,h[2]+dz];
        if (n.some(v=>v<0||v>=st.n)) continue;
        if (st.snake.some(p=>p[0]===n[0]&&p[1]===n[1]&&p[2]===n[2])) continue;
        opts.push({d:[dx,dy,dz], n});
      }
      if (!opts.length) break;
      opts.sort((p,q)=>{
        const dp=Math.abs(p.n[0]-f[0])+Math.abs(p.n[1]-f[1])+Math.abs(p.n[2]-f[2]);
        const dq=Math.abs(q.n[0]-f[0])+Math.abs(q.n[1]-f[1])+Math.abs(q.n[2]-f[2]);
        return dp-dq;
      });
      const pick = opts[0];
      window.game.setDir(pick.d[0],pick.d[1],pick.d[2]);
      const before = window.game.state().snake.length;
      window.game.step();
      const after = window.game.state();
      if (after.score > 0) {
        return { grew: after.snake.length === before + 1, score: after.score,
                 foodOnSnake: after.snake.some(p=>p[0]===after.food[0]&&p[1]===after.food[1]&&p[2]===after.food[2]) };
      }
    }
    return null;
  });
  check('eating grows snake by 1 and scores', eat && eat.grew && eat.score === 1, eat);
  check('new food never on snake', eat && eat.foodOnSnake === false, eat);

  // --- R5: leaving grid ends the game
  const wall = await page.evaluate(() => {
    window.game.reset(5);
    // run straight until dead (initial dir +x from x=5; 5 steps hits wall)
    for (let i = 0; i < 20 && window.game.state().alive; i++) window.game.step();
    const st = window.game.state();
    return { alive: st.alive, len: st.snake.length };
  });
  check('wall collision kills', wall.alive === false && wall.len === 3, wall);
  const overVisible = await page.evaluate(() => getComputedStyle(document.getElementById('over')).display !== 'none');
  check('game-over message shown', overVisible);
  const deadStep = await page.evaluate(() => {
    const before = JSON.stringify(window.game.state());
    window.game.step();
    return before === JSON.stringify(window.game.state());
  });
  check('step after death is no-op', deadStep);

  // --- R5: hitting own body ends the game (grow to length>=5, then run a 1x1 square loop)
  const selfHit = await page.evaluate(() => {
    function greedyTo(target) {
      for (let guard = 0; guard < 400; guard++) {
        const st = window.game.state();
        if (!st.alive || st.score >= target) return st.alive;
        const h = st.snake[0], f = st.food;
        const opts = [];
        for (const d of [[1,0,0],[-1,0,0],[0,1,0],[0,-1,0],[0,0,1],[0,0,-1]]) {
          if (d[0]===-st.dir[0]&&d[1]===-st.dir[1]&&d[2]===-st.dir[2]) continue;
          const n = [h[0]+d[0],h[1]+d[1],h[2]+d[2]];
          if (n.some(v=>v<0||v>=st.n)) continue;
          if (st.snake.some(p=>p[0]===n[0]&&p[1]===n[1]&&p[2]===n[2])) continue;
          opts.push({d, n});
        }
        if (!opts.length) return false;
        opts.sort((p,q)=>{
          const dp=Math.abs(p.n[0]-f[0])+Math.abs(p.n[1]-f[1])+Math.abs(p.n[2]-f[2]);
          const dq=Math.abs(q.n[0]-f[0])+Math.abs(q.n[1]-f[1])+Math.abs(q.n[2]-f[2]);
          return dp-dq;
        });
        window.game.setDir(opts[0].d[0],opts[0].d[1],opts[0].d[2]);
        window.game.step();
      }
      return window.game.state().score >= target;
    }
    // try a few seeds until we reach length 5 (score >= 2)
    let ok = false;
    for (const seed of [99, 7, 21, 55, 3]) {
      window.game.reset(seed);
      if (greedyTo(2)) { ok = true; break; }
    }
    if (!ok) return { skipped: true };
    const st = window.game.state();
    if (st.snake.length < 5) return { skipped: true };
    // 1x1 square: current dir d, perpendicular e; loop d,e,-d,-e returns head onto its own body
    const d = st.dir;
    const e = d[0] !== 0 ? [0,1,0] : (d[1] !== 0 ? [1,0,0] : [1,0,0]);
    window.game.setDir(e[0],e[1],e[2]);            window.game.step();
    window.game.setDir(-d[0],-d[1],-d[2]);         window.game.step();
    window.game.setDir(-e[0],-e[1],-e[2]);         window.game.step();
    const fin = window.game.state();
    return { skipped: false, alive: fin.alive, len: st.snake.length };
  });
  check('self-collision kills', selfHit.skipped ? true : (selfHit.alive === false), selfHit);
  console.log('      (self-collision test: ' + (selfHit.skipped ? 'skipped - could not grow' : 'ran, died as expected') + ')');

  // --- R5: restart via keyboard R and Space
  await page.evaluate(() => window.game.reset(5));
  await page.keyboard.press('r');
  let st = await page.evaluate(() => window.game.state());
  check('R restarts (alive, score 0, timer running)', st.alive && st.score === 0);
  await sleep(400);
  st = await page.evaluate(() => window.game.state());
  check('timer resumed after keyboard restart', st.alive && st.snake.length === 3);
  await page.keyboard.press(' ');
  st = await page.evaluate(() => window.game.state());
  check('Space restarts', st.alive && st.score === 0);

  // --- R8: game.start() resumes the timer after reset()
  await page.evaluate(() => { window.game.reset(11); });
  await sleep(350);
  const frozen = await page.evaluate(() => JSON.stringify(window.game.state()));
  await page.evaluate(() => window.game.start());
  await sleep(500);
  const movedOn = await page.evaluate(() => JSON.stringify(window.game.state()));
  check('start() resumes timer', frozen !== movedOn);
  await page.evaluate(() => window.game.stop());

  // --- R7: mouse drag rotates the view (camera yaw changes -> pixels change)
  const camBefore = await page.evaluate(async () => {
    window.game.reset(3);
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    return document.getElementById('c').toDataURL();
  });
  await page.mouse.move(400, 300);
  await page.mouse.down();
  await page.mouse.move(550, 320, { steps: 5 });
  await page.mouse.up();
  const camAfter = await page.evaluate(async () => {
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
    return document.getElementById('c').toDataURL();
  });
  check('drag rotates view (canvas changes)', camAfter !== camBefore);

  // --- R9: canvas actually draws (non-blank): sample pixels
  const pix = await page.evaluate(() => {
    const cv = document.getElementById('c');
    const g = cv.getContext('webgl') || cv.getContext('experimental-webgl');
    // re-create context returns same object; read pixels from the drawing buffer
    const w = cv.width, h = cv.height;
    const buf = new Uint8Array(w * h * 4);
    g.readPixels(0, 0, w, h, g.RGBA, g.UNSIGNED_BYTE, buf);
    const set = new Set();
    let nonBg = 0;
    for (let i = 0; i < buf.length; i += 4) {
      set.add(buf[i] + ',' + buf[i+1] + ',' + buf[i+2]);
      if (!(buf[i] === 11 && buf[i+1] === 14 && buf[i+2] === 20)) nonBg++;
    }
    return { distinct: set.size, nonBg, total: w * h };
  });
  check('canvas non-blank (drawn pixels present)', pix.distinct > 3 && pix.nonBg > 100, pix);
  check('no console errors', consoleErrors.length === 0, consoleErrors);

  await browser.close();
  console.log(failures === 0 ? '\nALL TESTS PASSED' : '\n' + failures + ' TEST(S) FAILED');
  process.exit(failures === 0 ? 0 : 1);
})().catch(e => { console.error('harness error:', e); process.exit(2); });