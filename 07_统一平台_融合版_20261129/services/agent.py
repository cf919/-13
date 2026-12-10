import json
import re
import sqlite3
import statistics
import time
from datetime import datetime

from services import alerts, caliber, consumer_recommend, llm, pricing, rag, recommend, region

INTENTS = {
    "tier": ["档位", "杂牌", "自营", "官方旗舰店", "高分店", "低分店", "店铺档", "评分档"],
    "high_risk": ["高风险", "极端价", "极端报价", "规格存疑", "虚高", "异常价", "风险价", "价格异常"],
    "top3": ["top3", "top 3", "预算", "买哪", "推荐哪", "哪个好", "值得买", "买什么", "选哪个商品"],
    "net_compare": ["净价", "到手", "扣完", "扣掉", "净收入", "能剩多少", "净赚", "跨平台"],
    "region_season": ["季节", "几月", "行情", "汇总", "指数", "月均", "产区偏好", "先验"],
    "summary": ["多少条", "多少 sku", "多少sku", "最新快照", "覆盖率", "覆盖多少", "评分覆盖", "核心指标", "核心口径", "多少个省"],
    "compare": ["价差", "比价", "差多少", "便宜", "价格对比"],
    "recommend": ["卖哪", "哪个渠道", "怎么卖", "卖到哪", "渠道合适", "哪个平台", "选哪个渠道"],
    "net_price": ["算一下净价", "这个 SKU"],
    "alerts": ["异常", "风险", "提醒", "预警", "机会", "促销", "负面"],
    "region": ["产区", "区域", "省份", "安溪", "武夷", "广东", "山东", "销区"],
}

KB_HINTS = ["怎么判断", "为什么", "是什么", "规则", "口径", "怎么算", "哪些字段", "能不能",
            "算异常", "算不算", "什么意思"]
STRONG_KB_HINTS = [h for h in KB_HINTS if h not in ("口径", "是什么")]

VARIETY_HINTS = {
    "铁观音": "tieguanyin", "乌龙": "tieguanyin",
    "岩茶": "rock_tea", "大红袍": "rock_tea", "肉桂": "rock_tea", "水仙": "rock_tea",
}
PLATFORM_HINTS = ["淘宝", "京东", "拼多多", "抖音"]
PROVINCE_HINTS = ["福建", "广东", "山东", "北京", "上海", "浙江", "江苏"]
GRADE_HINTS = ["特级", "一级", "二级", "未标"]


def detect_intent(question: str) -> str:
    q = question.lower()
    # 档位/杂牌/自营类问题优先，避免被“为什么/怎么”这类知识库提示抢走
    if any(w in q for w in INTENTS["tier"]):
        return "tier"
    if any(h in q for h in STRONG_KB_HINTS) and not any(h in q for h in ("预算", "风险")):
        return "kb_search"
    for intent, words in INTENTS.items():
        if any(w.lower() in q for w in words):
            return intent
    return "kb_search"


def extract_params(question: str, conn: sqlite3.Connection | None = None) -> dict:
    params: dict = {}
    for cn, code in VARIETY_HINTS.items():
        if cn in question:
            params["variety"] = code
            params["variety_cn"] = cn
            break
    for p in PLATFORM_HINTS:
        if p in question:
            params["platform"] = p
            break
    provinces = PROVINCE_HINTS
    if conn is not None:
        try:
            provinces = [r["province"] for r in conn.execute(
                "SELECT DISTINCT province FROM region_prior "
                "WHERE province IS NOT NULL AND province != '' ORDER BY province").fetchall()]
        except sqlite3.Error:
            provinces = PROVINCE_HINTS
    for pv in provinces:
        if pv in question:
            params["province"] = pv
            break
    for g in GRADE_HINTS:
        if g in question:
            params["grade"] = g
            break
    m = re.search(r"(\d+(?:\.\d+)?)\s*(斤|公斤|kg)", question)
    if m:
        qty = float(m.group(1))
        params["quantity_jin"] = qty * 2 if m.group(2) in ("公斤", "kg") else qty
    m = re.search(r"(?:预算|价格|价位)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*(?:元|块)?", question)
    if not m:
        m = re.search(r"(\d+(?:\.\d+)?)\s*元/斤", question)
    if m:
        params["budget"] = float(m.group(1))
    m = re.search(r"chabijia[:：]\s*(\d+)", question)
    if m:
        params["sku_key"] = f"chabijia:{m.group(1)}"
    m = re.search(r"(\d{1,2})\s*月", question)
    if m and 1 <= int(m.group(1)) <= 12:
        params["month"] = int(m.group(1))
    if "没有sc" in question.lower() or "没sc" in question.lower() or "无sc" in question.lower():
        params["has_sc"] = False
    elif "sc" in question.lower():
        params["has_sc"] = True
    return params


