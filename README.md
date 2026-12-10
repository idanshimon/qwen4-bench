<h1 align="center">qwen4-bench</h1>

<p align="center"><b>Is 2027 finally ready for local models?</b><br>
An open 35B model on one rented A100 runs the same coding jobs as Claude Opus 5.5, GPT-6.2 Sol and Gemini 4 Neon. The jobs run in two harnesses, each task starts in a clean session, and every number below was measured.</p>

<p align="center">
<a href="https://idanshimon.github.io/local-models-2027/">Read the article</a> ·
<a href="#results">Results</a> ·
<a href="#what-we-measured">What we measured</a> ·
<a href="#reproduce">Reproduce</a>
</p>

---

## The short answer

For small, well-specified coding tasks, yes. The original **Qwen4-35B-A3B** weights, quantized to Q4 and served by llama.cpp on one A100, passed every hidden test in the minimal harness: 3 build features, a bug fix, a test-writing task and a harder data-structure task. Its marginal cost was **$0.14**, against **$0.42** for Opus 5.5. It was about **3.5x slower** than Opus. On the hard task it needed **28 requests** where Opus needed 4. Inside GitHub Copilot CLI it failed the speed requirement once. Running our own GPU also cost us a 25-minute cold start and a platform deallocation in the middle of the run.

**Use local for the inner loop, with a human watching. It is not yet the default for unattended work.**

## Results

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/time-dark.svg">
  <img alt="Total time per run" src="docs/assets/time-light.svg" width="100%">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/cost-dark.svg">
  <img alt="Total cost per run" src="docs/assets/cost-light.svg" width="100%">
</picture>

### Minimal harness (`bench.py`)

| Model | Reasoning | Build (12 req) | Fix (12) | Test (9 mutants) | Hard (9) | Time | Cost |
|---|---|---|---|---|---|---|---|
| **Qwen4-35B-A3B Q4, local A100** | high | 12/12 · 106 s | 12/12 · 18 s | 34 tests, 9/9 · 49 s | **9/9** · 312 s, 28 requests | 485 s | **$0.14** |
| Opus 5.5 | default | 12/12, own test left red · 64 s | 12/12 · 7 s | 15 tests, 9/9 · 26 s | 9/9 · 42 s | 138 s | $0.42 |
| Opus 5.5 | high (16k thinking) | 12/12 · 67 s | 12/12 · 7 s | 11 tests, 9/9 · 23 s | 9/9 · 40 s | 137 s | $0.42 |
| GPT-6.2 Sol | high | 12/12 · 69 s | 12/12 · 12 s | 8 tests, 9/9 · 20 s | 9/9 · 66 s | 166 s | $0.27 |
| Gemini 4 Neon | high | 12/12 · 345 s | 12/12 · 40 s | 17 tests, 9/9 · 94 s | 9/9 · 247 s | 726 s | $1.47 |
| Gemini 4 Neon | xhigh | 12/12 · 531 s | 12/12 · 79 s | 25 tests, 9/9 | **0/9**: spent 32k tokens thinking and wrote no file | 1149 s | $2.28 |

### GitHub Copilot CLI 1.0.124 (clean home, no instructions, no MCP)

| Model | Reasoning | Build | Fix | Test | Hard | Time | Cost |
|---|---|---|---|---|---|---|---|
| **Qwen4-35B-A3B Q4, local A100** (BYOK) | high | 12/12 | 12/12 | 22 tests, 9/9 | **8/9**: failed the speed test | 496 s | **$0.14** |
| Opus 5.5 | CLI default (medium) | 12/12 | 12/12 | 23 tests, 9/9 | 9/9 | 232 s | $1.02 |
| Opus 5.5 | high | 12/12 | 12/12 | 32 tests, 9/9 | 9/9 | 271 s | $1.14 |
| GPT-6.2 Sol | high | 12/12 | 12/12 | 8 tests, 9/9 | 9/9 | 206 s | $0.43 |
| Gemini 4 Neon | high | 12/12 | 12/12 | 23 tests, 9/9 | 9/9 | 906 s | $2.06 |
| Gemini 4 Neon | xhigh | 12/12 | 12/12 | 20 tests, 9/9 | 9/9 · 610 s | 1284 s | $3.09 |

Times, costs, tokens and step counts per feature are in [`results/summary.md`](results/summary.md) and [`results/summary.json`](results/summary.json). Every run keeps its transcript and the final workspace under `results/<run>/<task>/`.

## What we measured

