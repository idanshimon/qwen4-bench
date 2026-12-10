# Spec: qwen4-bench coding benchmark

## Purpose
Compare a self-hosted open model (Qwen4-35B-A3B, Q8, llama.cpp on one A100 80GB spot VM)
with a frontier API model (Claude Opus 5.5) on the same small coding job, measuring
time, tokens, cost, quality and requirement coverage per task and per feature.

## Requirements

### R-CLEAN: clean session per task
- Every task starts from a fresh workspace copied from `fixtures/` (empty for build).
- The message history starts with ONE fixed system prompt. No memory, skills, repo
  instructions, prior turns or tool output from another task is carried in.
- Both models get identical system prompt, tool schemas (`bash`, `write_file`,
  `read_file`), prompts (`tasks.yaml`), step cap (40 tool calls / turn) and
  max_tokens (16384). Model-side defaults (temperature, thinking) are left as served.

### R-TASKS: three task types, frozen
- build: three feature turns in one session — F1 core store (R1-R5), F2 TTL (R6-R8),
  F3 CLI (R9-R12).
- fix: four seeded bugs in `textutils.py`; tests must not be edited.
- test: write a pytest suite for a correct `money.py`.
- snake3d: build a playable 3D snake game in one index.html (WebGL from scratch, window.game test hook);
  graded in headless Chromium (9 requirements); a same-procedure gameplay screenshot per run.
- hard: build `IntervalSet` (merge/split, set ops, gaps, O(log n)) from an empty folder.
  Added after every model scored 100% on the first three, so the benchmark has headroom.

### R-HARNESS: two harnesses, both clean
- `bench.py`: minimal loop as described in R-CLEAN.
- `copilot_bench.py`: GitHub Copilot CLI in prompt mode with a brand-new empty
  COPILOT_HOME per task, `--no-custom-instructions`, `--disable-builtin-mcps`, memory off,
  `--output-format json`; the build turns continue one session with `--resume`.
  Self-hosted models run through Copilot's BYOK provider (`COPILOT_PROVIDER_BASE_URL`).
- Reasoning level is set explicitly per run and recorded; Copilot CLI default for Opus 5.5 is medium.

### R-MEASURE: what is recorded
- Per run: the reasoning level each model ran at (`reasoning` in run.json). Neither run
  sends a reasoning_effort; Qwen runs with thinking ON (template default), Opus at API default.
- Per request: reasoning tokens/chars when the server reports them, wall seconds, prompt/completion/cached tokens, reasoning chars,
  server timings (llama.cpp), Copilot `total_nano_aiu`.
- Per turn (= feature): wall seconds, requests, tool calls, step-cap hit.
- Per task: hidden-grader result.

### R-GRADE: hidden graders (never shown to the model)
- build: 12 hidden tests, one per requirement R1-R12; plus whether the model's own
  tests are green at the end.
- fix: 12 hidden tests (incl. 4 new bad-input cases) + tests-untouched check.
- test: suite green on the original, then mutation score against 9 hand-written mutants.
- hard: 9 hidden tests incl. 300 randomized brute-force comparisons and a 6-second speed test;
  a missing or non-importable module scores 0/9.
- Graders are validated against `reference/` solutions before any model run.

### R-COST: how cost is computed
- Self-hosted: wall seconds of model work x live Azure retail Spot rate for
  NC24ads_A100_v4 in swedencentral (queried at run time), stated with and without
  idle/boot time. Tokens are free on the VM.
- Opus: Copilot-reported `total_nano_aiu` (1e9 nano-AIU = 1 AIU), converted at
  $0.01 per AIU (assumption, stated) and cross-checked with the per-token rate card
  the API returns.

### R-OPS: VM lifecycle
- Start the VM only for the run, record boot-to-ready time, deallocate after and read
  back PowerState/deallocated.

## Scenarios
- GIVEN a model that ends a turn without tool calls while its own tests fail
  THEN the turn is recorded as finished and the grader reports `own_tests_green=false`
  (no hidden retries, no nudging).

- GIVEN the GPU host disappears mid-run (eviction/deallocation)
  THEN the failed attempt is kept under `results/_incidents/` (excluded from scoring) and the
  task is re-run from a clean session once the host is back.
- GIVEN a model exhausts max_tokens on reasoning and writes nothing
  THEN that is the result (0/N); no retry with a larger budget.
