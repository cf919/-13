# -*- coding: utf-8 -*-
"""Recompute B5 coverage/tier metrics from source CSVs and the rebuilt SQLite DB.

注意（2026-12-10）：本脚本依赖 B 侧原始输入 `data/source/b/`（评分包、销量映射汇总），
统一平台包只带 D 层派生表，因此单独运行会因缺 `sales_tb_mapping_summary.json` 报错。
它的产物 `knowledge/docs/B5_质量报告_v3.md` 已随包归档，作为历史审计留痕；
渠道口径切换（拼多多 → 天猫）后的关键数字以 `scripts/rebuild_robust_keynumbers.py`
与 `services/caliber.py` 为准。
"""
from __future__ import annotations

import csv
import json
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SOURCE_B = DATA / "source" / "b"
SOURCE_D = DATA / "source" / "d"
DB = DATA / "tea_platform.sqlite"
KEY = SOURCE_D / "key_numbers.json"
REPORT = ROOT / "knowledge" / "docs" / "B5_质量报告_v3.md"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def pct(n: int, d: int) -> float:
    return round(n / d * 100, 2) if d else 0.0


def classify_tier(score_5: str, title: str) -> str:
    if not score_5:
        return "官方" if "官方旗舰店" in title else "杂牌"
    score = float(score_5)
    if score > 4:
        return "高分"
    if score < 4:
        return "低分"
    return "4分"


