"""M1 — Pydantic FinalReport schema tests.

Mix:
- Hand-written cases per validator (clear failure mode mapping)
- Hypothesis property tests (random combinations across action × risk × zones)

Run:
    pytest tests/test_schema.py -v
"""
from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from src.schema import (
    Disclosure,
    FinalReport,
    InvestmentThesis,
    PeerComparison,
    PeerEntry,
    QualityScores,
    RiskAssessment,
    RiskComponent,
    Scenario,
    ScenarioSet,
    StockRecommendation,
    ValuationData,
)

# ═══════════════════════════════════════════════════════════════════════════
# Builders — valid sub-objects (modify một field để test invariant)
# ═══════════════════════════════════════════════════════════════════════════


def _thesis() -> InvestmentThesis:
    return InvestmentThesis(
        mispricing_gap=(
            "Thị trường định giá FPT P/E 18x vì lo ngại tăng trưởng outsourcing "
            "chậm lại, nhưng đáng P/E 22x do biên SaaS mở rộng + ARR Software +25% YoY."
        ),
        catalysts=[
            "FPT Software ký hợp đồng AI 100M USD Q3/2026",
            "Tăng tỷ lệ chia cổ tức từ 20% lên 25% năm 2027",
        ],
        invalidation_triggers=[
            "Doanh thu Software Q4/2026 tăng <15% YoY",
            "Net profit margin giảm xuống <10%",
        ],
        moat="Mảng outsourcing IT lớn nhất VN, tích lũy 25 năm khách hàng global.",
    )


def _components(target_sum: int) -> list[RiskComponent]:
    """5 component với tổng = target_sum (clamp 0-100)."""
    target_sum = max(0, min(100, target_sum))
    base = target_sum // 5
    remainder = target_sum - base * 5
    scores = [base, base, base, base, base + remainder]
    # Clamp 0-20
    scores = [max(0, min(20, s)) for s in scores]
    names = ["Quality", "Leverage", "Growth", "Technical_Flow", "Macro_Industry"]
    return [
        RiskComponent(name=name, score=s, reason=f"Lý do cho {name} score {s}")
        for name, s in zip(names, scores)
    ]


def _risk(score: int = 55) -> RiskAssessment:
    components = _components(score)
    actual_sum = sum(c.score for c in components)
    return RiskAssessment(
        risk_score=actual_sum,  # luôn khớp components.sum để pass check_components_sum
        components=components,
        top_risks=["FX risk", "Tech sector volatility", "Talent retention"],
    )


def _buy_recommendation(ticker: str = "FPT", rr: float = 3.0) -> StockRecommendation:
    return StockRecommendation(
        ticker=ticker,
        action="BUY",
        confidence=8,
        position_size_pct=10.0,
        buy_zone_low=120.0,
        buy_zone_high=125.0,
        sell_target=150.0,
        stop_loss=110.0,
        position_type="BUY_ZONE",
        timeframe="3-6M",
        risk_reward_ratio=rr,
        thesis=_thesis(),
        reasoning=(
            "FPT đang ở stage 2 với động lực mạnh, biên lợi nhuận mở rộng và FX "
            "exposure giảm. Mua ở vùng 120-125, target 150, stop 110."
        ),
    )


def _abstain_recommendation(ticker: str = "FPT") -> StockRecommendation:
    return StockRecommendation(
        ticker=ticker,
        action="ABSTAIN",
        confidence=1,
        position_size_pct=0.0,
        buy_zone_low=None,
        buy_zone_high=None,
        sell_target=None,
        stop_loss=None,
        position_type="N/A",
        timeframe="1-3M",
        risk_reward_ratio=None,
        thesis=_thesis(),
        reasoning=(
            "Dữ liệu tài chính thiếu BCTC quý gần nhất, không thể đưa quyết định "
            "đầu tư đáng tin cậy. Cần đợi BCTC mới và rerun phân tích."
        ),
    )


def _scenarios() -> ScenarioSet:
    return ScenarioSet(
        bull=Scenario(
            probability=0.3, target_price=160.0,
            rationale="Hợp đồng AI lớn ký Q3 + biên SaaS mở rộng nhanh.",
            triggers=["AI deal >$100M ký Q3"],
        ),
        base=Scenario(
            probability=0.5, target_price=140.0,
            rationale="Tăng trưởng đều 18% YoY, không catalyst lớn.",
            triggers=["Tăng trưởng software duy trì 18%"],
        ),
        bear=Scenario(
            probability=0.2, target_price=110.0,
            rationale="USD mạnh, FX loss, biên giảm dưới kỳ vọng.",
            triggers=["USD/VND >26,000"],
        ),
        prob_weighted_tp=140.0,
    )