| Measure | How |
|---|---|
| **Time per feature** | Wall seconds for each user turn, including tool execution. The build task has 3 turns (F1 core, F2 expiry, F3 CLI). |
| **Time per task** | Sum of the task's turns. |
| **Tokens** | Prompt, completion, cached and reasoning tokens per request as reported by the server (minimal harness). Copilot CLI reports AI units instead of tokens. |
| **Cost per task / feature** | Frontier: Copilot-reported nano AI units, converted at $0.01 per AI unit (assumption). Qwen: seconds of model work x live Azure Spot price ($1.031/h, NC24ads_A100_v4, Sweden Central). |
| **Quality** | Hidden graders that the model never sees (below). |
| **Requirements** | One hidden test per numbered requirement in the build task (R1-R12). |
| **Reasoning level** | Recorded in every `run.json`, along with the exact parameter we sent. |
| **Steps** | Requests and tool calls per turn. |

### The four tasks ([`tasks.yaml`](tasks.yaml))

| Task | What the model gets | Hidden grader |
|---|---|---|
| **build** | Empty folder. Build a JSON key-value store in 3 feature turns of one session. | 12 tests, one per requirement, plus "are the model's own tests green". |
| **fix** | `textutils.py` with 4 planted bugs and failing tests. The tests must not be edited. | 12 tests, including 4 new bad-input cases. The test file must be unchanged. |
| **test** | A correct `money.py`. Write the tests. | The suite must pass on the real code, then catch 9 hand-made mutants. |
| **hard** | Empty folder. `IntervalSet` with merge/split, set operations, gaps and an O(log n) requirement. | 9 tests, including 300 randomized comparisons against brute force and a speed test. |

### Clean sessions

- **Minimal harness:** a fresh workspace and a fresh message history per task, one 3-sentence system prompt and 3 tools (`bash`, `write_file`, `read_file`). The cap is 40 tool calls per turn. A turn ends when the model stops calling tools; there is no nudging and there are no hidden retries.
- **Copilot CLI:** a brand-new empty `COPILOT_HOME` per task (no user config, MCP servers, skills, plugins or memories), `--no-custom-instructions`, `--disable-builtin-mcps`, memory off, fresh workspace. Build features continue one session via `--resume`. Qwen runs through Copilot's bring-your-own-model provider, pointed at our llama.cpp server.

## The local setup

| | |
|---|---|
| Model | `Qwen/Qwen4-35B-A3B`, GGUF Q4_K_M by ggml-org, revision `a13293c`. SHA-256 of all 3 files verified. |
| Server | llama.cpp `server-cuda`, context 262,144, all layers on GPU, flash attention, `--jinja` |
| Reasoning | Chat-template `reasoning_effort=high` (the template supports off/low/high/xhigh) |
| GPU | Azure NC24ads_A100_v4: 1x A100 80GB, Spot, Sweden Central, private over Tailscale |
| GPU bill for the whole benchmark | VM up about 57 minutes ≈ **$0.98** at Spot (≈ $4.54 at pay-as-you-go) |

**Operations log.** A 60 GB Q8 community build never finished loading in 25 minutes (cold managed disk), so we benchmarked the original Q4 instead. At 05:46 UTC the platform deallocated the VM in the middle of a run. That attempt is kept in [`results/_incidents/`](results/_incidents/), and the task was re-run after a restart.

## What this does not tell you

- One run per model per task. There are no repeats and no variance numbers.
- Small, well-specified Python tasks. Most models hit 100%, so this does not rank the frontier models against each other.
- $0.01 per AI unit is an assumption, and Spot prices change.
- The frontier runs ran in parallel with each other, while Qwen had its GPU to itself.
- The Copilot CLI scratch folders sat inside an unrelated git working tree. Copilot detected that repository's name, but no instruction files were loaded (`--no-custom-instructions`), and the model saw only the task folder.

## Reproduce

```bash
uv venv .venv -p 3.12 && uv pip install -p .venv pytest requests pyyaml
# minimal harness
QWEN_BASE_URL=http://<your-llama-server>:8080/v1 QWEN_KEY_COMMAND='cat ~/.qwen-key' \
  .venv/bin/python bench.py qwen4-origq4-high build fix test hard
.venv/bin/python bench.py opus55-high            # GitHub Copilot API via `gh auth token`
# GitHub Copilot CLI harness
.venv/bin/python copilot_bench.py cp-opus55-high
# grade any workspace, aggregate, chart
.venv/bin/python grader/grade.py hard results/<run>/hard/workspace
.venv/bin/python aggregate.py && .venv/bin/python charts.py
```

The benchmark contract is in [`openspec/specs/benchmark/spec.md`](openspec/specs/benchmark/spec.md). `reference/` holds the solutions used to check that the graders accept a correct answer.

## License

Code: MIT. Results and article text: CC-BY 4.0.
