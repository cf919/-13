# 答辩前 3 分钟一键验收清单

目录：`07_统一平台_融合版_20261210`　｜　首次使用先 `pip install -r requirements.txt`。

| # | 步骤 | 命令 | 预期通过标准 |
|---|---|---|---|
| 1 | 建库 | `python init_db.py --force` | 打印 22 表行数；末三行 `最新快照报价 496`、`最新快照 SKU 404`、`三类异常 186`；库约 3.8 MB |
| 2 | 全量测试 | `python -m pytest tests -q` | `41 passed`（库完整性 / MySQL 结构 / C-F API / 权重边界 / 智能体 / 月报 / 评分平台口径） |
| 3 | 启动 + 冒烟 | 先 `python app.py`（或 `start.bat`），再另开窗口 `python deploy/smoke_test.py --wait 60` | 6 项 `PASS`：health / summary / caliber / `/app` / `/` / `/classic` |
| 4 | 智能体评测 | `python knowledge/eval/agent_eval.py` | `completion_rate=1.0`、`footer_rate=1.0`、`caliber_consistency_rate=1.0`、`passed=true`，26 题 |
| 5 | 知识库评测 | `python knowledge/eval/kb_eval.py` | `recall_at_5=1.0`、`new_caliber_recall_at_5=1.0`、`passed=true`，30 题（新口径 20 题） |

## 答辩现场最短路径

```bash
start.bat          # Windows：安装依赖 → 建库 → 启动 → 冒烟 → 打开 /app
./start.sh         # Linux/macOS
```

看到浏览器出现「茶链数智」双端界面、顶栏显示「在线」即完成。要展示经典视图，访问 `/classic`。

## 失败对照

| 现象 | 原因 | 处理 |
|---|---|---|
| `init_db.py` 报缺文件 | `data/source/d` 或 `data/source/e` 不完整 | 从交付包补齐源 CSV/JSON |
| `pytest` 报 `db_error` | 未建库 | 先执行第 1 步 |
| `smoke_test` 连接失败 | 服务未启动或端口不符 | 先 `python app.py`；端口看 `.env` 的 `TEA_PORT` |
| 智能体 `engine=local` | 未配置 LLM Key（正常） | 页脚会写「回退原因」，答辩不受影响 |
| `/app` 返回 404 | 访问了无尾斜杠的旧路径 | `/` 会自动跳到 `/app/`，直接用它 |
| 月报 404 | 尚未导出 | `POST /api/report/export` 或页面点「导出月报」 |

## 关键口径（被问到时只报这些）

- 三平台 = 淘宝 / 天猫 / 京东（拼多多已于 12-10 整体替换为天猫）；主快照 2026-11-17，天猫 76 条 = 12-05 批量 75 + 11-24 核验 1。
- 最新快照 496 条 / 404 SKU；中性净价中位 **166.62**；保留率 **77.1%**（中位口径，均值 80.3% 仅脚注）。
- 稳健默认 median3x（648.40 元）：保留 407、剔除 89；均值 212.96、中位 176.94。
- 三类异常 89 / 26 / 71 / 310，合计 **186 条报价**（= 142 个商品×类别 = **127 个商品**）；价差中位 **1.88×**（配对 1.40×，215 组）。
- 店铺评分覆盖率按平台分列：淘宝 304/314 = **96.8%**、天猫 74/76 = **97.4%**、京东 35/106 = **33.0%**；三平台 413/496 = **83.3%**，核验表（京东+天猫）109/182 = **59.9%**。推荐权重按 70% 门槛回退为 0；销量覆盖 0%。
- 天猫三条口径假设：26 条未标净含量按 500g 折算并记「规格存疑」、稳定分留空、门槛分取同省淘宝 +10。
- 推荐权重 C 端 0.60/0.40/0；F 端 45/15/15/15/10；平手按 |价差|→评分→规格→sku。

## 产物路径

- 月报：`data/reports/月报_2026-11.docx`（默认主快照月 2026-11，取报价行数最多的采集日）
- 评测：`knowledge/eval/{agent,kb}_eval_result.json`、`*_report.md`
- 日志：`logs/server.log`（start 脚本写入）