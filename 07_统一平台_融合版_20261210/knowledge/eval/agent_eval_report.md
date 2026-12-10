# 风险智能体评测报告

- 题数：32
- 完成率：**1.0**（门槛 0.85，通过）
- 口径页脚覆盖率：1.0
- 数字与库一致率：1.0
- 平均耗时：87.0 ms
- 覆盖工具：compare_price, consumer_top3, core_summary, cross_platform_net, high_risk_alerts, kb_search, list_alerts, recommend_channels, region_profile, region_season, tier_stats
- 口径快照：2026-11-17 ｜ 中性净价中位 166.62 ｜ 保留率 77.1% ｜ 店铺覆盖 59.9%
- key_numbers 差异：0 处

## 未通过题目

- 无

## 判定口径

完成率 = 意图正确 + 首个工具正确 + 回答非兜底 + 回答带「数据来源/口径日期」页脚
+ 页脚中的关键数字与 `services/caliber.py` 一致 + 全文不出现旧口径（78.3% / 2.03×）。
正文里的子集数字（如某品种价差 2.49×）不参与全局口径判定。

## 复现命令

```bash
cd 07_统一平台_融合版_20261129
python knowledge/eval/agent_eval.py
python -m pytest tests/test_agent.py -q
```
