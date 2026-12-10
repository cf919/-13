# -*- coding: utf-8 -*-
"""重建前端离线快照 web/assets/js/snapshot.js 的 ITEMS 段。

渠道切换（拼多多 → 天猫）后，快照里的 `pdd` 字段已无意义，改为 `tm`（天猫）。
其余段（MONTHLY / WEATHER / MODEL / REGIONS / CRAFTS / VARIETIES / CONSUMER_SAMPLE）
保持原样，只替换 `const ITEMS = [...]` 与 DATA_META 的版本、条数。

用法：python scripts/build_web_snapshot.py
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DB = BASE / "data" / "tea_platform.sqlite"
TARGET = BASE / "web" / "assets" / "js" / "snapshot.js"

PLATFORM_KEY = {"天猫": "tm", "淘宝": "tb", "京东": "jd"}
VARIETY_CN = {"tieguanyin": "铁观音", "rock_tea": "武夷岩茶"}
PACK_CN = {"gift_box": "礼盒", "can": "罐装", "bag": "袋装", "loose": "散茶",
           "box": "盒装", "未标": "未标", "": "未标"}
BRANDS = ("华祥苑", "天福茗茶", "八马", "中茶", "武夷星", "正山堂", "小罐茶", "艺福堂",
          "张一元", "吴裕泰", "大益", "曦瓜", "孝文家茶", "瑞泉", "骏德")


def brand_of(title: str) -> str:
    for b in BRANDS:
        if b in title:
            return b
    head = re.split(r"[\s　]", title.strip())[0]
    return head if 1 < len(head) <= 6 else ""


def num(v):
    if v is None:
        return None
    f = float(v)
    return round(f, 2)


def build_items(con: sqlite3.Connection) -> list[dict]:
    rows = [dict(r) for r in con.execute(
        "SELECT * FROM items ORDER BY price_min DESC, sku_key")]
    prices: dict[str, dict[str, float]] = {}
    for r in con.execute(
            "SELECT sku_key, platform, MIN(unit_price_500g) u FROM quotes "
            "WHERE is_latest = 1 GROUP BY sku_key, platform"):
        prices.setdefault(r["sku_key"], {})[r["platform"]] = float(r["u"])
    dsr = {r["sku_key"]: r["dsr_mean_10"] for r in con.execute(
        "SELECT sku_key, dsr_mean_10 FROM shops")}
    flags: dict[str, list] = {}
    for r in con.execute(
            "SELECT sku_key, platform, anomaly_class, note FROM outliers "
            "WHERE anomaly_class != '正常'"):
        flags.setdefault(r["sku_key"], []).append(
            [r["platform"], r["anomaly_class"], r["note"] or ""])

    out = []
    for r in rows:
        sku = r["sku_key"]
        p = prices.get(sku, {})
        vals = [v for v in p.values() if v]
        low, high = (min(vals), max(vals)) if vals else (None, None)
        item = {
            "id": int(sku.split(":")[-1]) if sku.split(":")[-1].isdigit() else sku,
            "sku": sku,
            "brand": brand_of(r["title"] or ""),
            "title": r["title"] or "",
            "variety": VARIETY_CN.get(r["variety"], r["variety_cn"] or "其他茶"),
            "grade": r["grade"] or "未标",
            "craft": r["craft"] or "未标",
            "pack": PACK_CN.get(r["pack"] or "", "未标"),
            "spec": r["spec_g"],
            "tm": num(p.get("天猫")),
            "tb": num(p.get("淘宝")),
            "jd": num(p.get("京东")),
            "rating": dsr.get(sku),
            "ship": None,
            "low": num(low), "high": num(high),
            "spread": num(r["spread"]) if r["spread"] else None,
            "anomaly": bool(sku in flags),
            "flags": flags.get(sku, []),
            "net": num(r["net_neutral"]),
            "days": int(r["days"] or 0),
        }
        out.append(item)
    return out


def js_obj(item: dict) -> str:
    def fmt(v):
        if v is None:
            return "null"
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, str):
            return json.dumps(v, ensure_ascii=False)
        if isinstance(v, float):
            return ("%g" % v)
        return str(v)
    parts = []
    for k, v in item.items():
        if k == "flags":
            if v:
                inner = ", ".join(
                    "[%s, %s, %s]" % (json.dumps(f[0], ensure_ascii=False),
                                      json.dumps(f[1], ensure_ascii=False),
                                      json.dumps(f[2], ensure_ascii=False)) for f in v)
                parts.append("flags:[%s]" % inner)
            else:
                parts.append("flags:[]")
        elif k == "brand" and not v:
            parts.append('brand:""')
        else:
            parts.append("%s:%s" % (k, fmt(v)))
    return "  { " + ", ".join(parts) + " }"


def main() -> None:
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    items = build_items(con)
    n_lat = con.execute("SELECT COUNT(*) FROM quotes WHERE is_latest = 1").fetchone()[0]
    primary = con.execute(
        "SELECT snapshot_date FROM quotes GROUP BY snapshot_date "
        "ORDER BY COUNT(*) DESC, snapshot_date DESC LIMIT 1").fetchone()[0]
    platform_days = {r[0]: r[1] for r in con.execute(
        "SELECT platform, MAX(snapshot_date) FROM quotes GROUP BY platform")}
    con.close()

    text = TARGET.read_text(encoding="utf-8")
    body = "const ITEMS = [\n" + ",\n".join(js_obj(i) for i in items) + "\n];"
    new_text, n = re.subn(r"const ITEMS = \[.*?\n\];", body, text, count=1, flags=re.S)
    if not n:
        raise SystemExit("未找到 ITEMS 段，放弃写入")

    new_text = new_text.replace(
        "/* 离线快照（由 D交付包 v6 data.js 生成，2026-11-17 快照）",
        "/* 离线快照（由 scripts/build_web_snapshot.py 从 data/tea_platform.sqlite 生成）")
    new_text = new_text.replace(
        "/* 茶链数智 · 数据层（D v6 / 2026-11-17）",
        "/* 茶链数智 · 数据层（2026-12-10 / 主快照 2026-11-17 + 天猫 2026-12-05 单日）")
    new_text = new_text.replace(
        'version: "v6/2026-11-17", items: 432, quotes: 567, months: 24,',
        'version: "v7/%s", items: %d, quotes: %d, months: 24,\n'
        "  snapshot_by_platform: %s,"
        % (primary, len(items), n_lat,
           json.dumps(platform_days, ensure_ascii=False)))
    TARGET.write_text(new_text, encoding="utf-8")
    print("snapshot.js ITEMS:", len(items), "条，最新快照报价", n_lat,
          "，主快照", primary, "，各平台", platform_days)


if __name__ == "__main__":
    main()
