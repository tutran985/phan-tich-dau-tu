"""Pydantic schema cho FinalReport — output cuối cùng của agent Phase 1.

Module này định nghĩa schema strict-validation mà LLM phải tuân theo khi gọi
tool submit_report. Theo DESIGN.md §3, validator cố tình ÍT (chỉ 2 hard
invariant trên FinalReport) — Opus 4.7 thinking đủ coherent, không cần
voter / consistency-gate / CoVe layer như v1.

M1 chia thành 6 sub-task (xem CLAUDE.md "Quy trình làm việc"):
  - M1a: leaf models (RiskComponent, Scenario, PeerEntry) ✅
  - M1b: composite models (RiskAssessment, ScenarioSet, QualityScores) ← HIỆN TẠI
  - M1c: thesis + recommendation + valuation
  - M1d: peer + disclosure
  - M1e: FinalReport top-level + 2 hard validator
  - M1f: tests Hypothesis trong tests/test_schema.py
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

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
        min_length=1,
        description="Sự kiện cần xảy ra để kịch bản diễn biến (≥1, không cho rỗng).",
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


# ─────────────────────────────────────────────────────────────────────────────
# Composite models — chứa list / nest của leaf models (M1a)
# ─────────────────────────────────────────────────────────────────────────────


class RiskAssessment(BaseModel):
    """Đánh giá risk: tổng 0-100 + 5 component breakdown + top risks chính."""

    risk_score: int = Field(
        ...,
        ge=0,
        le=100,
        description="Tổng điểm risk 0-100. 0 = an toàn, 100 = rủi ro cực cao.",
    )
    components: list[RiskComponent] = Field(
        ...,
        min_length=5,
        max_length=5,
        description=(
            "Đúng 5 component, mỗi component 1 trong 5 name cố định "
            "(Quality / Leverage / Growth / Technical_Flow / Macro_Industry)."
        ),
    )
    top_risks: list[str] = Field(
        ...,
        description="Danh sách rủi ro chính, mỗi item 1 câu cụ thể (có ngưỡng số).",
    )

    @model_validator(mode="after")
    def check_components_sum(self) -> "RiskAssessment":
        """Hard invariant DESIGN §3 #2: Σ component.score ≈ risk_score (tolerance ±2).

        Tolerance ±2 cho phép LLM rounding khi chấm từng component rồi cộng.
        Drift > 2 → LLM coherence break, raise để fail fast (no silent retry).
        """
        total = sum(c.score for c in self.components)
        drift = total - self.risk_score
        if abs(drift) > 2:
            raise ValueError(
                f"Σ components.score = {total} không khớp risk_score = "
                f"{self.risk_score} (drift = {drift}, cho phép tối đa ±2)."
            )
        return self

    @model_validator(mode="after")
    def check_components_unique_names(self) -> "RiskAssessment":
        """5 component phải có name distinct, đủ 5 chiều risk.

        Nếu không check, LLM có thể submit 5x cùng 1 name (vd Quality x5)
        → schema pass nhưng semantic vô nghĩa, thiếu 4 chiều risk còn lại.
        Kết hợp với min_length/max_length=5 + Literal 5 giá trị → pigeonhole
        → buộc phải đủ {Quality, Leverage, Growth, Technical_Flow, Macro_Industry}.
        """
        names = [c.name for c in self.components]
        if len(set(names)) != 5:
            raise ValueError(
                f"5 component phải có name distinct, nhận: {names}. "
                f"Yêu cầu đủ Quality / Leverage / Growth / Technical_Flow / Macro_Industry."
            )
        return self


class ScenarioSet(BaseModel):
    """Bộ 3 kịch bản Bull/Base/Bear + giá mục tiêu trọng số xác suất."""

    bull: Scenario = Field(..., description="Kịch bản tốt — giá vượt target.")
    base: Scenario = Field(..., description="Kịch bản trung tính — giá theo CTCK consensus.")
    bear: Scenario = Field(..., description="Kịch bản xấu — giá rớt về stop_loss.")
    prob_weighted_tp: float = Field(
        ...,
        gt=0,
        description=(
            "Giá mục tiêu trọng số xác suất = "
            "Σ scenario.probability × scenario.target_price."
        ),
    )

    @model_validator(mode="after")
    def check_probability_sum(self) -> "ScenarioSet":
        """Hard math invariant: Bull + Base + Bear xác suất = 1.0 ± 0.02.

        Nếu không check, LLM có thể submit Bull=0.1, Base=0.2, Bear=0.2
        (tổng 0.5) → prob_weighted_tp tính ra vô nghĩa, sai phía sau (M5 agent
        report, M7 reviewer chấm tiêu chí #9 'scenario probability hợp lý').
        Tolerance ±0.02 dành cho float rounding, không phải LLM 'chém'.
        """
        total = self.bull.probability + self.base.probability + self.bear.probability
        if abs(total - 1.0) > 0.02:
            raise ValueError(
                f"Σ bull+base+bear probability = {total:.3f}, phải = 1.0 ±0.02. "
                f"prob_weighted_tp sẽ vô nghĩa nếu tổng ≠ 1."
            )
        return self


class QualityScores(BaseModel):
    """4 quality score truyền thống + danh sách red flag.

    Tất cả 4 score Optional vì banking sector skip nhiều score (vd Sloan
    accruals không apply cho bank do cấu trúc BCTC khác). Banking dùng
    NIM / NPL / CAR thay thế ở narrative khác.
    """

    piotroski_f: int | None = Field(
        None,
        ge=0,
        le=9,
        description="Piotroski F-Score 0-9. ≥7 = chất lượng tốt. None nếu sector không apply.",
    )
    beneish_m: float | None = Field(
        None,
        description="Beneish M-Score. < -2.22 = an toàn, > -1.78 = nghi gian lận EPS.",
    )
    sloan_accruals_pct: float | None = Field(
        None,
        description="Sloan accruals (%). > 10% = chất lượng EPS thấp (nhiều accrual ảo).",
    )
    altman_z: float | None = Field(
        None,
        description="Altman Z-Score. > 3 = an toàn, 1.8-3 = grey, < 1.8 = nguy cơ phá sản.",
    )
    red_flags: list[str] = Field(
        default_factory=list,
        description="Danh sách red flag phát hiện (vd 'DSO tăng 60% YoY 3 quý liên tiếp').",
    )
