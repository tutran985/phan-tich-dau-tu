# phan-tich-dau-tu — File Tree Skeleton

**Status**: Draft for review (chưa code)
**Companion**: [DESIGN.md](DESIGN.md) — đọc trước
**Last updated**: 2026-04-27

Tài liệu này liệt kê **mọi file** sẽ tồn tại trong project, kèm 1 dòng description. Không có logic Python — em chỉ commit file rỗng (hoặc khung) sau khi anh duyệt structure này.

**Tổng**: 5 directory chính + 1 ab_test (M9 defer) + skills/ + tests/ ≈ **~70 file**.

---

## Tree overview

```
phan-tich-dau-tu/
├── DESIGN.md                      # design contract (đã viết)
├── STRUCTURE.md                   # file tree này
├── README.md                      # quick start + usage
├── pyproject.toml                 # dependencies + Python module config
├── .env.example                   # env vars template (không commit .env)
├── .gitignore                     # ignore data/, logs/, .env, __pycache__
│
├── src/                           # source code (M1-M7)
│   ├── __init__.py
│   ├── main.py                    # entry point: python -m src.main TICKER
│   ├── config.py                  # settings (model, cost cap, paths, env)
│   ├── ingest.py                  # Phase 0: fetch_all(ticker) → DataPack
│   ├── agent.py                   # Phase 1: synthesize(ticker, data_pack) loop
│   ├── prompt.py                  # SYSTEM_PROMPT (VN, <200 dòng)
│   ├── schema.py                  # Pydantic FinalReport + sub-models
│   │
│   ├── tools/                     # 17 tool implementations
│   │   ├── __init__.py            # tool registry: TIER1, TIER2, TIER3, FINAL
│   │   ├── _http.py               # shared HTTP client (httpx) + retry/timeout
│   │   ├── _result.py             # ToolResult Pydantic model
│   │   ├── _errors.py             # PhaseZeroError, SchemaInvalidError, AgentMaxTurnsExceeded
│   │   ├── _cache.py              # tool output cache (key = tool×ticker×ngày)
│   │   ├── _registry.py           # decorator @tool + Anthropic spec generation
│   │   │
│   │   ├── fundamental.py         # Tier 1 #1 — get_fundamental (giá, market cap, sàn)
│   │   ├── reconciler.py          # Tier 1 #2 — get_reconciled_metrics (DuPont TTM banking-aware)
│   │   ├── quality_scores.py      # Tier 1 #3 — get_quality_scores (Piotroski/Beneish/Sloan/Altman)
│   │   ├── technical.py           # Tier 1 #4 — get_technical (MA/RSI/Bollinger/stage/zones/ATR)
│   │   ├── peers.py               # Tier 1 #5 — get_peers (industry classify + 5-10 peer + avg/median)
│   │   ├── consensus.py           # Tier 1 #6 — get_consensus (CTCK ratings + avg target)
│   │   ├── news.py                # Tier 1 #7 — get_news (Tavily + sentiment)
│   │   ├── macro.py               # Tier 1 #8 — get_macro (VN-Index breadth + CPI + FDI + rates + market_stage)
│   │   ├── money_flow.py          # Tier 1 #9 — get_money_flow (khối ngoại + tự doanh 60d)
│   │   ├── shareholders.py        # Tier 1 #10 — get_shareholders (major holders + insider)
│   │   │
│   │   ├── financial_statements.py # Tier 2 #11 — get_financial_statements (BCTC chi tiết theo quý)
│   │   ├── commodity.py           # Tier 2 #12 — get_commodity (HRC, Brent, gold, ...)
│   │   ├── policy_news.py         # Tier 2 #13 — get_policy_news (industry watchlist)
│   │   ├── events.py              # Tier 2 #14 — get_events (corporate events)
│   │   │
│   │   ├── position_sizing.py     # Tier 3 #15 — compute_position_sizing (ATR + R:R + Van Tharp)
│   │   └── skill_reader.py        # Tier 3 #16 — read_skill (load lens/industry md file)
│   │   # Note: #17 submit_report định nghĩa trong src/agent.py (forced final tool, gắn với FinalReport schema)
│   │
│   ├── post/                      # post-agent deterministic (no LLM)
│   │   ├── __init__.py
│   │   ├── validate.py            # Pydantic schema check + monotonic invariant
│   │   ├── disclosure.py          # build Disclosure block 8 fields
│   │   ├── save.py                # JSON report + state dump → data/reports/
│   │   └── notify.py              # Telegram + email render + send
│   │
│   └── utils/                     # cross-cutting helpers
│       ├── __init__.py
│       ├── cost_logger.py         # track token + $ per ticker, raise nếu vượt $3 cap
│       ├── vn_number.py           # parse "2,500"=2500 vs "15,2"=15.2 (VN format)
│       ├── citation.py            # regex check % số có "(Nguồn: X)"
│       └── format_pack.py         # DataPack → markdown user message (Q22)
│
├── skills/                        # Agent Skills (filesystem progressive disclosure)
│   ├── analysis-discipline/       # always loaded (core "Kỷ Luật Thép")
│   │   ├── SKILL.md               # Kỷ luật chung + lens index
│   │   ├── lens-financial.md      # CANSLIM C+A, DSO/DIO, DuPont rules
│   │   ├── lens-fraud.md          # Red flag #1 leadership, 4/4 criteria
│   │   ├── lens-quant.md          # 7-step Trend→Volume→Stage Minervini
│   │   ├── lens-news.md           # company + macro + sentiment template
│   │   ├── lens-macro.md          # CPI headline vs core, FDI đăng ký vs giải ngân
│   │   └── lens-risk.md           # 5-component scoring, bear mindset
│   │
│   └── industry-thesis/           # progressive load by industry
│       ├── SKILL.md               # routing + 9-bucket index + keyword map
│       ├── steel.md               # Thép: HRC, CBAM, capacity catalyst
│       ├── bank.md                # Ngân hàng: NIM, Basel, CAR, NPL, NII
│       ├── tech.md                # CNTT: SaaS, FX, license, vốn FII
│       ├── consumer-food.md       # Tiêu dùng-thực phẩm: margin, raw material, brand
│       ├── real-estate.md         # BĐS: backlog, presale, leverage, policy
│       ├── oil-gas.md             # Dầu khí: Brent linkage, refining margin
│       ├── retail.md              # Bán lẻ: SSSG, store ramp, consumer cycle
│       ├── securities.md          # CTCK: margin lending, brokerage fee, prop trading
│       └── generic.md             # fallback nếu industry không match 8 bucket
│
├── tests/                         # pytest, M1-M7 verify
│   ├── __init__.py
│   ├── conftest.py                # pytest fixtures + path setup
│   ├── archetypes.py              # 5 archetype dataclass: STEEL_LIKE, BANK_LIKE, TECH_LIKE, CONGLOMERATE_LIKE, SMALL_CAP_LIKE
│   │
│   ├── test_schema.py             # M1 — Hypothesis property tests (action × confidence × risk)
│   │
│   ├── fixtures/                  # cached tool outputs cho replay test (no LLM)
│   │   ├── STEEL_LIKE/            # HSG snapshot
│   │   │   ├── fundamental.json
│   │   │   ├── reconciled_metrics.json
│   │   │   ├── ... (10 Tier 1 tool output)
│   │   │   └── final_report.json  # ground-truth report cho replay
│   │   ├── BANK_LIKE/             # STB snapshot
│   │   ├── TECH_LIKE/             # CMG snapshot
│   │   ├── CONGLOMERATE_LIKE/     # GEX snapshot
│   │   └── SMALL_CAP_LIKE/        # DGW snapshot
│   │
│   ├── test_tools/                # M2 — replay test mỗi tool (cached fixture, no LLM)
│   │   ├── __init__.py
│   │   ├── test_fundamental.py
│   │   ├── test_reconciler.py     # banking-aware skip GM
│   │   ├── test_quality_scores.py # Piotroski 0-9 range, Beneish threshold
│   │   ├── test_technical.py      # MA/RSI/Bollinger sane
│   │   ├── test_peers.py          # peer count, industry classify
│   │   ├── test_consensus.py      # CTCK aggregate
│   │   ├── test_news.py           # Tavily sentiment parse
│   │   ├── test_macro.py          # NSO CPI core/headline distinction
│   │   ├── test_money_flow.py     # khối ngoại sign convention
│   │   ├── test_shareholders.py   # major holder threshold
│   │   ├── test_financial_statements.py
│   │   ├── test_commodity.py
│   │   ├── test_policy_news.py
│   │   ├── test_events.py
│   │   ├── test_position_sizing.py # ATR + R:R ≥ 2.5 invariant
│   │   └── test_skill_reader.py   # path validation, no escape
│   │
│   ├── test_ingest.py             # M3 — Phase 0 parallel + raise PhaseZeroError on tool fail
│   ├── test_agent_replay.py       # M5 — cached DataPack → agent → schema valid (mock LLM optional)
│   ├── test_post.py               # M6 — validate, disclosure, save, notify (mock SMTP)
│   └── test_e2e.py                # M7 — 1 archetype live (gated by env flag PHOENIX_LIVE_TEST=1)
│
├── ab_test/                       # M9 — A/B harness vs ai_investment_agent (defer)
│   ├── README.md                  # cách chạy A/B + interpret results
│   ├── run_ab.py                  # run v1 (multi-agent) + v2 (single-agent) on same ticker
│   ├── reviewer.py                # blinded Opus 4.7 reviewer chấm 15-tiêu-chí rubric
│   ├── compare.py                 # diff metrics + sinh comparison_<date>.md
│   ├── ticker_set.yml             # 5 archetype × 3 ticker = 15 ticker test set
│   └── results/                   # output dump (gitignored)
│       └── .gitkeep
│
├── scripts/                       # utility scripts
│   ├── replay_one.py              # chạy agent từ cached fixture (no API cost) — dev iterate prompt
│   ├── refresh_fixtures.py        # rerun Tier 1 ingest cho 5 archetype, lưu fixture mới
│   └── inspect_report.py          # pretty-print 1 report JSON (debug)
│
├── data/                          # runtime output (gitignored)
│   ├── reports/                   # final JSON reports per ticker
│   ├── cache/                     # tool output cache (per ticker × ngày)
│   └── logs/                      # cost log + agent.log
│
└── docs/                          # tài liệu nội bộ
    ├── ARCHITECTURE.md            # link DESIGN.md + giải thích pattern Anthropic taxonomy
    ├── ADDING_A_TOOL.md           # cách thêm 1 tool mới (Tier 1/2/3 routing)
    ├── ADDING_AN_INDUSTRY.md      # cách thêm 1 industry bucket vào skills/industry-thesis/
    └── TROUBLESHOOTING.md         # các lỗi phổ biến + cách fix
```