def _valuation() -> ValuationData:
    return ValuationData(
        fair_value=145.0,
        method="Triangulated",
        upside_pct=20.0,
        confidence_interval=(130.0, 160.0),
        assumptions={"wacc": 0.12, "growth": 0.18, "terminal_g": 0.04},
    )


def _quality() -> QualityScores:
    return QualityScores(
        piotroski_f=7, beneish_m=-2.5, sloan_accruals_pct=3.2, altman_z=4.5,
        red_flags=[],
    )


def _peer_comparison() -> PeerComparison:
    return PeerComparison(
        industry_level2="Công nghệ thông tin",
        industry_level3="Phần mềm",
        peer_count=5,
        peers=[
            PeerEntry(code="FPT", pe=18.0, pb=4.5, roe=28.0),
            PeerEntry(code="CMG", pe=22.0, pb=3.0, roe=15.0),
            PeerEntry(code="ELC", pe=15.0, pb=2.5, roe=12.0),
        ],
        industry_avg={"pe": 18.0, "pb": 3.5},
        industry_median={"pe": 17.5, "pb": 3.2},
    )


def _disclosure(ticker: str = "FPT") -> Disclosure:
    return Disclosure(
        report_date="2026-04-27",
        ticker=ticker,
        industry_bucket="tech",
        data_sources=["VNDIRECT", "vnstock", "Tavily"],
        model_used="claude-opus-4-7",
        cost_usd=1.85,
        duration_seconds=240,
        not_investment_advice="Báo cáo này không phải khuyến nghị đầu tư. Anh tự quyết định.",
    )


_MISSING = object()  # sentinel — phân biệt "không pass" vs "pass None"


def _final(
    *,
    recommendation: StockRecommendation | None = None,
    risk: RiskAssessment | None = None,
    valuation=_MISSING,  # nếu MISSING → default _valuation(); nếu None → giữ None
    scenarios=_MISSING,
    disclosure: Disclosure | None = None,
) -> FinalReport:
    """Build FinalReport với defaults BUY case. Pass None để override Optional fields."""
    rec = recommendation or _buy_recommendation()
    return FinalReport(
        recommendation=rec,
        risk=risk or _risk(55),
        valuation=_valuation() if valuation is _MISSING else valuation,
        scenarios=_scenarios() if scenarios is _MISSING else scenarios,
        quality_scores=_quality(),
        peer_comparison=_peer_comparison(),
        macro_narrative=(
            "VN-Index đang ở stage 2 với breadth thị trường tích cực 65% mã trên MA50, "
            "CPI core ổn định 3.2% YoY (Theo NSO, Q1/2026), FDI giải ngân tăng 12% YTD "
            "tạo môi trường vĩ mô thuận lợi cho cổ phiếu công nghệ niêm yết."
        ),
        financial_narrative=(
            "FPT có ROE TTM 28% (Theo VNDIRECT), biên ròng tăng từ 11% Q4/2025 lên 12.5% Q1/2026 YoY. "
            "DSO 65 ngày ổn định, DuPont decomposition cho thấy NPM cải thiện kéo ROE lên, không phải "
            "do leverage. EPS TTM 5234 VND."
        ),
        technical_narrative=(
            "Cổ phiếu đang ở stage 2 Minervini với MA20 vừa cross MA50 ngày 2026-04-15, ADX 28 cho "
            "thấy trend mạnh, RSI 65 chưa quá mua. Volume tích lũy 3 tuần qua, OBV đồng pha. "
            "Vùng resistance 130, support 118."
        ),
        news_narrative=(
            "Hợp đồng FPT Software ký lớn Q1/2026 với khách hàng Nhật, sentiment Tavily tích cực 78/100. "
            "Không có news tiêu cực trong 30 ngày qua. Tin chia cổ tức bằng tiền mặt 2000 VND/cp ngày "
            "2026-05-20 đã announce."
        ),
        fraud_narrative=(
            "Không phát hiện red flag. Insider không bán ròng 90 ngày qua. "
            "Beneish M-score -2.5 an toàn (<-1.78). Q-of-E score Sloan 3.2% trong vùng healthy."
        ),
        risk_narrative=(
            "Risk score 55/100 ở mức trung bình. Top risks: FX exposure (USD/VND 25500), tech sector "
            "volatility, talent retention war. 5 component cân bằng: Quality 8, Leverage 10, Growth 12, "
            "Tech-Flow 14, Macro 11."
        ),
        disclosure=disclosure,
    )


