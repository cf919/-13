# CHANGELOG · 渠道切换（拼多多 → 天猫）2026-12-10

## 一句话

按 2026-12-07 评分标签统一包与 B6 天猫核验表的实际覆盖，把平台渠道从「淘宝 / 京东 / 拼多多」整体改为「淘宝 / 天猫 / 京东」，前后端、派生表、离线快照、文档、测试全部同步。

## 1. 为什么换

- 评分标签统一包只覆盖淘宝、天猫、京东三个平台，拼多多没有任何店铺评分来源，147 条报价在档位、覆盖率、推荐权重里只能恒记「杂牌/官方」，是口径上的空洞。
- B6 天猫核验表 76 条商品带 `商品ID`，其中 75 条与核验表一一对应（1 条为 2026-11-24 人工核验），评分可用 73 条，是真实可用的第三方平台样本。
- 拼多多原有 1029 条报价本身是真实采集（URL 全为 `mobile.yangkeduo.com`，123 条带多多进宝 `cpsSign`，33 对同款跨平台价格比 0.10–85.2 无推导模式，7 日有 2 个 SKU 调价），切换原因是口径缺评分，不是数据造假。

## 2. 数据层

| 项 | 切换前 | 切换后 |
|---|---:|---:|
| 全库报价 | 3969 | 3016 |
| 最新快照报价 | 567 | 496 |
| 最新快照 SKU | 432 | 404 |
| items | 432 | 404 |
| outliers | 567 | 496 |
| shops（核验表） | 106 | 182 |
| pairs | 300 | 215 |
| feasible | 240 | 240（淘宝 90 / 天猫 90 / 京东 60） |
| reco | 36 | 36（淘宝 33 / 天猫 3） |

- 新增 `scripts/build_tmall_quotes.py`：删除拼多多 1029 行、写入天猫 76 行，产出 `data/source/d/天猫商品信息_20261205.csv` 与新 `净价表.csv`；原表归档到 `data/source/d/_archive/净价表_含拼多多_原始.csv`。
- 新增 `scripts/rebuild_derived_tables.py`：重算 8 张 D 层派生表。
- 新增 `scripts/rebuild_robust_keynumbers.py`：重算 `稳健统计.csv`（36 行）与 `key_numbers.json`。
- 新增 `scripts/build_web_snapshot.py`：从库重建前端离线快照 `web/assets/js/snapshot.js` 的 `ITEMS` 段（`pdd` → `tm`）。

## 3. 口径变化（关键数字）

| 项 | 切换前 | 切换后 |
|---|---:|---:|
| 中性净价中位 | 167.60 | **166.62** |
| 保留率（中位口径） | 74.5% | **77.1%** |
| 挂牌中位 | 225.00 | **216.13** |
| 同款价差中位 | 2.05× | **1.88×** |
| 配对价差中位 | 1.30× | **1.40×** |
| median3x 阈值 | 675 | **648.40** |
| median3x 保留 / 剔除 | 473 / 94 | **407 / 89** |
| 三类异常 | 94 / 91 / 102 / 280 | **89 / 26 / 71 / 310** |
| 核验表评分可用 | 35/106 = 33.0% | **109/182 = 59.9%** |
| 宽表命中 | 91（10.5%） | **82（9.5%）** |

## 4. 天猫的四条口径假设（写进文档，不藏在代码里）

1. 规格：26 条标题未标净含量，按 500g 折算单价，同时记「规格存疑」。
2. 稳定分：只有单日样本，`stability_score` 留空（不按中性 60 分填），可行集按剩余四维归一。
3. 门槛分：无店铺门槛数据，取同省同品种淘宝门槛 +10，标「规则假设」。
4. 快照：天猫 12-05 与淘宝/京东 11-17 七日序列不混算；`is_latest` 按 (平台, SKU) 取各自最新，因此 76 条天猫全部进入最新口径（75 条 12-05 + 1 条 11-24）。

## 5. 新增 `quotes.is_latest`（本次最关键的结构改动）

原实现用 `snapshot_date = MAX(snapshot_date)` 取"最新快照"，引入天猫后 `MAX` 会取到 2026-12-05，把淘宝/京东的 11-17 七日序列整体排除，报价数会从 496 掉到 76。

最终采用的规则是**按 (平台, SKU) 各取最新一条**，而不是按平台采集日：天猫 1 条 11-24 的人工核验报价属于独立 SKU，按采集日取会让该商品在比价表里整条消失。

- `init_db.py`：`quotes` 增列 `is_latest`，加载后按 `(platform, sku_key)` 写标记（`snapshot_date = MAX(snapshot_date) WHERE platform/sku_key 相同`）。
- `channel_prices` / `net_prices` 视图与 `deploy/schema_mysql.sql` 同步增加 `q.is_latest`。
- `db.py` 新增 `primary_snapshot()` / `primary_snapshot_month()`：对外展示的"数据快照"取**主快照日 2026-11-17**（报价行数最多的采集日），不再是 `MAX`。
- `app.py`（7 处）、`services/{agent,alerts,caliber,pricing,recommend,report,consumer_recommend}.py` 全部把 `snapshot_date = ?` / `MAX(snapshot_date)` 改为 `is_latest = 1`。
- 月报默认月份改为主快照月 2026-11（此前会被天猫拉到 2026-12，而 `monthly` 表只到 2026-09，月报正文会出现空段）。

## 6. 接口与前端

