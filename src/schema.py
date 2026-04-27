"""Pydantic schema cho FinalReport — output cuối cùng của agent Phase 1.

Module này định nghĩa schema strict-validation mà LLM phải tuân theo khi gọi
tool submit_report. Theo DESIGN.md §3, validator cố tình ÍT (chỉ 2 hard
invariant trên FinalReport) — Opus 4.7 thinking đủ coherent, không cần
voter / consistency-gate / CoVe layer như v1.

M1 chia thành 6 sub-task (xem CLAUDE.md "Quy trình làm việc"):
  - M1a: leaf models (RiskComponent, Scenario, PeerEntry) ✅
  - M1b: composite models (RiskAssessment, ScenarioSet, QualityScores) ✅
  - M1c: thesis + recommendation + valuation ✅
  - M1d: peer + disclosure ← HIỆN TẠI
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

# 5 hành động khuyến nghị. ABSTAIN khi LLM không đủ dữ liệu / fail Tier 1.
ActionLiteral = Literal["BUY", "HOLD", "SELL", "AVOID", "ABSTAIN"]

# Vị trí giá hiện tại so với buy_zone. N/A khi AVOID/ABSTAIN (không có zone).
PositionTypeLiteral = Literal["BUY_ZONE", "IN_ZONE", "ABOVE_ZONE", "N/A"]

# Khung thời gian nắm giữ dự kiến.
TimeframeLiteral = Literal["1-3M", "3-6M", "6-12M", "12M+"]

# Phương pháp định giá. Triangulated = trung bình có trọng số DCF + Multiples.
ValuationMethod = Literal["DCF", "Multiples", "DDM", "Triangulated"]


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


# ─────────────────────────────────────────────────────────────────────────────
# Thesis + Recommendation + Valuation (M1c) — trái tim báo cáo
# ─────────────────────────────────────────────────────────────────────────────


class InvestmentThesis(BaseModel):
    """Luận điểm đầu tư cốt lõi: định giá sai, catalyst, invalidation, lợi thế."""

    mispricing_gap: str = Field(
        ...,
        description=(
            "Lý do thị trường định giá sai. Format gợi ý: 'Thị trường định giá X "
            "ở P/E A vì... nhưng đáng P/E B bởi...'. Tối thiểu 2 lý do (≥2 'vì')."
        ),
    )
    catalysts: list[str] = Field(
        ...,
        min_length=2,
        description="Catalyst với thời điểm cụ thể (vd 'Petronas ký Q3/2026'). ≥2.",
    )
    invalidation_triggers: list[str] = Field(
        ...,
        min_length=2,
        description=(
            "Điều kiện invalidate thesis với ngưỡng số (vd 'EPS Q2 < 1200 VND'). ≥2."
        ),
    )
    moat: str = Field(
        ...,
        description="Lợi thế cạnh tranh 1-2 câu (brand, scale, switching cost, ...).",
    )


class StockRecommendation(BaseModel):
    """Action + zones + thesis. Trái tim báo cáo, output cốt lõi của agent."""

    ticker: str = Field(..., description="Mã cổ phiếu VN (vd 'FPT', 'HSG').")
    action: ActionLiteral = Field(..., description="Hành động khuyến nghị.")
    confidence: int = Field(
        ...,
        ge=1,
        le=10,
        description="Độ tin cậy quyết định 1-10. 10 = rất chắc.",
    )
    position_size_pct: float = Field(
        ...,
        ge=0,
        le=25,
        description=(
            "Tỷ trọng đề xuất trên tổng vốn (%). 0 cho HOLD/AVOID/ABSTAIN, "
            "≤25 cho BUY (cap an toàn)."
        ),
    )

    # Price zones — None khi action ∈ {AVOID, ABSTAIN} (validator C bắt)
    buy_zone_low: float | None = Field(
        None, gt=0, description="Giá vào thấp (VND). None nếu AVOID/ABSTAIN."
    )
    buy_zone_high: float | None = Field(
        None, gt=0, description="Giá vào cao (VND). None nếu AVOID/ABSTAIN."
    )
    sell_target: float | None = Field(
        None, gt=0, description="Giá chốt lời mục tiêu (VND). None nếu AVOID/ABSTAIN."
    )
    stop_loss: float | None = Field(
        None, gt=0, description="Giá cắt lỗ (VND). None nếu AVOID/ABSTAIN."
    )

    # Position management
    position_type: PositionTypeLiteral = Field(
        ...,
        description=(
            "BUY_ZONE = giá hiện tại trong vùng mua, IN_ZONE = chạm zone, "
            "ABOVE_ZONE = đã vượt zone, N/A nếu AVOID/ABSTAIN."
        ),
    )
    timeframe: TimeframeLiteral = Field(
        ..., description="Khung thời gian dự kiến nắm giữ."
    )
    risk_reward_ratio: float | None = Field(
        None,
        gt=0,
        description=(
            "(sell_target - entry) / (entry - stop_loss). ≥2.5 cho BUY, "
            "None cho AVOID/ABSTAIN."
        ),
    )

    # Thesis + reasoning
    thesis: InvestmentThesis = Field(..., description="Luận điểm đầu tư chi tiết.")
    reasoning: str = Field(
        ...,
        description="Tóm tắt 3-5 câu vì sao chốt action này (Vietnamese narrative).",
    )

    @model_validator(mode="after")
    def check_zones_monotonic(self) -> "StockRecommendation":
        """Hard invariant DESIGN §3 #1: BUY → stop_loss < buy_zone_low ≤ buy_zone_high < sell_target.

        Nếu sai monotonic, semantic giao dịch vô nghĩa (vd stop_loss đặt trên
        buy_zone → cắt lỗ trước khi mua). Validator chỉ check khi action=BUY;
        action khác (HOLD/SELL/AVOID/ABSTAIN) không bắt buộc đủ 4 zones tại
        validator này (validator C lo phần AVOID/ABSTAIN).
        """
        if self.action != "BUY":
            return self

        sl = self.stop_loss
        bl = self.buy_zone_low
        bh = self.buy_zone_high
        st = self.sell_target

        if sl is None or bl is None or bh is None or st is None:
            raise ValueError(
                f"BUY yêu cầu đủ 4 zones (stop_loss, buy_zone_low, buy_zone_high, "
                f"sell_target), nhận: stop={sl}, buy_low={bl}, buy_high={bh}, sell={st}"
            )

        if not (sl < bl <= bh < st):
            raise ValueError(
                f"BUY zones phải monotonic stop_loss < buy_zone_low ≤ buy_zone_high "
                f"< sell_target. Nhận: stop={sl}, buy_low={bl}, buy_high={bh}, sell={st}"
            )
        return self

    @model_validator(mode="after")
    def check_buy_rr_ratio(self) -> "StockRecommendation":
        """BUY phải có risk_reward_ratio ≥ 2.5 (DESIGN §3 spec).

        Nếu R:R < 2.5, kỳ vọng lợi nhuận không bù risk → không đáng vào lệnh.
        Tool M3 compute_position_sizing cũng yêu cầu R:R ≥ 2.5 để tính tier
        prices. Bắt ở schema → fail fast trước khi vào pipeline downstream.
        """
        if self.action != "BUY":
            return self
        if self.risk_reward_ratio is None:
            raise ValueError("BUY yêu cầu risk_reward_ratio (≥2.5), nhận None.")
        if self.risk_reward_ratio < 2.5:
            raise ValueError(
                f"BUY yêu cầu risk_reward_ratio ≥ 2.5, nhận {self.risk_reward_ratio}."
            )
        return self

    @model_validator(mode="after")
    def check_abstain_zones_none(self) -> "StockRecommendation":
        """AVOID/ABSTAIN: tất cả 4 zones = None, position_type = N/A.

        Structural consistency — nếu LLM nói "ABSTAIN" (không có quan điểm) mà
        vẫn submit zones, có nghĩa LLM mâu thuẫn nội bộ. Buộc sạch để
        downstream (M5 narrative, M6 notify) không gen text sai.
        """
        if self.action not in {"AVOID", "ABSTAIN"}:
            return self

        zones = (self.stop_loss, self.buy_zone_low, self.buy_zone_high, self.sell_target)
        if any(z is not None for z in zones):
            raise ValueError(
                f"action={self.action} yêu cầu tất cả zones = None, nhận: {zones}"
            )
        if self.position_type != "N/A":
            raise ValueError(
                f"action={self.action} yêu cầu position_type='N/A', "
                f"nhận: '{self.position_type}'"
            )
        return self


class ValuationData(BaseModel):
    """DCF / Multiples / DDM triangulation. Optional ở FinalReport (None khi AVOID/ABSTAIN)."""

    fair_value: float = Field(
        ..., gt=0, description="Giá hợp lý theo method (VND/cổ phiếu)."
    )
    method: ValuationMethod = Field(
        ...,
        description="Phương pháp định giá. Triangulated = trung bình có trọng số DCF + Multiples.",
    )
    upside_pct: float = Field(
        ...,
        description=(
            "(fair_value - current_price) / current_price * 100. "
            "Có thể âm (overvalued)."
        ),
    )
    confidence_interval: tuple[float, float] | None = Field(
        None,
        description="Khoảng tin cậy giá hợp lý (low, high). None nếu method không hỗ trợ.",
    )
    assumptions: dict = Field(
        ...,
        description=(
            "Giả định chính theo method (vd DCF: {'wacc': 0.12, 'growth': 0.05, "
            "'terminal_g': 0.03}). Schema không enforce key — method-dependent."
        ),
    )

    @model_validator(mode="after")
    def check_ci_ordered(self) -> "ValuationData":
        """confidence_interval (low, high): low > 0 và low ≤ high (math sanity).

        LLM có thể submit (90, 80) thay vì (80, 90) — bắt sớm để M5 narrative
        không in 'khoảng [90; 80]' (vô nghĩa).
        """
        if self.confidence_interval is None:
            return self
        low, high = self.confidence_interval
        if low <= 0:
            raise ValueError(f"confidence_interval low ({low}) phải > 0.")
        if low > high:
            raise ValueError(
                f"confidence_interval low ({low}) phải ≤ high ({high})."
            )
        return self


# ─────────────────────────────────────────────────────────────────────────────
# Peer + Disclosure (M1d)
# ─────────────────────────────────────────────────────────────────────────────


class PeerComparison(BaseModel):
    """So sánh ticker với 2-15 peer cùng industry — context chấm tiêu chí #8.

    Diverge khỏi DESIGN §3: bỏ field `peer_count` (redundant với len(peers)).
    Code downstream dùng `len(comparison.peers)` thay vì `comparison.peer_count`.
    """

    industry_level2: str = Field(
        ...,
        description="Phân ngành cấp 2 từ tool get_peers (vd 'Steel & Iron').",
    )
    industry_level3: str | None = Field(
        None,
        description="Phân ngành cấp 3 chi tiết (vd 'Steel - Galvanized'). None nếu không có.",
    )
    peers: list[PeerEntry] = Field(
        ...,
        min_length=2,
        max_length=15,
        description=(
            "Danh sách peer hiển thị (2-15). DESIGN §3 spec 5-10 peer — "
            "schema nới 2-15 cho industry ít/nhiều peer."
        ),
    )
    industry_avg: dict = Field(
        default_factory=dict,
        description=(
            "Trung bình industry (vd {'pe': 12.5, 'pb': 1.8, 'roe': 15.0}). "
            "Banking dùng key NIM/NPL/CAR thay PE/PB — schema không enforce key."
        ),
    )
    industry_median: dict = Field(
        default_factory=dict,
        description="Median industry (cùng key với industry_avg).",
    )


class Disclosure(BaseModel):
    """8 field metadata báo cáo, populate sau khi LLM xong (M6 post/disclosure.py).

    LLM KHÔNG gen 8 field này — Python populate deterministic từ:
      - report_date / ticker: input args
      - industry_bucket: detect từ peers industry → match keyword
      - data_sources: aggregate từ ToolResult.source của 10 Tier 1 tool
      - model_used: từ config (vd 'claude-opus-4-7')
      - cost_usd: từ cost_logger.summary()
      - duration_seconds: time.time() diff
      - not_investment_advice: boilerplate VN cố định
    """

    report_date: str = Field(
        ...,
        pattern=r"^\d{4}-\d{2}-\d{2}$",
        description="Ngày báo cáo, ISO format YYYY-MM-DD (vd '2026-04-27').",
    )
    ticker: str = Field(
        ...,
        description="Mã (validator M1e check khớp recommendation.ticker).",
    )
    industry_bucket: str = Field(
        ...,
        description="Bucket industry detect từ peers (vd 'steel', 'bank', 'tech', 'generic').",
    )
    data_sources: list[str] = Field(
        ...,
        min_length=1,
        description="Nguồn dữ liệu tool sử dụng (vd ['VNDIRECT', 'NSO', 'Tavily']).",
    )
    model_used: str = Field(
        ...,
        description="Model + version (vd 'claude-opus-4-7').",
    )
    cost_usd: float = Field(
        ...,
        ge=0,
        description="Tổng chi phí $/run từ token usage_metadata (Phase 1 only).",
    )
    duration_seconds: int = Field(
        ...,
        ge=0,
        description="Wall-clock time từ start analyze(ticker) đến save JSON.",
    )
    not_investment_advice: str = Field(
        ...,
        description="Boilerplate disclaimer Vietnamese (vd 'Báo cáo không phải khuyến nghị đầu tư...').",
    )
