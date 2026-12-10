You are designing and writing ONE self-contained HTML article page for the blog "Beyond AI" (author: Idan Shimon).

TITLE: Is 2027 finally ready for local models?
SUBTITLE (dek): One open model on one rented GPU against three frontier models, the same coding jobs, two harnesses, every number measured.
BYLINE: by Idan Shimon · December 2026   (nothing more in the byline)

HARD RULES (breaking any = rejected)
1. Use ONLY the facts in this brief and in FACTS_JSON below. Invent no numbers, no quotes, no benchmarks, no prices. If you compute a ratio, compute it from these numbers and round sensibly.
2. No em-dashes anywhere. No words: seamless, empower, unlock, journey, leverage, game-changer, revolutionize, delve. No "wow". No self-certifying lines ("every claim is grounded..."). Do not narrate the article.
3. Plain English, short sentences. The author is a non-native English speaker who wants plain words, no idioms.
4. Single file: inline CSS and inline SVG only. No external fonts, no CDN, no images, no external JS. A small amount of inline vanilla JS is allowed ONLY for a light/dark toggle and a harness tab switch on the results table; the page must be fully readable with JS off (all content visible by default).
5. Light theme by default, dark toggle. Brand: body serif (Georgia, "Charter", "Iowan Old Style", serif) 17-18px, line-height 1.6; headings and UI in -apple-system, "Inter", "Helvetica Neue", sans-serif; code in ui-monospace, "SF Mono", Menlo. Primary accent #2d6a3e (forest green), text #1a1a1a on #fafafa, muted #666, border #e5e5e5, links #1a5e7a. Reading column max-width 720px; charts may go wider (up to 1040px).
6. Must be responsive down to 360px wide with no horizontal page scroll (tables may scroll inside their own container).
7. Include at the very top a small nav link: "← Beyond AI" with href="../". Include <link rel="icon" type="image/svg+xml" href="../assets/favicon.svg">.
8. Charts are inline SVG built from the numbers below (bars proportional to values; label every bar with its value). Use theme CSS variables so they work in dark mode.
9. Include the footer card exactly with this HTML (keep it):
   <div class="footer-card"><p>If this article was useful to you and you want to support more writing like it, you can <a href="https://github.com/sponsors/idanshimon">sponsor my work on GitHub</a>. 100% goes to me, no platform fees.</p><p class="back"><a href="../">&larr; More writing at Beyond AI</a></p></div>
10. Link the public repo as https://github.com/idanshimon/qwen4-bench (code, raw transcripts, graders, results).

STRUCTURE (H2 sections, in this order)
1. Lede (no heading): the question, and the short answer in two or three sentences. The answer: for well-specified coding tasks, a 35B open model on one rented A100 now passes the same hidden tests as the frontier models, at about a third of the marginal cost of Opus 5.5. It is slower, it needed many more steps on the hard task, and running your own GPU brings real operational costs. So: ready for the inner loop with a human watching; not yet the default for unattended work.
2. "What we ran" : models, hardware, harnesses (cards or a compact table).
3. "The four jobs" : build (3 features, 12 requirements), fix (4 planted bugs), test (write a suite; scored by 9 mutants), hard (IntervalSet, 9 hidden tests incl. 300 randomized comparisons and a speed test).
4. "Quality" : results table per harness (tabs: Minimal harness / GitHub Copilot CLI; with JS off both tables show stacked). Highlight the three non-perfect cells.
5. "Time" : chart of total wall time per run (both harnesses), plus per-feature time for the build task.
6. "Cost" : chart of total cost per run. Then a short subsection "Marginal cost vs the GPU bill" explaining the difference with the numbers below.
7. "Where the local model struggled" : hard task step counts, the Copilot CLI speed-test failure, the cold start, the mid-run deallocation.
8. "Harness matters" : same model, two harnesses: Copilot CLI added cost (about 15k tokens of tool definitions per request) and changed time; Neon xhigh failure only in the minimal harness; Qwen speed-test failure only in Copilot CLI.
9. "What this benchmark does not tell you" : limitations (below).
10. "So, is 2027 ready?" : the answer, concrete, with when to use local and when not.
11. "How we measured" : methodology in a compact list.
Then the footer card.

