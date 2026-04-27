# phan-tich-dau-tu — Design Document

**Project name**: `phan-tich-dau-tu` (Python module: `phan_tich_dau_tu`)
**Architecture**: single-agent workflow + tool use, Opus 4.7 thinking
**Status**: Draft v2 (đã resolve 22 questions, ready cho STRUCTURE.md)
**Last updated**: 2026-04-27
**Author**: Tu Tran + Claude

---

## 0. Mục tiêu của tài liệu này

Đây là **design contract** anh review trước khi em chạm code. Mọi thứ trong file này phải được anh OK hoặc sửa trước khi em viết Python. Sửa text rẻ; sửa code đắt.

Cấu trúc:
- §1 Triết lý + nguyên tắc thiết kế
- §2 Architecture (1 diagram)
- §3 Output schema `FinalReport`
- §4 Tool spec (17 tool)
- §5 Skill spec (Agent Skills filesystem)
- §6 System prompt outline (VN)
- §7 Eval plan (archetype + Opus reviewer + A/B harness)
- §8 Cost + latency budget
- §9 Out-of-scope (cái KHÔNG làm)
- §10 Decisions (đã resolve)
- §11 Bước tiếp theo (milestone roadmap)
- §12 Roadmap giai đoạn 2 (ChromaDB case retrieval, cron, screener)

---

## 1. Triết lý + nguyên tắc thiết kế

### 1.1. Pattern theo taxonomy Anthropic

Phoenix v2 là **workflow** (path code-defined), **không phải autonomous agent**. Cụ thể là kết hợp 3 pattern Anthropic:

- **Prompt chaining** (Phase 0 deterministic data ingest → Phase 1 LLM synthesize)
- **Tool use loop** (Phase 1: LLM có discretionary tool cho context-dependent data + skill files)
- **Forced structured output** (final tool `submit_report`)

→ Đây là **workflow + prompt chaining + tool use**, không phải orchestrator-workers, không phải parallelization, không phải multi-agent.

**Khác đề xuất ban đầu**: thay vì LLM-driven tool calls 100% (rủi ro miss chỉ số), em chia 2 phase:
- **Phase 0 (Python orchestrate, parallel, deterministic)**: gọi đủ Tier 1 tools — coverage guaranteed
- **Phase 1 (LLM thinking + tool use)**: nhận full Tier 1 dataset trong context, gọi Tier 2/3 khi cần, gọi skill files theo industry, output FinalReport

Lý do: "không thiếu chỉ số nào" là yêu cầu cứng. LLM-driven discretionary fetch có thể skip → miss red flag. Pre-fetch deterministic loại bỏ class lỗi này.

### 1.2. Bảy nguyên tắc thiết kế

1. **1 agent, 1 trace, 1 quyết định coherent** — Cognition principle: share full context, không split.
2. **Python orchestrate, không LLM orchestrate** — outer loop là Python script, không phải LangGraph.
3. **Tool đơn ý** — không tool nào chồng intent với tool khác. Bloated tool-set là failure mode #1.
4. **Just-in-time data** — không pre-load data vào prompt. LLM gọi tool theo nhu cầu.
5. **Progressive disclosure cho domain knowledge** — 9 industry thesis + 5 analyst lens dạng Skill, chỉ load file relevant.
6. **External reviewer là gate** — self-runner chỉ là smoke. Quality runner internal đã chứng minh lying (gap 1.6pt vs Opus reviewer).
7. **Mỗi tool/skill độc lập test được** — replay mode (tool output cache), không cần LLM khi test.

### 1.3. Cái KHÔNG dùng

| Bỏ | Lý do |
|---|---|
| LangGraph | Anthropic: framework "obscure underlying prompts, harder to debug" |
| Multi-agent fan-out | Cognition: "fragile systems, conflicting decisions" |
| RAG cho dữ liệu số | RAG là cho prose unstructured; số structured → tool call |
| MCP giai đoạn 1 | Chỉ đáng khi cần Claude Desktop integration; chưa cần |
| ChromaDB làm RAG-on-numbers | Giữ làm "case retrieval" trên past reports — khác semantic |
| 5 analyst node song song | Cùng đọc 1 BCTC → fake specialization |
| Consistency gate, voter, CoVe retry loop | Layer phòng vệ cho LLM yếu; Opus thinking ít cần |
| 2-3 retry CIO + 2-3 retry CoVe = compound 9× | 1 retry duy nhất nếu schema invalid |

---

## 2. Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│ src/main.py: analyze(ticker)                                         │
│                                                                      │
│   1. data_pack = ingest.fetch_all(ticker)    # Phase 0 — Python      │
│   2. report = agent.synthesize(ticker, data_pack)  # Phase 1 — LLM   │
│   3. post.validate(report)                   # Pydantic              │
│   4. post.disclosure.attach(report)          # 0 LLM                 │
│   5. post.save(report, state_dump=True)      # JSON                  │
│   6. post.notify(report)                     # Telegram + email      │
│   7. cost_logger.summary()                                           │
└──────────────────────────┬───────────────────────────────────────────┘
                           ↓