def _tool_top3(conn: sqlite3.Connection, params: dict) -> dict:
    variety = params.get("variety_cn", "")
    assumed = params.get("budget") is None
    budget = params.get("budget")
    if budget is None:
        row = conn.execute(
            "SELECT AVG(price_med) v FROM items WHERE (? = '' OR variety = ?)",
            (params.get("variety", ""), params.get("variety", ""))).fetchone()
        budget = round(float(row["v"] or 300), 2)
    result = consumer_recommend.recommend_consumer(
        conn, budget=budget, variety=variety,
        province=params.get("province", ""), top_k=3,
    )
    result["budget_used"] = round(float(budget), 2)
    result["budget_assumed"] = assumed
    return result


def _tool_net_compare(conn: sqlite3.Connection, params: dict) -> dict:
    latest = conn.execute("SELECT MAX(snapshot_date) FROM quotes").fetchone()[0]
    if params.get("sku_key"):
        rows = conn.execute(
            "SELECT platform, unit_price_500g, net_opt, net_neutral, net_cons, spec_g, pack, title, "
            "anomaly_class, shop_dsr_mean_10 FROM quotes WHERE sku_key = ? AND snapshot_date = ? "
            "ORDER BY net_neutral DESC", (params["sku_key"], latest)).fetchall()
        if not rows:
            return {"ok": False, "error": "该 SKU 在最新快照中没有报价", "sku_key": params["sku_key"]}
        return {"ok": True, "sku_key": params["sku_key"], "title": rows[0]["title"],
                "variety": params.get("variety_cn", ""),
                "items": [dict(r) for r in rows], "spread": None}

    v = params.get("variety", "tieguanyin")
    v_cn = params.get("variety_cn") or {"tieguanyin": "铁观音", "rock_tea": "岩茶"}.get(v, "全部")
    out = []
    for p in ("淘宝", "京东", "拼多多"):
        rows = conn.execute(
            "SELECT unit_price_500g, net_neutral FROM quotes "
            "WHERE snapshot_date = ? AND variety = ? AND platform = ? "
            "AND robust_keep = 1 AND net_neutral IS NOT NULL AND unit_price_500g IS NOT NULL",
            (latest, v, p)).fetchall()
        if not rows:
            continue
        nets = [float(r["net_neutral"]) for r in rows]
        lists = [float(r["unit_price_500g"]) for r in rows]
        out.append({
            "platform": p, "n": len(rows),
            "median_net": round(statistics.median(nets), 2),
            "median_list": round(statistics.median(lists), 2),
            "net_min": round(min(nets), 2),
            "net_max": round(max(nets), 2),
        })
    spreads = [float(r[0]) for r in conn.execute(
        "SELECT spread FROM items WHERE variety = ? AND spread IS NOT NULL AND spread > 1",
        (v,)).fetchall()]
    return {"ok": True, "variety": v, "variety_cn": v_cn, "platforms": out,
            "spread_median": round(statistics.median(spreads), 2) if spreads else None,
            "scope": "最新快照，default median3x 口径（剔除极端报价）"}


def _tool_high_risk(conn: sqlite3.Connection, params: dict) -> dict:
    counts = {r["anomaly_class"]: r["n"] for r in conn.execute(
        "SELECT anomaly_class, COUNT(*) n FROM outliers WHERE anomaly_class != '正常' GROUP BY 1")}
    top = [dict(r) for r in conn.execute(
        "SELECT sku_key, platform, variety, spec_g, unit_price_500g, net_neutral, anomaly_class, rule, note "
        "FROM outliers WHERE anomaly_class IN ('极端报价','规格存疑') "
        "ORDER BY unit_price_500g DESC LIMIT 5").fetchall()]
    perturb = [dict(r) for r in conn.execute(
        "SELECT sku_key, platform, variety, unit_price_500g, note FROM outliers "
        "WHERE anomaly_class = '价格扰动' ORDER BY unit_price_500g DESC LIMIT 3").fetchall()]
    return {"counts": counts, "top": top, "perturb": perturb,
            "spread_median": caliber.snapshot_caliber(conn)["spread_median"]}


