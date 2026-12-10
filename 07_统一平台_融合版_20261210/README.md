# 闽茶多源融合与渠道比价决策平台（统一版 v8）

> **访问地址**：新版双端 `http://127.0.0.1:5000/app/`（根路径 `/` 自动跳转）；
> 经典视图（E 端 7 个页面，兼容备用）`http://127.0.0.1:5000/classic`；API 前缀 `/api/*`。

E 部分 Flask 分层骨架 + D 交付包 v8 数据的统一实现：一份 SQLite、一套 API、一个前端（`/app`）。
**渠道口径（2026-12-10）**：拼多多已整体替换为**天猫**，三平台为淘宝 / 天猫 / 京东。主快照 2026-11-17：496 条报价 / 404 SKU / 三类异常 186 条；天猫 76 条（75 条 2026-12-05 批量 + 1 条 11-24 人工核验），用 `quotes.is_latest` 逐平台标记，不与七日序列混算。
店铺评分覆盖率按平台分列：淘宝 304/314（96.8%）、天猫 74/76（97.4%）、京东 35/106（33.0%）、三平台合计 413/496（83.3%）。店铺评分只作为商品档位与参考标注展示，不进入推荐排序。

## 快速开始（3 条命令）

```bash
git clone <repo> && cd 07_统一平台_融合版_20261210     # 1
pip install -r requirements.txt                        # 2
start.bat        # Windows；Linux/macOS 用 ./start.sh   # 3
```

启动脚本内部依次完成：安装依赖 → 复制 `.env` → 建库（`init_db.py --force`，已有库则跳过）→
启动后端（前端由同一进程托管）→ 冒烟测试（`deploy/smoke_test.py`）→ 打开 `http://127.0.0.1:5000/app`。

手动方式：

```bash
python init_db.py --force      # 建库（22 表 + 5 视图）
python app.py                  # 后端 + 前端，默认 5000
python deploy/smoke_test.py    # 6 项冒烟
python -m pytest tests -q      # 41 项全系统测试
```

`.env` 可改端口（`TEA_PORT`）、CORS、LLM 与 MySQL 连接；不配 LLM Key 时智能体走本地模式。

## 目录

```
app.py              统一路由（32 个 API + 8 个页面 + /app 前端托管）
init_db.py          统一建库：读 data/source 下的 A/B/C/D 产出，建 22 表 + 5 兼容视图
db.py               连接、快照/月份/评分覆盖工具
config.py           口径常量、权重、阈值、.env 加载
services/
  caliber.py        唯一口径中心（所有数字由 SQL 实时计算，并与 key_numbers.json 比对）
  agent.py          RAG + 意图路由（10 类工具）+ 口径页脚 + LLM 降级
  llm.py            可选大模型（未配置/超时/数字不一致时回退本地）
  report.py         Word 月报（图表 + 口径校验）
  recommend.py      F 端渠道推荐（净价/区域/回款/门槛/稳定）
  consumer_recommend.py  C 端推荐（价位 + 口味排序；店铺评分仅作补充标注）
  pricing.py        净价重算（挂牌 → 四项扣减 → 净价）
  region.py         产区、区域先验、季节、地图载荷
  alerts.py         三类异常 + 净价倒挂 + 评分缺口 + 舆情
  rag.py            知识库检索（BM25 + jieba）；eval 目录不进入语料
web/                正式前端（原生 HTML/CSS/ESM），由 /app 托管
templates/ static/  E 端页面（估价/行情/比价/地图/智能体/月报）
data/source/        A/B/C/D 交付的 CSV/JSON（入库唯一来源）
data/tea_platform.sqlite  统一库（init_db.py 生成）
knowledge/docs/     口径与交接文档（RAG 语料）
knowledge/eval/     智能体评测（26 题，不进入语料）
deploy/             MySQL schema、迁移、冒烟、Gunicorn/Nginx/systemd、deploy.sh、3 分钟验收清单
tests/              test_full_system.py（单一套件）
```

## 数据流水线：A/B/C/D 如何入库

`init_db.py` 只读 `data/source/`，不再读散落的旧包；下表的“源文件”均已复制到该目录。