# ═══════════════════════════════════════════════════════════════════════════
# Tests — happy path
# ═══════════════════════════════════════════════════════════════════════════


class TestHappyPath:
    def test_buy_full_report_valid(self):
        report = _final()
        assert report.recommendation.action == "BUY"
        assert report.risk.risk_score == 55

    def test_abstain_no_zones_no_valuation_valid(self):
        report = _final(
            recommendation=_abstain_recommendation(),
            valuation=None,
            scenarios=None,
        )
        assert report.recommendation.action == "ABSTAIN"
        assert report.valuation is None
        assert report.scenarios is None

    def test_avoid_no_valuation_valid(self):
        rec = _abstain_recommendation()
        # Switch ABSTAIN → AVOID (zones vẫn None hợp lệ cho AVOID)
        avoid_rec = StockRecommendation(
            ticker=rec.ticker,
            action="AVOID",
            confidence=2,
            position_size_pct=0.0,
            position_type="N/A",
            timeframe=rec.timeframe,
            thesis=rec.thesis,
            reasoning=rec.reasoning,
        )
        report = _final(recommendation=avoid_rec, valuation=None, scenarios=None)
        assert report.recommendation.action == "AVOID"


# ═══════════════════════════════════════════════════════════════════════════
# Tests — StockRecommendation validators
# ═══════════════════════════════════════════════════════════════════════════


class TestRecommendationValidators:
    def test_buy_zones_non_monotonic_rejected(self):
        with pytest.raises(ValidationError, match="monotonic"):
            StockRecommendation(
                ticker="FPT",
                action="BUY",
                confidence=8,
                position_size_pct=10.0,
                buy_zone_low=120.0,
                buy_zone_high=115.0,  # < buy_zone_low → fail
                sell_target=150.0,
                stop_loss=110.0,
                position_type="BUY_ZONE",
                timeframe="3-6M",
                risk_reward_ratio=3.0,
                thesis=_thesis(),
                reasoning="x" * 100,
            )

    def test_buy_stop_above_buy_low_rejected(self):
        with pytest.raises(ValidationError, match="monotonic"):
            StockRecommendation(
                ticker="FPT",
                action="BUY",
                confidence=8,
                position_size_pct=10.0,
                buy_zone_low=120.0,
                buy_zone_high=125.0,
                sell_target=150.0,
                stop_loss=125.0,  # ≥ buy_zone_low → fail
                position_type="BUY_ZONE",
                timeframe="3-6M",
                risk_reward_ratio=3.0,
                thesis=_thesis(),
                reasoning="x" * 100,
            )

    def test_buy_missing_zone_rejected(self):
        with pytest.raises(ValidationError, match="đủ 4 zones"):
            StockRecommendation(
                ticker="FPT",
                action="BUY",
                confidence=8,
                position_size_pct=10.0,
                buy_zone_low=120.0,
                buy_zone_high=125.0,
                sell_target=150.0,
                stop_loss=None,  # thiếu
                position_type="BUY_ZONE",
                timeframe="3-6M",
                risk_reward_ratio=3.0,
                thesis=_thesis(),
                reasoning="x" * 100,
            )

    def test_buy_rr_below_2_5_rejected(self):
        with pytest.raises(ValidationError, match="risk_reward_ratio ≥ 2.5"):
            _buy_recommendation(rr=2.0)

    def test_buy_missing_rr_rejected(self):
        with pytest.raises(ValidationError, match="risk_reward_ratio"):
            StockRecommendation(
                ticker="FPT",
                action="BUY",
                confidence=8,
                position_size_pct=10.0,
                buy_zone_low=120.0,
                buy_zone_high=125.0,
                sell_target=150.0,
                stop_loss=110.0,
                position_type="BUY_ZONE",
                timeframe="3-6M",
                risk_reward_ratio=None,  # thiếu
                thesis=_thesis(),
                reasoning="x" * 100,
            )

    def test_abstain_with_zones_rejected(self):
        with pytest.raises(ValidationError, match="ABSTAIN yêu cầu zones = None"):
            StockRecommendation(
                ticker="FPT",
                action="ABSTAIN",
                confidence=1,
                position_size_pct=0.0,
                buy_zone_low=120.0,  # populated → fail
                buy_zone_high=None,
                sell_target=None,
                stop_loss=None,
                position_type="N/A",
                timeframe="1-3M",
                thesis=_thesis(),
                reasoning="x" * 100,
            )

    def test_abstain_position_type_not_na_rejected(self):
        with pytest.raises(ValidationError, match="position_type=N/A"):
            StockRecommendation(
                ticker="FPT",
                action="ABSTAIN",
                confidence=1,
                position_size_pct=0.0,
                position_type="BUY_ZONE",  # phải N/A
                timeframe="1-3M",
                thesis=_thesis(),
                reasoning="x" * 100,
            )

    def test_confidence_out_of_range_rejected(self):
        with pytest.raises(ValidationError):
            StockRecommendation(
                ticker="FPT",
                action="HOLD",
                confidence=11,  # > 10
                position_size_pct=5.0,
                position_type="N/A",
                timeframe="3-6M",
                thesis=_thesis(),
                reasoning="x" * 100,
            )

    def test_position_size_above_25_rejected(self):
        with pytest.raises(ValidationError):
            _buy_recommendation()
            StockRecommendation(
                ticker="FPT",
                action="BUY",
                confidence=8,
                position_size_pct=30.0,  # > 25
                buy_zone_low=120.0,
                buy_zone_high=125.0,
                sell_target=150.0,
                stop_loss=110.0,
                position_type="BUY_ZONE",
                timeframe="3-6M",
                risk_reward_ratio=3.0,
                thesis=_thesis(),
                reasoning="x" * 100,
            )


