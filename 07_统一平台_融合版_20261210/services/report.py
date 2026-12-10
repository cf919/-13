import pathlib
import sqlite3
from datetime import datetime

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

from config import REPORT_DIR
from services import caliber

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "WenQuanYi Zen Hei", "Noto Sans CJK SC", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False

GREEN = "#2F6F5E"
CORAL = "#C05746"
SAND = "#D9A441"


def _fig_dir() -> pathlib.Path:
    d = REPORT_DIR / "figures"
    d.mkdir(parents=True, exist_ok=True)
    return d


def make_figures(conn: sqlite3.Connection) -> dict:
    d = _fig_dir()

    prices = pd.read_sql_query(
        "SELECT unit_price_500g FROM channel_prices WHERE unit_price_500g BETWEEN 0 AND 1000 "
        "AND is_latest = 1", conn
    )["unit_price_500g"]
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    ax.hist(prices, bins=40, color=GREEN, alpha=0.85, edgecolor="white")
    ax.set_title("渠道挂牌价分布（元/500g，0–1000 区间）")
    ax.set_xlabel("元/500g")
    ax.set_ylabel("记录数")
    fig.tight_layout()
    fig.savefig(d / "fig_price_dist.png", dpi=160)
    plt.close(fig)

    net = pd.read_sql_query(
        "SELECT platform, AVG(net_neutral) avg_net, AVG(net_optimistic) high, "
        "AVG(net_conservative) low FROM net_prices "
        "WHERE is_latest = 1 "
        "GROUP BY platform ORDER BY avg_net DESC", conn
    )
    fig, ax = plt.subplots(figsize=(6.4, 3.2))
    x = range(len(net))
    ax.bar(x, net["avg_net"], color=GREEN, width=0.55, label="中性")
    ax.errorbar(x, net["avg_net"],
                yerr=[(net["avg_net"] - net["low"]).clip(lower=0),
                      (net["high"] - net["avg_net"]).clip(lower=0)],
                fmt="none", ecolor=CORAL, capsize=6, label="乐观–保守区间")
    ax.set_xticks(list(x))
    ax.set_xticklabels(net["platform"])
    ax.set_ylabel("元/500g")
    ax.set_title("各平台中性净价与三档区间")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(d / "fig_net_by_platform.png", dpi=160)
    plt.close(fig)

    sev = pd.read_sql_query(
        "SELECT severity, COUNT(*) n FROM anomalies GROUP BY severity ORDER BY severity", conn
    )
    fig, ax = plt.subplots(figsize=(5.6, 3.0))
    ax.bar(sev["severity"].astype(str), sev["n"], color=[SAND, CORAL, "#8C2F20"][:len(sev)])
    ax.set_xlabel("严重度")
    ax.set_ylabel("商品×类别 组合数")
    ax.set_title("异常商品严重度分布（SKU×类别）")
    fig.tight_layout()
    fig.savefig(d / "fig_anomaly.png", dpi=160)
    plt.close(fig)

    return {
        "price_dist": d / "fig_price_dist.png",
        "net_platform": d / "fig_net_by_platform.png",
        "anomaly": d / "fig_anomaly.png",
    }


def _add_table(doc: Document, headers: list[str], rows: list[list]):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for i, h in enumerate(headers):
        table.rows[0].cells[i].text = str(h)
    for r in rows:
        cells = table.add_row().cells
        for i, v in enumerate(r):
            cells[i].text = "" if v is None else str(v)
    return table


