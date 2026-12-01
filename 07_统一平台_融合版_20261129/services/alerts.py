import sqlite3

from config import SHOP_COVERAGE_THRESHOLD


def _row_to_dict(row) -> dict:
    return {k: row[k] for k in row.keys()}


def _fmt(x, digits=2):
    return "—" if x is None else ("%." + str(digits) + "f") % float(x)


def list_alerts(conn: sqlite3.Connection, limit: int = 30) -> dict:
    items: list[dict] = []

    for r in conn.execute(
        "SELECT sku_key, title, variety, platforms, price_min, price_max, spread, rules, "
        "rules_detail, anomaly_class, severity, evidence, url FROM anomalies "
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
            "trigger": "命中规则 %s" % (d["rules"] or d["anomaly_class"]),
            "evidence": d["evidence"],
            "url": d["url"] or "",
        })

    latest = conn.execute("SELECT MAX(snapshot_date) FROM quotes").fetchone()[0]
    negative = conn.execute(
        "SELECT COUNT(*) n, MIN(net_neutral) low FROM quotes "
        "WHERE snapshot_date = ? AND net_negative = 1", (latest,)).fetchone()
    if negative["n"]:
        items.append({
            "type": "净价倒挂",
            "level": "高",
            "class": "净价异常",
            "title": "扣费后净价为负的报价",
            "sku_key": "",
            "detail": "%d 条报价净价小于 0，最低 %s 元/500g；多为低价引流款" % (
                negative["n"], _fmt(negative["low"])),
            "trigger": "net_negative = 1",
            "evidence": "净价表.csv（三档情景假设）",
            "url": "",
        })

    shop = conn.execute("SELECT COUNT(*) n, SUM(usable) u FROM shops").fetchone()
    if shop["n"] and (shop["u"] or 0) / shop["n"] < SHOP_COVERAGE_THRESHOLD:
        items.append({
            "type": "评分缺口",
            "level": "中",
            "class": "数据缺口",
            "title": "店铺评分覆盖不足，未进入推荐权重",
            "sku_key": "",
            "detail": "可用评分 %d/%d = %.1f%%，门槛 %.0f%%；淘宝评分只有数字 ID，映射不到 SKU" % (
                shop["u"] or 0, shop["n"], (shop["u"] or 0) / shop["n"] * 100,
                SHOP_COVERAGE_THRESHOLD * 100),
            "trigger": "usable_ratio < %.2f" % SHOP_COVERAGE_THRESHOLD,
            "evidence": "店铺评分可用性.csv",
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
                "trigger": "负面占比 ≥ 20%",
                "evidence": "monthly_text_features.csv（region=anxi）",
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
            "title": "中位 3 倍口径剔除极端报价",
            "sku_key": "",
            "detail": "有效报价 %d 条，剔除 %d 条（%.1f%%），对外统计使用保留样本" % (
                robust["n_valid"], robust["n_excluded"], robust["excluded_pct"] or 0),
            "trigger": "unit_price_500g > 3 × 全体中位",
            "evidence": "稳健统计.csv",
            "url": "",
        })

    items.append({
        "type": "区域信号",
        "level": "低",
        "class": "数据缺口",
        "title": "省份搜索指数尚未接入",
        "sku_key": "",
        "detail": "quotes 无销区省份字段，区域偏好只能给先验值（行业口径 + 新闻提及）",
        "trigger": "region_province 覆盖率 0",
        "evidence": "区域先验.csv",
        "url": "",
    })

    return {
        "items": items,
        "counts": {
            "价格异常": sum(1 for i in items if i["type"] == "价格异常"),
            "费率缺失": sum(1 for i in items if i["type"] == "净价倒挂"),
            "新闻负面": sum(1 for i in items if i["type"] == "新闻负面"),
            "数据缺口": sum(1 for i in items if i["type"] == "数据缺口"),
        },
        "note": "每条提醒都带触发条件与证据文件；无数据支撑的维度只列缺口，不生成结论。",
    }