"""Pydantic schema cho FinalReport — output cuối cùng của agent Phase 1.

Module này định nghĩa schema strict-validation mà LLM phải tuân theo khi gọi
tool submit_report. Theo DESIGN.md §3, validator cố tình ÍT (chỉ 2 hard
invariant trên FinalReport) — Opus 4.7 thinking đủ coherent, không cần
voter / consistency-gate / CoVe layer như v1.

M1 chia thành 6 sub-task (xem CLAUDE.md "Quy trình làm việc"):
  - M1a: leaf models (RiskComponent, Scenario, PeerEntry) ← FILE NÀY HIỆN TẠI
  - M1b: composite models (RiskAssessment, ScenarioSet, QualityScores)
  - M1c: thesis + recommendation + valuation
  - M1d: peer + disclosure
  - M1e: FinalReport top-level + 2 hard validator
  - M1f: tests Hypothesis trong tests/test_schema.py
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# ─────────────────────────────────────────────────────────────────────────────
# Type aliases — Literal dùng chung cho các enum-like field
# ─────────────────────────────────────────────────────────────────────────────

# 5 thành phần của risk score, mỗi cái 0-20 điểm, tổng = risk_score (0-100).
# Tên cố định để validator M1b có thể check uniqueness và match đủ 5.
RiskComponentName = Literal[
    "Quality",         # chất lượng BCTC (Piotroski / Beneish / Sloan / Altman)
    "Leverage",        # đòn bẩy (D/E, interest coverage, NPL với bank)
    "Growth",          # tăng trưởng doanh thu / EPS YoY
    "Technical_Flow",  # technical stage + dòng tiền (foreign / prop)
    "Macro_Industry",  # macro + ngành (CPI, lãi suất, commodity)
]


# ─────────────────────────────────────────────────────────────────────────────
# Leaf models — không nest model khác, chưa có validator
# ─────────────────────────────────────────────────────────────────────────────


class RiskComponent(BaseModel):
    """Một thành phần trong 5-component risk score (tổng = risk_score)."""

    name: RiskComponentName = Field(
        ...,
        description="Tên thành phần risk (1 trong 5 loại cố định).",
    )
    score: int = Field(
        ...,
        ge=0,
        le=20,
        description="Điểm risk của thành phần, 0-20. 0 = không rủi ro, 20 = cực cao.",
    )
    reason: str = Field(
        ...,
        description="Giải thích chấm điểm (1-2 câu, có số cụ thể + nguồn).",
    )


class Scenario(BaseModel):
    """Một kịch bản (Bull / Base / Bear) trong ScenarioSet."""

    probability: float = Field(
        ...,
        ge=0,
        le=1,
        description="Xác suất kịch bản xảy ra (0.0-1.0). Bull+Base+Bear = 1.0.",
    )
    target_price: float = Field(
        ...,
        gt=0,
        description="Giá mục tiêu nếu kịch bản xảy ra (VND/cổ phiếu).",
    )
    rationale: str = Field(
        ...,
        description="Lý do của xác suất + giá mục tiêu này (1-2 câu).",
    )
    triggers: list[str] = Field(
        ...,
        description="Sự kiện cần xảy ra để kịch bản diễn biến.",
    )


class PeerEntry(BaseModel):
    """Một peer cùng industry để so sánh trong PeerComparison.peers."""

    code: str = Field(
        ...,
        description="Mã ticker peer (vd 'HPG', 'NKG').",
    )
    pe: float | None = Field(
        None,
        description="P/E TTM của peer. None nếu không lấy được (vd EPS âm).",
    )
    pb: float | None = Field(
        None,
        description="P/B của peer. None nếu không lấy được.",
    )
    roe: float | None = Field(
        None,
        description="ROE TTM (%) của peer. None nếu không lấy được.",
    )
    eps: float | None = Field(
        None,
        description="EPS TTM (VND) của peer. None nếu không lấy được.",
    )
    mcap: float | None = Field(
        None,
        description="Vốn hoá thị trường (tỷ VND). None nếu không lấy được.",
    )
