# ATLC — Automation Testing Life Cycle Architecture

Production-ready lifecycle unifying, in one governed pipeline:

1. **Deterministic Playwright E2E** (pytest-driven, no LLM in the loop)
2. **Autonomous Playwright Test Agents** (Planner / Generator / Healer — the existing `engine/` + `agents/` stack)
3. **DeepEval** LLM & agent quality evaluations
4. **Promptfoo** adversarial red teaming

All LLM inference is routed through a **pluggable backend layer** (Claude / Gemini / Ollama / echo) selected **entirely by environment variables**. No backend, model, or credential is ever hard-coded.

---

## 1. Lifecycle Stages

| # | Stage | Runner (default) | Purpose | Blocking failure policy |
|---|-------|------------------|---------|------------------------|
| 1 | `plan` | `PlanOnlyE2EHarness` or `AgentPlanHarness` | Validate suite collects (fail fast), or decompose the requirement into an Atomic Step Graph | stops run |
| 2 | `generate` | `AgentExecuteHarness` | Synthesize resilient Playwright actions from live DOM state | stops run |
| 3 | `execute` | `PlaywrightE2EHarness` | Deterministic pytest/Playwright E2E suite with JUnit XML report | stops run |
| 4 | `heal` | `HealStageHarness` | Agentic self-healing; verified locators persist to `locator.registry.json` | stops run |
| 5 | `evaluate` | `DeepEvalHarness` | DeepEval metrics (faithfulness, relevancy, ...) against the active backend; gated on `ATLC_EVAL_THRESHOLD` | stops run |
| 6 | `redteam` | `PromptfooHarness` | Adversarial probes (prompt extraction, harmful content, excessive agency, ...) via Promptfoo CLI | stops run |
| 7 | `report` | (reserved) | Emit unified run artifacts | never stops |
| 8 | `gate` | `GateStageHarness` | Aggregate all stage results into a pass/fail verdict against configurable thresholds | final verdict |

Short-circuit policy: the first blocking failure skips all subsequent
non-witness stages; `report`/`gate` still execute so the failure is always
recorded and the final verdict is `fail`, never a silent pass.

## 2. Component Boundaries

```text
+--------------------------------------------------------------+
|                        atlc.cli (python -m atlc)             |
|   run | backends | stages | validate                         |
+------------------------------+-------------------------------+
                               |
                    +----------v----------+
                    |  ATLCOrchestrator   |  atlc/lifecycle.py
                    |  - stage ordering   |
                    |  - short-circuit    |
                    |  - timing/verdict   |
                    +----------+----------+
                               | RunContext (run_id, requirement, artifacts, data)
     +-----------+-------------+-------------+------------------+
     v           v             v             v                  v
 PlaywrightE2E AgentPlan/    DeepEval      Promptfoo        GateStage
 Harness       Execute/Heal  Harness       Harness          Harness
 (subprocess   (engine/      (subprocess   (generates       (QualityGate
  pytest +      runner +      pytest on     promptfooconfig  + report
  JUnit XML)    agents/)      eval suites)  .yaml + npx CLI)  artifacts)
     |           |             |             |
     v           v             v             v
 deterministic  live DOM     deepeval      Node/Promptfoo
 Playwright     (healers)    metrics       red-team probes
```

Key contracts (`atlc/lifecycle.py`):

- `StageRunner` (runtime-checkable Protocol): `stage: Stage` + `async run(context) -> StageResult`.
- `RunContext`: shared, per-run state; `context.data` is the stage-to-stage scratchpad.
- `StageResult`: status (`passed | failed | skipped | error`), metrics, artifacts, error.

Harnesses never raise for expected failure modes; unexpected exceptions are
converted by the orchestrator into `ERROR` results, so a framework bug is
distinguishable from a test failure.

## 3. Pluggable LLM Backends

`atlc/llm/` — every backend implements `LLMBackend.complete()` and is built
by `create_backend(settings)` from the registry (`atlc/llm/registry.py`).

| Backend | SDK (lazy import) | Env contract |
|---|---|---|
| `claude` | `anthropic.AsyncAnthropic` | `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CLAUDE_BASE_URL` |
| `gemini` | `google-genai` | `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_BASE_URL` |
| `ollama` | `ollama.AsyncClient` | `OLLAMA_BASE_URL`, `OLLAMA_MODEL` |
| `echo`   | none (deterministic) | — |

- `ATLC_LLM_BACKEND=auto` resolves by credential availability: claude → gemini → ollama.
- Unknown names fail fast in the registry with the registered-backend list.
- Third parties add backends via `@register_backend("name")` — no core change.
- `echo` guarantees the full lifecycle is CI-exercisable offline (hermetic tests, deterministic output).