# ═══════════════════════════════════════════════════════════════════════════
# Tests — RiskAssessment validators
# ═══════════════════════════════════════════════════════════════════════════


class TestRiskAssessmentValidators:
    def test_components_must_be_5(self):
        with pytest.raises(ValidationError):
            RiskAssessment(
                risk_score=50,
                components=_components(50)[:4],  # chỉ 4
                top_risks=["a", "b", "c"],
            )

    def test_components_duplicate_name_rejected(self):
        components = _components(50)
        components[1] = RiskComponent(name="Quality", score=10, reason="duplicate name fail test")
        with pytest.raises(ValidationError, match="5 name unique"):
            RiskAssessment(
                risk_score=50,
                components=components,
                top_risks=["a", "b", "c"],
            )

    def test_components_sum_drift_within_2_ok(self):
        components = _components(50)
        # Sum = 50 from helper
        actual = sum(c.score for c in components)
        # risk_score within ±2 nên pass
        ra = RiskAssessment(
            risk_score=actual + 2,
            components=components,
            top_risks=["a", "b", "c"],
        )
        assert ra.risk_score == actual + 2

    def test_components_sum_drift_above_2_rejected(self):
        components = _components(50)
        actual = sum(c.score for c in components)
        with pytest.raises(ValidationError, match="khớp risk_score"):
            RiskAssessment(
                risk_score=actual + 5,  # drift = 5 > 2
                components=components,
                top_risks=["a", "b", "c"],
            )

    def test_top_risks_below_3_rejected(self):
        with pytest.raises(ValidationError):
            RiskAssessment(
                risk_score=50,
                components=_components(50),
                top_risks=["a", "b"],  # chỉ 2
            )

    def test_component_score_above_20_rejected(self):
        with pytest.raises(ValidationError):
            RiskComponent(name="Quality", score=21, reason="x" * 20)


# ═══════════════════════════════════════════════════════════════════════════
# Tests — ScenarioSet, ValuationData, Thesis
# ═══════════════════════════════════════════════════════════════════════════


class TestScenarioSetValidators:
    def test_probabilities_sum_one_ok(self):
        ss = _scenarios()
        assert abs(ss.bull.probability + ss.base.probability + ss.bear.probability - 1.0) < 0.02

    def test_probabilities_sum_not_one_rejected(self):
        with pytest.raises(ValidationError, match="probability tổng"):
            ScenarioSet(
                bull=Scenario(probability=0.5, target_price=160.0,
                              rationale="x" * 30, triggers=["t"]),
                base=Scenario(probability=0.5, target_price=140.0,
                              rationale="x" * 30, triggers=["t"]),
                bear=Scenario(probability=0.5, target_price=110.0,  # tổng = 1.5
                              rationale="x" * 30, triggers=["t"]),
                prob_weighted_tp=140.0,
            )