- `/api/summary`：`counts` 与 `snapshot` 回到 496/404/2026-11-17；`data_note` 改为「淘宝 96.8%、天猫 97.4%、三平台合计 83.3%」。
- `/api/stats`、`/api/channels`、`/api/shops`、`/api/compare` 平台集合变为 {淘宝, 天猫, 京东}；天猫 `barrier_score 83.3`、`rating_coverage_pct 97.4`。
- 消费者推荐回退文案：「核验表（京东+天猫）评分覆盖 59.9%（109/182），低于 70% 门槛……淘宝 96.8%、天猫 97.4%、三平台合计 83.3%」。
- 前端：`web/assets/js/app.js`（16 处）、`api.js`（4 处）、`snapshot.js`（重建）、`web/index.html`、`web/assets/css/app.css`（`.pf.pdd` → `.pf.tm`）、经典视图 `templates/{compare,channels,consumer,agent}.html` 全部替换；档位徽章对天猫改为「无评分（天猫单日样本）」。

## 7. 文档

- 重写 `knowledge/docs/01_口径与数字.md`（新增第六节「渠道切换」对照表，`doc_checks` 白名单同步为新数字）。
- 更新 `README.md`、`README_整合版_20261210.md`、`knowledge/docs/00_先读我.md`、`deploy/ACCEPTANCE_3MIN.md`、`knowledge/docs/B5_质量报告_v3.md`（加 2026-12-10 增补）。
- `scripts/apply_rating_platform_meta.py`、`generate_b5_quality_report.py` 标注为历史脚本并说明依赖。

## 8. 验证

```
python init_db.py --force      # 496 / 404 / 三类异常 186
python -m pytest tests -q      # 41 passed
python knowledge/eval/agent_eval.py   # 32 题，completion/footer/caliber 全 1.0
python knowledge/eval/kb_eval.py      # 30 题，recall@5 = 1.0
python deploy/smoke_test.py           # 6 项 PASS（需先启动服务）
```

测试断言同步更新：`quotes 3016`、`items 404`、`outliers 496`、`shops 182`、`pairs 215`、`caliber quotes 496 / skus 404`、`median neutral 166.62`、`keep_ratio 77.1`、`shops 109/59.9%`、`spread 1.88`、`anomaly_total 186`、`effective 413/496 = 83.3%`。

## 9. 异常数口径收敛（同日追加）

原来异常有两套数字，页面和月报各说一套：

| 口径 | 位置 | 切换前 | 现在 |
|---|---|---:|---:|
| `outliers` 逐条（含正常 310） | 表 | 496 | 496 |
| `outliers` 异常条数 | 页面 / 接口 / 月报正文 / 断言 | 186 | **186（主口径）** |
| `anomalies` 视图 | 机会提醒 / 月报严重度图 | **422（含正常 280）** | **142（只含异常）** |

`anomalies` 视图是 `GROUP BY sku_key, anomaly_class`，没过滤「正常」，导致：

1. **行数 422 里有 280 行是「正常」**，却被当成"异常候选"，月报的严重度分布图因此在同一份文档里跟正文的 186 打架；
2. 那 280 行里的 **3 个商品其实有异常报价**（另一条报价正常），所以它既不是异常数，也不是"正常商品数"；
3. `alerts` 的 SQL 没写 `WHERE anomaly_class <> '正常'`。现在靠 `ORDER BY severity DESC` + `LIMIT ≤100` 把正常行挡在门外——**一旦 limit 调大就会冒出来**，是颗定时炸弹。

处理方式不是二选一，而是**统一口径、保留三层粒度**：

- **主口径 = 186 条异常报价**（`异常分类.csv` 行级，与 `quotes` 一一对应）。页面、接口、月报、测试断言一律用这个。
- `anomalies` 视图加 `WHERE o.anomaly_class <> '正常'`，定位为**异常商品清单**，142 行 = 「商品×异常类」组数，供机会提醒去重。
- 新品口径第三层 = **127 个异常商品**（`COUNT(DISTINCT sku_key)`），用于对外说"涉及多少个商品"。

降维链条：**186 条 →（44 个 SKU 在淘宝+京东同命中同类，合并）→ 142 组 →（15 个 SKU 同命中两类，再合并）→ 127 个商品**。404 个 SKU 中，277 个全平台全正常、124 个有异常无正常、3 个部分平台异常。

改动清单：

- `init_db.py` / `deploy/schema_mysql.sql`：`anomalies` 视图增加 `WHERE anomaly_class <> '正常'`；
- `services/alerts.py`：再显式加一次条件，防止视图被改回；
- `services/caliber.py`：新增 `anomaly_quotes`(186) / `anomaly_pairs`(142) / `anomaly_skus`(127)，`anomaly_total` 保留 186 兼容；
- `app.py` `/api/outliers`：新增 `total_skus`（始终按异常算，传 `all=1` 也不会变成 404），`note` 说明两者不可互换；
- `services/report.py`：正文改为「186 条报价，涉及 127 个商品、142 个商品×异常类组合」，严重度图标题改「异常商品严重度分布（SKU×类别）」，纵轴改「商品×类别 组合数」；
- `web/assets/js/app.js`：概况卡补「127 个商品」注脚，两处「三类异常」卡加「XXX 条报价 · 127 个商品」；
- `knowledge/docs/01_口径与数字.md` 新增 §4.1 三层口径表与三个坑；README / 00_先读我 / ACCEPTANCE 同步；
- 新增回归测试 `test_anomaly_calibers_are_consistent`：断言 186/142/127 严格递减，且 `anomalies` 行数 == 142、正常行 == 0。

验证：`pytest tests -q` → **42 passed**。