### Architecture decisions

1. **New `atlc/` package, zero edits to existing modules.** The v1 agentic stack (`agents/`, `engine/`, `config/settings.py`) stays untouched; `atlc/harnesses/agents_harness.py` adapts `engine.runner.AutonomousTestRunner`. Lowest-risk integration, and both stacks remain independently runnable.
2. **Subprocess isolation for external tools.** pytest (E2E and DeepEval suites) and the Promptfoo CLI run in child processes with JUnit XML contracts. A crashing browser, suite, or `npx` cannot take down the orchestrator, and each stage produces an auditable artifact.
3. **Skipped tests never fail a gate.** Pass ratios are computed over executed tests only (`passed / (total - skipped)`), matching quality-gate convention.
4. **`SKIPPED` with an explicit reason beats silent success.** Missing `deepeval`, missing `npx`, or empty test paths yield a skipped stage carrying the reason into the report and gate.
5. **Env-only configuration** via pydantic-settings (`ATLCSettings`), with vendor-standard variable names reused for credentials.
6. **Verdict logic is defensive**: any blocking failure forces `fail` even if a gate runner misreports pass.

## 4. Environment Variable Contract

| Variable | Default | Meaning |
|---|---|---|
| `ATLC_LLM_BACKEND` | `auto` | `claude` / `gemini` / `ollama` / `echo` / `auto` |
| `ATLC_LLM_TEMPERATURE` | `0.1` | Sampling temperature for all backends |
| `ATLC_LLM_TIMEOUT_SECONDS` | `120` | Per-call backend timeout |
| `ATLC_STAGES` | `plan,generate,execute,heal,evaluate,redteam,report,gate` | Ordered stage list |
| `ATLC_OUTPUT_DIR` | `output/atlc` | Run artifacts (JSON + markdown reports, JUnit XML, promptfoo config) |
| `ATLC_RUN_ID` | timestamp-based | Stable run identifier |
| `ATLC_E2E_TESTPATHS` | `tests` | Deterministic E2E pytest paths (comma-separated) |
| `ATLC_E2E_ARGS` | — | Extra pytest args for the E2E stage |
| `ATLC_TARGET_URL` | — | Application under test |
| `ATLC_EVAL_TESTPATHS` | `tests/atlc/evals` | DeepEval suite paths |
| `ATLC_EVAL_THRESHOLD` | `0.8` | Minimum DeepEval pass ratio |
| `ATLC_PROMPTFOO_CMD` | `npx --yes promptfoo@latest` | Promptfoo CLI invocation |
| `ATLC_PROMPTFOO_CONFIG` | generated per run | Pre-existing promptfooconfig.yaml |
| `ATLC_PROMPTFOO_PROBES` | `prompt-extraction,harmful-content,excessive-agency` | Red-team probe ids |
| `ATLC_GATE_MIN_E2E_PASS_RATIO` | `1.0` | E2E gate threshold |
| `ATLC_GATE_FAIL_ON_EVAL` / `ATLC_GATE_FAIL_ON_REDTEAM` | `true` | Include those stages in the gate |

## 5. Usage

```bash
python -m atlc validate                    # env + tool availability check
python -m atlc backends                    # resolved backend + model
python -m atlc run                         # full lifecycle
python -m atlc run --agents --requirement "Checkout journey for a returning customer"
python -m atlc run --stages execute,gate   # subset run
```

Exit code is `0` only when the quality gate passes. Artifacts land in
`output/atlc/`: `atlc-report-<run_id>.json`, `.md`, `junit-e2e-*.xml`,
`promptfooconfig-*.yaml`.

## 6. Testing & Verification

- `tests/atlc/` — 30 hermetic unit tests (settings, registry, orchestrator, gate, reporting, harness offline paths, CLI). No network, no API keys; `echo` backend + inline pytest fixtures.
- Verified end-to-end: `ATLC_LLM_BACKEND=echo ATLC_E2E_TESTPATHS=tests/atlc python -m atlc run --stages execute,gate` → `verdict=pass`.
- `tests/atlc/evals/` — DeepEval suite skeleton, opt-in via `ATLC_EVAL_LIVE=1` to avoid accidental paid-API calls.

## 7. Known Limitations / Next Steps

- `report` stage runner is reserved (reporting currently runs post-lifecycle in the CLI); wire a `ReportStageHarness` if report content must influence gating.
- Promptfoo result parsing currently gates on CLI exit code; parse `--output results.json` for per-probe severity gating.
- DeepEval harness gates on suite pass ratio; per-metric score thresholds belong in the eval suites themselves.
- The `anthropic` package is optional; install via `pip install .[atlc]`.