---

## Phân tích theo milestone

| Milestone | File ship | LOC dự kiến |
|---|---|---|
| **M1** Schema | `src/schema.py`, `tests/test_schema.py` | ~300 |
| **M2** Tools Tier 1 | 10 tool file + 6 helper (_http, _result, _errors, _cache, _registry, __init__) + 10 test file + fixture seeds | ~1500 |
| **M3** Ingest | `src/ingest.py`, `tests/test_ingest.py` | ~250 |
| **M4** Tier 2/3 + Skills | 4 Tier 2 + 2 Tier 3 file + 6 test + 17 skill MD + skill SKILL.md × 2 | ~1200 (mostly markdown) |
| **M5** Agent | `src/agent.py`, `src/prompt.py`, `tests/test_agent_replay.py` | ~500 |
| **M6** Post | `src/post/{validate,disclosure,save,notify}.py`, `tests/test_post.py` | ~400 |
| **M7** Main + E2E | `src/main.py`, `src/utils/*`, `tests/test_e2e.py`, `pyproject.toml`, `README.md`, `.env.example` | ~300 |
| **M8** | (defer cron) | — |
| **M9** A/B harness | `ab_test/*` | ~400 |
| **Utility** | `scripts/*`, `docs/*` | ~200 |

**Tổng dự kiến**: ~5000 LOC (~80% giảm so với v1 23.5k LOC).

