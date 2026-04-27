# A/B Test Harness — phan-tich-dau-tu vs ai_investment_agent

M9 milestone (defer). So sánh single-agent v2 vs multi-agent v1 trên cùng ticker × ngày × data snapshot, blinded Opus 4.7 reviewer chấm 15-tiêu-chí rubric.

## Run

```bash
python ab_test/run_ab.py HSG          # 1 ticker
python ab_test/run_ab.py --all        # 15 ticker từ ticker_set.yml
python ab_test/reviewer.py 2026-04-28 # blinded review pair
python ab_test/compare.py 2026-04-28  # generate comparison_<date>.md
```

## Cost

~$85/lần đầy đủ (15 ticker × 2 run × 2 architecture + reviewer). Xem DESIGN.md §7.5.