| 环节 | 交付物 | 源文件 | 入库表 / 视图 |
|---|---|---|---|
| A 行情与地理 | 协会月度指数、POI | `e/s1_monthly_index.csv`、`e/s8_poi.csv` | `monthly`（→`monthly_index` 视图）、`poi`、`regions` |
| B 采集扩展 | 渠道报价、字段字典 | `d/净价表.csv`（37 列 × 3,969 行） | `quotes`（→`channel_prices`、`net_prices` 视图） |
| C 融合与净价 | 净价宽表、特征表、稳健统计、配对质检 | `d/SKU净价宽表.csv`、`d/宽表_865.csv`、`d/稳健统计.csv`、`d/配对质检.csv` | `items`（→`features` 视图）、`wide_865`、`robust`、`pairs` |
| D 统计与推荐 | 异常、评分、区域、推荐、季节、日汇总 | `d/异常分类.csv`、`d/店铺评分可用性.csv`、`d/区域先验.csv`、`d/推荐Top3.csv`、`d/可行集打分.csv`、`d/推荐权重评估.csv`、`d/季节指数.json`、`d/日汇总.csv`、`d/key_numbers.json` | `outliers`（→`anomalies` 视图）、`shops`、`region_prior`、`reco`、`feasible`、`reco_weights`、`season`、`daily`、`meta` |

规则：一份数据只落一张物理表；旧表名做视图兼容，页面与旧服务不必改 SQL。
数字来源只有一个：`services/caliber.py`。

## 平台能力

- 茶农端：估价（`/api/estimate`）、行情与稳健四口径、消费者画像、渠道推荐 Top3。
- 消费者端：按预算/口味/区域推荐、同款跨平台比价（默认剔除极端报价）、成本拆解抽屉。
- 工具：福建产区 ECharts 地图、智能体（可问预算推荐/净价/高风险/季节行情）、一键导出月报。
- 答与报都有口径页脚：数据来源、快照日期、月度行情最新月、核心口径。

## 关键口径（与 `knowledge/docs/01_口径与数字.md` 一致）

| 项 | 值 |
|---|---|
| 报价 / SKU | 最新快照 496 条 / 404 个（淘宝 314、京东 106、天猫 76；库内 9 个采集日、3,016 条历史） |
| 快照日期 | 主快照 **2026-11-17**（淘宝·京东七日序列）；天猫 **2026-12-05** 批量 + 11-24 人工核验；`is_latest` 按 (平台, SKU) 取各自最新一条 |
| 净价中位 | 挂牌 216.13 / 乐观 186.14 / 中性 **166.62** / 保守 137.09 |
| 保留率 | **77.1%**（中位口径）；均值口径 80.3%，只在表格标注 |
| 稳健统计 | 默认 median3x 648.40 元：保留 407、剔除 89；均值 212.96、中位 176.94 |
| 三类异常 | 极端 89 / 规格 26 / 扰动 71 / 正常 310（互斥，极端优先）；合计 **186 条报价 = 142 个商品×类别 = 127 个商品** |
| 店铺评分 | 淘宝 304/314 = 96.8%；天猫 74/76 = 97.4%；京东 35/106 = 33.0%；三平台合计 413/496 = 83.3%；仅作商品补充标注 |
| 价差中位 | 1.88×（配对 1.40×，215 组） |
| 推荐排序 | C 端 价位 0.60 + 口味 0.40，店铺评分与区域**不参与排序**（仅作每款茶的补充标注，恒为 0）；F 端 净价 45/区域 15/回款 15/门槛 15/稳定 10（天猫单日样本稳定分留空） |

## 验收命令

```bash
python -m pytest tests -q                     # 45 项：库完整性、C/F API、店铺评分不进总分、用户可见文案、智能体、月报
python knowledge/eval/agent_eval.py           # 26 题评测（完成率 1.0、页脚 1.0、数字一致 1.0）
python -c "from services import report; import db; print(report.export_monthly_report(db.connect()))"
```

答辩现场直接看 `deploy/ACCEPTANCE_3MIN.md`（5 步、预期标准、失败对照）。
```

## MySQL 部署（可选）

```bash
mysql -u tea_user -p tea_platform < deploy/schema_mysql.sql
TEA_DB_PASSWORD=xxx python deploy/migrate_sqlite_to_mysql.py --truncate
```

`schema_mysql.sql` 由 SQLite 实际结构生成，22 表列名逐一对应、5 个视图同名同义；
`tests/test_full_system.py::test_mysql_schema_matches_sqlite` 会防止结构漂移。

## 已知边界

- `/api/weather` 无气象快照，返回空并说明原因，不画假图。
- 淘宝评分只有数字商品 ID，无法映射 `chabijia` SKU，评分覆盖实际为 0。
- 销量 `sales_30d` 全空，不进推荐；区域指数是先验（行业 80% + 新闻 20%），不参与定价。
- 智能体未配置 LLM Key 时自动本地模式，页脚注明回退原因，答辩不会因网络失败报错。