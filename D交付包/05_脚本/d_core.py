# -*- coding: utf-8 -*-
"""D 侧 v5 公共口径（净价公式、三档情景、区域先验、五维打分）。"""

from __future__ import annotations

import csv
import json
import os
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE) if os.path.basename(HERE) == "05_脚本" else HERE
DATA_IN = os.path.join(PKG, "data_in")
OUT = os.path.join(PKG, "04_数据")
WEB = os.path.join(PKG, "web")

LATEST = "2026-11-17"
DATES = ["2026-11-11", "2026-11-12", "2026-11-13", "2026-11-14",
         "2026-11-15", "2026-11-16", "2026-11-17"]
CAP_RATE = 0.045

PACK_TOTAL = {"gift_box": 10.2, "can": 4.8, "bag": 1.1, "loose": 1.1, "未标": 1.1, "unknown": 1.1}

SCENARIOS = {
    "乐观": {"淘宝": (0.02, 0.03, 7, 3.0), "京东": (0.05, 0.03, 15, 4.0), "拼多多": (0.02, 0.03, 3, 2.5)},
    "中性": {"淘宝": (0.05, 0.08, 15, 5.0), "京东": (0.08, 0.08, 30, 6.0), "拼多多": (0.04, 0.08, 7, 4.0)},
    "保守": {"淘宝": (0.08, 0.15, 30, 8.0), "京东": (0.12, 0.15, 45, 10.0), "拼多多": (0.06, 0.15, 15, 6.0)},
}
PLATFORMS = ["淘宝", "京东", "拼多多"]

REGION_PRIOR = {
    "福建": (0.95, 0.95, 0.0, True), "广东": (0.90, 0.88, 0.5, True),
    "山东": (0.78, 0.55, 1.2, True), "北京": (0.60, 0.72, 1.5, True),
    "上海": (0.58, 0.70, 0.8, True), "浙江": (0.55, 0.68, 0.5, True),
    "江苏": (0.55, 0.65, 0.8, True), "河南": (0.50, 0.45, 1.2, False),
    "河北": (0.48, 0.45, 1.5, False), "四川": (0.45, 0.50, 1.8, False),
    "湖南": (0.42, 0.40, 1.0, False), "湖北": (0.40, 0.42, 1.0, False),
    "辽宁": (0.40, 0.38, 1.8, False), "陕西": (0.38, 0.40, 1.5, False),
    "天津": (0.45, 0.50, 1.5, False), "安徽": (0.40, 0.44, 0.8, False),
}

PROFILES = {
    "P1_小户茶农": {"desc": "5—30 亩，只有毛茶，无 SC，无店铺，只能散装发货",
                    "state": {"拼多多": ("可行", 80), "淘宝": ("条件可行", 45), "京东": ("排除", 10)}},
    "P2_合作社": {"desc": "有初制所与 SC，能小批量包装、自己发货",
                  "state": {"拼多多": ("可行", 85), "淘宝": ("可行", 85), "京东": ("条件可行", 35)}},
    "P3_中小茶企": {"desc": "有店铺、有库存、有客服，能承担保证金与账期",
                    "state": {"拼多多": ("可行", 85), "淘宝": ("可行", 90), "京东": ("可行", 75)}},
}

WEIGHTS = {"net": 0.45, "region": 0.15, "payback": 0.15, "barrier": 0.15, "stability": 0.10}
STABILITY_NEUTRAL = 60.0

VARIETY_CN = {"tieguanyin": "铁观音", "rock_tea": "岩茶"}
VARIETY_ALIAS = {"铁观音": "tieguanyin", "tieguanyin": "tieguanyin",
                 "岩茶": "rock_tea", "rock_tea": "rock_tea", "大红袍": "rock_tea",
                 "肉桂": "rock_tea", "水仙": "rock_tea"}


def read_csv(path, base=None):
    p = path if os.path.isabs(path) else os.path.join(base or DATA_IN, path)
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if fields is None:
        fields = list(rows[0].keys()) if rows else []
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def fnum(v, default=None):
    try:
        if v is None or str(v).strip() in ("", "unknown", "NA", "nan", "None"):
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def norm_variety(v):
    return VARIETY_ALIAS.get((v or "").strip(), "other")


def pack_cost_500g(pack, spec_g):
    return PACK_TOTAL.get(pack, 1.1) / spec_g * 500.0


def net_price(list_price, spec_g, pack, platform, scenario):
    cr, rr, days, logi = SCENARIOS[scenario][platform]
    unit = list_price / spec_g * 500.0
    gross = unit * (1 - cr - rr)
    pack500 = pack_cost_500g(pack, spec_g)
    logi500 = logi * 500.0 / spec_g
    cap = unit * days / 365.0 * CAP_RATE
    net = gross - pack500 - logi500 - cap
    return {"unit": unit, "commission": unit - gross, "pack": pack500,
            "logistics": logi500, "capital": cap, "net": net}


def payback_score(platform):
    return max(0.0, (45 - SCENARIOS["中性"][platform][2]) / 45.0 * 100.0)


def composite(net_score, region_s, payback_s, barrier_s, stability_s=STABILITY_NEUTRAL):
    return (WEIGHTS["net"] * net_score + WEIGHTS["region"] * region_s
            + WEIGHTS["payback"] * payback_s + WEIGHTS["barrier"] * barrier_s
            + WEIGHTS["stability"] * stability_s)