def _tool_region_season(conn: sqlite3.Connection, params: dict) -> dict:
    c = caliber.snapshot_caliber(conn)
    prior = [dict(r) for r in conn.execute(
        "SELECT province, variety_cn, pi_score, confidence, usable_for_reco FROM region_prior "
        "ORDER BY pi_score DESC LIMIT 6").fetchall()]
    season = {r["month"]: r["seasonal_index"] for r in conn.execute(
        "SELECT month, seasonal_index FROM season ORDER BY month")}
    monthly = [dict(r) for r in conn.execute(
        "SELECT month, price, suspect_unit FROM monthly ORDER BY month DESC LIMIT 4").fetchall()]
    return {"caliber": {k: c[k] for k in ("snapshot", "latest_month", "quotes", "price", "keep_ratio",
                                          "anomaly_total", "shop", "region", "spread_median", "monthly")},
            "prior": prior, "season": season, "monthly": monthly}


def _tool_summary(conn: sqlite3.Connection, params: dict) -> dict:
    return caliber.snapshot_caliber(conn)


def _tool_compare(conn: sqlite3.Connection, params: dict) -> dict:
    latest = conn.execute("SELECT MAX(snapshot_date) FROM quotes").fetchone()[0]
    out = []
    for p in ("淘宝", "京东", "拼多多"):
        args = [latest, p]
        clause = ""
        if params.get("variety"):
            clause = " AND variety = ?"
            args.append(params["variety"])
        units, nets = [], []
        for r in conn.execute(
            "SELECT unit_price_500g, net_neutral FROM quotes "
            "WHERE snapshot_date = ? AND platform = ? AND robust_keep = 1" + clause, args):
            if r["unit_price_500g"] is not None:
                units.append(float(r["unit_price_500g"]))
            if r["net_neutral"] is not None:
                nets.append(float(r["net_neutral"]))
        if not units:
            continue
        units.sort()
        nets.sort()
        out.append({
            "platform": p, "n": len(units),
            "median_list": round(statistics.median(units), 2),
            "p10_price": round(units[max(0, int(len(units) * 0.1) - 1)], 2),
            "p90_price": round(units[min(len(units) - 1, int(len(units) * 0.9))], 2),
            "median_net": round(statistics.median(nets), 2) if nets else None,
        })
    return {"items": out, "variety": params.get("variety_cn", "全部"), "snapshot": latest}


