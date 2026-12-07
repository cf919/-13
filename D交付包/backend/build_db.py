# -*- coding: utf-8 -*-
"""把 05_数据 的 CSV 装进 SQLite（v6：新增稳健统计、异常分类、店铺评分三张表）。"""
from __future__ import annotations

import csv
import json
import os
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
OUT = os.path.join(PKG, "04_数据")
DB = os.path.join(HERE, "data", "api.db")


def rd(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def f(v, d=None):
    try:
        return float(v) if str(v).strip() not in ("", "None") else d
    except (TypeError, ValueError):
        return d


def i(v, d=None):
    try:
        return int(float(v)) if str(v).strip() not in ("", "None") else d
    except (TypeError, ValueError):
        return d


SCHEMA = """
DROP TABLE IF EXISTS items; DROP TABLE IF EXISTS quotes; DROP TABLE IF EXISTS monthly;
DROP TABLE IF EXISTS weather; DROP TABLE IF EXISTS region; DROP TABLE IF EXISTS reco;
DROP TABLE IF EXISTS pairs; DROP TABLE IF EXISTS meta;
DROP TABLE IF EXISTS robust; DROP TABLE IF EXISTS outliers; DROP TABLE IF EXISTS shops;

CREATE TABLE items (
  sku_key TEXT PRIMARY KEY, title TEXT, variety TEXT, variety_cn TEXT, grade TEXT,
  craft TEXT, pack TEXT, spec_g REAL, platform_n INTEGER,
  price_min REAL, price_max REAL, price_med REAL, spread REAL,
  net_opt REAL, net_neutral REAL, net_cons REAL,
  best_platform TEXT, days INTEGER, n_quotes INTEGER,
  price_first REAL, price_last REAL, price_change_pct REAL,
  negative INTEGER, url TEXT);

CREATE TABLE quotes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, sku_key TEXT, platform TEXT, snapshot_date TEXT,
  list_price REAL, unit_price_500g REAL, net_opt REAL, net_neutral REAL, net_cons REAL,
  title TEXT, spec_g REAL, pack TEXT, url TEXT, variety TEXT, grade TEXT,
  robust_keep INTEGER, anomaly_class TEXT, shop_rating_status TEXT, shop_dsr_mean_10 REAL,
  shop_tier TEXT);
CREATE INDEX idx_q_sku ON quotes(sku_key);
CREATE INDEX idx_q_plat ON quotes(platform, snapshot_date);

CREATE TABLE monthly (month TEXT PRIMARY KEY, price REAL, index_value REAL,
  volume_ton REAL, suspect_unit INTEGER);

CREATE TABLE weather (date TEXT, region_id TEXT, temp_max REAL, temp_min REAL,
  precip REAL, humidity REAL, wind REAL, station TEXT, PRIMARY KEY (date, region_id));

CREATE TABLE region (province TEXT, variety TEXT, pi_score REAL, news_n INTEGER,
  confidence TEXT, usable INTEGER, logistics_delta REAL, PRIMARY KEY (province, variety));

CREATE TABLE reco (profile TEXT, variety TEXT, grade TEXT, rank INTEGER, platform TEXT,
  province TEXT, score REAL, net REAL, income REAL, pay_days INTEGER,
  reason TEXT, need_prep TEXT, shop_quality_available INTEGER, shop_quality_note TEXT,
  PRIMARY KEY (profile, variety, grade, rank));

CREATE TABLE pairs (pair_id TEXT PRIMARY KEY, sku_key TEXT, variety TEXT, spec_g REAL,
  platform_hi TEXT, platform_lo TEXT, price_hi REAL, price_lo REAL, spread REAL,
  pass INTEGER, in_7day INTEGER);

CREATE TABLE robust (scope TEXT, rule TEXT, n_valid INTEGER, n_kept INTEGER,
  n_excluded INTEGER, excluded_pct REAL, mean REAL, median REAL,
  PRIMARY KEY (scope, rule));

CREATE TABLE outliers (sku_key TEXT, platform TEXT, variety TEXT, grade TEXT, pack TEXT,
  spec_g REAL, unit_price_500g REAL, net_neutral REAL, anomaly_class TEXT, rule TEXT,
  note TEXT, robust_keep INTEGER);

CREATE TABLE shops (sku_key TEXT PRIMARY KEY, title TEXT, unit_price_500g REAL,
  match_status TEXT, rating_status TEXT, dsr_mean_10 REAL, dsr_n INTEGER,
  evidence TEXT, usable INTEGER);

CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
"""


def main():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    if os.path.exists(DB):
        os.remove(DB)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)

    items = rd(os.path.join(OUT, "SKU净价宽表.csv"))
    con.executemany(
        "INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(r["sku_key"], r["title"], r["variety"], r["variety_cn"], r["grade"], r["craft"],
          r["pack"], f(r["spec_g"]), i(r["platform_n"]), f(r["price_min"]), f(r["price_max"]),
          f(r["price_med"]), f(r["spread"]), f(r["net_opt_med"]), f(r["net_neutral_med"]),
          f(r["net_cons_med"]), r["net_best_platform"], i(r["days"]), i(r["n_quotes"]),
          f(r["price_first"]), f(r["price_last"]), f(r["price_change_pct"]),
          i(r["negative"], 0), r["url"]) for r in items])

    q = rd(os.path.join(OUT, "净价表.csv"))
    con.executemany(
        "INSERT INTO quotes (sku_key,platform,snapshot_date,list_price,unit_price_500g,"
        "net_opt,net_neutral,net_cons,title,spec_g,pack,url,variety,grade,"
        "robust_keep,anomaly_class,shop_rating_status,shop_dsr_mean_10,shop_tier) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(r["sku_key"], r["platform"], r["snapshot_date"], f(r["list_price"]), f(r["unit_price_500g"]),
          f(r["net_乐观"]), f(r["net_中性"]), f(r["net_保守"]), r["title"], f(r["spec_g"]),
          r["pack"], r["url"], r["variety"], r["grade"], i(r.get("robust_keep"), 0),
          r.get("anomaly_class", ""), r.get("shop_rating_status", ""),
          f(r.get("shop_dsr_mean_10")), r.get("shop_tier", "")) for r in q])

    for r in rd(os.path.join(OUT, "月度行情.csv")):
        con.execute("INSERT INTO monthly VALUES (?,?,?,?,?)",
                    (r["month"], f(r["price_yuan_per_jin"]), f(r["index_value"]), f(r["volume_ton"]),
                     i(r["suspect_unit"], 0)))

    seen = set()
    for r in rd(os.path.join(PKG, "data_in", "s5_records.csv")):
        key = (r["date"], r["region_id"])
        if key in seen:
            continue
        seen.add(key)
        con.execute("INSERT INTO weather VALUES (?,?,?,?,?,?,?,?)",
                    (r["date"], r["region_id"], f(r["temp_max_c"]), f(r["temp_min_c"]),
                     f(r["precipitation_mm"]), f(r["humidity_mean_pct"]), f(r["wind_mean_kmh"]),
                     r.get("station_name", "")))

    for r in rd(os.path.join(OUT, "区域先验.csv")):
        con.execute("INSERT INTO region VALUES (?,?,?,?,?,?,?)",
                    (r["province"], r["variety"], f(r["pi_score"]), i(r["news_n"]),
                     r["confidence"], i(r["usable_for_reco"]), f(r["logistics_delta_cny"])))

    reco = rd(os.path.join(OUT, "推荐Top3.csv"))
    con.executemany(
        "INSERT INTO reco VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(r["profile"], r["variety"], r["grade"], i(r["rank"]), r["platform"], r["province"],
          f(r["total_score"]), f(r["net_neutral_500g"]), f(r["income_500jin"]), i(r["pay_days"]),
          r["reason"], r["need_prep"], i(r.get("shop_quality_available"), 0),
          r.get("shop_quality_note", "")) for r in reco])

    for r in rd(os.path.join(OUT, "配对质检.csv")):
        con.execute("INSERT INTO pairs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (r["pair_id"], r["sku_key"], r["variety"], f(r["spec_g"]), r["platform_hi"],
                     r["platform_lo"], f(r["price_hi"]), f(r["price_lo"]), f(r["spread"]),
                     i(r["pass"], 0), i(r["in_7day_set"], 0)))

    for r in rd(os.path.join(OUT, "稳健统计.csv")):
        con.execute("INSERT OR REPLACE INTO robust VALUES (?,?,?,?,?,?,?,?)",
                    (r["scope"], r["rule"], i(r["n_valid"]), i(r["n_kept"]), i(r["n_excluded"]),
                     f(r["excluded_pct"]), f(r["mean"]), f(r["median"])))

    for r in rd(os.path.join(OUT, "异常分类.csv")):
        con.execute("INSERT INTO outliers VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (r["sku_key"], r["platform"], r["variety"], r["grade"], r["pack"],
                     f(r["spec_g"]), f(r["unit_price_500g"]), f(r["net_neutral"]),
                     r["anomaly_class"], r["rule"], r["note"], i(r["robust_keep"], 0)))

    for r in rd(os.path.join(OUT, "店铺评分可用性.csv")):
        con.execute("INSERT INTO shops VALUES (?,?,?,?,?,?,?,?,?)",
                    (r["sku_key"], r["title"], f(r["unit_price_500g"]), r["match_status"],
                     r["rating_status"], f(r["dsr_mean_10"]), i(r["dsr_n"]), r["evidence"],
                     i(r["usable"], 0)))

    key = json.load(open(os.path.join(OUT, "key_numbers.json"), encoding="utf-8"))
    meta = {
        "data_version": "v6 / 2026-11-17（11-27 重算稳健统计与店铺评分）",
        "package": "D_v6_稳健统计与店铺评分_20261127",
        "generated_from": "净价表.csv / D8 / D9 / D10",
        "items": str(len(items)), "quotes": str(len(q)),
        "dates": "2026-11-11,2026-11-12,2026-11-13,2026-11-14,2026-11-15,2026-11-16,2026-11-17",
        "price_basis": "公开聚合页挂牌参考价，非成交价",
        "fee_basis": "佣金/退货/账期/物流为三档情景假设，源站未公开",
        "region_basis": "省份字段覆盖率 0，区域为先验指数，不参与定价",
        "pair_note": "300 组配对来自 2026-11-13 全量抓取，其中 57 组在 7 日序列内",
        "synthetic": "consumer prefs 由前端本地收集；无真实问卷样本",
        "robust_rule": "默认中位3倍（675 元/500g）；MAD3.5 与 IQR1.5 作敏感性对照",
        "rating_note": "京东评分可用覆盖 33%%，未达 70%% 目标，不进入推荐权重",
        "key_numbers": json.dumps(key, ensure_ascii=False),
    }
    con.executemany("INSERT INTO meta VALUES (?,?)", list(meta.items()))
    con.commit()

    counts = {t: con.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
              for t in ("items", "quotes", "monthly", "weather", "region", "reco",
                        "pairs", "robust", "outliers", "shops")}
    con.close()
    print("db:", DB, round(os.path.getsize(DB) / 1048576, 2), "MB")
    print(counts)


if __name__ == "__main__":
    main()