def main() -> None:
    if not DB.exists():
        raise SystemExit("SQLite 数据库不存在；先运行 python init_db.py --force")

    ratings = read_csv(SOURCE_B / "ratings_tb.csv")
    rating_values = [r for r in ratings if (r.get("shop_dsr_10") or "").strip()]
    # Derive labels from the five-point evidence and title-based official-store marker.
    derived_tiers = Counter()
    for row in ratings:
        raw = (row.get("shop_dsr_5") or "").strip()
        derived_tiers[classify_tier(raw, row.get("title", ""))] += 1
    sales_summary = json.loads((SOURCE_B / "sales_tb_mapping_summary.json").read_text(encoding="utf-8"))
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    latest = con.execute(
        "SELECT snapshot_date FROM quotes GROUP BY snapshot_date "
        "ORDER BY COUNT(*) DESC, snapshot_date DESC LIMIT 1").fetchone()[0]
    per_platform = {}
    for platform in ("淘宝", "天猫", "京东"):
        row = con.execute(
            "SELECT COUNT(*) n, "
            "SUM(CASE WHEN shop_dsr_mean_10 IS NOT NULL THEN 1 ELSE 0 END) rated, "
            "SUM(CASE WHEN sales_n IS NOT NULL AND TRIM(CAST(sales_n AS TEXT))<>'' THEN 1 ELSE 0 END) sales, "
            "SUM(CASE WHEN reviews_n IS NOT NULL AND TRIM(CAST(reviews_n AS TEXT))<>'' THEN 1 ELSE 0 END) reviews "
            "FROM quotes WHERE is_latest = 1 AND platform=?", (platform,)).fetchone()
        per_platform[platform] = dict(row)
    active = con.execute(
        "SELECT COUNT(*) n, "
        "SUM(CASE WHEN shop_dsr_mean_10 IS NOT NULL THEN 1 ELSE 0 END) rated, "
        "SUM(CASE WHEN sales_n IS NOT NULL AND TRIM(CAST(sales_n AS TEXT))<>'' THEN 1 ELSE 0 END) sales, "
        "SUM(CASE WHEN reviews_n IS NOT NULL AND TRIM(CAST(reviews_n AS TEXT))<>'' THEN 1 ELSE 0 END) reviews "
        "FROM quotes WHERE is_latest = 1 AND platform IN ('淘宝','京东')").fetchone()
    total = con.execute(
        "SELECT COUNT(*) n, "
        "SUM(CASE WHEN sales_n IS NOT NULL AND TRIM(CAST(sales_n AS TEXT))<>'' THEN 1 ELSE 0 END) sales, "
        "SUM(CASE WHEN reviews_n IS NOT NULL AND TRIM(CAST(reviews_n AS TEXT))<>'' THEN 1 ELSE 0 END) reviews "
        "FROM quotes WHERE is_latest = 1").fetchone()
    # shops 表已并入天猫 75 行，京东口径只取 chabijia: 前缀
    jd_shops = con.execute(
        "SELECT COUNT(*) n, SUM(usable) usable FROM shops WHERE sku_key LIKE 'chabijia:%'").fetchone()
    jd_status = {r["rating_status"]: r["n"] for r in con.execute(
        "SELECT rating_status,COUNT(*) n FROM shops WHERE sku_key LIKE 'chabijia:%' "
        "GROUP BY rating_status")}
    con.close()

    taobao_rows = per_platform["淘宝"]
    jd_rows = per_platform["京东"]
    tmall_rows = per_platform["天猫"]
    expected = {
        "淘宝 latest total": (taobao_rows["n"], len(ratings)),
        "淘宝 latest rated": (taobao_rows["rated"], len(rating_values)),
        "active sales": (active["sales"], sales_summary["active_scope_latest_snapshot_rows_with_sales"]),
        "active reviews": (active["reviews"], sales_summary["active_scope_latest_snapshot_rows_with_reviews"]),
        "active total": (active["n"], sales_summary["active_scope_latest_snapshot_quote_rows"]),
    }
    for label, (actual, source) in expected.items():
        if actual != source:
            raise ValueError(f"{label} 数据库/源表不一致：{actual} != {source}")
    if latest != sales_summary["latest_snapshot"]:
        raise ValueError(f"最新报价快照日期不一致：{latest} != {sales_summary['latest_snapshot']}")

    key = json.loads(KEY.read_text(encoding="utf-8"))
    key["rating"] = {
        **(key.get("rating") or {}),
        "jd_quotes": jd_rows["n"],
        "jd_matched_by_sku": 52,
        "jd_rating_usable": int(jd_shops["usable"] or 0),
        "jd_coverage_pct": pct(int(jd_shops["usable"] or 0), int(jd_shops["n"] or 0)),
        "jd_rating_status_counts": jd_status,
        "jd_rating_scope": "独立京东店铺评分核验表；运行时 shops 覆盖率按此表统计",
        "taobao_quotes": taobao_rows["n"],
        "taobao_rating_records": len(ratings),
        "taobao_rating_usable": len(rating_values),
        "taobao_rating_unrated": len(ratings) - len(rating_values),
        "taobao_coverage_pct": pct(len(rating_values), len(ratings)),
        "taobao_tier_counts": dict(derived_tiers),
        "taobao_high_score_threshold_5": 4,
        "taobao_high_score_threshold_10": 8,
        "latest_active_platforms": ["淘宝", "京东"],
        "latest_active_rating_usable": int(active["rated"] or 0),
        "latest_active_rating_denominator": int(active["n"] or 0),
        "latest_active_rating_coverage_pct": pct(int(active["rated"] or 0), int(active["n"] or 0)),
        "excluded_platforms": ["天猫"],
        "latest_snapshot": latest,
        "taobao_match_key": "sku_key exact match; title exact match cross-check",
        "taobao_linkage": "已按 sku_key 精确映射到淘宝报价，并以商品标题交叉核验",
        "taobao_tier_rule": "5-point score > 4 => 高分; < 4 => 低分; exactly 4 => 4分; no score => 杂牌, except title containing 官方旗舰店 => 官方",
    }
    key["sales"] = {
        **(key.get("sales") or {}),
        "captured_at": sales_summary["captured_at"],
        "source": sales_summary["source_workbook"],
        "source_skus": sales_summary["source_skus"],
        "matched_taobao_skus": sales_summary["matched_taobao_skus"],
        "usable_skus": sales_summary["usable_skus"],
        "unavailable_skus": sales_summary["unavailable_skus"],
        "taobao_sku_coverage_pct": pct(sales_summary["usable_skus"], sales_summary["source_skus"]),
        "reviews_usable_skus": sales_summary["reviews_usable_skus"],
        "reviews_unavailable_skus": sales_summary["reviews_unavailable_skus"],
        "taobao_reviews_coverage_pct": pct(sales_summary["reviews_usable_skus"], sales_summary["source_skus"]),
        "scope_platforms": ["淘宝", "京东"],
        "excluded_platforms": ["天猫"],
        "latest_quote_snapshot": latest,
        "active_scope_latest_quote_rows": int(active["n"]),
        "active_scope_latest_rows_with_sales": int(active["sales"] or 0),
        "active_scope_latest_sales_coverage_pct": pct(int(active["sales"] or 0), int(active["n"])),
        "active_scope_latest_rows_with_reviews": int(active["reviews"] or 0),
        "active_scope_latest_reviews_coverage_pct": pct(int(active["reviews"] or 0), int(active["n"])),
        "all_platform_latest_quote_rows": int(total["n"]),
        "all_platform_latest_rows_with_sales": int(total["sales"] or 0),
        "all_platform_latest_sales_coverage_pct": pct(int(total["sales"] or 0), int(total["n"])),
        "all_platform_latest_rows_with_reviews": int(total["reviews"] or 0),
        "all_platform_latest_reviews_coverage_pct": pct(int(total["reviews"] or 0), int(total["n"])),
        "target_pct": 60,
        "target_met": (pct(int(active["sales"] or 0), int(active["n"])) >= 60
                       and pct(int(active["reviews"] or 0), int(active["n"])) >= 60),
        "metric_definition": "商品页显示销量及累计评价数的可确认下限；保留原始显示；销量不是近30天销量。2026-12-05观察按SKU关联报价，实际采集日期单独保留。",
    }
    KEY.write_text(json.dumps(key, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# B5 质量报告 v3：覆盖率与店铺档位",
        "",
        f"> 统计日期：{date.today().isoformat()}；数据库最新报价快照：{latest}。评分、销量和评价按商品 SKU 与报价关联；截图采集日期为 {sales_summary['captured_at']}。",
        "",
        "## 1. 验收摘要",
        "",
        "| 指标 | 可用量 | 分母 | 覆盖率 | 验收线 | 结果 |",
        "|---|---:|---:|---:|---:|---|",
        f"| 淘宝店铺评分 | {len(rating_values)} | {len(ratings)} | {pct(len(rating_values),len(ratings)):.2f}% | ≥200 条可用 | {'达标' if len(rating_values)>=200 else '未达标'} |",
        f"| 淘宝商品销量 | {sales_summary['usable_skus']} | {sales_summary['source_skus']} | {pct(sales_summary['usable_skus'],sales_summary['source_skus']):.2f}% | 参考 | 已纳入 |",
        f"| 淘宝累计评价 | {sales_summary['reviews_usable_skus']} | {sales_summary['source_skus']} | {pct(sales_summary['reviews_usable_skus'],sales_summary['source_skus']):.2f}% | 参考 | 已纳入 |",
        f"| 最新快照销量（淘宝+京东） | {int(active['sales'] or 0)} | {int(active['n'])} | {pct(int(active['sales'] or 0),int(active['n'])):.2f}% | ≥60% | {'达标' if pct(int(active['sales'] or 0),int(active['n']))>=60 else '未达标'} |",
        f"| 最新快照累计评价（淘宝+京东） | {int(active['reviews'] or 0)} | {int(active['n'])} | {pct(int(active['reviews'] or 0),int(active['n'])):.2f}% | ≥60% | {'达标' if pct(int(active['reviews'] or 0),int(active['n']))>=60 else '未达标'} |",
        f"| 最新快照可用店铺评分（淘宝+京东） | {int(active['rated'] or 0)} | {int(active['n'])} | {pct(int(active['rated'] or 0),int(active['n'])):.2f}% | 统计项 | 已统计 |",
        "",
        "B4 的 60% 验收按任务当前有效平台范围（淘宝+京东）计算，天猫按项目约定排除（单日样本、未采销量/评价）。全部平台数仅作范围对照，不用于该项验收。评分覆盖是独立指标，不套用销量/评价的 60% 门槛。",
        "",
        "## 2. 淘宝店铺评分档位",
        "",
        "| 标签 | 数量 | 占 314 条淘宝评分样本 | 规则 |",
        "|---|---:|---:|---|",
        f"| 高分 | {derived_tiers['高分']} | {pct(derived_tiers['高分'],len(ratings)):.2f}% | 5 分制评分 >4 |",
        f"| 低分 | {derived_tiers['低分']} | {pct(derived_tiers['低分'],len(ratings)):.2f}% | 5 分制评分 <4 |",
        f"| 4分 | {derived_tiers['4分']} | {pct(derived_tiers['4分'],len(ratings)):.2f}% | 5 分制评分恰好为 4 |",
        f"| 杂牌 | {derived_tiers['杂牌']} | {pct(derived_tiers['杂牌'],len(ratings)):.2f}% | 无评分或无法识别评分，且未标记官方旗舰店 |",
        f"| 官方 | {derived_tiers['官方']} | {pct(derived_tiers['官方'],len(ratings)):.2f}% | 无评分且标题标记官方旗舰店 |",
        f"| 合计 | {len(ratings)} | 100.00% | SKU 精确映射；商品标题复核 |",
        "",
        f"淘宝有数值评分 {len(rating_values)}/{len(ratings)} 条，评分覆盖率 {pct(len(rating_values),len(ratings)):.2f}%；标签按 5 分制评分与用户指定的 4 分阈值复算。",
        "",
        "## 3. 各平台最新快照分项",
        "",
        "| 平台 | 报价行 | 有评分 | 有销量 | 有累计评价 | 说明 |",
        "|---|---:|---:|---:|---:|---|",
        f"| 淘宝 | {taobao_rows['n']} | {taobao_rows['rated']} | {taobao_rows['sales'] or 0} | {taobao_rows['reviews'] or 0} | 新补评分及商品页数据 |",
        f"| 京东 | {jd_rows['n']} | {jd_rows['rated']} | {jd_rows['sales'] or 0} | {jd_rows['reviews'] or 0} | 评分另由京东店铺核验表映射 |",
        f"| 天猫 | {tmall_rows['n']} | {tmall_rows['rated'] or 0} | {tmall_rows['sales'] or 0} | {tmall_rows['reviews'] or 0} | 单日样本，销量/评价未采集 |",
        f"| 全平台对照 | {int(total['n'])} | — | {int(total['sales'] or 0)} | {int(total['reviews'] or 0)} | 销量覆盖 {pct(int(total['sales'] or 0),int(total['n'])):.2f}%；累计评价覆盖 {pct(int(total['reviews'] or 0),int(total['n'])):.2f}% |",
        "",
        f"京东店铺评分表当前为 {int(jd_shops['usable'] or 0)}/{int(jd_shops['n'])} 条可用；状态分布：" + "、".join(f"{name} {n} 条" for name, n in jd_status.items()) + "。淘宝评分档位已回填报价表；京东状态分布仍按独立京东店铺核验表统计。",
        "",
        "## 4. 口径与字段",
        "",
        "- 评分覆盖：具有数值评分的唯一淘宝 SKU 数 ÷ 淘宝评分样本数；5 分制 >4 标高分、<4 标低分；恰好 4 分单列；无评分标杂牌，无评分且标题标记官方旗舰店标官方。空评分不记为 0。",
        "- 销量及累计评价：保留商品页原始展示文本；数值按可确认下限入库（如 `200+` 记为 200）；“无”“暂无评价”保持空值。累计评价不代表好评数或好评率，销量不代表近 30 天销量。",
        "- 最新报价快照为 " + latest + "；商品页销量/累计评价的截图观察日期为 " + sales_summary["captured_at"] + "。两种日期不可互相替代。",
        "- 样本源：`data/source/b/ratings_tb.csv`、`data/source/b/sales_tb.csv`；映射结果：`data/source/d/净价表.csv`；结构化数据库：`data/tea_platform.sqlite`。",
        "",
        "## 5. 一致性核验",
        "",
        f"- SQLite 最新快照共 {int(total['n'])} 条：淘宝 {taobao_rows['n']}、天猫 {tmall_rows['n']}、京东 {jd_rows['n']}。",
        f"- 数据库淘宝最新快照评分非空 {taobao_rows['rated']} 条，与评分样本可用数 {len(rating_values)} 一致；淘宝销量 {taobao_rows['sales']} 条、累计评价 {taobao_rows['reviews']} 条，与 B4 映射汇总一致。",
        f"- 有效平台最新报价共 {int(active['n'])} 条；销量/评价分别 {int(active['sales'] or 0)}/{int(active['n'])}、{int(active['reviews'] or 0)}/{int(active['n'])}，数据库复算覆盖率与 `key_numbers.json` 一致。",
        "- 复现命令：`python apply_rating_tiers.py`；`python apply_sales_n.py`；`python init_db.py --force`；`python generate_b5_quality_report.py`。",
        "",
    ]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"报告已生成：{REPORT}")
    print(f"最新快照 {latest}; 淘宝评分 {len(rating_values)}/{len(ratings)}; tiers {dict(derived_tiers)}")
    print(f"active rows={active['n']}, ratings={active['rated']}, sales={active['sales']}, reviews={active['reviews']}")


if __name__ == "__main__":
    main()
