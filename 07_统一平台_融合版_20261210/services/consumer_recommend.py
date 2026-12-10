import json
import re
import sqlite3
import statistics

from collections import Counter

from db import latest_snapshot, shop_rating_coverage, snapshot_dates


def _rating_coverage_by_platform(conn: sqlite3.Connection) -> dict:
    """分平台评分覆盖（唯一口径来源：db.shop_rating_coverage）。"""
    cov = shop_rating_coverage(conn)
    return {
        "by_platform": cov["by_platform"],
        "effective": cov["effective"],
        "all_platforms": cov["all_platforms"],
        "scope_note": cov["scope_note"],
    }


def _pct_text(cov: dict, key: str) -> str:
    if key == "effective":
        return "%.1f" % (cov["effective"]["pct"] * 100)
    for row in cov["by_platform"]:
        if row["platform"] == key:
            return "%.1f" % (row["pct"] * 100)
    return "0.0"


from config import (
    COLD_START_CATEGORY_WEIGHT,
    CONSUMER_RULE_VERSION,
    CONSUMER_WEIGHTS,
    CONSUMER_WEIGHTS_WITH_SHOP,
    MIN_SPEC_G_DEFAULT,
    SHOP_COVERAGE_THRESHOLD,
    SHOP_QUALITY_WEIGHTS,
    TIER_ORDER,
    TIER_QUOTA_ENABLED,
    TIER_QUOTA_SCENES,
    TIER_QUOTAS,
)

VARIETY_ALIASES = {
    "岩茶": "rock_tea", "武夷岩茶": "rock_tea", "大红袍": "rock_tea", "肉桂": "rock_tea",
    "水仙": "rock_tea", "rock_tea": "rock_tea",
    "铁观音": "tieguanyin", "安溪铁观音": "tieguanyin", "乌龙": "tieguanyin",
    "乌龙茶": "tieguanyin", "tieguanyin": "tieguanyin",
    "其他": "other", "其他茶": "other", "other": "other", "other_tea": "other",
}
VARIETY_CN = {"tieguanyin": "铁观音", "rock_tea": "岩茶", "other": "其他茶"}
PACK_CN = {"gift_box": "礼盒", "can": "罐装", "bag": "袋装", "loose": "散茶", "未标": "未标"}

TASTE_CRAFT = {"清香型": "清香型", "浓香型": "浓香型", "陈香型": "陈香型",
               "岩茶（焙火）": "焙火", "焙火": "焙火", "岩茶": "焙火"}
TASTE_PACK = {"送礼礼盒": {"gift_box"}, "礼盒": {"gift_box"},
              "口粮散茶": {"loose", "bag"}, "散茶": {"loose"},
              "袋装": {"bag"}, "罐装": {"can"}}
TASTE_LABEL = {"送礼礼盒": "礼盒包装", "礼盒": "礼盒包装", "口粮散茶": "口粮包装",
               "散茶": "口粮包装", "袋装": "口粮包装"}

BRAND_DICT = (
    "华祥苑", "八马", "中茶海堤", "中茶", "天福茗茶", "天福", "吴裕泰", "小罐茶",
    "武夷星", "曦瓜", "日春", "中闽魏氏", "中闽峰州", "戏球", "茶人岭", "张一元",
    "品品香", "绿雪芽", "广诚行", "苏文峰", "绿大师", "万山红", "正宗安溪",
    "飘香韵", "正山堂", "瑞泉", "孝文家茶", "手尚工夫", "春伦", "满叶香",
)
PROMO = ("赠", "包邮", "拍", "到手", "券", "折", "特价", "秒杀", "自产自销", "旗舰店",
         "正品", "茶业", "茶叶", "茶行", "茶庄", "礼盒", "新茶", "试饮", "品鉴")
STOP_WORDS = {"特级", "一级", "二级", "三级", "散装", "罐装", "袋装", "盒装", "自饮",
              "送礼", "口粮", "高山", "正宗", "浓香型", "清香型", "陈香型", "焙火",
              "安溪铁观音", "铁观音", "武夷岩茶", "武夷山", "岩茶", "大红袍", "肉桂",
              "水仙", "乌龙茶", "安溪", "福建",
              "明前", "雨前", "明后", "头采", "头春", "二采", "三采", "春茶", "秋茶",
              "早春", "新春", "新茶", "老茶", "陈茶", "荒野", "古树", "老树", "老枞",
              "正岩", "半岩", "洲茶", "正山", "核心产区", "手工炭焙", "炭焙", "日晒",
              "单丛", "小种", "红碎", "绿碎", "芽尖", "一芽", "两叶", "一叶"}
