# 评分标签平台口径同步说明（2026-12-10）

对应更新包：`闽茶评分标签统一更新交付包_20261207.zip`（分支 feat/b-rating-unify，提交 52ce99c1）。

## 一、先说结论：数据本来就在，缺的是“平台口径”

逐表逐行核对结果：本平台的 `data/source/{b,d}` CSV、`data/tea_platform.sqlite` 与交付包快照
**完全一致**（quotes 3969 / items 432 / shops 106 / outliers 567 / reco 36 / feasible 240 逐行相同，
净价中位 167.60、保留率 74.5%、档位分布 高分 2310 / 杂牌 1554 / 低分 49 / 官方 42 / 4分 14 均一致）。

交付包里真正没被平台吸收的部分有两处：

1. 交付包的 `init_db.py` 基于 20261129 分支，**缺少**本平台已合并的 E2/E3（weather_daily、tea_region、region_media），
   不能整体覆盖，只吸收其 meta 口径改动。
2. 交付包定义的**分平台覆盖率口径**没有进入前后端：平台只有一行 `shop_coverage_pct=33.0`
   （京东核验表 35/106），被页面读成“全平台评分覆盖 33%”，而淘宝实测 304/314 = 96.8% 完全没有露出。

因此本次同步不改任何算法权重、不重建数据库、不动运行时表（agent_logs 61 条、prefs 保留），
只做“同一口径在数据层、接口层、页面层贯通”。

## 二、统一后的评分覆盖率口径

| 范围 | 有评分 / 报价 | 覆盖率 | 用途 |
|---|---:|---:|---|
| 淘宝 | 304 / 314 | **96.8%** | 5 分制经 sku_key 精确映射，用于档位分层与配额 |
| 京东 | 35 / 106 | **33.0%** | 独立店铺核验表，10 分制；推荐权重按此口径判定 |
| 拼多多 | 0 / 147 | **0.0%** | 本轮未采集，档位恒为杂牌/官方，**不代表质量** |
| 淘宝 + 京东（有效平台） | 339 / 420 | **80.7%** | 交付包 B5 验收口径 |
| 三平台合计（对照） | 339 / 567 | **59.8%** | 含未采集行，仅作对照，不用于验收 |

推荐权重仍为价位 0.60 / 口味 0.40 / 店铺 0：京东口径 33.0% < 70% 门槛，按既有规则保守回退，
**排序结果与上一版一致**（tests 中 `shop_weight_enabled is False`、`33.0%` 断言均保留通过）。

## 三、改动清单

### 数据层

- `db.py` 新增 `shop_rating_coverage()`：一次返回 `by_platform` / `effective` / `all_platforms` / `jd_register`，
  成为覆盖率唯一取数入口。
- `scripts/apply_rating_platform_meta.py`（新增）：只更新 `meta`，不重建库。
  写入 `rating_coverage_tb_pct=96.8`、`_jd_pct=33.0`、`_pdd_pct=0.0`、
  `_effective_pct=80.7`、`_all_pct=59.8`、`rating_scope_note`，并把 `data_version` 升到 v7、
  `package` 改为 `07_统一平台_融合版_20261210`。
- `init_db.py`：写入同一批 meta，保证从 CSV 重建后仍然一致。

### 接口层

| 接口 | 新增字段 |
|---|---|
| `/api/shops` | `coverage_scope`、`coverage_by_platform`、`coverage_effective_pct`、`coverage_all_pct`（`coverage_pct=33.0` 保留原义） |
| `/api/stats` | 每平台 `rated_n`、`rating_coverage_pct`；顶层 `rating_coverage` |
| `/api/channels` | `barrier_score`、`stability_score`、`rating_coverage_pct`、`tier_counts`、`top_tier` |
| `/api/compare` | 返回 `shop_tier`；`sort=rating` 改为按 `shop_dsr_mean_10` 排序（原来按恒为 NULL 的 rating，等于没排）；包装代码给中文 |
| `/api/meta`、`/api/summary` | `rating_coverage`、分平台 `rating_note` |
| `/api/items/<sku>` | 报价行补 `shop_tier` |
| `/api/consumer/recommend` | `meta.shop_rating_coverage_by_platform`、`shop_rating_coverage_scope`；`shop_fallback_reason` 说明“33.0% 只代表京东” |
| `/api/alerts` | 新增 `types`；`counts` 按真实 type 计数（`费率缺失` 作为 `净价倒挂` 旧称保留） |

### 页面层

- SPA（`/app`）：统计页新增「店铺评分覆盖率（分平台）」卡片与每平台“有评分/报价、覆盖率”列；
  比价页新增档位列，拼多多显示「无评分（未采集）」；详情抽屉补档位徽章；侧栏与页脚改为 v7。
- 经典页：
  - `channels.html`：修「门槛分 undefined」（接口从不返回 `barrier_score`），补稳定分与档位构成；
  - `compare.html`：修「永远显示 stale」（字段值是 `fresh_7d`/`stale_over_7d`，页面判 `fresh`）、包装列英文代码、评分列改 DSR 并加档位；
  - `consumer.html`：权重未启用时列出三平台覆盖率，而不是只给一个 33%；
  - `alerts.html`：筛选按钮改为按接口 `types` 生成（原来写死的「费率缺失」「价格窗口」永远匹配不到，点了是空列表）；
  - `index.html`：修五维权重写反（门槛 15 / 稳定 10，原写门槛 10 / 稳定 15）；
  - `agent.html`：工具数 6 → 12，并说明可配置个人 Key；`base.html` 版本号 20261129 → 20261210。

## 四、验证

```bash
pytest tests -q                 # 41 passed（新增 4 条平台口径用例）
python deploy/smoke_test.py     # 6 项通过
```

- 新增用例：`test_rating_coverage_is_per_platform`、`test_api_exposes_platform_rating_fields`、
  `test_compare_returns_shop_tier_and_sorts_by_dsr`、`test_alert_types_and_counts_are_consistent`。
- 证据：`evidence/pytest_20261210.txt`、`evidence/rating_platform_sync_20261210.json`（逐接口返回值快照）。
- 已知边界：`/api/channels` 只统计 1–3000 元/500g 区间，故该页淘宝覆盖为 96.7%（295/305），
  与全局 96.8%（304/314）的差异来自价格区间过滤，不是口径冲突。