---

## Quy ước

### Naming
- **File Python**: `snake_case.py` (vd `quality_scores.py`)
- **Skill markdown**: `kebab-case.md` (vd `consumer-food.md`)
- **Function/tool name**: `snake_case` matching file name (vd `def get_quality_scores`)
- **Class**: `PascalCase` (vd `FinalReport`, `DataPack`)
- **Constant**: `UPPER_SNAKE` (vd `MAX_TURNS`, `COST_CAP_PER_TICKER_USD`)

### Tool file structure
Mỗi tool file follows pattern:
```python
"""<one-line tool intent>"""
from src.tools._registry import tool
from src.tools._result import ToolResult
from src.tools._errors import PhaseZeroError

@tool(name="get_X", description="...", tier=1)
def get_X(ticker: str) -> ToolResult:
    """LLM-facing docstring (Anthropic spec generation)"""
    ...
```

### Test file structure
Mỗi test file:
```python
import pytest
from tests.archetypes import STEEL_LIKE
from src.tools.X import get_X

def test_X_steel_archetype():
    result = get_X(STEEL_LIKE.ticker)
    assert result.data["..."] == ...
```

### Skill MD structure
Mỗi skill file frontmatter + body:
```markdown
---
name: <skill-name>
description: <one-line trigger description for LLM>
---
# <Title>
... (body)
```