def export_monthly_report(conn: sqlite3.Connection, month: str | None = None) -> dict:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    c = caliber.snapshot_caliber(conn)
    latest = c["snapshot"]
    month = month or (latest[:7] if latest else "2026-11")
    figs = make_figures(conn)

    doc = Document()
    styles = doc.styles
    styles["Normal"].font.name = "微软雅黑"
    styles["Normal"].font.size = Pt(10.5)

    title = doc.add_heading("闽茶渠道比价与净收益月报", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph(
        "统计月份：%s（数据快照月）　｜　月度行情最新：%s　｜　数据快照：%s　｜　生成时间：%s"
        % (month, c["latest_month"], latest, datetime.now().strftime("%Y-%m-%d %H:%M")))
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER

    poi_total = conn.execute("SELECT SUM(poi_count) FROM regions").fetchone()[0] or 0
    tea_poi = conn.execute("SELECT SUM(tea_poi_count) FROM regions").fetchone()[0] or 0

    doc.add_heading("1　数据概况", level=1)
    doc.add_paragraph(
        "最新快照 %d 条报价、覆盖 %d 个 SKU（库内共 %d 个采集日、%d 条历史报价）。"
        "商品特征表 %d 行，命中渠道价 %d 行（%.1f%%）；异常报价 %d 条；POI %d 个，其中茶相关 %d 个。"
        "挂牌价为公开聚合页参考价，佣金、账期、物流费源站未公开，净价按三档情景假设计算。"
        % (c["quotes"]["n"], c["quotes"]["skus"], c["quotes"]["snapshots"],
           c["quotes"]["all_snapshots"], c["wide"]["rows"], c["wide"]["matched"],
           c["wide"]["matched_pct"], c["anomaly_total"], poi_total, tea_poi)
    )
    _add_table(doc, ["数据表", "行数", "口径"], [
        ["quotes", c["quotes"]["n"], "最新快照 %s；历史 %d 条 / %d 个采集日"
         % (latest, c["quotes"]["all_snapshots"], c["quotes"]["snapshots"])],
        ["wide_865", c["wide"]["rows"], "命中渠道价 %d（%.1f%%）"
         % (c["wide"]["matched"], c["wide"]["matched_pct"])],
        ["outliers", c["anomaly_total"], "极端报价 / 规格存疑 / 价格扰动"],
        ["region_prior", c["region"]["rows"], "%d 省 × 2 品种，可用 %d 行"
         % (c["region"]["provinces"], c["region"]["usable"])],
        ["monthly", c["monthly"]["n"], "%s—%s；有效 %d 个月"
         % (c["monthly"]["first"], c["monthly"]["latest"], c["monthly"]["valid"])],
    ])

    doc.add_heading("2　价格与净价", level=1)
    m = c["price"]["median"]
    width = (m["cons"] / m["opt"] - 1) * 100 if m["opt"] else 0
    doc.add_paragraph(
        "最新快照的中位：挂牌 %.2f、乐观净价 %.2f、中性净价 %.2f、保守净价 %.2f 元/500g。"
        "中性净价中位 ÷ 挂牌中位 = %.1f%%（中位口径，正文采用）；均值口径 %.1f%% 只在表格中标注，两者不混用。"
        % (m["list"], m["opt"], m["neutral"], m["cons"],
           c["keep_ratio"]["median_pct"], c["keep_ratio"]["mean_pct"])
    )
    _add_table(doc, ["指标", "数值", "口径"], [
        ["中性净价中位", "%.2f 元/500g" % m["neutral"], "最新快照全样本"],
        ["保留率（中位口径）", "%.1f%%" % c["keep_ratio"]["median_pct"], "中性中位 ÷ 挂牌中位"],
        ["保留率（均值口径）", "%.1f%%" % c["keep_ratio"]["mean_pct"], "AVG 净价 ÷ AVG 挂牌，仅参考"],
        ["负净价", "%d 条（%.1f%%）" % (c["negative"]["n"], c["negative"]["pct"]), "小规格导致，扣费后为负"],
        ["保守 vs 乐观", "%.1f%%" % width, "三档情景区间宽度"],
    ])
    _add_table(doc, ["平台", "全量条数", "挂牌中位（全量）", "挂牌中位（默认口径）", "默认口径保留"],
               [[r["platform"], r["n_full"], "%.2f" % r["median_full"],
                 "%.2f" % r["median_robust"], r["n_robust"]] for r in c["platforms"]])
    doc.add_picture(str(figs["price_dist"]), width=Cm(15.5))
    doc.add_picture(str(figs["net_platform"]), width=Cm(15.2))

    doc.add_heading("3　异常与价差", level=1)
    robust = c["robust"].get("全部", {})
    order = [("raw", "原始"), ("median3x", "中位 ×3（675 元，默认）"),
             ("mad", "MAD 3.5 倍（778 元）"), ("iqr", "IQR 1.5 倍（1009 元）")]
    _add_table(doc, ["口径", "保留", "剔除", "均值", "中位"],
               [[label, robust[rule]["n_kept"], robust[rule]["n_excluded"],
                 "%.2f" % robust[rule]["mean"], "%.2f" % robust[rule]["median"]]
                for rule, label in order if rule in robust])
    doc.add_paragraph(
        "稳健统计在最新快照上按固定阈值计算，筛选只改变展示范围；对外默认用 median3x（保留 %d 条）。"
        % (robust.get("median3x", {}).get("n_kept", 0)))
    class_rows = [(k, v) for k, v in c["anomaly"].items() if k != "正常"]
    class_rows.sort(key=lambda x: -x[1])
    _add_table(doc, ["类别", "条数", "规则"], [
        ["极端报价", c["anomaly"].get("极端报价", 0), "单价 > 全体中位 3 倍（675 元/500g）"],
        ["规格存疑", c["anomaly"].get("规格存疑", 0), "净含量 <20g，或单价偏离品种中位 3 倍"],
        ["价格扰动", c["anomaly"].get("价格扰动", 0), "同 SKU 跨平台价差 ≥1.8 倍"],
        ["正常", c["anomaly"].get("正常", 0), "以上都不满足"],
    ])
    doc.add_paragraph(
        "异常报价共 %d 条（%s），涉及 %d 个商品、%d 个「商品×异常类」组合。"
        "条数按 (平台, SKU) 报价行计，与 异常分类.csv 行一一对应；同一商品在淘宝、京东同时命中"
        "同类时合并为 1 组，同款跨平台价差中位 %.2f×（items.spread，>1 的 SKU）。"
        "异常只改标记、不改原值，也不直接当作价差收益。"
        % (c["anomaly_total"], "、".join("%s %d 条" % (k, v) for k, v in class_rows),
           c["anomaly_skus"], c["anomaly_pairs"], c["spread_median"] or 0)
    )
    top = conn.execute(
        "SELECT sku_key,variety,platforms,price_min,price_max,spread,severity,rules "
        "FROM anomalies ORDER BY severity DESC, spread DESC LIMIT 8"
    ).fetchall()
    _add_table(doc, ["SKU", "品种", "平台", "最低价", "最高价", "价差", "严重度", "规则"],
               [[r["sku_key"], r["variety"], r["platforms"], r["price_min"],
                 r["price_max"], r["spread"], r["severity"], r["rules"]] for r in top])
    doc.add_picture(str(figs["anomaly"]), width=Cm(12.5))

    doc.add_heading("4　产区、区域先验与季节", level=1)
    regs = conn.execute("SELECT * FROM regions ORDER BY poi_count DESC").fetchall()
    _add_table(doc, ["产区", "POI", "茶相关 POI", "经纬度"],
               [[r["region_name"], r["poi_count"], r["tea_poi_count"],
                 "%.3f, %.3f" % (r["longitude"], r["latitude"])] for r in regs])
    prior = conn.execute(
        "SELECT province, variety_cn, pi_score, confidence, usable_for_reco FROM region_prior "
        "ORDER BY pi_score DESC LIMIT 8").fetchall()
    _add_table(doc, ["省份", "品种", "先验指数", "置信度", "可用"],
               [[r["province"], r["variety_cn"], r["pi_score"], r["confidence"],
                 "是" if r["usable_for_reco"] else "否"] for r in prior])
    season = conn.execute(
        "SELECT month, seasonal_index, mean_price FROM season ORDER BY month").fetchall()
    _add_table(doc, ["月份", "季节指数（100 = 全年均值）", "年均价（元/斤）"],
               [[r["month"], r["seasonal_index"], r["mean_price"]] for r in season])
    doc.add_paragraph(
        "区域指数 = 行业先验 80%% + 新闻提及 20%%，%d 省 × 2 品种，可用 岩茶 %d / 铁观音 %d；标“先验”，不参与定价。"
        "月度行情 %d 个月（有效 %d），10 月单价疑似单位混用，已剔除不进季节指数。"
        "销区省份字段覆盖率为 0，不能出实测偏好。"
        % (c["region"]["provinces"], c["region"]["usable_by_variety"].get("rock_tea", 0),
           c["region"]["usable_by_variety"].get("tieguanyin", 0),
           c["monthly"]["n"], c["monthly"]["valid"])
    )

    doc.add_heading("5　结论与口径", level=1)
    for text in [
        "同款跨平台价差中位 %.2f×；极端值多为引流款与小规格折算，不能直接当作套利空间。"
        % (c["spread_median"] or 0),
        "中性净价中位 %.2f 元/500g、保留率 %.1f%%（中位口径）；保守比乐观低 %.1f%%，净价必须写区间。"
        % (m["neutral"], c["keep_ratio"]["median_pct"], abs(width)),
        "店铺评分可用 %d/%d（%.1f%%），未达 70%% 验收线，不进推荐权重；淘宝 %d 条评分只有数字 ID，无可用映射。"
        % (c["shop"]["usable"], c["shop"]["quotes"], c["shop"]["coverage_pct"],
           c["shop"]["taobao_rating_records"] or 0),
        "推荐权重：目标 价位 %.2f + 口味 %.2f + 店铺质量 %.2f（质量 = 评分分位 45%% + 销量 35%% + 履约 20%%）；"
        "当前店铺评分覆盖 %.1f%%，店铺质量权重回退 0，按价位 %.2f + 口味 %.2f 排序。"
        % (c["weights"]["target"]["price"], c["weights"]["target"]["taste"],
           c["weights"]["target"]["shop"], c["shop"]["coverage_pct"],
           c["weights"]["price"], c["weights"]["taste"]),
        "区域与季节是“先验 + 指数”，不是实测需求；报告不把先验写成结论。",
    ]:
        doc.add_paragraph(text, style="List Bullet")

    doc.add_heading("6　引用、来源与校验", level=1)
    refs = [
        "净价表.csv（{:,} 行，7 个采集日；最新快照 {} 共 {} 条）".format(
            c["quotes"]["all_snapshots"], latest, c["quotes"]["n"]),
        "SKU净价宽表.csv（%d 个 SKU 聚合）" % c["quotes"]["skus"],
        "宽表_865.csv（%d 行，命中渠道价 %d）" % (c["wide"]["rows"], c["wide"]["matched"]),
        "异常分类.csv（%d 条报价判定，异常 %d 条）" % (c["quotes"]["n"], c["anomaly_total"]),
        "店铺评分可用性.csv（%d 条报价 → 可用 %d，%.1f%%）"
        % (c["shop"]["quotes"], c["shop"]["usable"], c["shop"]["coverage_pct"]),
        "区域先验.csv（%d 省 × 2 品种）、season 表（%d 个月）"
        % (c["region"]["provinces"], len(season)),
        "月度行情.csv（%d 个月协会口径月均价）、s8_poi.csv（POI，ODbL 1.0）" % c["monthly"]["n"],
        "口径文件：01_口径与数字.md（若与库不一致，以库为准并在下方列出）",
    ]
    for r in refs:
        doc.add_paragraph(r, style="List Number")
    if c["key_mismatch"]:
        doc.add_paragraph("校验：key_numbers.json 与库存在 %d 处差异，报告全部采用库内实时值。"
                          % len(c["key_mismatch"]))
        _add_table(doc, ["项目", "库内值", "key_numbers"],
                   [[x["item"], x["db"], x["key_numbers"]] for x in c["key_mismatch"]])
    else:
        doc.add_paragraph(
            "校验：本报告全部数字由 SQL 在统一库上实时计算，与 key_numbers.json 逐项一致"
            "（报价、SKU、异常分类、稳健四口径、评分可用数）。")
    doc.add_paragraph(
        "数据来源：%s；口径日期：快照 %s、月度行情最新 %s、生成 %s。"
        "说明：C 包净价中位 170.68（80.3%%）按包装最低值计算，本报告采用 D 口径 %.2f（%.1f%% 中位），二者不混用。"
        % (c["source"]["db"], latest, c["monthly"]["latest"],
           c["generated_at"][:16].replace("T", " "), m["neutral"], c["keep_ratio"]["median_pct"])
    )

    out = REPORT_DIR / ("月报_%s.docx" % month)
    doc.save(out)
    return {
        "ok": True, "path": str(out), "bytes": out.stat().st_size,
        "figures": [str(p) for p in figs.values()],
        "month": month, "snapshot": latest,
        "caliber": {
            "quotes": c["quotes"]["n"], "skus": c["quotes"]["skus"],
            "neutral_median": m["neutral"], "keep_ratio_median_pct": c["keep_ratio"]["median_pct"],
            "anomaly_total": c["anomaly_total"], "shop_coverage_pct": c["shop"]["coverage_pct"],
            "spread_median": c["spread_median"], "key_mismatch": len(c["key_mismatch"]),
        },
    }