┌──────────────────────────┴───────────────────────────────────────────┐
│ PHASE 0 — src/ingest.py: fetch_all(ticker) → DataPack                │
│                          (Python, parallel, deterministic, NO LLM)   │
│                                                                      │
│   with ThreadPoolExecutor(max_workers=10) as ex:                     │
│     futures = {                                                      │
│       "fundamental":         ex.submit(get_fundamental, ticker),     │
│       "reconciled_metrics":  ex.submit(get_reconciled_metrics, ...), │
│       "quality_scores":      ex.submit(get_quality_scores, ticker),  │
│       "technical":           ex.submit(get_technical, ticker),       │
│       "peers":               ex.submit(get_peers, ticker),           │
│       "consensus":           ex.submit(get_consensus, ticker),       │
│       "news":                ex.submit(get_news, ticker, days=30),   │
│       "macro":               ex.submit(get_macro),                   │
│       "money_flow":          ex.submit(get_money_flow, ticker),      │
│       "shareholders":        ex.submit(get_shareholders, ticker),    │
│     }                                                                │
│   data_pack = DataPack(ticker=ticker, **{k: f.result() for k,f in}   │
│                                                                      │
│   # No-silent-retry policy (Q21): bất kỳ tool nào fail → raise       │
│   # PhaseZeroError(tool, error). Không retry, không fallback.        │
│   # User chạy lại manual. Đảm bảo coverage 100% Tier 1.              │
└──────────────────────────┬───────────────────────────────────────────┘
                           ↓
┌──────────────────────────┴───────────────────────────────────────────┐
│ PHASE 1 — src/agent.py: synthesize(ticker, data_pack) → FinalReport  │
│                          (Opus 4.7 thinking + discretionary tools)   │
│                                                                      │
│   initial_msg = format_data_pack(data_pack)  # ~25k token user msg   │
│   messages = [{"role": "user", "content": initial_msg}]              │
│                                                                      │
│   for turn in range(MAX_TURNS = 15):                                 │
│     resp = client.messages.create(                                   │
│       model="claude-opus-4-7",                                       │
│       system=SYSTEM_PROMPT,                                          │
│       thinking={"type": "enabled", "budget_tokens": 8000},           │
│       tools=TIER2_TOOLS + SKILL_TOOLS + [submit_report],             │
│       messages=messages,                                             │
│     )                                                                │
│       max_tokens=16000,                                              │
│     messages.append(assistant_msg)                                   │
│                                                                      │
│     if any tool_use is submit_report:                                │
│       return FinalReport(**tool_input)        # DONE                 │
│                                                                      │
│     for tool_use in resp.tool_uses:                                  │
│       result = TOOL_REGISTRY[name](**input)                          │
│       messages.append(tool_result)                                   │
│                                                                      │
│   raise AgentMaxTurnsExceeded                                        │
└──────────────────────────────────────────────────────────────────────┘
```

**Key decisions:**
- **Phase 0 deterministic ingest** đảm bảo coverage 10 Tier 1 tool — không miss chỉ số
- **Phase 1 max 15 turn** thay vì 25 (vì Tier 1 đã có sẵn, LLM chỉ cần Tier 2/3 + skill + submit)
- **`format_data_pack`** convert DataPack thành 1 user message structured (markdown sections per tool) — LLM thấy full context ngay turn 1
- **No-silent-retry (Q21)**: bất kỳ tool nào (Phase 0) hoặc LLM call (Phase 1) fail → raise + exit. KHÔNG retry, KHÔNG fallback Sonnet, KHÔNG ABSTAIN bypass. User chạy lại manual.
- **`submit_report`** forced final tool, không parse JSON từ text
- **Schema invalid Phase 1 output** → raise SchemaInvalidError, không retry. User rerun manual.

---

## 3. Output schema `FinalReport`

Pydantic model. Port từ `ai_investment_agent/src/models/schemas.py:FinalInvestmentReport` nhưng cắt phần serve-only và phần cho multi-agent (consistency_report, cove_report, voter, ...).

```python
# src/schema.py

class StockRecommendation(BaseModel):
    ticker: str
    action: Literal["BUY", "HOLD", "SELL", "AVOID", "ABSTAIN"]
    confidence: int = Field(ge=1, le=10)
    position_size_pct: float = Field(ge=0, le=25)

    # Price zones (None nếu action ∈ {AVOID, ABSTAIN})
    buy_zone_low: Optional[float] = None
    buy_zone_high: Optional[float] = None
    sell_target: Optional[float] = None
    stop_loss: Optional[float] = None

    # Position management
    position_type: Literal["BUY_ZONE", "IN_ZONE", "ABOVE_ZONE", "N/A"]
    timeframe: Literal["1-3M", "3-6M", "6-12M", "12M+"]
    risk_reward_ratio: Optional[float] = None  # ≥2.5 cho BUY

    # Thesis
    thesis: InvestmentThesis  # mispricing_gap, catalysts, invalidation_triggers
    reasoning: str  # 3-5 câu narrative VN


class InvestmentThesis(BaseModel):
    mispricing_gap: str           # "because/vì" ≥2 count
    catalysts: list[str]          # ≥2, có thời điểm cụ thể
    invalidation_triggers: list[str]  # ≥2, ngưỡng số cụ thể
    moat: str                     # 1-2 câu


class RiskAssessment(BaseModel):
    risk_score: int = Field(ge=0, le=100)
    components: list[RiskComponent]  # 5 components, Σ score = risk_score
    top_risks: list[str]          # 3-5 risk chính

class RiskComponent(BaseModel):
    name: Literal["Quality", "Leverage", "Growth", "Technical_Flow", "Macro_Industry"]
    score: int = Field(ge=0, le=20)
    reason: str


class ValuationData(BaseModel):
    fair_value: float
    method: Literal["DCF", "Multiples", "DDM", "Triangulated"]
    upside_pct: float
    confidence_interval: Optional[tuple[float, float]] = None
    assumptions: dict  # WACC, growth, terminal


class ScenarioSet(BaseModel):
    bull: Scenario
    base: Scenario
    bear: Scenario
    prob_weighted_tp: float

class Scenario(BaseModel):
    probability: float = Field(ge=0, le=1)
    target_price: float
    rationale: str
    triggers: list[str]


class QualityScores(BaseModel):
    piotroski_f: Optional[int]  # 0-9
    beneish_m: Optional[float]
    sloan_accruals_pct: Optional[float]
    altman_z: Optional[float]
    red_flags: list[str]


class PeerComparison(BaseModel):
    industry_level2: str
    industry_level3: Optional[str]
    peer_count: int
    peers: list[PeerEntry]
    industry_avg: dict  # {pe, pb, roe, eps}
    industry_median: dict


class Disclosure(BaseModel):
    """8 fields populated post-LLM, deterministic."""
    report_date: str
    ticker: str
    industry_bucket: str
    data_sources: list[str]
    model_used: str
    cost_usd: float
    duration_seconds: int
    not_investment_advice: str  # boilerplate VN


class FinalReport(BaseModel):
    """The single submit_report tool input."""
    recommendation: StockRecommendation
    risk: RiskAssessment
    valuation: Optional[ValuationData] = None  # None nếu AVOID/ABSTAIN
    scenarios: Optional[ScenarioSet] = None    # None nếu AVOID/ABSTAIN
    quality_scores: QualityScores
    peer_comparison: Optional[PeerComparison] = None

    # Narrative reports per lens (LLM-generated, ~300-500 tokens each)
    macro_narrative: str
    financial_narrative: str
    technical_narrative: str
    news_narrative: str
    fraud_narrative: str
    risk_narrative: str

    # Post-LLM populated
    disclosure: Optional[Disclosure] = None  # populated after agent done

    @model_validator(mode="after")
    def check_zones_monotonic(self):
        rec = self.recommendation
        if rec.action == "BUY" and all(x is not None for x in [rec.stop_loss, rec.buy_zone_low, rec.buy_zone_high, rec.sell_target]):
            assert rec.stop_loss < rec.buy_zone_low <= rec.buy_zone_high < rec.sell_target, \
                "Zones must be monotonic: stop_loss < buy_zone < sell_target"
        return self

    @model_validator(mode="after")
    def check_components_sum(self):
        total = sum(c.score for c in self.risk.components)
        assert abs(total - self.risk.risk_score) <= 2, \
            f"Risk components sum ({total}) phải khớp risk_score ({self.risk.risk_score}) ±2"
        return self
```

**Validators cố tình ÍT** — chỉ 2 hard invariant. Dropped:
- CONF-01/02 (action-confidence range): Opus thinking tự coherent
- RATE-01/02 (consensus band): scenario block đã coverage
- TECH-01 (zones consistency): đã ở `check_zones_monotonic`
- SC-01/02 (voter + cross-model): không có voter

→ Tổng schema: ~250 LOC (vs 1902 LOC hiện tại).

---

## 4. Tool spec

Tools là plain Python function. Đăng ký với Claude Agent SDK qua decorator. Mỗi tool:
- **Đơn intent** — không overlap
- **Trả Vietnamese narrative + structured data** — pattern Phoenix hiện tại đúng, giữ
- **Source attribution** — "(Nguồn: VNDIRECT, ngày 2026-04-27)" trong narrative
- **Idempotent + cacheable** — cache key = (tool, ticker, ngày)

### 4.1. Tool registry — 3 Tier

**Tier 1 (Mandatory pre-fetch, Phase 0 Python parallel)** — 10 tool, coverage guaranteed:

| # | Tool | Input | Return | Critical? |
|---|---|---|---|---|
| 1 | `get_fundamental` | `ticker` | dict + narrative | ✅ critical (fail → ABSTAIN) |
| 2 | `get_reconciled_metrics` | `ticker` | ROE/ROA/EPS/P/E/P/B/DuPont TTM (banking-aware) + narrative | ✅ critical |
| 3 | `get_quality_scores` | `ticker` | Piotroski/Beneish/Sloan/Altman + red_flags + narrative | ⚠️ non-critical (skip nếu bank) |
| 4 | `get_technical` | `ticker, period="6mo"` | MA/RSI/Bollinger/stage/zones + narrative | ✅ critical |
| 5 | `get_peers` | `ticker` | industry_level2/3 + 5-10 peer + avg/median + narrative | ✅ critical |
| 6 | `get_consensus` | `ticker` | CTCK ratings + avg_target + stance breakdown + narrative | ⚠️ non-critical |
| 7 | `get_news` | `ticker, days=30` | news list + sentiment + narrative | ✅ critical |
| 8 | `get_macro` | (none, cached 1h) | VN-Index + breadth + CPI + FDI + rates + market_stage + narrative | ✅ critical |
| 9 | `get_money_flow` | `ticker, days=60` | foreign + prop flow + narrative | ⚠️ non-critical |
| 10 | `get_shareholders` | `ticker` | major holders + insider + narrative | ⚠️ non-critical |

**Critical fail → early ABSTAIN** (bypass Phase 1, output ABSTAIN report). Non-critical fail → narrative `[KHÔNG LẤY ĐƯỢC]` + LLM aware via DataPack.

**Tier 2 (LLM-discretionary, Phase 1 on-demand)** — 4 tool, gọi khi context cần:

| # | Tool | Khi gọi | Input | Return |
|---|---|---|---|---|
| 11 | `get_financial_statements` | Cần BCTC chi tiết theo quý | `ticker, periods=4` | income/balance/cashflow + narrative |
| 12 | `get_commodity` | Industry phụ thuộc commodity | `industry: Literal["steel", "oil_gas", "metals", "jewelry"]` | commodity prices + narrative |
| 13 | `get_policy_news` | Industry trong policy watchlist | `industry: str, days=30` | policy keywords matched + Tavily raw + narrative |
| 14 | `get_events` | Cần audit corporate events | `ticker, days=90` | events list (cổ tức, ĐHCĐ, phát hành) + narrative |

**Tier 3 (Compute on demand, Phase 1)** — 2 tool, deterministic compute:

| # | Tool | Khi gọi | Input | Return |
|---|---|---|---|---|
| 15 | `compute_position_sizing` | Sau khi quyết action=BUY | `entry, stop, atr_pct, capital, confidence` | position_size_pct + tier prices + narrative |
| 16 | `read_skill` | Đọc lens/industry bucket | `skill_name, file` | file content (markdown) |

**Tier Final** — 1 tool kết thúc loop:

| # | Tool | Input | Return |
|---|---|---|---|
| 17 | `submit_report` | `FinalReport schema` | "OK, report saved" — kết thúc loop |

→ **Tổng 17 tool** (10 Tier 1 + 4 Tier 2 + 2 Tier 3 + 1 Final). Tier 1 100% coverage qua Python pre-fetch; Tier 2/3 LLM tự quyết.

**Comparison vs ai_investment_agent (multi-agent)**: bỏ `cove_verifier`, `cio_voter`, `consistency_gate` (node trong workflow cũ, không phải tool). DCF + multiples gộp vào agent reasoning trên `reconciled_metrics + peers` thay vì tool riêng (DCF assumptions cần judgment, không pure compute) — đã resolve Q3.

### 4.2. Tool signature — ví dụ chi tiết

```python
@tool(
    name="get_reconciled_metrics",
    description=(
        "Lấy 13 chỉ số tài chính đã reconcile (ROE/ROA/EPS/P/E/P/B/DuPont TTM) "
        "từ single source of truth. Banking sector tự động skip metric không phù hợp "
        "(asset turnover, GM). Dùng cho mọi ticker. Giá trị có source + timebase."
    ),
)
def get_reconciled_metrics(ticker: str) -> ToolResult:
    """
    Returns:
      ToolResult(
        narrative="Mã FPT: ROE TTM 28.4% (Nguồn: VNDIRECT)... DuPont: NPM 12.1% × ATO 2.3 × Lev 1.8...",
        data={
          "roe_ttm": 28.4, "roa_ttm": 15.7, "eps_ttm": 5234.0,
          "pe": 18.2, "pb": 4.5,
          "dupont": {"npm": 0.121, "ato": 2.3, "leverage": 1.8},
          "timebase": "TTM 2026Q1",
          "source": "VNDIRECT",
          "sector": "tech",
          "is_bank": False,
        }
      )
    """
```

`ToolResult` là model chuẩn:
```python
class ToolResult(BaseModel):
    narrative: str       # cho LLM đọc + context
    data: dict           # cho post-pipeline + audit
    source: str          # "VNDIRECT" / "NSO" / "yfinance" / ...
    fetched_at: str      # ISO timestamp
    cache_hit: bool = False
```

LLM thấy chỉ `narrative`. `data` giữ lại trong tool log để audit + replay test.

### 4.3. Tool error handling — no silent retry (Q21)

**Phase 0 (Tier 1)** — bất kỳ tool fail → raise PhaseZeroError + exit pipeline. KHÔNG fallback narrative `[KHÔNG LẤY ĐƯỢC]`. KHÔNG retry. User chạy lại manual.

```python
class PhaseZeroError(Exception):
    """Phase 0 deterministic ingest fail. User phải rerun manual."""
    def __init__(self, tool_name: str, ticker: str, original: Exception):
        self.tool_name = tool_name
        self.ticker = ticker
        self.original = original
        super().__init__(f"Phase 0 tool {tool_name}({ticker}) fail: {original}")

def get_X(ticker: str) -> ToolResult:
    try:
        ...
        return ToolResult(narrative=..., data=..., source=...)
    except APIError as e:
        raise PhaseZeroError(tool_name="get_X", ticker=ticker, original=e)
```

**Phase 1 (Tier 2/3)** — discretionary tool fail → return narrative `[KHÔNG LẤY ĐƯỢC]` để LLM aware + tự quyết skip. Lý do: Tier 2 không phải coverage requirement, miss được.

```python
# Tier 2/3 only
def get_X_tier2(ticker: str) -> ToolResult:
    try:
        return ToolResult(...)
    except APIError as e:
        return ToolResult(
            narrative=f"[KHÔNG LẤY ĐƯỢC] {tool_name}: {e}. LLM cân nhắc skip lens này.",
            data={"error": str(e)},
            source="ERROR",
        )
```

**Phase 1 LLM call** (Anthropic API) fail (network, timeout, schema invalid) → raise + exit. Anh chạy lại manual.

→ Áp dụng nguyên tắc `feedback_no_silent_retry`: pipeline fail → raise + kill ngay, không retry/fallback hidden.

---

## 5. Skill spec

### 5.1. Filesystem layout

```
phan-tich-dau-tu/skills/
├── analysis-discipline/             # always loaded
│   ├── SKILL.md                    # core "Kỷ Luật Thép" + lens index
│   ├── lens-financial.md           # CANSLIM C+A, DSO/DIO, DuPont rules
│   ├── lens-fraud.md               # Red flag #1 leadership, 4/4 criteria
│   ├── lens-quant.md               # 7-step Trend→Volume→Stage Minervini
│   ├── lens-news.md                # company + macro + sentiment template
│   ├── lens-macro.md               # CPI headline vs core, FDI đăng ký vs giải ngân
│   └── lens-risk.md                # 5-component scoring, bear mindset
└── industry-thesis/                 # progressive load by industry
    ├── SKILL.md                    # routing + 9-bucket index
    ├── steel.md                    # HRC, CBAM, capacity catalyst
    ├── bank.md                     # NIM, Basel, CAR, NPL, NII
    ├── tech.md                     # SaaS, FX, license, vốn FII
    ├── consumer-food.md            # margin, raw material, brand value
    ├── real-estate.md              # backlog, presale, leverage, policy
    ├── oil-gas.md                  # Brent linkage, refining margin
    ├── retail.md                   # SSSG, store ramp, consumer cycle
    ├── securities.md               # margin lending, brokerage fee, prop trading
    └── generic.md                  # fallback nếu industry không match 8 bucket
```

### 5.2. SKILL.md format

```markdown
---
name: analysis-discipline
description: Vietnamese stock analysis core principles ("Kỷ Luật Thép"). Apply to every analysis. Routes to lens files for specific deep-dive.
---

# Kỷ Luật Thép — Nguyên tắc chung

1. **Mỗi số phải có nguồn**: tag "(Theo X)" cho mọi số trong narrative
2. **Phân biệt số học vs niềm tin**: số dùng "(theo BCTC Q1/2026)", niềm tin dùng "(em ước tính)"
3. **VN comma format**: "2,500" = 2500 (3-digit thousand sep), "15,2" = 15.2 (decimal)
4. **Banking sector**: skip GM, asset turnover, revenue-based metric — dùng NIM, NPL, CAR
5. **Consensus alignment**: target ±10% CTCK avg; lệch >10% phải giải thích

# Lens (đọc khi cần deep-dive một góc)

- Financial: `lens-financial.md` — đọc khi đào sâu BCTC/DuPont/quality
- Fraud: `lens-fraud.md` — đọc khi check red flag/leadership
- Quant: `lens-quant.md` — đọc khi check stage/momentum/zones
- News: `lens-news.md` — đọc khi đánh giá sentiment/policy impact
- Macro: `lens-macro.md` — đọc khi đánh giá market_stage/CPI/FDI
- Risk: `lens-risk.md` — đọc khi build 5-component risk_score
```

```markdown
---
name: industry-thesis
description: Industry-specific thesis templates (9 buckets). Detect industry from peers data, load only relevant bucket file.
---

# Industry Thesis — Routing

1. Đọc industry_level2/3 từ tool `get_peers` output
2. Match keyword → bucket (xem `_INDUSTRY_KEYWORD_MAP`)
3. Đọc file bucket tương ứng (steel.md, bank.md, ...)
4. Nếu không match → đọc generic.md

# Bucket files

- `steel.md` — Thép (HPG, HSG, NKG, SMC, ...)
- `bank.md` — Ngân hàng (VCB, TCB, MBB, ACB, ...)
- ... (xem filesystem)
```

### 5.3. Loading mechanics

Vì Phoenix v2 chạy local Python (không phải Claude Code/Claude.ai), Skill loading được implement bằng tool:

```python
@tool
def read_skill(skill_name: str, file: str) -> ToolResult:
    """
    Đọc một file trong skill directory. SKILL.md auto-loaded; file khác load on-demand.
    Args:
        skill_name: "analysis-discipline" | "industry-thesis"
        file: filename trong skill dir (vd "lens-financial.md", "steel.md")
    """
    path = f"phan-tich-dau-tu/skills/{skill_name}/{file}"
    return ToolResult(narrative=read_file(path), data={"path": path}, source="skill")
```

LLM thấy SKILL.md trong system prompt; tự quyết đọc lens/bucket nào qua `read_skill`.

→ **Thay thế** "Skills feature của Claude Code" bằng convention nội bộ. Khi project deploy lên Claude.ai sau, swap sang Skills SDK chính thức.

---

## 6. System prompt outline (VN)

System prompt **<200 dòng**, không hard-code ví dụ ticker. Outline:

```markdown
# Bạn là Phoenix — chuyên viên phân tích cổ phiếu Việt Nam

## Nhiệm vụ
Phân tích 1 mã VN, output 1 FinalReport có cấu trúc qua tool submit_report.
Mọi số phải có nguồn. Mọi quyết định phải coherent.

## Quy trình đề xuất (LLM tự dẫn, không bắt buộc thứ tự)
1. Lấy fundamental + reconciled_metrics + peers → hiểu mã
2. Lấy quality_scores + financial_statements → đánh giá chất lượng
3. Lấy technical + money_flow → xác định stage + entry/exit
4. Lấy macro + news + (commodity/policy nếu cần) → context
5. Đọc skills/industry-thesis/<bucket>.md theo industry detected
6. Đọc skills/analysis-discipline/lens-*.md khi cần deep-dive
7. Build risk 5-component → action + zones → submit_report

## Kỷ luật
- Đọc skills/analysis-discipline/SKILL.md TRƯỚC mọi thứ
- Mỗi số phải có (Nguồn: X)
- Banking sector: skip GM/asset turnover; dùng NIM/NPL/CAR
- VN comma: "2,500" = 2500; "15,2" = 15.2
- Force reject nếu fraud Red Flag #1 (leadership violations) → action AVOID
- Force reject nếu risk_score > 85 → action AVOID/SELL

## Output
Khi xong, gọi submit_report với FinalReport hoàn chỉnh.
KHÔNG output free text. KHÔNG markdown response.
```

Cụ thể full prompt em viết trong `src/prompt.py` khi anh duyệt outline.

---

## 7. Eval plan

### 7.1. Archetype fixture (5)

Test fixture cho mọi tool + e2e. Thay vì test trên VN30 cụ thể, test trên archetype:

| Archetype | Đại diện | Đặc điểm |
|---|---|---|
| `STEEL_LIKE` | HSG | commodity-dependent, cyclical, leverage cao |
| `BANK_LIKE` | STB | banking-aware reconciler, NIM/NPL |
| `TECH_LIKE` | CMG | high P/E, low leverage, FX exposure |
| `CONGLOMERATE_LIKE` | GEX | equity income, holding structure |
| `SMALL_CAP_LIKE` | DGW | thanh khoản thấp, peer ít |

Mỗi archetype có cached tool output (`tests/fixtures/<archetype>/`). Replay test = dùng cache → schema valid + content sanity check.

### 7.2. Property-based test (Hypothesis)

```python
@given(action=sampled_from(["BUY", "HOLD", "SELL", "AVOID", "ABSTAIN"]),
       confidence=integers(min_value=1, max_value=10),
       risk_score=integers(min_value=0, max_value=100))
def test_schema_invariants(action, confidence, risk_score):
    # FinalReport schema validators must catch invariant violations
    ...
```

→ Bắt corner case (vd action=BUY + risk_score=90 phải fail).

### 7.3. Live archetype run + Opus reviewer

**Gate ship**: 5 archetype run live → external Opus reviewer chấm rubric → AVG ≥ 8.0/10.

Reviewer rubric (15 tiêu chí, 0-10 mỗi cái):
1. Số có nguồn?
2. Action coherent với thesis?
3. Zones monotonic + R:R hợp lý?
4. Risk components sum đúng?
5. Industry-specific catalyst đúng (steel: HRC; bank: NIM)?
6. Banking-aware (skip GM)?
7. Quality scores integrated?
8. Peer comparison có context?
9. Scenario probability hợp lý theo market_stage?
10. Invalidation triggers có ngưỡng số?
11. Mispricing gap có "vì/because" ≥2?
12. Disclosure đầy đủ 8 field?
13. Macro context relevant (không generic)?
14. News integrated (không cherry-pick)?
15. Tổng thể coherent (không contradict bên trong)?

→ AVG 5 archetype × 15 tiêu chí ≥ 8.0/10 thì ship.

### 7.4. Self-runner downgrade

Quality runner 32-check hiện tại → giữ làm **CI smoke** (chạy nhanh, free). KHÔNG gate ship. Lý do: đã chứng minh self-runner lying gap 1.6pt.

### 7.5. A/B test — Phoenix v2 vs ai_investment_agent (multi-agent baseline)

**Mục tiêu**: đo lường thật chứ không argue. So sánh 2 architecture trên cùng ticker với cùng thời điểm dữ liệu, blinded reviewer chấm.

**Harness layout**:

```
phan-tich-dau-tu/ab_test/
├── run_ab.py             # chạy v1 + v2 trên cùng ticker, lưu output riêng
├── reviewer.py           # blinded Opus 4.7 reviewer chấm 2 report
├── compare.py            # diff metrics + sinh report so sánh
├── ticker_set.yml        # 5 archetype × 3 ticker = 15 ticker test
└── results/
    ├── 2026-04-28/
    │   ├── HSG_v1.json
    │   ├── HSG_v2.json
    │   ├── HSG_review.json   # blinded scores
    │   └── ...
    └── comparison_2026-04-28.md
```

**Run protocol**:

1. **Cùng ticker, cùng ngày, cùng data snapshot**: `run_ab.py HSG` chạy v1 và v2 sequential trong ≤30 phút (cùng API state).
2. **Blinded reviewer**: `reviewer.py` nhận 2 file JSON unlabeled (`report_A.json`, `report_B.json`), random gán A/B; chấm rubric 15 tiêu chí (§7.3) cho cả 2 độc lập; trả mapping ngược (A=v1, B=v2 hoặc A=v2, B=v1).
3. **Tránh self-favoring**: reviewer là Opus 4.7 instance riêng (different system prompt, không biết kiến trúc nào sinh report nào).

**Metrics đo (per ticker, sau aggregate)**:

| Metric | v1 (multi-agent) | v2 (single-agent) | Đo thế nào |
|---|---|---|---|
| Reviewer rubric AVG | ? | ? | Opus blinded, 15 tiêu chí × 0-10 |
| Cost per report | ? | ? | API token cost từ usage_metadata |
| Latency wall-clock | ? | ? | Từ start ticker đến save JSON |
| Schema validity | ? | ? | Pydantic pass rate |
| Coverage (% tool data populated) | ? | ? | Đếm field non-null trong final_json |
| Citation rate | ? | ? | % số có "(Nguồn: X)" |
| Self-consistency (run 2 lần) | ? | ? | Diff action + zones giữa 2 run |
| ABSTAIN rate | ? | ? | % run end up ABSTAIN |
| Hard-fail rate | ? | ? | Schema invalid hoặc crash |

**Test set — 5 archetype × 3 ticker = 15 ticker**:

| Archetype | Ticker 1 | Ticker 2 | Ticker 3 |
|---|---|---|---|
| STEEL_LIKE | HPG | HSG | NKG |
| BANK_LIKE | VCB | TCB | STB |
| TECH_LIKE | FPT | CMG | ELC |
| CONGLOMERATE_LIKE | MSN | VIC | GEX |
| SMALL_CAP_LIKE | DGW | YEG | FRT |

**Mỗi ticker chạy 2 lần** (đo self-consistency) → tổng 30 run × 2 architecture = 60 invocation.

**Decision rule sau A/B**:

| Kết quả | Hành động |
|---|---|
| v2 AVG ≥ v1 AVG + 0.5pt + cheaper + faster | Ship v2, archive v1 (read-only reference) |
| v2 AVG ≥ v1 AVG nhưng đắt hơn | Discuss tradeoff với anh; có thể giữ v2 |
| v2 AVG < v1 AVG | Investigate gap, tune v2, re-test. KHÔNG ship v2. |
| v2 AVG < v1 AVG sau 2 cycle tune | Honest: multi-agent thực sự thắng cho usecase này. Quay về v1 + apply lesson rút ra. |

**Cost A/B test 1 lần đầy đủ**:
- v1: 30 run × ~$0.10 (DeepSeek) = $3
- v2: 30 run × ~$1.75 (Opus thinking) = $52
- Reviewer: 30 ticker × 2 report × ~$0.50 (Opus chấm rubric) = $30
- **Tổng ~$85** cho 1 lần A/B đầy đủ.

**Frequency**:
- A/B đầy đủ: 1 lần khi v2 ready (gate ship)
- Subsequent A/B: chạy 5 ticker × 1 lần (~$15) mỗi khi update v2 prompt/tool
- Continuous: sau ship, A/B 1 ticker random/ngày để track regression (~$2/ngày)

---

## 8. Cost + latency budget

### 8.1. Cost per ticker (Opus 4.7 thinking)

| Phần | Token | Đơn giá $/1M | $ |
|---|---|---|---|
| System prompt | 3k | 15 (input) | 0.045 |
| Skill files loaded (~3 file/run) | 6k | 15 | 0.090 |
| Tool descriptions (15 tool) | 4k | 15 | 0.060 |
| Tool results (14 tool × ~2k) | 28k | 15 | 0.420 |
| Thinking | 5-8k | 75 (output) | 0.375-0.600 |
| Final submit_report output | 5k | 75 | 0.375 |
| Cache read (cached input) | 30k | 1.5 (cache hit) | 0.045 |
| **Tổng/ticker** | | | **~$1.5-2.0** |

### 8.2. Cost theo cadence

- 3 ticker/ngày × 22 ngày trading = 66 ticker/tháng × $1.75 = **$115/tháng**
- Sonnet 4.6 thinking thay Opus = **$30-45/tháng** (chất lượng giảm ~10-15%)

### 8.3. Latency

- Mỗi ticker: 3-7 phút (tool call + thinking)
- 3 ticker batch: 10-20 phút (sequential, batch 16:30 OK)

### 8.4. Cost cap mechanism

```python
# config.py
COST_CAP_PER_TICKER_USD = 3.0    # hard stop, per Q13
THINKING_BUDGET_TOKENS = 8000
MAX_TURNS = 15                    # Phase 1 only; Phase 0 là Python parallel
```

Pipeline raise nếu vượt cap → tránh runaway loop.

Trung bình thực tế ~$1.5-2.0/ticker. Cap $3 chỉ trigger nếu LLM stuck loop → kill, anh không bị đốt tiền.

---

## 9. Out-of-scope

Cái KHÔNG làm trong v2 (ghi rõ để tránh creep):

| Thứ | Lý do | Khi nào revisit |
|---|---|---|
| MCP server wrap | Chỉ cron job, 1 client | Khi cần Claude Desktop |
| RAG trên BCTC PDF | Số đã có ở API | Khi cần phân tích prose phần MD&A |
| LangGraph migration | Bỏ orchestration phức tạp là goal | Không bao giờ |
| Multi-agent | Field consensus + Phoenix v1 chứng minh | Không bao giờ cho usecase này |
| ChromaDB RAG-on-numbers | Tool API rồi | Không bao giờ |
| ChromaDB case retrieval | OK đáng giữ, nhưng giai đoạn 2 | Sau khi v2 stable 1 tháng |
| Streamlit dashboard | Notification email + JSON đủ | Khi user thật cần UI |
| Auto-screener VN30 momentum | Tách riêng, không trong agent | Giai đoạn 2 |
| Scheduler 16:30 daily | Cron OS-level, không phải agent code | Giai đoạn 2 |
| Live trading integration | Personal tool, manual decision | Sau Oct 2026 productization |

---

## 10. Decisions (đã resolve)

| # | Câu hỏi | Quyết định |
|---|---|---|
| Q1 | Project name | `phan-tich-dau-tu/` (Python module `phan_tich_dau_tu`) |
| Q2 | Model | **Opus 4.7 thinking** (latest 2026-01). Không fallback Sonnet runtime — Q21 thắng. |
| Q3 | `compute_valuation` tool riêng | **Không**. DCF inline trong agent reasoning + `reconciled_metrics + peers`. |
| Q4 | `compute_position_sizing` | LLM gọi khi action=BUY (Tier 3 tool) |
| Q5 | Skill convention | Nội bộ giai đoạn 1 (Python `read_skill` tool). Swap Skills SDK khi deploy Claude.ai. |
| Q6 | Quality runner 32-check | **Downgrade thành CI smoke** (chạy free, fast, catch obvious bugs). KHÔNG gate. External Opus reviewer là gate. |
| Q7 | ChromaDB case retrieval | **Giai đoạn 2** (§12) — sau v2 stable 1 tháng + có ≥30 case để retrieve |
| Q8 | Industry bucket filename | hyphen (`consumer-food.md`, `oil-gas.md`, `real-estate.md`) |
| Q9 | Ngôn ngữ DESIGN | Mix VN/EN technical terms |
| Q10 | Code structure | `src/` |
| Q11 | `valuation_data` schema | Optional, None nếu action ∈ {AVOID, ABSTAIN}. Block: fair_value + method + upside_pct + WACC. |
| Q12 | Eval rubric | 15 tiêu chí (§7.3). Mục đích: định lượng chất lượng thay vì cảm tính. AVG ≥ 8.0/10 → ship. |
| Q13 | Cost cap | **$3/ticker hard stop**. Trung bình thực tế ~$1.5-2/ticker. Cap kill runaway loop. |
| Q14 | Cron daily | Giai đoạn 2 (§12). Manual trước. |
| Q15 | Tier 1 size | 10 tool đủ. `commodity` giữ Tier 2 (LLM tự quyết theo industry). |
| Q16 | Critical tool list | 6 tool: fundamental, reconciled_metrics, technical, peers, news, macro. quality_scores/consensus/money_flow/shareholders non-critical. |
| Q17-Q20 | A/B test | **Move M9 cuối cùng**, anh tự run khi muốn. Em chỉ build harness. Continuous A/B daily defer giai đoạn 2. |
| Q21 | Retry policy | **No silent retry, no fallback**. Phase 0 API fail → raise PhaseZeroError + exit. Phase 1 LLM fail → raise + exit. User chạy lại manual. Áp dụng [feedback_no_silent_retry](/Users/tutran/.claude/projects/-Users-tutran-work-phoenix/memory/feedback_no_silent_retry.md). |
| Q22 | DataPack format | Markdown sections (## per tool) |

---

## 11. Bước tiếp theo — Milestone roadmap

Sau khi anh review DESIGN.md xong:

1. Em viết `phan-tich-dau-tu/STRUCTURE.md` (skeleton file tree với 1-line description mỗi file)
2. Anh OK STRUCTURE.md → em viết file rỗng (0 logic) commit
3. Em viết logic theo thứ tự M1 → M9. Mỗi milestone xong, anh review trước khi đi tiếp:

| M | Tên | Output | Verify bằng |
|---|---|---|---|
| **M1** | Schema | `src/schema.py` + `tests/test_schema.py` Hypothesis property | pytest pass + edge case fail đúng |
| **M2** | Tools Tier 1 | 10 tool + replay test mỗi tool (no LLM) | pytest pass + cached output sane |
| **M3** | Ingest | `src/ingest.py` Phase 0 parallel + raise PhaseZeroError | 1 ticker live success + 1 ticker force-fail raise đúng |
| **M4** | Tools Tier 2/3 + Skills | 4 Tier 2 tool + 2 Tier 3 + 9 industry MD + 6 lens MD | pytest pass + skill files render markdown OK |
| **M5** | Agent | `src/agent.py` Phase 1 loop + system prompt + `submit_report` schema-forced | 1 ticker live → FinalReport schema valid |
| **M6** | Post | `src/post/{validate,disclosure,save,notify}.py` | 1 ticker run end-to-end → JSON saved + Telegram + email arrived |
| **M7** | Main + E2E | `src/main.py` + 5 archetype live run | 5 archetype báo cáo dump + Opus reviewer chấm AVG ≥ 8.0/10 |
| **M8** | (defer) | — | — |
| **M9** | A/B harness | `ab_test/` + reviewer + compare scripts | Anh tự run 15 ticker so v1 vs v2 khi muốn |

4. Sau M7, **báo cáo Opus reviewer AVG ≥ 8.0/10 trên 5 archetype** → ship v2
5. M9 (A/B) anh run khi muốn benchmark thực vs v1

**Em CHƯA viết code Python.** Tất cả vẫn trong `DESIGN.md`. Anh comment thoải mái.

---

## 12. Roadmap giai đoạn 2

Sau v2 stable ≥1 tháng (≥30 ticker đã run), bật từng cái:

| Feature | Mô tả | Khi nào | Cost thêm |
|---|---|---|---|
| **ChromaDB case retrieval** | Embed (ticker, snapshot, action, T+30 outcome) → retrieve top-3 case tương đồng → inject prompt context cho run mới | Cần ≥30 case để retrieve hữu ích | $0 (local) |
| **Cron 16:30 daily** | OS-level cron `python -m phan_tich_dau_tu.main FPT` | Khi anh OK auto | $0 |
| **VN30 momentum auto-screener** | Script chọn top 3 momentum/ngày → cron analyze | Sau cron stable | $0 |
| **Continuous A/B daily** | 1 ticker random/ngày so v1 vs v2 → track regression | Sau ship v2 | ~$2/ngày |
| **MCP server wrapper** | Tools wrap thành MCP server | Khi anh muốn dùng từ Claude Desktop | $0 |
| **RAG prose BCTC** | Chunk + semantic search MD&A section của BCTC PDF | Khi cần phân tích management commentary | $0 (local Chroma) |
| **Multi-judge reviewer** | Opus + Sonnet vote thay vì Opus single | Khi A/B variance cao bất thường | +$30/A/B run |
| **Skills SDK chính thức** | Swap `read_skill` tool → Anthropic Skills SDK | Khi deploy Claude.ai/Claude Code | $0 |

**Nguyên tắc**: mỗi feature giai đoạn 2 chỉ bật khi (a) có data chứng minh cần thiết, (b) v2 đã stable ≥1 tháng. Không bật cùng lúc nhiều.
