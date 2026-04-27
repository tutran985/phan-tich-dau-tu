# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**phan-tich-dau-tu** is a single-agent Vietnamese stock analysis tool — Claude Opus 4.7 thinking + 17 tools + filesystem-based Agent Skills. It is the **v2 rewrite** of the multi-agent LangGraph predecessor at `../ai_investment_agent/` (which has its own CLAUDE.md and is **not** what this directory builds on). Target: ~5000 LOC (–80% vs v1), external Opus reviewer rubric ≥ 8.0/10 on 5 archetypes.

**Status (2026-04-27)**: skeleton committed. M1–M9 not yet implemented. Read [DESIGN.md](DESIGN.md) and [STRUCTURE.md](STRUCTURE.md) before touching code — they are the source-of-truth contract.

## Commands

```bash
# Setup
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env  # fill keys: ANTHROPIC_API_KEY, TAVILY_API_KEY, TELEGRAM_*, EMAIL_*

# Analyze 1 ticker (after M7)
python -m src.main FPT

# Tests (pytest)
pytest                                    # all M1-M7
pytest tests/test_schema.py -v            # single file
pytest tests/test_tools/test_reconciler.py::test_banking_skip_gm  # single test
pytest -m "not slow and not live"         # CI fast path
PHOENIX_LIVE_TEST=1 pytest tests/test_e2e.py  # live LLM e2e (gated)

# Lint + types
ruff check .
ruff format .
mypy src/

# Dev iterate (no API cost)
python scripts/replay_one.py STEEL_LIKE   # rerun agent from cached fixture
python scripts/refresh_fixtures.py        # regenerate Tier 1 cache for 5 archetypes
python scripts/inspect_report.py data/reports/<file>.json

# A/B vs ai_investment_agent v1 (M9)
python ab_test/run_ab.py                  # run both architectures on ticker_set.yml
python ab_test/reviewer.py                # blinded Opus reviewer scoring
python ab_test/compare.py                 # diff metrics → comparison_<date>.md
```

## Architecture

**Pattern (Anthropic taxonomy)**: workflow + prompt chaining + tool use + forced structured output. **Not** autonomous agent, **not** multi-agent, **not** orchestrator-workers.

```
src/main.analyze(ticker)
  ├─ Phase 0  ingest.fetch_all(ticker) → DataPack
  │           Python ThreadPoolExecutor, 10 Tier 1 tools parallel, NO LLM
  │           Tool fail → raise PhaseZeroError + exit (no retry, no fallback)
  ├─ Phase 1  agent.synthesize(ticker, data_pack) → FinalReport
  │           Opus 4.7 thinking, max 15 turns
  │           DataPack injected as 1 markdown user msg (~25k tokens) turn 1
  │           Discretionary Tier 2/3 tools + read_skill on demand
  │           Loop ends when LLM calls submit_report (forced final tool)
  └─ Post     validate (Pydantic) → disclosure (8 fields) → save JSON → notify
              Deterministic, NO LLM
```

### Key invariants

- **No silent retry / no fallback** (DESIGN §4.3, Q21). Phase 0 tool fail → `PhaseZeroError` and kill. Phase 1 Anthropic API fail → raise and kill. Schema invalid → raise. User reruns manually. Do **not** add Sonnet fallback, ABSTAIN bypass, or retry loops.
- **Phase 0 = coverage guarantee**. The 10 Tier 1 tools are pre-fetched deterministically because "không thiếu chỉ số nào" is a hard requirement; LLM-driven discretionary fetch can skip and miss red flags.
- **Tools are single-intent**. No tool overlaps another's scope. Bloated tool-set is failure mode #1 (DESIGN §1.2).
- **Each tool returns `ToolResult(narrative, data, source, fetched_at)`**. LLM sees only `narrative` (Vietnamese, with `(Nguồn: X)` attribution). `data` is for audit + post-pipeline + replay tests.
- **Cost cap**: `COST_CAP_PER_TICKER_USD = 3.0` hard stop. Average expected ~$1.5–2.0/ticker (Opus 4.7 thinking + 8k thinking budget). Cap exists to kill runaway loops.

### Tool tiers (17 total)

| Tier | When | Tools |
|---|---|---|
| **Tier 1** (Phase 0, parallel pre-fetch, mandatory) | All runs | fundamental, reconciled_metrics, quality_scores, technical, peers, consensus, news, macro, money_flow, shareholders |
| **Tier 2** (Phase 1, LLM-discretionary) | Context-dependent | financial_statements, commodity, policy_news, events |
| **Tier 3** (Phase 1, deterministic compute) | On demand | compute_position_sizing, read_skill |
| **Final** | Ends loop | submit_report (forced, schema = `FinalReport`) |

Critical Tier 1 tools (fail = early ABSTAIN): fundamental, reconciled_metrics, technical, peers, news, macro. Non-critical: quality_scores, consensus, money_flow, shareholders (fail → narrative `[KHÔNG LẤY ĐƯỢC]`, LLM aware).

