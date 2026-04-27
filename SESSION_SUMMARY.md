# SESSION_SUMMARY — Handoff từ Phoenix workspace

**Ngày**: 2026-04-27
**Mục đích**: Cho session đầu tiên ở project `phan-tich-dau-tu` đọc cold để pick up context. Sau session đầu, file này có thể delete.

---

## 1. Origin — vì sao có project này

User đang dùng `/Users/tutran/work/phoenix/ai_investment_agent/` (multi-agent LangGraph, 23.5k LOC, 13 node) để phân tích cổ phiếu VN. Sau ~2 tuần phase 4-5 stack thêm layer mỗi cycle, phát hiện:

- Self-runner score 9.27/10 nhưng **External Opus reviewer 7.67/10** → self-eval lying gap **-1.6pt**
- Phase 4a fix → cycle 2 **regressed -0.70pt** (thêm code làm tệ hơn)
- 1500 mã VN scope nhưng đang patch per-ticker
- 3 giờ phiên debug, fatigue cao, user cảm giác "tạo rác hơn tạo value"

Sau đó user muốn dẹp cả project. Trao đổi → audit code thấy 85% data layer tốt (banking detection dynamic, peer resolution dynamic, NSO scraper, reconciler, quality_scoring). **Vấn đề là orchestration layer**, không phải domain layer.

→ Quyết định: **rewrite v2 = single-agent + tools, port data layer**.

## 2. Research — decisions có cơ sở

User yêu cầu nghiên cứu big tech. Em sync primary source:

- **Anthropic "Building Effective Agents"** (Dec 2024) — 6 pattern taxonomy. Recommend workflow > agent.
- **Cognition "Don't Build Multi-Agents"** (Jun 2025) — Devin team: "running multiple agents only results in fragile systems". 2 nguyên tắc: share full context, conflicting decisions = bad results.
- **Anthropic "How we built multi-agent research system"** — counterpoint, criteria hẹp (parallel, context vượt window, không interdependencies, value cao). Phoenix usecase **không đạt bar**.
- **OpenAI Agents SDK** (Mar 2025) — "maximize a single agent's capabilities first... orchestrating via code makes tasks more deterministic".
- **Anthropic Effective Context Engineering** (2025) — progressive disclosure, just-in-time retrieval, tool curation.

**Kết luận**: single-agent + tool use + skills là pattern Anthropic + Cognition + OpenAI consensus 2025-2026 cho usecase này.

## 3. Architecture chốt

Workflow (code-defined) + prompt chaining + tool use + forced structured output. **Không** autonomous agent, **không** multi-agent.

```
Phase 0 (Python parallel, NO LLM):
  ingest.fetch_all(ticker) → DataPack
  10 Tier 1 tools mandatory, raise PhaseZeroError on any fail

Phase 1 (Opus 4.7 thinking, max 15 turn):
  agent.synthesize(ticker, data_pack) → FinalReport
  DataPack injected as 1 markdown user msg
  LLM gọi Tier 2 (4 tool) + Tier 3 (2 tool) + read_skill on demand
  Loop end khi LLM gọi submit_report (forced final tool)

Post (Python, NO LLM):
  validate (Pydantic) → disclosure → save → notify
```

**17 tool**: 10 Tier 1 + 4 Tier 2 + 2 Tier 3 + 1 Final
**17 Skill markdown**: 7 lens (`analysis-discipline/`) + 10 industry (`industry-thesis/`)

## 4. Key user decisions (resolved 22 Q + 8 S)