def _tool_net_price(conn: sqlite3.Connection, params: dict) -> dict:
    if params.get("sku_key") and params.get("platform"):
        return pricing.get_net_price(
            conn, params["sku_key"], params["platform"],
            quantity_jin=params.get("quantity_jin", 1.0),
        )
    where = ["np.snapshot_date = (SELECT MAX(snapshot_date) FROM quotes)"]
    args: list = []
    if params.get("platform"):
        where.append("np.platform = ?")
        args.append(params["platform"])
    if params.get("variety"):
        where.append("f.variety = ?")
        args.append(params["variety"])
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    count = conn.execute(
        "SELECT COUNT(*) n FROM net_prices np LEFT JOIN features f ON np.sku_key=f.sku_key" + clause,
        args
    ).fetchone()["n"]
    row = conn.execute(
        "SELECT np.sku_key, np.platform FROM net_prices np "
        "LEFT JOIN features f ON np.sku_key=f.sku_key" + clause +
        " ORDER BY np.net_neutral LIMIT 1 OFFSET ?", args + [count // 2]
    ).fetchone()
    if row is None:
        return {"ok": False, "error": "净价表为空"}
    return pricing.get_net_price(
        conn, row["sku_key"], row["platform"],
        quantity_jin=params.get("quantity_jin", 1.0),
    )


def _tool_recommend(conn: sqlite3.Connection, params: dict) -> dict:
    return recommend.recommend_channels(
        conn,
        variety=params.get("variety_cn", ""),
        quantity_jin=params.get("quantity_jin", 1.0),
        has_sc=params.get("has_sc", False),
        province=params.get("province", ""),
    )


def _tool_region(conn: sqlite3.Connection, params: dict) -> dict:
    data = region.region_profiles(conn)
    return {
        "regions": data["regions"],
        "coverage": data["coverage"],
        "prior_note": data["prior_note"],
    }


def _tool_alerts(conn: sqlite3.Connection) -> dict:
    data = alerts.list_alerts(conn, limit=8)
    return {"items": data["items"][:8], "counts": data["counts"]}


def _tool_tier(conn: sqlite3.Connection, params: dict) -> dict:
    """档位分布 + 当前查询的 Top3 档位构成 + 配额解释。"""
    tiers = {}
    cols = {r[1] for r in conn.execute("PRAGMA table_info(quotes)")}
    if "shop_tier" in cols:
        for r in conn.execute(
                "SELECT shop_tier, COUNT(*) n FROM quotes "
                "WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM quotes) GROUP BY shop_tier"):
            tiers[r["shop_tier"] or "杂牌"] = r["n"]
    else:
        n = conn.execute("SELECT COUNT(*) FROM quotes WHERE snapshot_date = "
                         "(SELECT MAX(snapshot_date) FROM quotes)").fetchone()[0]
        tiers["杂牌"] = n
    budget = float(params.get("budget") or 300.0)
    try:
        top = consumer_recommend.recommend_consumer(
            conn, budget=budget, variety=params.get("variety", ""), top_k=3)
    except ValueError:
        top = {}
    return {
        "tiers": tiers,
        "quotas": (top.get("meta") or {}).get("tier_quotas"),
        "top3": top.get("items", []),
        "top3_tiers": (top.get("tier_summary") or {}).get("top_counts", {}),
        "quota_note": top.get("quota_note", ""),
        "budget": budget,
    }


def _tool_kb(conn: sqlite3.Connection, params: dict, question: str) -> dict:
    return rag.search(conn, question, top_k=5)


def _answer(intent: str, result: dict, params: dict, conn: sqlite3.Connection) -> str:
    c = caliber.snapshot_caliber(conn)

    if intent == "tier":
        tiers = result.get("tiers") or {}
        order = ["官方", "高分", "4分", "低分", "杂牌"]
        dist = "、".join("%s %d" % (k, tiers[k]) for k in order if k in tiers)
        parts = ["最新快照各档位报价数：%s" % dist]
        quotas = result.get("quotas") or {}
        if quotas:
            parts.append("TopK 档位配额：%s（%s）" % (
                "、".join("%s≤%d" % (k, v) for k, v in quotas.items()),
                "任务书“自营”对应数据标签“官方”"))
        if result.get("top3_tiers"):
            parts.append("本次 Top3 档位构成：%s" % "、".join(
                "%s %d" % (k, v) for k, v in result["top3_tiers"].items()))
        if result.get("quota_note"):
            parts.append(result["quota_note"])
        if result.get("top3"):
            parts.append("示例：" + "；".join(
                "%s（%s）" % ((i.get("title") or "")[:18], i.get("shop_tier", "")) for i in result["top3"]))
        return "。".join(parts)

    if intent == "top3" and result.get("items"):
        head = "按预算 %s 元/斤%s筛出的 Top3（同品类跨品牌排序，不是同款比价）：" % (
            result["budget_used"], ("（未说预算，取该品类价位中位）" if result.get("budget_assumed") else ""))
        lines = [head]
        for it in result["items"]:
            hits = [t for t in it["reason_tags"]
                    if t in ("清香型", "浓香型", "岩茶（焙火）", "礼盒包装", "口粮包装")]
            region_tag = next((t for t in it["reason_tags"] if t.startswith("区域先验")), "")
            lines.append("%d. %s %s：%s 元/斤，中性净价 %s，总分 %s；命中 %s%s" % (
                it["rank"], it["brand"] or "未识别品牌", it["title"][:20],
                it["min_price"], it["net_neutral"], it["total_score"],
                "、".join(hits) or "仅价位", ("；" + region_tag) if region_tag else ""))
        st = result["pool_stats"]
        lines.append("候选池 %d 个 SKU，价位中位 %s 元/斤（P10 %s / P90 %s）。" % (
            st["candidate_count"], st["median_price"], st["p10_price"], st["p90_price"]))
        target = c["weights"]["target"]
        if c["shop"]["coverage_pct"] >= c["shop"]["target_pct"]:
            lines.append("口径：价位 %.2f + 口味 %.2f + 店铺质量 %.2f（质量 = 评分分位 0.45 + 销量 0.35 + 履约 0.20）；<100g 试饮装已剔除。" % (
                target["price"], target["taste"], target["shop"]))
        else:
            lines.append("口径：目标 价位 %.2f + 口味 %.2f + 店铺质量 %.2f；当前店铺评分覆盖 %s%% 不足 %.0f%%，"
                         "店铺质量权重强制 0，按价位 %.2f + 口味 %.2f 排序；<100g 试饮装已剔除。" % (
                             target["price"], target["taste"], target["shop"],
                             c["shop"]["coverage_pct"], c["shop"]["target_pct"],
                             c["weights"]["price"], c["weights"]["taste"]))
        return "\n".join(lines)

    if intent == "net_compare" and result.get("ok"):
        if result.get("items"):
            lines = ["%s 各平台报价（最新快照，元/500g）：" % result["sku_key"]]
            for it in result["items"]:
                lines.append("- %s：挂牌 %s，中性净价 %s（乐观 %s / 保守 %s），规格 %sg%s" % (
                    it["platform"], it["unit_price_500g"], it["net_neutral"], it["net_opt"], it["net_cons"],
                    it["spec_g"], ("，异常：" + it["anomaly_class"]) if it.get("anomaly_class") not in (None, "", "正常") else ""))
            return "\n".join(lines)
        lines = ["%s 跨平台中性净价（元/500g，默认 median3x 口径）：" % result["variety_cn"]]
        for it in result.get("platforms", []):
            lines.append("- %s：净价中位 %s，挂牌中位 %s，%d 条" % (
                it["platform"], it["median_net"], it["median_list"], it["n"]))
        if result.get("spread_median"):
            lines.append("同款跨平台价差中位 %s×（价差 ≥1.8× 即触发“价格扰动”提示）。" % result["spread_median"])
        lines.append("口径：净价 = 挂牌 − 佣金退货 − 包装 − 物流 − 资金；费率/账期为三档情景假设。")
        return "\n".join(lines)

    if intent == "high_risk":
        high = sum(v for k, v in result["counts"].items() if k in ("极端报价", "规格存疑"))
        lines = ["高风险异常报价 %d 条（极端报价 + 规格存疑）：%s；提示级价格扰动 %d 条。" % (
            high, "、".join("%s %d 条" % (k, v) for k, v in result["counts"].items()
                            if k in ("极端报价", "规格存疑")), result["counts"].get("价格扰动", 0))]
        for it in result.get("top", [])[:3]:
            lines.append("- %s %s：%s 元/500g（%s）— %s" % (
                it["sku_key"], it["platform"], it["unit_price_500g"], it["anomaly_class"], it["note"]))
        if result.get("spread_median"):
            lines.append("同款跨平台价差中位 %s×；异常只改标记不改原值，极端值多为小规格或引流款。" % result["spread_median"])
        return "\n".join(lines)

    if intent == "region_season":
        cal = result["caliber"]
        lines = ["产区先验：%d 省 × 2 品种，可用 %s；指数 = 行业先验 80%% + 新闻提及 20%%。" % (
            cal["region"]["provinces"],
            "、".join("%s %d 省" % ({"rock_tea": "岩茶", "tieguanyin": "铁观音"}.get(k, k), v)
                     for k, v in cal["region"]["usable_by_variety"].items()))]
        if result.get("prior"):
            p = result["prior"][0]
            lines.append("先验最高：%s %s %s（%s）。" % (p["province"], p["variety_cn"],
                                                     p["pi_score"], p["confidence"]))
        season = result.get("season", {})
        picked = [k for k in (3, 5, 9, 12) if k in season]
        lines.append("季节指数（100 = 全年均值）：%s。" % "、".join(
            "%d 月 %s" % (k, season[k]) for k in picked))
        lines.append("月度行情最新 %s（%d 个月，有效 %d；10 月单位存疑已剔除）。" % (
            cal["monthly"]["latest"], cal["monthly"]["n"], cal["monthly"]["valid"]))
        lines.append("核心：报价 %d 条 / %d SKU；中性净价中位 %s（保留率 %s%%）；异常 %d 条；店铺评分可用 %d/%d。" % (
            cal["quotes"]["n"], cal["quotes"]["skus"], cal["price"]["median"]["neutral"],
            cal["keep_ratio"]["median_pct"], cal["anomaly_total"],
            cal["shop"]["usable"], cal["shop"]["quotes"]))
        return "\n".join(lines)

    if intent == "summary":
        return (
            "核心汇总（快照 %s）：报价 %d 条 / %d SKU；异常 %d 条（极端 %d、规格存疑 %d、价格扰动 %d）；"
            "店铺评分可用 %d/%d（%.1f%%，未达 %.0f%% 门槛，不进权重）；区域先验 %d 省 × 2 品种；"
            "月度行情 %d 个月（有效 %d）；同款价差中位 %s×。"
            % (c["snapshot"], c["quotes"]["n"], c["quotes"]["skus"], c["anomaly_total"],
               c["anomaly"].get("极端报价", 0), c["anomaly"].get("规格存疑", 0),
               c["anomaly"].get("价格扰动", 0), c["shop"]["usable"], c["shop"]["quotes"],
               c["shop"]["coverage_pct"], c["shop"]["target_pct"], c["region"]["provinces"],
               c["monthly"]["n"], c["monthly"]["valid"], c["spread_median"])
        )

    if intent == "compare" and result.get("items"):
        lines = ["%s各平台挂牌中位（元/500g，默认剔除极端报价，快照 %s）：" % (
            result.get("variety", "") or "全部", result.get("snapshot"))]
        for it in result["items"]:
            lines.append("- %s：挂牌中位 %s（P10–P90 %s–%s），中性净价中位 %s，%s 条" % (
                it["platform"], it["median_list"], it["p10_price"], it["p90_price"],
                it.get("median_net"), it["n"]))
        lines.append("同款跨平台价差中位 %s×；极端值多为引流款或链接错配，不能直接比。" % c["spread_median"])
        return "\n".join(lines)

    if intent == "net_price" and result.get("ok"):
        return (
            "%s · %s：挂牌 %s 元/500g，中性净价 %s，当前参数下 %s；三档区间 %s–%s。"
            "注意：费率、账期、物流为三档情景假设，不是实测。"
            % (result["platform"], result["title"][:26], result["unit_price_500g"],
               result["net_neutral"], result["net_current"],
               result["net_conservative"], result["net_optimistic"])
        )

    if intent == "recommend" and result.get("items"):
        lines = ["按净价、区域、回款、门槛、稳定五维打分，Top3 渠道："]
        for i, it in enumerate(result["items"], 1):
            need = "；".join(it["needs"]) if it["needs"] else "暂无额外条件"
            lines.append("%d. %s（总分 %s）：%s；需补：%s" % (
                i, it["platform"], it["total"], it["reason"], need))
        lines.append("口径：%s" % result["note"])
        return "\n".join(lines)

    if intent == "region" and result.get("regions"):
        lines = ["产区："]
        for r in result["regions"]:
            lines.append("- %s（%s）：POI %d 个，茶相关 %d 个，SKU %d 个，挂牌均价 %s–%s 元/500g" % (
                r["region_name"], r["variety_cn"], r["poi_count"], r["tea_poi_count"], r["sku_n"],
                r["price_avg_low"], r["price_avg_high"]))
        lines.append("销区：%s" % result["coverage"]["province_field_note"])
        lines.append(result["prior_note"])
        return "\n".join(lines)

    if intent == "alerts" and result.get("items"):
        lines = ["机会与风险提醒（共 %d 条）：" % len(result["items"])]
        for it in result["items"][:6]:
            lines.append("- [%s] %s：%s（触发：%s）" % (it["level"], it["title"], it["detail"], it["trigger"]))
        return "\n".join(lines)

    if intent == "kb_search" and result.get("hits"):
        lines = ["知识库检索结果："]
        for i, h in enumerate(result["hits"][:3], 1):
            lines.append("%d. %s · %s：%s…" % (i, h["doc_title"], h["section"], h["content"][:90]))
        return "\n".join(lines)

    return "没有匹配到可回答的数据，已记录该问题；可以问预算推荐、跨平台净价、高风险异常、产区季节行情或净价算法。"


def ask(conn: sqlite3.Connection, question: str) -> dict:
    started = time.perf_counter()
    intent = detect_intent(question)
    params = extract_params(question, conn)
    steps: list[dict] = []
    tools_used: list[str] = []

    def run(name: str, fn):
        t0 = time.perf_counter()
        result = fn()
        ms = round((time.perf_counter() - t0) * 1000, 1)
        steps.append({
            "tool": name,
            "args": {k: v for k, v in params.items() if k != "variety_cn"},
            "ms": ms,
            "summary": _summarize(result),
        })
        tools_used.append(name)
        return result

    if intent == "tier":
        result = run("tier_stats", lambda: _tool_tier(conn, params))
    elif intent == "top3":
        result = run("consumer_top3", lambda: _tool_top3(conn, params))
    elif intent == "net_compare":
        result = run("cross_platform_net", lambda: _tool_net_compare(conn, params))
    elif intent == "high_risk":
        result = run("high_risk_alerts", lambda: _tool_high_risk(conn, params))
    elif intent == "region_season":
        result = run("region_season", lambda: _tool_region_season(conn, params))
    elif intent == "summary":
        result = run("core_summary", lambda: _tool_summary(conn, params))
    elif intent == "compare":
        result = run("compare_price", lambda: _tool_compare(conn, params))
    elif intent == "net_price":
        result = run("compute_net_price", lambda: _tool_net_price(conn, params))
    elif intent == "recommend":
        result = run("recommend_channels", lambda: _tool_recommend(conn, params))
        run("list_alerts", lambda: _tool_alerts(conn))
    elif intent == "region":
        result = run("region_profile", lambda: _tool_region(conn, params))
        run("kb_search", lambda: _tool_kb(conn, params, question))
    elif intent == "alerts":
        result = run("list_alerts", lambda: _tool_alerts(conn))
    else:
        result = run("kb_search", lambda: _tool_kb(conn, params, question))
        run("list_alerts", lambda: _tool_alerts(conn))

    local_answer = _answer(intent, result, params, conn)
    composed = llm.compose(question, result, local_answer)
    engine_label = composed["engine"]
    if composed["engine"] == "llm":
        engine_label = "llm（%s）" % llm.LLM_MODEL
    answer = composed["text"].strip() + "\n\n" + caliber.footer(
        conn, extra="引擎：%s%s" % (engine_label,
                                    ("（回退原因：%s）" % composed["reason"]) if composed["reason"] else ""))
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    conn.execute(
        "INSERT INTO agent_logs (created_at,question,intent,tools,answer,steps_json,elapsed_ms) "
        "VALUES (?,?,?,?,?,?,?)",
        (datetime.now().isoformat(timespec="seconds"), question, intent,
         ",".join(tools_used), answer, json.dumps(steps, ensure_ascii=False), elapsed),
    )
    conn.commit()
    return {
        "question": question,
        "intent": intent,
        "tools": tools_used,
        "steps": steps,
        "answer": answer,
        "engine": composed["engine"],
        "fallback_reason": composed["reason"],
        "elapsed_ms": elapsed,
    }


def _summarize(result: dict) -> str:
    if not isinstance(result, dict):
        return "ok"
    if "items" in result:
        return "%d 条结果" % len(result["items"])
    if "hits" in result:
        return "%s 条命中" % result.get("hit_n", 0)
    if "regions" in result:
        return "%d 个产区" % len(result["regions"])
    if "platforms" in result:
        return "%d 个平台" % len(result["platforms"])
    if "tiers" in result:
        return "档位 %d 类" % len(result["tiers"])
    if "counts" in result:
        return "异常 %d 条" % sum(v for k, v in result["counts"].items() if k != "正常")
    if "caliber" in result:
        return "口径快照 %s" % result["caliber"]["snapshot"]
    if result.get("ok"):
        return "计算完成"
    return "无结果"


def trace_logs(conn: sqlite3.Connection, limit: int = 10) -> list[dict]:
    rows = conn.execute(
        "SELECT id,created_at,question,intent,tools,steps_json,elapsed_ms "
        "FROM agent_logs ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    out = []
    for r in rows:
        out.append({
            "id": r["id"], "created_at": r["created_at"], "question": r["question"],
            "intent": r["intent"], "tools": r["tools"],
            "steps": json.loads(r["steps_json"] or "[]"),
            "elapsed_ms": r["elapsed_ms"],
        })
    return out