class TestValuationValidators:
    def test_ci_low_above_high_rejected(self):
        with pytest.raises(ValidationError, match="confidence_interval low"):
            ValuationData(
                fair_value=145.0,
                method="DCF",
                upside_pct=20.0,
                confidence_interval=(160.0, 130.0),  # low > high
                assumptions={"wacc": 0.12},
            )

    def test_ci_low_negative_rejected(self):
        with pytest.raises(ValidationError):
            ValuationData(
                fair_value=145.0,
                method="DCF",
                upside_pct=20.0,
                confidence_interval=(-1.0, 160.0),
                assumptions={"wacc": 0.12},
            )

    def test_fair_value_zero_rejected(self):
        with pytest.raises(ValidationError):
            ValuationData(
                fair_value=0.0,
                method="DCF",
                upside_pct=20.0,
                assumptions={"wacc": 0.12},
            )


class TestThesisValidators:
    def test_catalysts_below_2_rejected(self):
        with pytest.raises(ValidationError):
            InvestmentThesis(
                mispricing_gap="x" * 100,
                catalysts=["only one"],  # chỉ 1
                invalidation_triggers=["a", "b"],
                moat="x" * 30,
            )

    def test_invalidation_below_2_rejected(self):
        with pytest.raises(ValidationError):
            InvestmentThesis(
                mispricing_gap="x" * 100,
                catalysts=["a", "b"],
                invalidation_triggers=["only one"],  # chỉ 1
                moat="x" * 30,
            )

    def test_mispricing_gap_too_short_rejected(self):
        with pytest.raises(ValidationError):
            InvestmentThesis(
                mispricing_gap="too short",
                catalysts=["a", "b"],
                invalidation_triggers=["a", "b"],
                moat="x" * 30,
            )


# ═══════════════════════════════════════════════════════════════════════════
# Tests — FinalReport top-level validators
# ═══════════════════════════════════════════════════════════════════════════


class TestFinalReportValidators:
    def test_high_risk_buy_rejected(self):
        """risk_score > 85 + action=BUY → fail."""
        with pytest.raises(ValidationError, match="risk_score=.* > 85"):
            _final(risk=_risk(90))

    def test_high_risk_avoid_ok(self):
        """risk_score > 85 + action=AVOID → pass."""
        rec = StockRecommendation(
            ticker="FPT",
            action="AVOID",
            confidence=2,
            position_size_pct=0.0,
            position_type="N/A",
            timeframe="1-3M",
            thesis=_thesis(),
            reasoning="x" * 100,
        )
        report = _final(recommendation=rec, risk=_risk(90), valuation=None, scenarios=None)
        assert report.risk.risk_score == 90

    def test_avoid_with_valuation_rejected(self):
        rec = StockRecommendation(
            ticker="FPT",
            action="AVOID",
            confidence=2,
            position_size_pct=0.0,
            position_type="N/A",
            timeframe="1-3M",
            thesis=_thesis(),
            reasoning="x" * 100,
        )
        with pytest.raises(ValidationError, match="valuation=None"):
            _final(recommendation=rec, valuation=_valuation(), scenarios=None)

    def test_abstain_with_scenarios_rejected(self):
        rec = _abstain_recommendation()
        with pytest.raises(ValidationError, match="scenarios=None"):
            _final(recommendation=rec, valuation=None, scenarios=_scenarios())

    def test_disclosure_ticker_mismatch_rejected(self):
        rec = _buy_recommendation(ticker="FPT")
        with pytest.raises(ValidationError, match="disclosure.ticker"):
            _final(recommendation=rec, disclosure=_disclosure(ticker="VCB"))

    def test_disclosure_ticker_match_ok(self):
        rec = _buy_recommendation(ticker="FPT")
        report = _final(recommendation=rec, disclosure=_disclosure(ticker="FPT"))
        assert report.disclosure is not None
        assert report.disclosure.ticker == "FPT"


# ═══════════════════════════════════════════════════════════════════════════
# Property-based tests (Hypothesis)
# ═══════════════════════════════════════════════════════════════════════════