### Import rules
- `src/tools/X.py` không import từ `src/tools/Y.py` (tool độc lập)
- Shared utility ở `src/tools/_<name>.py` (underscore prefix)
- `src/agent.py` import từ `src/tools/__init__.py` (registry), không import tool trực tiếp
- `src/post/*` không import LLM client (deterministic only)

---

## Files gitignored

```gitignore
# .gitignore content
.env
__pycache__/
*.pyc
.pytest_cache/
.hypothesis/
data/cache/
data/reports/
data/logs/
ab_test/results/
*.swp
.DS_Store
venv/
.venv/
```

---

## Câu hỏi trước khi em commit skeleton

| # | Câu hỏi | Em đề xuất |
|---|---|---|
| S1 | `pyproject.toml` hay `requirements.txt`? | **`pyproject.toml`** (modern, dependency groups dev/test) |
| S2 | Python version min? | **3.11+** (cho `Literal`, structural pattern matching, ExceptionGroup) |
| S3 | Test framework | **pytest** (giữ giống v1) |
| S4 | Import style trong `src/`: relative (`from .tools import ...`) hay absolute (`from src.tools import ...`)? | **Absolute** (giống v1 main.py pattern, dễ debug) |
| S5 | `src/utils/format_pack.py` (DataPack → markdown) — file riêng hay inline trong `agent.py`? | **File riêng** (test được độc lập) |
| S6 | `submit_report` định nghĩa ở `src/agent.py` hay `src/tools/submit.py`? | **`src/agent.py`** (gắn chặt với FinalReport schema + agent loop) |
| S7 | `scripts/replay_one.py` — useful hay defer? | **Useful M5** (dev iterate prompt rẻ, không tốn API mỗi lần) |
| S8 | `docs/` 4 file dev guide — viết giai đoạn 1 hay defer? | **Defer giai đoạn 2** (M7 ship trước, doc sau khi code stable) |

---

## Bước tiếp theo

Sau khi anh OK STRUCTURE.md (hoặc sửa S1-S8):

1. Em commit **skeleton 1**: tạo tất cả file rỗng (chỉ docstring 1 dòng) + `pyproject.toml` đầy đủ + `README.md` + `.env.example`. Anh review trên ổ.
2. Em bắt đầu **M1 (schema)**: `src/schema.py` + `tests/test_schema.py` Hypothesis property test. Verify pytest pass.
3. Anh review M1 → em sang M2 (10 tool Tier 1).
4. Tiếp tục theo roadmap §11 DESIGN.md.

**Em vẫn chưa code Python logic.** Skeleton commit ở bước 1 là file rỗng có 1 dòng docstring để define module boundary.
