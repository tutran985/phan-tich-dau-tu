"""Pydantic FinalReport + sub-models — strict validation cho output Phase 1.

M1 deliverable. 9 hard validators chia 2 cấp:
- StockRecommendation: zones monotonic, BUY R:R≥2.5, ABSTAIN zones=None
- RiskAssessment: 5 component unique names, components.sum ≈ risk_score ±2
- ScenarioSet: probability sum = 1.0 ±0.02
- ValuationData: confidence_interval ordered
- FinalReport: risk>85→AVOID/SELL, AVOID/ABSTAIN→valuation+scenarios=None,
  disclosure.ticker khớp recommendation.ticker

Validators cố tình KHÔNG check: action-confidence range (CONF-01), consensus
band (RATE-01), industry catalyst keyword — đã chứng minh v1 brittle.
Để Opus thinking + lens-risk skill lo phần soft.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator

# ═══════════════════════════════════════════════════════════════════════════
# Type aliases
# ═══════════════════════════════════════════════════════════════════════════

ActionLiteral = Literal["BUY", "HOLD", "SELL", "AVOID", "ABSTAIN"]
PositionTypeLiteral = Literal["BUY_ZONE", "IN_ZONE", "ABOVE_ZONE", "N/A"]
TimeframeLiteral = Literal["1-3M", "3-6M", "6-12M", "12M+"]
RiskComponentName = Literal["Quality", "Leverage", "Growth", "Technical_Flow", "Macro_Industry"]
ValuationMethod = Literal["DCF", "Multiples", "DDM", "Triangulated"]


# ═══════════════════════════════════════════════════════════════════════════
# Sub-models
# ═══════════════════════════════════════════════════════════════════════════


class InvestmentThesis(BaseModel):
    """Luận điểm đầu tư cốt lõi: định giá sai, catalyst, invalidation, lợi thế."""

    mispricing_gap: str = Field(
        ...,
        min_length=80,
        description=(
            "Lý do thị trường định giá sai. Format gợi ý: 'Thị trường định "
            "giá X ở P/E A vì... nhưng đáng P/E B bởi...'. Tối thiểu 2 lý do."
        ),
    )
    catalysts: list[str] = Field(
        ...,
        min_length=2,
        description="Catalyst với thời điểm cụ thể. Tối thiểu 2.",
    )
    invalidation_triggers: list[str] = Field(
        ...,
        min_length=2,
        description="Điều kiện invalidate thesis với ngưỡng số. Tối thiểu 2.",
    )
    moat: str = Field(..., min_length=20, description="Lợi thế cạnh tranh 1-2 câu.")


class RiskComponent(BaseModel):
    """1 thành phần trong 5-component risk score (tổng = risk_score)."""

    name: RiskComponentName
    score: int = Field(..., ge=0, le=20)
    reason: str = Field(..., min_length=10)


class RiskAssessment(BaseModel):
    """Risk 0-100, breakdown 5 component, top risks list."""

    risk_score: int = Field(..., ge=0, le=100)
    components: list[RiskComponent] = Field(..., min_length=5, max_length=5)
    top_risks: list[str] = Field(..., min_length=3, max_length=5)

    @model_validator(mode="after")
    def check_components_unique_names(self) -> "RiskAssessment":
        names = [c.name for c in self.components]
        if len(set(names)) != 5:
            raise ValueError(
                f"Risk components phải có 5 name unique "
                f"(Quality/Leverage/Growth/Technical_Flow/Macro_Industry), "
                f"nhận: {names}"
            )
        return self

    @model_validator(mode="after")
    def check_components_sum(self) -> "RiskAssessment":
        total = sum(c.score for c in self.components)
        drift = total - self.risk_score
        if abs(drift) > 2:
            raise ValueError(
                f"Risk components.sum ({total}) phải khớp risk_score "
                f"({self.risk_score}) ±2, drift={drift}"
            )
        return self


class ValuationData(BaseModel):
    """DCF/multiples/DDM triangulation. None khi action ∈ {AVOID, ABSTAIN}."""

    fair_value: float = Field(..., gt=0)
    method: ValuationMethod
    upside_pct: float = Field(..., description="(fair_value - current_price) / current_price * 100")
    confidence_interval: Optional[tuple[float, float]] = None
    assumptions: dict = Field(
        ...,
        description="WACC, growth, terminal, ... — keys phụ thuộc method",
    )

    @model_validator(mode="after")
    def check_ci_ordered(self) -> "ValuationData":
        if self.confidence_interval is not None:
            low, high = self.confidence_interval
            if low <= 0:
                raise ValueError(f"confidence_interval low ({low}) phải > 0")
            if low > high:
                raise ValueError(
                    f"confidence_interval low ({low}) phải ≤ high ({high})"
                )
        return self


class Scenario(BaseModel):
    """1 scenario: Bull/Base/Bear với probability + target + triggers."""

    probability: float = Field(..., ge=0, le=1)
    target_price: float = Field(..., gt=0)
    rationale: str = Field(..., min_length=20)
    triggers: list[str] = Field(..., min_length=1)


class ScenarioSet(BaseModel):
    """Bộ 3 scenario + probability-weighted target. None khi AVOID/ABSTAIN."""

    bull: Scenario
    base: Scenario
    bear: Scenario
    prob_weighted_tp: float = Field(..., gt=0)

    @model_validator(mode="after")
    def check_probabilities_sum(self) -> "ScenarioSet":
        total = self.bull.probability + self.base.probability + self.bear.probability
        if abs(total - 1.0) > 0.02:
            raise ValueError(
                f"Bull+Base+Bear probability tổng = {total:.3f}, "
                f"phải = 1.0 ± 0.02"
            )
        return self


class QualityScores(BaseModel):
    """Piotroski/Beneish/Sloan/Altman + red_flags. Cho phép None (banking sector)."""

    piotroski_f: Optional[int] = Field(None, ge=0, le=9)
    beneish_m: Optional[float] = None
    sloan_accruals_pct: Optional[float] = None
    altman_z: Optional[float] = None
    red_flags: list[str] = Field(default_factory=list)


class PeerEntry(BaseModel):
    """1 peer trong industry comparison."""

    code: str = Field(..., min_length=2, max_length=10)
    pe: Optional[float] = None
    pb: Optional[float] = None
    roe: Optional[float] = None
    eps: Optional[float] = None
    mcap: Optional[float] = None


class PeerComparison(BaseModel):
    """Industry classification + 5-10 peer + avg/median benchmark."""

    industry_level2: str = Field(..., min_length=2)
    industry_level3: Optional[str] = None
    peer_count: int = Field(..., ge=2)
    peers: list[PeerEntry] = Field(..., min_length=2)
    industry_avg: dict = Field(default_factory=dict)
    industry_median: dict = Field(default_factory=dict)


class Disclosure(BaseModel):
    """8 fields populated post-LLM, deterministic từ state + datetime."""

    report_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    ticker: str = Field(..., min_length=2, max_length=10)
    industry_bucket: str
    data_sources: list[str] = Field(..., min_length=1)
    model_used: str
    cost_usd: float = Field(..., ge=0)
    duration_seconds: int = Field(..., ge=0)
    not_investment_advice: str = Field(..., min_length=20)


# ═══════════════════════════════════════════════════════════════════════════
# StockRecommendation — action + zones + thesis (core decision)
# ═══════════════════════════════════════════════════════════════════════════


class StockRecommendation(BaseModel):
    """Action + confidence + zones + thesis. Output cốt lõi của agent."""

    ticker: str = Field(..., min_length=2, max_length=10)
    action: ActionLiteral
    confidence: int = Field(..., ge=1, le=10)
    position_size_pct: float = Field(..., ge=0, le=25)

    # Price zones (None khi action ∈ {AVOID, ABSTAIN})
    buy_zone_low: Optional[float] = Field(None, gt=0)
    buy_zone_high: Optional[float] = Field(None, gt=0)
    sell_target: Optional[float] = Field(None, gt=0)
    stop_loss: Optional[float] = Field(None, gt=0)

    # Position management
    position_type: PositionTypeLiteral
    timeframe: TimeframeLiteral
    risk_reward_ratio: Optional[float] = Field(None, gt=0)

    # Thesis + reasoning
    thesis: InvestmentThesis
    reasoning: str = Field(..., min_length=100, description="3-5 câu narrative VN")

    @model_validator(mode="after")
    def check_zones_monotonic_for_buy(self) -> "StockRecommendation":
        """BUY: stop_loss < buy_zone_low ≤ buy_zone_high < sell_target."""
        if self.action != "BUY":
            return self

        zones = [self.stop_loss, self.buy_zone_low, self.buy_zone_high, self.sell_target]
        if any(z is None for z in zones):
            raise ValueError(
                f"BUY yêu cầu đủ 4 zones (stop_loss, buy_zone_low, "
                f"buy_zone_high, sell_target), nhận: {zones}"
            )

        # type narrowing: tất cả đều non-None tại đây
        sl, bl, bh, st_ = self.stop_loss, self.buy_zone_low, self.buy_zone_high, self.sell_target
        assert sl is not None and bl is not None and bh is not None and st_ is not None

        if not (sl < bl <= bh < st_):
            raise ValueError(
                f"BUY zones phải monotonic stop_loss < buy_zone_low ≤ "
                f"buy_zone_high < sell_target. Nhận: stop={sl}, "
                f"buy_low={bl}, buy_high={bh}, sell={st_}"
            )
        return self

    @model_validator(mode="after")
    def check_buy_rr_ratio(self) -> "StockRecommendation":
        """BUY phải có R:R ≥ 2.5."""
        if self.action == "BUY":
            if self.risk_reward_ratio is None:
                raise ValueError("BUY yêu cầu risk_reward_ratio (≥2.5)")
            if self.risk_reward_ratio < 2.5:
                raise ValueError(
                    f"BUY yêu cầu risk_reward_ratio ≥ 2.5, "
                    f"nhận {self.risk_reward_ratio}"
                )
        return self

    @model_validator(mode="after")
    def check_abstain_zones_none(self) -> "StockRecommendation":
        """ABSTAIN: tất cả zones = None, position_type = N/A."""
        if self.action == "ABSTAIN":
            zones = [self.stop_loss, self.buy_zone_low, self.buy_zone_high, self.sell_target]
            if any(z is not None for z in zones):
                raise ValueError(
                    f"ABSTAIN yêu cầu zones = None, nhận: {zones}"
                )
            if self.position_type != "N/A":
                raise ValueError(
                    f"ABSTAIN yêu cầu position_type=N/A, nhận: {self.position_type}"
                )
        return self


# ═══════════════════════════════════════════════════════════════════════════
# FinalReport — top-level submit_report tool input
# ═══════════════════════════════════════════════════════════════════════════


class FinalReport(BaseModel):
    """Output của submit_report tool. Schema validate sau khi LLM submit."""

    recommendation: StockRecommendation
    risk: RiskAssessment
    valuation: Optional[ValuationData] = None
    scenarios: Optional[ScenarioSet] = None
    quality_scores: QualityScores
    peer_comparison: Optional[PeerComparison] = None

    # Per-lens narrative (LLM-generated, ~300-500 token mỗi cái)
    macro_narrative: str = Field(..., min_length=100)
    financial_narrative: str = Field(..., min_length=100)
    technical_narrative: str = Field(..., min_length=100)
    news_narrative: str = Field(..., min_length=100)
    fraud_narrative: str = Field(..., min_length=50)
    risk_narrative: str = Field(..., min_length=100)

    # Post-LLM populated by post.disclosure
    disclosure: Optional[Disclosure] = None

    @model_validator(mode="after")
    def check_action_risk_consistency(self) -> "FinalReport":
        """risk_score > 85 → action ∈ {AVOID, SELL}."""
        if self.risk.risk_score > 85 and self.recommendation.action not in {"AVOID", "SELL"}:
            raise ValueError(
                f"risk_score={self.risk.risk_score} > 85 yêu cầu action ∈ "
                f"{{AVOID, SELL}}, nhận: {self.recommendation.action}"
            )
        return self

    @model_validator(mode="after")
    def check_avoid_abstain_no_valuation(self) -> "FinalReport":
        """AVOID/ABSTAIN: valuation + scenarios phải None."""
        if self.recommendation.action in {"AVOID", "ABSTAIN"}:
            if self.valuation is not None:
                raise ValueError(
                    f"action={self.recommendation.action} yêu cầu valuation=None"
                )
            if self.scenarios is not None:
                raise ValueError(
                    f"action={self.recommendation.action} yêu cầu scenarios=None"
                )
        return self

    @model_validator(mode="after")
    def check_disclosure_ticker_match(self) -> "FinalReport":
        """disclosure.ticker phải khớp recommendation.ticker (nếu populated)."""
        if self.disclosure is not None:
            if self.disclosure.ticker != self.recommendation.ticker:
                raise ValueError(
                    f"disclosure.ticker ({self.disclosure.ticker}) ≠ "
                    f"recommendation.ticker ({self.recommendation.ticker})"
                )
        return self
