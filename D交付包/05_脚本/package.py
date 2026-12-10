# -*- coding: utf-8 -*-
"""生成 03_文件清单.csv、MANIFEST.csv 并打包。"""
from __future__ import annotations

import csv
import hashlib
import os
import zipfile

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DESC = {
    "00_先读我.md": ("一页总览：有什么、怎么跑、六个数字、限制", "全体"),
    "01_口径与数字.md": ("净价公式、三档、稳健统计、异常、评分、与 C 的差异", "A/E"),
    "02_检查报告_1117.md": ("11/17 交付的 8 个问题 + 11/27 复核", "全体"),
    "03_文件清单.csv": ("本清单", "全体"),
    "MANIFEST.csv": ("大小、行数、sha256", "验收"),
    "启动_后端.bat": ("双击启动后端（8083）", "E"),
    "05_脚本/package.py": ("生成文件清单、校验和与 D 交付压缩包", "复现"),
    "03_交接说明/给A_报告用哪些数.md": ("报告/PPT 的数字与禁语", "A"),
    "03_交接说明/给B_补采清单.md": ("865 清单、变价、空字段、评分覆盖", "B"),
    "03_交接说明/给C_并表回执与口径.md": ("命中 91、配对横截面、包装口径", "C"),
    "03_交接说明/给E_接口与页面.md": ("13 接口、页面规则、异常筛选、推荐权重", "E"),
    "03_交接说明/给E_推荐权重优化.md": ("推荐权重实测：改定义 vs 改权重、平手规则", "E"),
    "04_数据/推荐权重评估.csv": ("7 套推荐方案的指标对比", "E/A"),
    "04_数据/推荐权重_推荐.json": ("建议权重与评估指标", "E"),
    "04_数据/推荐样例_前6.csv": ("3 个画像下 基线 vs 推荐 的 Top6", "E"),
    "04_数据/净价表.csv": ("7 日净价、稳健标记、异常类别、评分及统一标签、销量与累计评价", "E/A"),
    "04_数据/净价表_基础.csv": ("中间产物：v5 净价基础表", "复现"),
    "04_数据/SKU净价宽表.csv": ("432 个 SKU 的挂牌/净价/7 日变化", "E"),
    "04_数据/宽表_865.csv": ("865 × 51，C 的契约，命中 91", "C/A"),
    "04_数据/配对质检.csv": ("300 组逐组质检（含是否在 7 日序列）", "C"),
    "04_数据/稳健统计.csv": ("9 个范围 × 4 种口径", "A/E"),
    "04_数据/异常分类.csv": ("567 条报价的三类判定", "E/A"),
    "04_数据/店铺评分可用性.csv": ("京东 106 条报价 × 评分包，含统一评分标签", "E/B"),
    "04_数据/淘宝样本价格表_B7.csv": ("150 个淘宝/天猫商品当前展示价格并关联评分", "B"),
    "04_数据/淘宝样本价格表_B7.xlsx": ("B7 价格样本与 288 条覆盖清单", "B"),
    "04_数据/B7价格覆盖清单_288.csv": ("评分包 288 个商品 ID 的当前价格覆盖情况", "B"),
    "04_数据/B7统计.json": ("B7 价格采集与映射统计", "B"),
    "04_数据/区域先验.csv": ("16 省 × 2 品种", "E/A"),
    "04_数据/区域先验汇总.json": ("新闻提及与可用省", "A"),
    "04_数据/可行集打分.csv": ("240 个候选组合的五维分", "E"),
    "04_数据/推荐Top3.csv": ("36 条 Top3（含店铺质量可用性）", "E/A"),
    "04_数据/推荐Top3_基础.csv": ("中间产物：v5 推荐基础表", "复现"),
    "04_数据/月度行情.csv": ("66 个月月均价，10 月标 suspect_unit", "A/E"),
    "04_数据/日汇总.csv": ("7 日 × 3 平台的日中位", "A"),
    "04_数据/季节指数.json": ("季节指数与峰值月", "A"),
    "04_数据/key_numbers.json": ("v6 数字总表", "全体"),
    "04_数据/key_numbers_基础.json": ("中间产物：基础数字", "复现"),
    "05_脚本/d_core.py": ("口径源：参数、净价、打分", "复现"),
    "05_脚本/build_data.py": ("净价基础表、SKU 宽表、865 宽表、配对质检、日汇总", "复现"),
    "05_脚本/build_reco.py": ("区域、可行集、推荐基础表、月行情、季节指数", "复现"),
    "05_脚本/build_v6.py": ("稳健统计、异常分类、评分可用性、最终表", "复现"),
    "05_脚本/build_web_data.py": ("从 v6 数据重建 data.js 与 standalone.html", "复现"),
    "05_脚本/build_reco_weights.py": ("推荐权重评估与网格搜索", "复现"),
    "backend/server.py": ("13 个接口（标准库 http.server + SQLite）", "E"),
    "backend/build_db.py": ("CSV → SQLite", "E"),
    "backend/test_api.py": ("49 条接口自检", "验收"),
    "backend/api.md": ("接口文档与字段约定", "E"),
    "backend/data/api.db": ("SQLite 数据库（2.3 MB）", "E"),
    "web/index.html": ("页面外壳（11/26 整合版）", "E"),
    "web/standalone.html": ("离线单文件版", "答辩"),
    "web/assets/js/data.js": ("页面静态数据（432 SKU）", "E"),
    "web/assets/js/app.js": ("页面逻辑", "E"),
    "web/assets/css/app.css": ("样式", "E"),
}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def shape(p):
    try:
        with open(p, encoding="utf-8-sig", newline="") as f:
            r = csv.reader(f)
            h = next(r)
            n = sum(1 for _ in r)
        return n, len(h)
    except Exception:
        return "", ""