FACTS (verified; all runs executed 2026-12-10 between 05:14 and 06:11 UTC)

Models
- Qwen4-35B-A3B, original weights from Qwen, GGUF Q4_K_M conversion by ggml-org (the llama.cpp project), pinned revision a13293c, SHA-256 of all three files matched the published hashes. Mixture-of-experts: 35B total, about 3B active per token. Served by llama.cpp server (CUDA container), 262,144 context, all layers on GPU. Reasoning: the model's chat template supports off/low/high/xhigh; we set high (which is also the template default).
- Claude Opus 5.5: run twice, at default reasoning (the Copilot CLI default for this model is medium) and with a 16k thinking budget ("high").
- GPT-6.2 Sol: reasoning effort high.
- Gemini 4 Neon: reasoning effort high and xhigh.
- All frontier models were called through the GitHub Copilot API.

Hardware
- Azure NC24ads_A100_v4: 1x NVIDIA A100 80GB, 24 vCPU, 220 GB RAM, Spot pricing, Sweden Central.
- Live Azure retail price at run time: Spot $1.031/hour; pay-as-you-go $4.775/hour.
- Private access over Tailscale, no public IP.

Harnesses
- Minimal harness (bench.py, about 200 lines of Python): one fixed 3-sentence system prompt, three tools (bash, write_file, read_file), cap 40 tool calls per turn, fresh workspace per task, nothing else in context. The turn ends when the model stops calling tools; no nudging, no hidden retries.
- GitHub Copilot CLI 1.0.124: the real product agent. Clean per task: brand-new empty Copilot home directory (no user config, MCP servers, skills, plugins, memories), custom instructions off (AGENTS.md and similar files not loaded), built-in MCP servers off, memory off, fresh scratch workspace per task. The 3 build features continue one Copilot session. Qwen ran inside Copilot CLI through its bring-your-own-model provider setting, pointed at our llama.cpp server.

Tasks and graders (graders are hidden from the models)
- build: a JSON key-value store in 3 feature turns. F1 core (R1-R5: set/get, delete, sorted prefix keys, persistence, atomic writes), F2 expiry (R6-R8: ttl, injected clock, purge), F3 command line (R9-R12). 12 hidden tests, one per requirement, plus "are the model's own tests green at the end".
- fix: a small text module with 4 planted bugs and failing tests; the model may not edit tests. 12 hidden tests.
- test: write a pytest suite for a correct money module; score = suite passes on the real code, then how many of 9 hand-made broken versions (mutants) it catches.
- hard: an IntervalSet with merge/split, set operations, gaps, and an O(log n) requirement. 9 hidden tests including 300 randomized comparisons with a brute-force model and a speed test (40,000 intervals within 6 seconds).

Cost method
- Frontier models: the Copilot API reports usage in nano AI units per request; converted at $0.01 per AI unit (GitHub AI credit list rate; stated assumption).
- Qwen marginal cost: seconds of model work x Spot $1.031/hour. Tokens are free on your own GPU.
- Qwen session cost (the real GPU bill for this benchmark): the VM was up about 57 minutes in total (05:11-05:47 and 05:51-06:12 UTC) = about $0.98 at Spot, which covered BOTH Qwen runs plus all waiting, loading and the restart. At pay-as-you-go the same 57 minutes would be about $4.54.