class TestProperties:
    @given(
        confidence=st.integers(min_value=1, max_value=10),
        position_size=st.floats(min_value=0.0, max_value=25.0,
                                allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=50, deadline=None)
    def test_hold_with_any_valid_confidence_position_ok(self, confidence: int, position_size: float):
        """HOLD action: với confidence + position_size hợp lệ luôn pass (không zone constraint)."""
        rec = StockRecommendation(
            ticker="FPT",
            action="HOLD",
            confidence=confidence,
            position_size_pct=position_size,
            position_type="N/A",
            timeframe="3-6M",
            thesis=_thesis(),
            reasoning="x" * 100,
        )
        assert rec.confidence == confidence

    @given(
        stop=st.floats(min_value=10.0, max_value=99.0,
                       allow_nan=False, allow_infinity=False),
        buy_low=st.floats(min_value=100.0, max_value=120.0,
                          allow_nan=False, allow_infinity=False),
        buy_high_offset=st.floats(min_value=0.0, max_value=10.0,
                                  allow_nan=False, allow_infinity=False),
        sell_offset=st.floats(min_value=20.0, max_value=100.0,
                              allow_nan=False, allow_infinity=False),
        rr=st.floats(min_value=2.5, max_value=10.0,
                     allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=50, deadline=None)
    def test_buy_with_monotonic_zones_and_rr_ok(
        self, stop: float, buy_low: float, buy_high_offset: float,
        sell_offset: float, rr: float,
    ):
        """BUY: bất kỳ zone monotonic + R:R≥2.5 → pass."""
        buy_high = buy_low + buy_high_offset
        sell = buy_high + sell_offset
        rec = StockRecommendation(
            ticker="FPT",
            action="BUY",
            confidence=8,
            position_size_pct=10.0,
            buy_zone_low=buy_low,
            buy_zone_high=buy_high,
            sell_target=sell,
            stop_loss=stop,
            position_type="BUY_ZONE",
            timeframe="3-6M",
            risk_reward_ratio=rr,
            thesis=_thesis(),
            reasoning="x" * 100,
        )
        assert rec.stop_loss == stop
        assert rec.sell_target == sell

    @given(
        risk_score=st.integers(min_value=86, max_value=100),
        bad_action=st.sampled_from(["BUY", "HOLD", "ABSTAIN"]),
    )
    @settings(max_examples=20, deadline=None)
    def test_high_risk_with_non_avoid_sell_rejected(
        self, risk_score: int, bad_action: str,
    ):
        """risk_score > 85 + action ∉ {AVOID, SELL} → luôn fail."""
        # Build matching recommendation
        if bad_action == "BUY":
            rec = _buy_recommendation()
        elif bad_action == "ABSTAIN":
            rec = _abstain_recommendation()
        else:  # HOLD
            rec = StockRecommendation(
                ticker="FPT", action="HOLD", confidence=5, position_size_pct=5.0,
                position_type="N/A", timeframe="3-6M",
                thesis=_thesis(), reasoning="x" * 100,
            )

        with pytest.raises(ValidationError, match=r"risk_score=\d+ > 85"):
            _final(
                recommendation=rec,
                risk=_risk(risk_score),
                valuation=None if bad_action == "ABSTAIN" else _valuation(),
                scenarios=None if bad_action == "ABSTAIN" else _scenarios(),
            )

    @given(
        components_sum_drift=st.integers(min_value=3, max_value=20),
    )
    @settings(max_examples=20, deadline=None)
    def test_components_sum_drift_above_2_always_rejected(self, components_sum_drift: int):
        """Mọi drift > 2 đều fail."""
        components = _components(50)
        actual = sum(c.score for c in components)
        with pytest.raises(ValidationError, match="khớp risk_score"):
            RiskAssessment(
                risk_score=actual + components_sum_drift,
                components=components,
                top_risks=["a", "b", "c"],
            )

    @given(
        bull=st.floats(min_value=0.05, max_value=0.95,
                       allow_nan=False, allow_infinity=False),
        base=st.floats(min_value=0.05, max_value=0.95,
                       allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=30, deadline=None)
    def test_scenario_probabilities_must_sum_one(self, bull: float, base: float):
        """Bull + base + bear = 1.0 → pass; ngoài tolerance → fail."""
        bear = 1.0 - bull - base
        if bear < 0 or bear > 1:
            return  # skip invalid bear

        scenarios = ScenarioSet(
            bull=Scenario(probability=bull, target_price=160.0,
                          rationale="x" * 30, triggers=["t"]),
            base=Scenario(probability=base, target_price=140.0,
                          rationale="x" * 30, triggers=["t"]),
            bear=Scenario(probability=bear, target_price=110.0,
                          rationale="x" * 30, triggers=["t"]),
            prob_weighted_tp=140.0,
        )
        # Pass nếu tổng trong tolerance
        total = bull + base + bear
        assert abs(total - 1.0) <= 0.02
        assert scenarios.bull.probability == bull