PLATFORM_ORDER = {"天猫": 0, "淘宝": 1, "京东": 2, "抖音": 3}

POOL_SQL = (
    "SELECT q.sku_key, q.platform, q.title, q.variety, q.grade, q.craft, q.pack, q.spec_g, "
    "q.unit_price_500g, q.net_neutral, q.shop_rating_status, q.shop_dsr_mean_10, "
    "q.shop_tier, q.sales_n "
    "FROM quotes q WHERE q.is_latest = 1 "
    "AND q.unit_price_500g BETWEEN 1 AND 10000"
)


def normalize_variety(value: str) -> str:
    v = (value or "").strip()
    if v in VARIETY_ALIASES:
        return VARIETY_ALIASES[v]
    for alias, code in VARIETY_ALIASES.items():
        if len(alias) >= 2 and alias in v:
            return code
    return ""


def clean_brand(title: str | None) -> str | None:
    t = (title or "").strip()
    if not t:
        return None
    for brand in BRAND_DICT:
        if brand in t:
            return brand
    clean = re.sub(r"[【\[（(][^】\]）)]*[】\]）)]", " ", t)
    for frag in re.split(r"[\s　·|,，、]+", clean):
        frag = frag.strip(" -_/【】[]（）()")
        if len(frag) < 2:
            continue
        for brand in BRAND_DICT:
            if len(frag) >= 3 and brand.startswith(frag):
                return brand
        if len(frag) > 8 or re.search(r"\d", frag):
            continue
        if any(w in frag for w in PROMO) or frag in STOP_WORDS:
            continue
        return frag
    return None


def _quantile(sorted_values: list[float], q: float) -> float | None:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return round(sorted_values[0], 2)
    pos = (len(sorted_values) - 1) * q
    low = int(pos)
    high = min(low + 1, len(sorted_values) - 1)
    frac = pos - low
    return round(sorted_values[low] * (1 - frac) + sorted_values[high] * frac, 2)


def _shop_quality_map(conn: sqlite3.Connection):
    """生成店铺档位展示用的分位值（仅供页面标注，不参与推荐排序）。

    当前 shops 表只有评分字段，销量与履约缺列，因此这两个因子返回 None，
    并在 missing 里明确列出，避免把缺失当成 0 分。
    """
    rows = conn.execute(
        "SELECT sku_key, usable, dsr_mean_10 FROM shops").fetchall()
    rated_values = sorted(float(r["dsr_mean_10"]) for r in rows
                          if r["usable"] == 1 and r["dsr_mean_10"] is not None)

    def _rank(value: float):
        if not rated_values:
            return None
        below = sum(1 for v in rated_values if v < value)
        equal = sum(1 for v in rated_values if v == value)
        return round((below + 0.5 * equal) / len(rated_values), 4)

    quality = {}
    for row in rows:
        parts = {"rating": None, "sales": None, "fulfillment": None}
        if row["usable"] == 1 and row["dsr_mean_10"] is not None:
            parts["rating"] = _rank(float(row["dsr_mean_10"]))
        available = {k: v for k, v in parts.items() if v is not None}
        denom = sum(SHOP_QUALITY_WEIGHTS[k] for k in available)
        score = (sum(SHOP_QUALITY_WEIGHTS[k] * v for k, v in available.items()) / denom
                 if denom else 0.0)
        quality[row["sku_key"]] = {"quality": round(score, 4), "parts": parts}

    sample = {"rating": len(rated_values), "sales": 0, "fulfillment": 0}
    return quality, sample, ["销量", "履约"]


def _normalize_tastes(raw) -> tuple[list[str], list[str]]:
    warns: list[str] = []
    if raw in (None, ""):
        return [], warns
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple, set)):
        return [], ["tastes/crafts 类型非法（应为字符串或数组），已忽略口味条件"]
    out: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            warns.append("tastes/crafts 中存在非字符串项，已跳过")
            continue
        s = item.strip()
        if s:
            out.append(s)
    return list(dict.fromkeys(out)), warns