Xem [DESIGN.md §10](DESIGN.md#10-decisions-đã-resolve) cho table đầy đủ. Highlights:

| Decision | Lý do |
|---|---|
| **Project name**: `phan-tich-dau-tu` | User chọn |
| **Model**: Opus 4.7 thinking | Latest, $115/tháng cho 3 ticker/ngày |
| **No fallback** runtime (Sonnet) | User no-silent-retry policy |
| **Cost cap**: $3/ticker hard stop | User Q13 |
| **Phase 0 fail → raise**, **Phase 1 fail → raise** | User no-silent-retry, manual rerun |
| **External Opus reviewer = ship gate**, KHÔNG self-runner | Self-runner v1 lying gap 1.6pt |
| **Skip ChromaDB giai đoạn 1** | Defer giai đoạn 2 sau v2 stable 1 tháng |
| **Bỏ LangGraph + LangChain hoàn toàn** | Plain `anthropic` SDK đủ |

## 5. Status hiện tại

**Done**:
- ✅ Research big tech agent design (primary sources)
- ✅ DESIGN.md (12 section, 22 Q resolved)
- ✅ STRUCTURE.md (file tree ~70 file, 8 S resolved)
- ✅ CLAUDE.md (comprehensive project rules)
- ✅ README.md (user-facing quickstart)
- ✅ pyproject.toml (deps + dev/test groups)
- ✅ .env.example, .gitignore
- ✅ Skeleton commit M0: tất cả file Python rỗng + skill directory rỗng
- ✅ .git initialized, first commit

**Not yet** (theo milestone DESIGN §11):
- ⏳ M1: `src/schema.py` + Hypothesis property tests
- ⏳ M2: 10 Tier 1 tool implementations + replay tests
- ⏳ M3: `src/ingest.py` Phase 0 parallel + PhaseZeroError
- ⏳ M4: Tier 2/3 tools + skill markdown content
- ⏳ M5: `src/agent.py` Phase 1 loop + system prompt
- ⏳ M6: post/{validate, disclosure, save, notify}
- ⏳ M7: main.py + 5 archetype live + Opus reviewer ≥ 8.0
- ⏳ M8: defer (cron giai đoạn 2)
- ⏳ M9: A/B harness vs ai_investment_agent v1

## 6. Bước tiếp theo cụ thể

**Bắt đầu M1 (schema)**:
1. Đọc [DESIGN.md §3](DESIGN.md#3-output-schema-finalreport) — schema spec đầy đủ
2. Implement `src/schema.py` với 8 Pydantic model + 2 hard validator (zones monotonic, components sum)
3. Implement `tests/test_schema.py` với Hypothesis property test:
   - `@given(action, confidence, risk_score)` → invariant catch corner case
   - vd: action=BUY + risk_score=90 phải fail validation
4. Verify `pytest tests/test_schema.py -v` pass

**Sau M1**: anh review trước khi sang M2 (10 Tier 1 tool).

## 7. Reference docs

| File | Khi cần |
|---|---|
| [CLAUDE.md](CLAUDE.md) | Auto-load mọi session — project rules + user prefs encoded |
| [DESIGN.md](DESIGN.md) | Source-of-truth contract, 12 section |
| [STRUCTURE.md](STRUCTURE.md) | File tree + naming convention |
| [README.md](README.md) | User-facing quickstart |
| `../phoenix/ai_investment_agent/` | v1 read-only reference (port logic data layer) |

## 8. User context cần biết

- User: Tu Tran, Vietnamese dev, vốn ban đầu ~200tr VND
- 2-session workflow: session 1 (project này) task/code; session 2 (`learning/` folder phoenix) học finance
- Ngôn ngữ: Vietnamese cho domain logic + user-facing. Mix VN/EN technical OK.
- Email: thuy.huongle244@gmail.com
- Productization target: Oct 2026 (sau FTSE upgrade)

## 9. Memory pointer

Memory phoenix project gốc (key feedbacks đã encode vào [CLAUDE.md](CLAUDE.md) §Nguyên tắc làm việc):
`/Users/tutran/.claude/projects/-Users-tutran-work-phoenix/memory/`

Quan trọng nhất:
- `feedback_no_silent_retry.md`
- `feedback_fix_by_class_not_ticker.md`
- `feedback_presence_vs_quality_checks.md`
- `feedback_quality_over_speed.md`
- `feedback_review_thorough_first_pass.md`
- `feedback_mark_tasks_done.md`
- `feedback_audit_before_phase.md`
- `feedback_user_defers_technical_priority.md`
- `feedback_explain_and_ask.md`
- `feedback_vn_data_bugs.md`

User có thể copy thủ công sang project memory mới nếu muốn.

---

**Sau khi đọc file này, session đầu tiên nên**: confirm "đã pick up context", verify trạng thái skeleton bằng `ls src/ tests/ ab_test/ skills/`, rồi đợi user chỉ định "start M1" hoặc câu hỏi cụ thể khác.
