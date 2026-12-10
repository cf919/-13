import sqlite3

from config import SHOP_COVERAGE_THRESHOLD


def _row_to_dict(row) -> dict:
    return {k: row[k] for k in row.keys()}


_TRIGGER_CN = {
    "极端报价": "单价高于当日所有报价中位数的 3 倍",
    "规格存疑": "净含量不足 20g，或单价偏离当日同品种中位数 3 倍",
    "价格扰动": "同款同一天跨平台最高价达到最低价的 1.8 倍以上",
}


def _fmt(x, digits=2):
    return "—" if x is None else ("%." + str(digits) + "f") % float(x)


def list_alerts(conn: sqlite3.Connection, limit: int = 30) -> dict:
    items: list[dict] = []

    for r in conn.execute(
        "SELECT sku_key, title, variety, platforms, price_min, price_max, spread, rules, "
        "rules_detail, anomaly_class, severity, evidence, url FROM anomalies "
        "WHERE anomaly_class <> '正常' "  # 视图已过滤，这里再显式写一次防止视图被改回
        "ORDER BY severity DESC, spread DESC LIMIT ?", (limit,)
    ).fetchall():
        d = _row_to_dict(r)

        items.append({
            "type": "价格异常",
            "level": "高" if (d["severity"] or 0) >= 3 else "中",
            "class": d["anomaly_class"],
            "title": d["title"] or d["sku_key"],
            "sku_key": d["sku_key"],
            "detail": "跨 %s 价差 %s×（%s–%s 元/500g）" % (
                d["platforms"] or "单平台", _fmt(d["spread"]),
                _fmt(d["price_min"]), _fmt(d["price_max"])),
            "trigger": _TRIGGER_CN.get(d["anomaly_class"], "报价与同期同类差异明显"),
            "evidence": "",
            "url": d["url"] or "",
        })

    latest = conn.execute("SELECT snapshot_date FROM quotes GROUP BY snapshot_date ORDER BY COUNT(*) DESC, snapshot_date DESC LIMIT 1").fetchone()[0]
    negative = conn.execute(
        "SELECT COUNT(*) n, MIN(net_neutral) low FROM quotes "
        "WHERE is_latest = 1 AND net_negative = 1").fetchone()
    if negative["n"]:
        items.append({
            "type": "净价倒挂",
            "level": "高",
            "class": "净价异常",
            "title": "扣费后净价为负的报价",
            "sku_key": "",
            "detail": "%d 条报价净价小于 0，最低 %s 元/500g；多为低价引流款" % (
                negative["n"], _fmt(negative["low"])),
            "trigger": "扣除费用后净价小于 0",
            "evidence": "",
            "url": "",
        })

    shop = conn.execute("SELECT COUNT(*) n, SUM(usable) u FROM shops").fetchone()
    if shop["n"] and (shop["u"] or 0) / shop["n"] < SHOP_COVERAGE_THRESHOLD:
        latest = conn.execute("SELECT snapshot_date FROM quotes GROUP BY snapshot_date ORDER BY COUNT(*) DESC, snapshot_date DESC LIMIT 1").fetchone()[0]
        cov = {r[0]: (int(r[1] or 0), int(r[2] or 0)) for r in conn.execute(
            "SELECT platform, COUNT(*), "
            "SUM(CASE WHEN shop_dsr_mean_10 IS NOT NULL THEN 1 ELSE 0 END) "
            "FROM quotes WHERE is_latest = 1 GROUP BY platform")}
        eff_n = sum(v[0] for p, v in cov.items() if p in ("淘宝", "京东"))
        eff_r = sum(v[1] for p, v in cov.items() if p in ("淘宝", "京东"))

        def _p(plat):
            n, r = cov.get(plat, (0, 0))
            return "%.1f%%" % (r / n * 100) if n else "0.0%"

        items.append({
            "type": "评分缺口",
            "level": "中",
            "class": "数据缺口",
            "title": "部分商品暂无店铺评分",
            "sku_key": "",
            "detail": "京东与天猫 %d/%d 的店铺有评分（%.1f%%）；淘宝 %s（%d/%d）、"
                      "天猫 %s、三平台合计 %.1f%%（%d/%d）。评分只作参考标注，不影响推荐排序" % (
                          shop["u"] or 0, shop["n"], (shop["u"] or 0) / shop["n"] * 100,
                          _p("淘宝"),
                          cov.get("淘宝", (0, 0))[1], cov.get("淘宝", (0, 0))[0],
                          _p("天猫"),
                          eff_r / eff_n * 100 if eff_n else 0.0, eff_r, eff_n),
            "trigger": "有评分的店铺比例低于 %.0f%%" % (SHOP_COVERAGE_THRESHOLD * 100),
            "evidence": "",
            "url": "",
        })

    for r in conn.execute(
        "SELECT month, news_n, news_neg_n, news_sent_mean FROM news_monthly "
        "WHERE region = 'anxi' AND news_n > 0 ORDER BY month DESC LIMIT 12"
    ).fetchall():
        d = _row_to_dict(r)
        if d["news_neg_n"] is not None and d["news_neg_n"] / d["news_n"] >= 0.2:
            items.append({
                "type": "新闻负面",
                "level": "中",
                "class": "舆情",
                "title": "%s 安溪相关新闻负面占比偏高" % d["month"],
                "sku_key": "",
                "detail": "新闻 %d 条，负面 %d 条，情感均值 %s" % (
                    int(d["news_n"]), int(d["news_neg_n"]), d["news_sent_mean"]),
                "trigger": "负面新闻占比达到 20% 以上",
                "evidence": "",
                "url": "",
            })

    robust = conn.execute(
        "SELECT scope, rule, n_valid, n_excluded, excluded_pct FROM robust "
        "WHERE scope = '全部' AND rule = 'median3x'").fetchone()
    if robust and robust["n_excluded"]:
        items.append({
            "type": "稳健剔除",
            "level": "低",
            "class": "统计口径",
            "title": "价格明显偏高的报价已剔除",
            "sku_key": "",
            "detail": "有效报价 %d 条，剔除明显偏高 %d 条（%.1f%%），统计只采用保留的报价" % (
                robust["n_valid"], robust["n_excluded"], robust["excluded_pct"] or 0),
            "trigger": "单价高于全体中位数的 3 倍",
            "evidence": "",
            "url": "",
        })

    items.append({
        "type": "区域信号",
        "level": "低",
        "class": "数据缺口",
        "title": "销区省份数据暂缺",
        "sku_key": "",
        "detail": "当前报价里没有销区省份信息，区域偏好只能参考行业经验与新闻提及",
        "trigger": "报价中缺少销区省份",
        "evidence": "",
        "url": "",
    })

    counts = {"全部": len(items)}
    for i in items:
        counts[i["type"]] = counts.get(i["type"], 0) + 1
    # 兼容旧前端按键名读计数；“费率缺失”即“净价倒挂”的旧称
    counts["费率缺失"] = counts.get("净价倒挂", 0)
    return {
        "items": items,
        "counts": counts,
        "types": ["价格异常", "净价倒挂", "评分缺口", "新闻负面", "稳健剔除", "区域信号"],
        "note": "每条提醒都写明了触发条件；数据不足的部分只说明缺口，不给出结论。",
    }