def main():
    rows = []
    for dp, dn, fn in os.walk(PKG):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in sorted(fn):
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, PKG).replace("\\", "/")
            if rel.endswith(".zip") or rel in ("MANIFEST.csv", "03_文件清单.csv"):
                continue
            n, c = shape(p) if rel.lower().endswith(".csv") else ("", "")
            if rel in (
                "data_in/rating/taobao_tmall_rated_records.csv",
                "data_in/rating/jd_rating_records.csv",
                "data_in/rating/京东关联候选.csv",
                "data_in/rating/ratings_tb.csv",
            ):
                desc, who = "评分核验原始记录，附按统一阈值生成的评分标签", "B/E"
            elif rel.startswith("data_in/"):
                desc, who = "输入快照（不改动）", "复现"
            else:
                desc, who = DESC.get(rel, ("（未登记）", ""))
            rows.append({"路径": rel, "说明": desc, "谁用": who,
                         "字节": os.path.getsize(p), "数据行数": n, "列数": c, "sha256": sha(p)})
    rows.sort(key=lambda x: x["路径"])

    with open(os.path.join(PKG, "MANIFEST.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["路径", "说明", "谁用", "字节", "数据行数", "列数", "sha256"])
        w.writeheader()
        w.writerows(rows)
    with open(os.path.join(PKG, "03_文件清单.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["文件", "说明", "谁用", "行数", "大小KB"])
        for r in rows:
            w.writerow([r["路径"], r["说明"], r["谁用"], r["数据行数"], round(r["字节"] / 1024, 1)])

    zpath = PKG + ".zip"
    if os.path.exists(zpath):
        os.remove(zpath)
    n = 0
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for dp, dn, fn in os.walk(PKG):
            dn[:] = [d for d in dn if d != "__pycache__"]
            for f in sorted(fn):
                p = os.path.join(dp, f)
                rel = os.path.relpath(p, PKG).replace("\\", "/")
                z.write(p, os.path.basename(PKG) + "/" + rel)
                n += 1
    print("files", len(rows), "total MB", round(sum(r["字节"] for r in rows) / 1048576, 2))
    print("zip", os.path.basename(zpath), round(os.path.getsize(zpath) / 1048576, 2), "MB,", n, "entries")
    missing = [r["路径"] for r in rows if r["说明"] == "（未登记）"]
    if missing:
        print("未登记:", missing)


if __name__ == "__main__":
    main()
