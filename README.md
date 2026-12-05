# 茶链数智（第 13 组）

闽茶多源异构数据融合与市场风险预警平台。仓库包含最终融合平台与 D 阶段数据交付包。

## 仓库结构

- `07_统一平台_融合版_20261129/`：最终融合平台（主入口）
  - `app.py`：Flask 入口
  - `init_db.py`：从 `data/source` 重建 SQLite
  - `services/`：估价、推荐、比价、报告、智能体
  - `web/`、`templates/`：新版前端与经典页
  - `deploy/`：部署与冒烟脚本
  - `tests/`：37 项回归测试
- `D交付包/`：D 阶段数据产物、交接说明、零依赖后端与离线演示页

## 运行最终平台（答辩入口）

```bash
cd 07_统一平台_融合版_20261129
python init_db.py --force
python app.py
```

打开 `http://127.0.0.1:5000`。依赖见 `07_统一平台_融合版_20261129/requirements.txt`。

验收：

```bash
python -m pytest tests -q
python deploy/smoke_test.py
```

## 运行 D 交付包（数据层 / 离线演示）

答辩不从这里启动。需要看数据层接口时：

```bash
cd D交付包/backend
python build_db.py
python test_api.py
python server.py 8083
```

`backend/data/api.db` 是构建产物，不提交仓库；`build_db.py` 会从 `04_数据` 重建。离线演示直接打开 `D交付包/web/standalone.html`。

## 口径

- 报价 567 条 / 432 SKU；中性净价中位 167.60 元/500g，保留率 74.5%
- 淘宝评分 304/314 = 96.82%；京东评分表 35/106 = 33.02%。应用运行时店铺质量覆盖率按京东 `shops` 表计算，当前仍回退价位 0.60 + 口味 0.40 + 店铺 0
- B5 覆盖率与档位报告：`07_统一平台_融合版_20261129/knowledge/docs/B5_质量报告_v3.md`
- 净价为三档情景假设，不是成交价

## 仓库约定

- 不提交 `data/tea_platform.sqlite`、`api.db`、月报、日志、截图、`.env`、`__pycache__`
- 数据库由 `init_db.py` / `build_db.py` 重建
- `07_统一平台_融合版_20261129/data/source/` 与 `D交付包/04_数据/` 各保留一份，保证两个包可独立运行