def normalize_consumer_weights(raw, coverage: float, cold_start: bool) -> tuple[dict, dict, list[str]]:
    """价位与口味之间归一。店铺评分与区域分不参与排序，传进来也会被忽略。

    coverage 参数只为兼容旧调用方保留，不再影响权重。
    """
    warns: list[str] = []
    base = dict(CONSUMER_WEIGHTS)
    if isinstance(raw, dict):
        for k in base:
            if k not in raw:
                continue
            try:
                base[k] = max(0.0, float(raw[k]))
            except (TypeError, ValueError):
                warns.append("权重 %s 不是数字，已用默认值" % k)
    if base.get("shop", 0) > 0 or base.get("region", 0) > 0:
        warns.append("店铺评分与区域分仅作参考标注，不参与推荐排序，对应权重已忽略")
        base["shop"] = 0.0
        base["region"] = 0.0

    category = COLD_START_CATEGORY_WEIGHT if cold_start else 0.0
    total = sum(base.values()) + category
    if total <= 0:
        base = {"price": 0.60, "taste": 0.40, "shop": 0.0, "region": 0.0}
        category = COLD_START_CATEGORY_WEIGHT if cold_start else 0.0
        total = sum(base.values()) + category
        warns.append("权重全为 0，已回退默认 60:40")
    normalized = {k: round(v / total, 4) for k, v in base.items()}
    if category:
        normalized["category"] = round(category / total, 4)
    return base, {"weights": normalized, "total": round(total, 4), "category_weight": category}, warns


def _within_platform_percentile(values, target: float | None) -> float:
    vals = sorted(float(v) for v in values if v is not None)
    if not vals or target is None:
        return 0.0
    below = sum(1 for v in vals if v < float(target))
    equal = sum(1 for v in vals if v == float(target))
    return round((below + 0.5 * equal) / len(vals), 4)


def _aggregate_pool(rows) -> list[dict]:
    by_sku: dict[str, list] = {}
    for r in rows:
        by_sku.setdefault(r["sku_key"], []).append(r)
    pool = []
    for sku, group in by_sku.items():
        group.sort(key=lambda r: (float(r["unit_price_500g"]),
                                  PLATFORM_ORDER.get(r["platform"], 9), r["platform"]))
        best = group[0]
        best_dsr = float(best["shop_dsr_mean_10"]) if best["shop_dsr_mean_10"] is not None else None
        alt = next(((g["platform"], float(g["shop_dsr_mean_10"])) for g in group
                    if g["platform"] != best["platform"]
                    and g["shop_dsr_mean_10"] is not None), None)
        pool.append({
            "sku_key": sku,
            "platform": best["platform"],
            "title": best["title"],
            "variety_code": best["variety"] or "",
            "variety": VARIETY_CN.get(best["variety"] or "", best["variety"] or ""),
            "grade": best["grade"],
            "craft": best["craft"],
            "pack": best["pack"],
            "spec_g": float(best["spec_g"]) if best["spec_g"] is not None else 0.0,
            "min_price": float(best["unit_price_500g"]),
            "net_neutral": float(best["net_neutral"]) if best["net_neutral"] is not None else None,
            "shop_dsr_10": best_dsr,
            "shop_dsr_platform": best["platform"] if best_dsr is not None else None,
            "shop_dsr_alt": alt[1] if alt else None,
            "shop_dsr_alt_platform": alt[0] if alt else None,
            "shop_tier": best["shop_tier"] or "杂牌",
            "sales_n": best["sales_n"],
            "n_platforms": len({g["platform"] for g in group}),
        })
    return pool


def _taste_hits(item: dict, tastes: list[str]) -> list[str]:
    matched: list[str] = []
    for taste in tastes:
        label = TASTE_LABEL.get(taste, taste)
        if taste in TASTE_CRAFT:
            if item["craft"] == TASTE_CRAFT[taste]:
                matched.append(label)
        elif taste in TASTE_PACK:
            if (item["pack"] or "") in TASTE_PACK[taste]:
                matched.append(label)
        elif item["craft"] == taste:
            matched.append(label)
    return list(dict.fromkeys(matched))