Key results (from FACTS_JSON; minimal harness unless noted)
- Every model scored 12/12 on build requirements, 12/12 on fix, and caught 9/9 mutants on test, in both harnesses, with these exceptions:
  a) Opus 5.5 at default reasoning (minimal harness) met all 12 hidden requirements, but ended the CLI feature turn with one of its own tests failing: it wrote "I'll have main look up time.time at call time" and stopped without making the change. With high reasoning, its own tests were green.
  b) Gemini 4 Neon xhigh (minimal harness) on the hard task: its third request spent all 32,000 output tokens on reasoning and never wrote the file. Score 0/9. The same model at xhigh inside Copilot CLI passed 9/9 (610 s, the slowest run in the benchmark).
  c) Qwen4 inside Copilot CLI on the hard task: 8/9, it failed the speed test (R8). Its own tests were green. In the minimal harness Qwen passed 9/9.
- Qwen on the hard task needed 28 requests and 27 tool calls (312 s) in the minimal harness and 22 model calls / 25 tool calls (334 s) in Copilot CLI. Opus 5.5 high needed 4 requests / 3 tool calls (40 s). GPT-6.2 Sol high: 4 requests / 5 tool calls (66 s).
- Totals, minimal harness (time, cost, mean quality over 4 tasks):
  Opus 5.5 default 138 s, $0.42, 100%
  Opus 5.5 high 137 s, $0.42, 100%
  GPT-6.2 Sol high 166 s, $0.27, 100%
  Gemini 4 Neon high 726 s, $1.47, 100%
  Gemini 4 Neon xhigh 1149 s, $2.28, 75%
  Qwen4 Q4 high 485 s, $0.14 marginal, 100%
- Totals, GitHub Copilot CLI:
  Opus 5.5 default 232 s, $1.02, 100%
  Opus 5.5 high 271 s, $1.14, 100%
  GPT-6.2 Sol high 206 s, $0.43, 100%
  Gemini 4 Neon high 906 s, $2.06, 100%
  Gemini 4 Neon xhigh 1284 s, $3.09, 100%
  Qwen4 Q4 high 496 s, $0.14 marginal, 97% (8/9 on hard)
- On the easy three tasks Qwen was close to frontier speed: build 106 s (Opus high 67 s, GPT-6.2 Sol 69 s, Neon high 345 s), fix 18 s, test 49 s. Qwen generation speed on this GPU: about 108 tokens/second.
- Copilot CLI costs more than the minimal harness for the same model and task (for Opus high, $1.14 vs $0.42 total) because each request carries the agent's tool definitions (about 15k tokens) and system prompt.
- Test suites written: Qwen wrote the most tests on the test task (34 in the minimal harness); GPT-6.2 Sol wrote 8; all caught 9/9 mutants.

Operations (the part a cloud API hides)
- Cold start: after the VM was started, the first model (a 60 GB Q8 community build) never finished loading in 25 minutes because the Azure disk reads were slow right after starting (about 16 MB/s, later 100 MB/s with parallel reads). We switched to the original Q4 file, which loaded in 83 seconds once it was in memory. The Q8 build was not benchmarked.
- At 05:46 UTC the VM was deallocated by the platform, not by us (consistent with a Spot eviction). One Qwen run (Copilot CLI, test task) died with "server is shutting down". We restarted the VM (ready again after about 8 minutes) and re-ran that task; the failed attempt is kept in the repo as an incident record.
- After the benchmark the VM was deallocated and read back as deallocated. The disk still costs money while stopped.

Limitations (say them plainly)
- One run per model per task. No repeats, so no variance numbers. Small differences in time are noise.
- The tasks are small, well-specified Python jobs. Most models scored 100%, so this benchmark cannot rank the frontier models against each other on quality. It does show whether a local model clears the same bar.
- Cost per AI unit is an assumption ($0.01). Spot price changes over time.
- The frontier models ran in parallel with each other; Qwen ran alone on its GPU.
- A100 Spot capacity can be taken away at any time, as happened here.

FACTS_JSON (per run, per task, per feature; cost_usd and wall_s are measured; prompt/completion tokens are 0 for Copilot CLI runs because the CLI reports AI units, not tokens):
{{FACTS_JSON}}

Return ONLY the complete HTML document, starting with <!doctype html>.
