# 答辩前 3 分钟一键验收清单

目录：`07_统一平台_融合版_20261129`　｜　首次使用先 `pip install -r requirements.txt`。

| # | 步骤 | 命令 | 预期通过标准 |
|---|---|---|---|
| 1 | 建库 | `python init_db.py --force` | 打印 22 表行数；末三行 `最新快照报价 567`、`最新快照 SKU 432`、`三类异常 287`；库约 4.6 MB |
| 2 | 全量测试 | `python -m pytest tests -q` | `27 passed`（库完整性 / MySQL 结构 / C-F API / 权重边界 / 智能体 / 月报） |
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

- 报价 567 条 / 432 SKU；中性净价中位 **167.60**；保留率 **74.5%**（中位口径，均值 79.2% 仅脚注）。
- 稳健默认 median3x（675 元）：保留 473、剔除 94；均值 216.22、中位 178.36。
- 三类异常 94 / 91 / 102 / 280；价差中位 **2.05×**。
- 店铺评分可用 35/106 = **33.0%**，未达 70%，权重 0；销量覆盖 0%。
- 推荐权重 C 端 0.60/0.40/0；F 端 45/15/15/15/10；平手按 |价差|→评分→规格→sku。

## 产物路径

- 月报：`data/reports/月报_2026-11.docx`（默认最新快照月 2026-11）
- 评测：`knowledge/eval/{agent,kb}_eval_result.json`、`*_report.md`
- 日志：`logs/server.log`（start 脚本写入）