def _region_score_map(conn: sqlite3.Connection, province: str) -> tuple[dict, str]:
    if not province:
        return {}, "未传省份，区域分不计入"
    rows = conn.execute(
        "SELECT variety, pi_score FROM region_prior WHERE province = ?", (province,)).fetchall()
    mapping = {r["variety"]: round(float(r["pi_score"]) / 100.0, 4)
               for r in rows if r["pi_score"] is not None}
    if not mapping:
        return {}, "%s 无任何品种先验，区域分不计入" % province
    return mapping, "%s 覆盖 %d 个品种的先验（按商品品种逐项打分）" % (province, len(mapping))


def _resolve_tier_quotas(scene: str | None, overrides) -> dict | None:
    """确定 TopK 内每档上限：显式传入 > 场景 > 默认；scene=off 时不做配额。

    这里每次调用都从 config 模块现读，改 config.py（重启）或进程内改属性都立即生效。
    """
    import config as _cfg
    if not getattr(_cfg, "TIER_QUOTA_ENABLED", TIER_QUOTA_ENABLED):
        return None
    if (scene or "") == "off":
        return None
    scenes = getattr(_cfg, "TIER_QUOTA_SCENES", TIER_QUOTA_SCENES)
    defaults = getattr(_cfg, "TIER_QUOTAS", TIER_QUOTAS)
    quotas = dict(scenes.get((scene or "balanced"), defaults))
    if isinstance(overrides, dict):
        for k, v in overrides.items():
            if k in quotas:
                try:
                    quotas[k] = max(0, int(v))
                except (TypeError, ValueError):
                    continue
    return quotas


def _select_with_quotas(scored: list, top_k: int, quotas: dict | None):
    """按分数排序后逐档计数，超配额的跳过；不足 top_k 时按分数回填。"""
    if not quotas:
        sel = scored[:top_k]
        return sel, dict(Counter(i.get("shop_tier") or "杂牌" for i in sel)), {}, []
    selected, counts, skipped, blocked = [], {}, {}, []
    for item in scored:
        tier = item.get("shop_tier") or "杂牌"
        if counts.get(tier, 0) >= quotas.get(tier, 0):
            skipped[tier] = skipped.get(tier, 0) + 1
            blocked.append({"sku_key": item["sku_key"], "tier": tier})
            continue
        selected.append(item)
        counts[tier] = counts.get(tier, 0) + 1
        if len(selected) >= top_k:
            break
    if len(selected) < top_k:  # 配额过严时回填，保证条数
        chosen = {i["sku_key"] for i in selected}
        for item in scored:
            if item["sku_key"] in chosen:
                continue
            tier = item.get("shop_tier") or "杂牌"
            selected.append(item)
            chosen.add(item["sku_key"])
            counts[tier] = counts.get(tier, 0) + 1
            if len(selected) >= top_k:
                break
    return selected, counts, skipped, blocked


def _quota_note(selected: list, pool: list, quotas: dict | None, skipped: dict) -> str:
    """给“为什么没推官方/为什么杂牌只 1 个”的一句话解释。"""
    if not quotas:
        return ""
    pool_counts = Counter(i.get("shop_tier") or "杂牌" for i in pool)
    parts = []
    for tier in TIER_ORDER:
        if pool_counts.get(tier, 0) == 0:
            if tier == "官方":
                parts.append("本次未推官方旗舰店：候选池内没有“官方旗舰店”档位商品")
            continue
        sel_n = sum(1 for i in selected if (i.get("shop_tier") or "杂牌") == tier)
        if skipped.get(tier):
            parts.append("%s：候选 %d 条，配额上限 %d，本次保留 %d 条、另有 %d 条按档位配额未进 Top%d"
                         % (tier, pool_counts[tier], quotas.get(tier, 0), sel_n, skipped[tier], len(selected)))
        elif sel_n == 0:
            parts.append("%s：候选 %d 条，本次未进入 Top%d（分数低于入选线）"
                         % (tier, pool_counts[tier], len(selected)))
    return "；".join(parts)