### Skills (filesystem progressive disclosure)

`skills/analysis-discipline/SKILL.md` is auto-loaded (core "Kỷ Luật Thép"). Lens files (`lens-financial.md`, `lens-fraud.md`, …) and `industry-thesis/<bucket>.md` (steel, bank, tech, consumer-food, real-estate, oil-gas, retail, securities, generic) are loaded on demand via the `read_skill` tool. Industry bucket is detected from `get_peers` industry_level2/3 output.

When this project deploys to Claude.ai/Claude Code later, swap `read_skill` for the Anthropic Skills SDK; keep the file layout identical so migration is mechanical.

### `FinalReport` schema (`src/schema.py`)

Pydantic model. Validators are deliberately **few** — only 2 hard invariants (DESIGN §3):

1. `check_zones_monotonic`: for action=BUY, `stop_loss < buy_zone_low ≤ buy_zone_high < sell_target`.
2. `check_components_sum`: `sum(risk.components.score) == risk.risk_score ± 2`.

Dropped from v1: CONF-01/02, RATE-01/02, TECH-01, SC-01/02 (those existed because v1 used cheaper/weaker LLMs in voter loops; Opus 4.7 thinking is coherent enough not to need them).

`valuation` and `scenarios` are `Optional` (None when action ∈ {AVOID, ABSTAIN}). DCF is **not** a separate tool — it's inline LLM reasoning over `reconciled_metrics + peers` (DCF assumptions need judgment, not pure compute; Q3).

## Vietnam-specific rules (do not violate)

- **VN comma format**: `"2,500"` = 2500 (3-digit thousand separator). `"15,2"` = 15.2 (decimal, 1–2 digits after comma). Never `replace(",", ".")` naively. Helper lives at `src/utils/vn_number.py`.
- **Banking sector reconciler**: auto-detect via `is_bank` flag from peer industry classification + 27-bank frozenset. For banks, **skip** GM, asset turnover, revenue-based metrics; use NIM, NPL, CAR, NII instead. Calling DuPont on a bank produces ~80% scale drift.
- **CPI distinction**: macro tool must distinguish `(headline)` vs `(core)`. NSO Vietnam is primary; FRED is fallback.
- **FDI distinction**: must distinguish `(đăng ký)` vs `(giải ngân)`.
- **Source attribution**: every number in any narrative needs `(Nguồn: X, ngày YYYY-MM-DD)`. The `analysis-discipline` skill enforces this; tools must produce it natively.
- **All user-facing output is Vietnamese.** Prompts, narratives, notifications, error messages → tiếng Việt. Code comments and identifiers can stay English.

## Conventions

- Imports: **absolute** (`from src.tools.reconciler import ...`), not relative.
- Tools never import other tools. Shared helpers live in `src/tools/_<name>.py` (underscore prefix): `_http`, `_result`, `_errors`, `_cache`, `_registry`.
- `src/post/*` must not import an LLM client — it is deterministic only.
- `submit_report` is defined in `src/agent.py` (not a separate tool file) because it is bound to `FinalReport` schema and the agent loop.
- Tool/file naming: `snake_case.py`, function `get_X` matching filename.
- Skill files: `kebab-case.md` with frontmatter `name:` + `description:`.

## Quy trình làm việc — review-from-day-1 (BẮT BUỘC)

Anh muốn review chi tiết từng phần code, **không vibe coding**. Áp dụng cho mọi milestone (M1 → M9):

1. **Chia nhỏ milestone thành sub-task**: trước khi viết code milestone nào, **đề xuất breakdown sub-task** (M1a, M1b, M1c, …). Mỗi sub-task review được trong 1 lần ngồi (≲150 LOC code + test). Đợi anh OK breakdown trước khi code.
2. **Dừng giữa sub-task để anh review**: sau mỗi sub-task, DỪNG và text `"M{n}{x} xong, anh review trước khi em sang M{n}{y}"`. CHỜ anh OK rồi mới làm tiếp. Không bao giờ ship multiple sub-task trong 1 message khi anh chưa OK từng cái.
3. **Comment + docstring 100% tiếng Việt**: mọi `"""docstring"""`, `# comment`, error message inline (vd `raise ValueError("...")`) đều tiếng Việt. Tên hàm/biến/class/constant giữ English (snake_case/PascalCase/UPPER_SNAKE).
4. **Nếu sub-task >150 LOC**: tự chia nhỏ thêm thay vì commit hết một lần. Code ít, review kỹ.
5. **Giải thích mục đích trước/sau mỗi task hoặc plan** (BẮT BUỘC):
   - **Trước khi propose breakdown** (M{n}a/b/c…): viết 1 đoạn ngắn trả lời 4 câu — (a) **Làm gì?** (b) **Mục đích gì?** (c) **Kết quả được gì?** (d) **Tại sao chọn approach này?**
   - **Sau mỗi sub-task**: trong message "M{n}{x} xong, anh review" PHẢI có dòng "**Kết quả**: anh giờ làm được X mà trước M{n}{x} chưa làm được."
   - **Khi raise issue / question / decision** cho anh: PHẢI giải thích đầy đủ ngay lần đầu — (a) Vấn đề là gì? (b) Tại sao lại là vấn đề (concrete bug case + demo)? (c) 2-3 option fix với trade-off rõ? (d) Em đề xuất gì + lý do? **Không** flag issue 1-2 dòng rồi đợi anh hỏi lại "vấn đề là gì". Anh là leader bận, round-trip tốn thời gian.
   - **Khi anh hỏi mở** ("task này là gì", "tại sao làm", "không hiểu"): KHÔNG trả lời vội — viết lại có cấu trúc 4 câu hỏi trên + **demo concrete bắt buộc** (JSON mock, code snippet, ASCII diagram, table input/output, happy path + fail case).
   - **Khái niệm mới** (LOC, Pydantic validator, tool use, ...): giải thích bằng ngôn ngữ phổ thông + analogy + ví dụ. Không ném jargon thẳng.

