# 茶链数智（第 13 组）

闽茶多源异构数据融合与市场风险预警平台。仓库包含最终融合平台（2026-12-10 版）。

## 仓库结构

- `07_统一平台_融合版_20261210/`：**最终融合平台（唯一主入口）**
  - `app.py`：Flask 入口（54 个接口）
  - `init_db.py`：从 `data/source` 重建 SQLite
  - `services/`：估价、推荐、比价、报告、智能体（含档位问答 `tier_stats`）
  - `web/`、`templates/`：双端 SPA（`/app/`）与经典页（`/classic/`）
  - `deploy/`：部署、冒烟与 systemd/nginx 配置
  - `tests/`：45 项回归测试
  - `knowledge/`：口径文档、评测集、知识库
  - `data/source/`：全部数据源 CSV（含 D 的净价表、推荐、区域、月行情）

## 运行

```bash
cd 07_统一平台_融合版_20261210
python -m pip install -r requirements.txt
python init_db.py --force
python app.py
```

打开 `http://127.0.0.1:5000/app/`（经典页 `/classic/`）。验收：

```bash
python -m pytest tests -q          # 45 passed
python deploy/smoke_test.py
```

线上：`http://121.36.39.46/app/`（华为云，systemd + nginx）。

## 这一版的关键口径

- 三平台 = **淘宝 / 天猫 / 京东**（拼多多 12-10 晚整体下线，原始数据归档在 `data/source/d/_archive/`）
- 主快照 2026-11-17：**496 条报价 / 404 SKU**；三类异常 186 条；中性净价中位 167.60 元/500g
- 店铺档位：官方（任务书“自营”）/ 高分 / 4分 / 低分 / 杂牌；评分覆盖 **413/496 = 83.3%**；**评分退出推荐权重**，只做档位标注
- 分层配额默认关闭（`TIER_QUOTA_ENABLED = False`），需要时在 `config.py` 打开
- 智能体：无 Key 走本地规则，页面可填个人 Key；配置见 `knowledge/docs/如何配置Key.md`

## 仓库约定

- 不提交 `.env`、`__pycache__`、`.pytest_cache`、`data/*.sqlite`、月报、日志、截图
- 数据库由 `init_db.py` 重建
- 只保留一个平台目录；历史版本看 git 记录