def recommend_consumer(
    conn: sqlite3.Connection,
    *,
    budget: float,
    variety: str = "",
    tastes=None,
    top_k: int = 6,
    min_spec_g: float = MIN_SPEC_G_DEFAULT,
    weights=None,
    province: str = "",
    scene: str = "balanced",
    tier_quotas=None,
) -> dict:
    budget = float(budget)
    if budget <= 0:
        raise ValueError("budget 必须大于 0")
    top_k = max(1, int(top_k))
    min_spec_g = float(min_spec_g)

    codes = normalize_variety(variety)
    labels, warnings = _normalize_tastes(tastes)
    cold_start = not codes

    shop_row = conn.execute("SELECT COUNT(*) n, SUM(usable) u FROM shops").fetchone()
    coverage = round((shop_row["u"] or 0) / shop_row["n"], 4) if shop_row["n"] else 0.0
    _, shop_sample, shop_missing = _shop_quality_map(conn)

    region_map, region_basis = _region_score_map(conn, province.strip())
    weights_raw = weights
    if region_map:
        explicit = isinstance(weights, dict) and "region" in weights
        if not explicit:
            weights_raw = dict(weights) if isinstance(weights, dict) else {}
            weights_raw["region"] = 0.10
    weights_base, weight_info, weight_warns = normalize_consumer_weights(
        weights_raw, coverage, cold_start)
    warnings.extend(weight_warns)
    if not region_map:
        weights_base["region"] = 0.0
        weight_info = normalize_consumer_weights(weights_base, coverage, cold_start)[1]

    pool = _aggregate_pool(conn.execute(POOL_SQL).fetchall())
    filtered = [i for i in pool if i["spec_g"] >= min_spec_g]
    if codes:
        filtered = [i for i in filtered if i["variety_code"] == codes]
    filtered = [i for i in filtered if i["min_price"] > 0]

    quotas = _resolve_tier_quotas(scene, tier_quotas)
    tier_counts: dict = {}
    tier_skipped: dict = {}

    meta = {
        "rule_version": CONSUMER_RULE_VERSION,
        "weights": weights_base,
        "normalized_weights": weight_info["weights"],
        "weight_total": weight_info["total"],
        "category_weight": weight_info["category_weight"],
        "shop_weight_enabled": False,
        "shop_rating_coverage": coverage,
        "shop_rating_coverage_by_platform": _rating_coverage_by_platform(conn),
        "shop_rating_note": "店铺评分只作为每款茶的补充标注，不参与推荐排序",
        "shop_quality_sample": shop_sample,
        "shop_missing_factors": shop_missing,
        "target_weights": dict(CONSUMER_WEIGHTS),
        "coverage_threshold": SHOP_COVERAGE_THRESHOLD,
        "cold_start": cold_start,
        "region": province or "",
        "region_basis": region_basis,
        "data_snapshot": latest_snapshot(conn),
        "data_snapshot_by_platform": snapshot_dates(conn),
        "tie_break_rule": ["-total_score", "price_diff", "-spec_g", "sku_key"],
        "boundary": ("规则排序不是训练模型；品类传入即硬过滤，未传则以品类分 0.30 参与归一；"
                     "店铺评分与区域分只作参考标注，不参与排序"),
        "warnings": warnings,
        "tier_quota_enabled": bool(quotas),
        "tier_scene": scene if quotas else None,
        "tier_quotas": quotas,
        "tier_order": list(TIER_ORDER),
        "tier_pool_counts": dict(Counter(i.get("shop_tier") or "杂牌" for i in filtered)),
        "tier_considered_counts": dict(tier_counts),
        "tier_skipped": dict(tier_skipped),
        "tier_note": "档位依据店铺评分给出，仅作参考；各平台评分标准不同，不宜直接对比",
    }
    if not filtered:
        return {
            "ok": True,
            "query": {"variety": variety or "", "variety_code": codes, "budget": budget,
                      "tastes": labels, "top_k": top_k, "min_spec_g": min_spec_g,
                      "province": province or ""},
            "items": [],
            "pool_stats": {"candidate_count": 0, "median_price": None, "avg_price": None,
                           "p10_price": None, "p90_price": None},
            "meta": meta,
            "note": "当前条件下没有满足规格与价位的候选商品",
        }

    total_weight = weight_info["total"]
    scored = []
    for item in filtered:
        diff = abs(item["min_price"] - budget) / budget
        price_score = 1.0 if diff <= 0.20 else max(0.0, 1.0 - (diff - 0.20) / 0.80)
        hits = _taste_hits(item, labels)
        taste_score = min(1.0, 0.5 * len(hits))
        shop_score = round(item["shop_dsr_10"] / 10.0, 4) if item["shop_dsr_10"] is not None else 0.0
        region_score_value = region_map.get(item["variety_code"], 0.5) if region_map else 0.0
        category_score = 1.0 if cold_start else 0.0
        # 店铺评分不参与打分：shop_score 只写进结果供页面标注
        raw = (weights_base["price"] * price_score
               + weights_base["taste"] * taste_score
               + weight_info["category_weight"] * category_score)
        scored.append({
            **item, "price_score": price_score, "taste_score": taste_score,
            "shop_score": shop_score, "region_score": region_score_value,
            "category_score": category_score, "hits": hits, "diff": diff,
            "total_score": round(raw / total_weight, 4),
        })

    scored.sort(key=lambda x: (-x["total_score"], x["diff"], -x["spec_g"], x["sku_key"]))
    price_order = sorted(filtered, key=lambda x: (x["min_price"], x["sku_key"]))
    price_rank = {item["sku_key"]: n + 1 for n, item in enumerate(price_order)}

    selected, tier_counts, tier_skipped, tier_blocked = _select_with_quotas(scored, top_k, quotas)
    items = []
    previous = None
    for rank, item in enumerate(selected, start=1):
        tie = previous is not None and abs(item["total_score"] - previous) < 1e-9
        gap = (item["min_price"] - budget) / budget
        if abs(gap) <= 0.20:
            budget_tag = "预算内（±20%）"
        elif gap > 0:
            budget_tag = "高于预算 %d%%" % round(abs(gap) * 100)
        else:
            budget_tag = "低于预算 %d%%" % round(abs(gap) * 100)
        tags = [budget_tag]
        tags.append(("同品类：" if not cold_start else "品类：") + (item["variety"] or "未标"))
        tags.extend(item["hits"])
        tags.append("同品类价位第 %d 低" % price_rank[item["sku_key"]])
        # 店铺评分与区域先验不参与排序，因此不作为"推荐理由"输出，只在条目字段里标注
        items.append({
            "rank": rank,
            "sku_key": item["sku_key"],
            "title": item["title"],
            "brand": clean_brand(item["title"]),
            "variety": item["variety"],
            "variety_code": item["variety_code"],
            "grade": item["grade"],
            "craft": item["craft"],
            "pack": PACK_CN.get(item["pack"], item["pack"] or "未标"),
            "spec_g": round(item["spec_g"], 1),
            "min_price": round(item["min_price"], 2),
            "price_platform": item["platform"],
            "net_neutral": round(item["net_neutral"], 2) if item["net_neutral"] is not None else None,
            "shop_dsr_10": item["shop_dsr_10"],
            "shop_dsr_platform": item.get("shop_dsr_platform"),
            "shop_dsr_alt": item.get("shop_dsr_alt"),
            "shop_dsr_alt_platform": item.get("shop_dsr_alt_platform"),
            "shop_tier": item.get("shop_tier") or "杂牌",
            "sales_n": item.get("sales_n"),
            "n_platforms": item["n_platforms"],
            "total_score": item["total_score"],
            "score_breakdown": {
                "price": round(item["price_score"], 4),
                "taste": round(item["taste_score"], 4),
                "shop": round(item["shop_score"], 4),
                "region": round(item["region_score"], 4),
                "category": round(item["category_score"], 4),
                "price_diff": round(item["diff"], 4),
                "shop_weight_enabled": weights_base.get("shop", 0) > 0,
                "tie_break_applied": tie,
            },
            "reason_tags": tags,
        })
        previous = item["total_score"]

    prices = sorted(i["min_price"] for i in filtered)
    return {
        "ok": True,
        "query": {"variety": variety or "", "variety_code": codes, "budget": budget,
                  "tastes": labels, "top_k": top_k, "min_spec_g": min_spec_g,
                  "province": province or ""},
        "items": items,
        "pool_stats": {
            "candidate_count": len(filtered),
            "median_price": _quantile(prices, 0.5),
            "avg_price": round(sum(prices) / len(prices), 2),
            "p10_price": _quantile(prices, 0.10),
            "p90_price": _quantile(prices, 0.90),
        },
        "tier_summary": {
            "pool_counts": dict(Counter(i.get("shop_tier") or "杂牌" for i in filtered)),
            "top_counts": dict(tier_counts),
            "skipped": dict(tier_skipped),
            "quotas": quotas,
            "scene": scene if quotas else None,
        },
        "quota_note": _quota_note(selected, filtered, quotas, tier_skipped),
        "meta": meta,
    }