**Lý do**: bài học từ v1 (`../ai_investment_agent/`) — phase 4-5 stack thêm layer mỗi cycle, code rác tích lũy nhanh hơn anh review nổi (self-runner -1.6pt vs Opus reviewer, cycle 2 regress -0.70pt). Workflow review-from-day-1 + giải-thích-mục-đích-trước là 2 phòng vệ chính cho v2.

## Testing

- 5 archetype fixtures under `tests/fixtures/`: `STEEL_LIKE` (HSG), `BANK_LIKE` (STB), `TECH_LIKE` (CMG), `CONGLOMERATE_LIKE` (GEX), `SMALL_CAP_LIKE` (DGW). Each holds cached Tier 1 tool outputs + ground-truth final report for replay tests.
- Replay tests (`tests/test_tools/`, `tests/test_agent_replay.py`) use cached fixtures → **no LLM cost** in CI.
- Property-based tests for schema invariants use Hypothesis (`tests/test_schema.py`).
- Live e2e is gated by `PHOENIX_LIVE_TEST=1`. Default CI run skips it.
- Markers: `live` (needs API), `slow` (>5s).

## Eval gates

- **Ship gate (M7)**: 5 archetypes run live → external Opus reviewer rubric (15 criteria, 0–10 each, see DESIGN §7.3) → AVG ≥ 8.0/10.
- **CI smoke**: lint + replay tests + schema property tests. Self-runner is **not** a ship gate (proven to lie by ~1.6pt vs external reviewer in v1).
- **A/B (M9)**: `ab_test/` runs v2 vs `../ai_investment_agent/` v1 on 15 tickers (5 archetypes × 3), blinded Opus reviewer. Decision rules in DESIGN §7.5.

## Milestone roadmap (DESIGN §11)

| M | Output | Status |
|---|---|---|
| M1 | `src/schema.py` + Hypothesis property tests | ⏳ skeleton |
| M2 | 10 Tier 1 tools + replay tests | ⏳ |
| M3 | `src/ingest.py` Phase 0 parallel + PhaseZeroError | ⏳ |
| M4 | 4 Tier 2 + 2 Tier 3 tools + skill markdown files | ⏳ |
| M5 | `src/agent.py` Phase 1 loop + system prompt | ⏳ |
| M6 | `src/post/*` validate/disclosure/save/notify | ⏳ |
| M7 | `src/main.py` + 5 archetype live + Opus reviewer ≥ 8.0/10 | ⏳ |
| M8 | (defer — cron) | — |
| M9 | `ab_test/` harness vs v1 | ⏳ |

Implement in milestone order. Do not skip ahead. Each milestone gets reviewed before the next starts.

## Out-of-scope (do not add without explicit ask)

LangGraph, multi-agent fan-out, voter/consistency-gate/CoVe retry loops, RAG-on-numbers, ChromaDB case retrieval (giai đoạn 2), Streamlit UI, auto-screener, scheduler, MCP server, live trading. See DESIGN §9 for full list and §12 for what's reserved for "giai đoạn 2" after v2 is stable ≥1 month.

## Documentation precedence

1. **[DESIGN.md](DESIGN.md)** — design contract. If code disagrees with DESIGN, fix the code (or update DESIGN first with explicit reason).
2. **[STRUCTURE.md](STRUCTURE.md)** — file tree + naming/import conventions.
3. **[README.md](README.md)** — user-facing quickstart.
4. `docs/` (ARCHITECTURE, ADDING_A_TOOL, ADDING_AN_INDUSTRY, TROUBLESHOOTING) — deferred, written after M7 ship.

## Relationship to `../ai_investment_agent/`

The sibling `ai_investment_agent/` is the **v1 multi-agent LangGraph** version (23.5k LOC, 13 nodes, DeepSeek + Gemini + Claude SC-02). It has its own `CLAUDE.md` at `/Users/tutran/work/phoenix/CLAUDE.md`. **Do not import from it, do not modify it from this project.** It is kept as a read-only A/B baseline (M9) until v2 ships, then archived.
