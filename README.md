# phan-tich-dau-tu

Single-agent Vietnamese stock analysis tool. Claude Opus 4.7 thinking + 17 data tools + filesystem-based skills (Anthropic Agent Skills pattern).

> **Status**: skeleton (Apr 2026). Code chưa implement. Đọc [DESIGN.md](DESIGN.md) + [STRUCTURE.md](STRUCTURE.md) trước.

## Architecture

2-phase workflow (không phải multi-agent, không phải autonomous agent):

- **Phase 0 — Ingest** (Python, parallel, deterministic, no LLM): gọi 10 Tier 1 tool song song → DataPack đầy đủ. Tool fail → raise + exit.
- **Phase 1 — Synthesize** (Opus 4.7 thinking): nhận DataPack, gọi Tier 2/3 + skills theo nhu cầu, output FinalReport qua `submit_report` forced tool.
- **Post** (Python, no LLM): validate schema, attach disclosure, save JSON, send Telegram + email.

## Quick start (sau khi M7 ship)

```bash
# Setup
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env  # fill in API keys

# Analyze 1 ticker
python -m src.main FPT

# Run tests (M1-M7)
pytest

# Run with live LLM (M7 e2e)
PHOENIX_LIVE_TEST=1 pytest tests/test_e2e.py
```

## Project layout

Xem [STRUCTURE.md](STRUCTURE.md) chi tiết. Tóm tắt:

```
src/         # 6 core file + tools/ (17 tool) + post/ (4 file) + utils/
skills/      # 17 markdown (7 lens + 10 industry bucket)
tests/       # archetype fixtures + replay tests + e2e
ab_test/     # M9 — A/B vs ai_investment_agent baseline (defer)
scripts/     # dev utility (replay_one, refresh_fixtures, inspect_report)
data/        # gitignored runtime output
```

## Documentation

- [DESIGN.md](DESIGN.md) — design contract: triết lý, architecture, schema, tool spec, eval plan, decisions
- [STRUCTURE.md](STRUCTURE.md) — file tree với 1-line description mỗi file
- `docs/` — defer giai đoạn 2 (ARCHITECTURE, ADDING_A_TOOL, ADDING_AN_INDUSTRY, TROUBLESHOOTING)

## Why this architecture

Replaces a multi-agent LangGraph predecessor (`ai_investment_agent/`) that scaled out of control (23.5k LOC, 13 nodes, retry loops, self-runner score 9.27 vs external Opus reviewer 7.67 — internal evals lying).

Single-agent + tools chosen based on:
- Anthropic "Building Effective Agents" (Dec 2024) — workflow > agent for predictable output shape
- Cognition "Don't Build Multi-Agents" (Jun 2025) — share full context, conflicting decisions kill quality
- OpenAI Agents SDK guidance — maximize single agent before going multi

Target: ~5000 LOC (-80% vs predecessor), external Opus reviewer rubric ≥ 8.0/10 on 5 archetype.
