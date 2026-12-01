import sqlite3

from config import KB_DIR


def _row_to_dict(row) -> dict:
    return {k: row[k] for k in row.keys()}


def region_labels() -> dict:
    return {
        "anxi": {"name": "安溪县", "variety": "tieguanyin", "cn": "铁观音"},
        "wuyishan": {"name": "武夷山市", "variety": "rock_tea", "cn": "岩茶"},
    }


def region_profiles(conn: sqlite3.Connection) -> dict:
    labels = region_labels()
    regions = [_row_to_dict(r) for r in conn.execute(
        "SELECT * FROM regions ORDER BY poi_count DESC").fetchall()]
    for r in regions:
        meta = labels.get(r["region_id"], {})
        r["variety"] = meta.get("variety", "")
        r["variety_cn"] = meta.get("cn", "")
        r["center"] = [r.get("longitude"), r.get("latitude")]
        ft = conn.execute(
            "SELECT COUNT(*) n, ROUND(AVG(price_min),2) p_min, ROUND(AVG(price_max),2) p_max, "
            "ROUND(AVG(news_n),2) news_n, ROUND(AVG(news_sent_mean),3) sent "
            "FROM features WHERE variety = ?", (r["variety"],)).fetchone()
        r["sku_n"] = ft["n"] if ft else 0
        r["price_avg_low"] = ft["p_min"] if ft else None
        r["price_avg_high"] = ft["p_max"] if ft else None
        r["news_avg_n"] = ft["news_n"] if ft else None
        r["news_sent"] = ft["sent"] if ft else None
        np_row = conn.execute(
            "SELECT COUNT(*) n, ROUND(AVG(np.net_neutral),2) net FROM net_prices np "
            "JOIN features f ON np.sku_key = f.sku_key WHERE f.variety = ?",
            (r["variety"],)).fetchone()
        r["net_sku_n"] = np_row["n"] if np_row else 0
        r["net_avg"] = np_row["net"] if np_row else None

    tea_points = [_row_to_dict(r) for r in conn.execute(
        "SELECT name, region_name, longitude, latitude, tea_relevance, poi_type "
        "FROM poi WHERE tea_relevance IN ('explicit_tea_category','tea_name_match') "
        "ORDER BY region_name, name").fetchall()]

    province_row = conn.execute(
        "SELECT COUNT(region_province), COUNT(*) FROM channel_prices").fetchone()
    coverage = round(province_row[0] / province_row[1], 4) if province_row[1] else 0.0

    prior = [_row_to_dict(r) for r in conn.execute(
        "SELECT province, variety, variety_cn, pi_score, prior, confidence, news_n, "
        "usable_for_reco FROM region_prior ORDER BY pi_score DESC").fetchall()]

    return {
        "regions": regions,
        "tea_points": tea_points,
        "coverage": {
            "poi_total": sum(r["poi_count"] for r in regions),
            "tea_poi_total": sum(r["tea_poi_count"] for r in regions),
            "province_field_coverage": coverage,
            "province_field_note": "渠道价 region_province 覆盖率为 0，无法按销区省份出实测偏好",
        },
        "province_prior": prior,
        "prior_note": "区域先验 = 行业口径 80% + 新闻提及 20%，非本项目实测需求；不参与定价",
    }


def region_price_series(conn: sqlite3.Connection, months: int = 24) -> dict:
    rows = [_row_to_dict(r) for r in conn.execute(
        "SELECT month_key, index_value, volume_ton, avg_price_yuan_per_jin "
        "FROM monthly_index WHERE suspect_unit = 0 ORDER BY month_key DESC LIMIT ?",
        (months,)).fetchall()]
    rows.reverse()
    news = [_row_to_dict(r) for r in conn.execute(
        "SELECT month, news_n, news_neg_n, news_sent_mean FROM news_monthly "
        "WHERE region = 'anxi' ORDER BY month DESC LIMIT ?", (months,)).fetchall()]
    news.reverse()
    return {"price": rows, "news": news}


def map_payload(conn: sqlite3.Connection) -> dict:
    profiles = region_profiles(conn)
    return {
        "regions": [{k: r[k] for k in ("region_id", "region_name", "poi_count",
                                       "tea_poi_count", "longitude", "latitude", "center")}
                    for r in profiles["regions"]],
        "points": profiles["tea_points"],
        "coverage": profiles["coverage"],
        "note": "POI 来自高德/OSM 公开检索结果，茶相关点仅 %d 个；不代表全部茶企分布"
                % len(profiles["tea_points"]),
        "kb_dir": str(KB_DIR),
    }