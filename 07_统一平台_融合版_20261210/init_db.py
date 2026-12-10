import argparse
import csv
import json
import os
import sqlite3

from config import DB_PATH, SOURCE_D, SOURCE_E


def rd(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def f(v, d=None):
    try:
        s = str(v).strip()
        return float(s) if s not in ("", "None", "nan", "NaN") else d
    except (TypeError, ValueError):
        return d


def i(v, d=None):
    num = f(v)
    return int(num) if num is not None else d


def t(v, d=None):
    s = (v if v is not None else "").strip()
    return s if s not in ("None", "nan") else d


F, I, T = f, i, t

SCHEMA = """
DROP VIEW IF EXISTS channel_prices;
DROP VIEW IF EXISTS net_prices;
DROP VIEW IF EXISTS features;
DROP VIEW IF EXISTS anomalies;
DROP VIEW IF EXISTS monthly_index;
DROP TABLE IF EXISTS quotes;
DROP TABLE IF EXISTS items;
DROP TABLE IF EXISTS outliers;
DROP TABLE IF EXISTS shops;
DROP TABLE IF EXISTS robust;
DROP TABLE IF EXISTS monthly;
DROP TABLE IF EXISTS daily;
DROP TABLE IF EXISTS region_prior;
DROP TABLE IF EXISTS reco;
DROP TABLE IF EXISTS feasible;
DROP TABLE IF EXISTS reco_weights;
DROP TABLE IF EXISTS pairs;
DROP TABLE IF EXISTS wide_865;
DROP TABLE IF EXISTS season;
DROP TABLE IF EXISTS poi;
DROP TABLE IF EXISTS regions;
DROP TABLE IF EXISTS news_monthly;
DROP TABLE IF EXISTS kb_docs;
DROP TABLE IF EXISTS kb_chunks;
DROP TABLE IF EXISTS agent_logs;
DROP TABLE IF EXISTS prefs;
DROP TABLE IF EXISTS weather_daily;
DROP TABLE IF EXISTS tea_region;
DROP TABLE IF EXISTS region_media;
DROP TABLE IF EXISTS meta;

CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);

CREATE TABLE quotes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sku_key TEXT NOT NULL, platform TEXT NOT NULL, snapshot_date TEXT NOT NULL,
  title TEXT, variety TEXT, variety_raw TEXT, grade TEXT, craft TEXT, pack TEXT, pack_row TEXT,
  spec_g REAL, list_price REAL, unit_price_500g REAL, url TEXT, trace_id TEXT,
  freshness_flag TEXT,
  net_opt REAL, net_neutral REAL, net_cons REAL,
  commission_cny REAL, pack_cost_500g REAL, logistics_cny REAL, capital_cny REAL,
  cost_breakdown TEXT, pay_days_used REAL, commission_rate_used REAL,
  return_rate_used REAL, logistics_used REAL, net_negative INTEGER, scenario_note TEXT,
  u REAL, net REAL, spec REAL, robust_keep INTEGER, anomaly_class TEXT,
  shop_rating_status TEXT, shop_dsr_mean_10 REAL, shop_tier TEXT,
  sales_n REAL, sales_n_display TEXT, sales_n_basis TEXT,
  sales_n_source TEXT, sales_n_captured_at TEXT,
  reviews_n REAL, reviews_n_display TEXT, reviews_n_basis TEXT,
  reviews_n_source TEXT, reviews_n_captured_at TEXT,
  is_latest INTEGER DEFAULT 0  -- 各平台自己的最新快照标记（平台采集日不同：淘宝/京东 11-17、天猫 12-05）
);
CREATE INDEX idx_q_sku ON quotes(sku_key);
CREATE INDEX idx_q_date ON quotes(snapshot_date);
CREATE INDEX idx_q_plat ON quotes(platform, snapshot_date);
CREATE INDEX idx_q_anom ON quotes(anomaly_class);

CREATE TABLE items (
  sku_key TEXT PRIMARY KEY, title TEXT, variety TEXT, variety_cn TEXT, grade TEXT,
  craft TEXT, pack TEXT, spec_g REAL, platform_n INTEGER, platforms TEXT,
  price_min REAL, price_max REAL, price_med REAL, spread REAL,
  net_opt REAL, net_neutral REAL, net_cons REAL,
  best_platform TEXT, net_best REAL, net_worst REAL, days INTEGER, n_quotes INTEGER,
  price_first REAL, price_last REAL, price_change_pct REAL, url TEXT, negative INTEGER
);

CREATE TABLE outliers (
  sku_key TEXT, platform TEXT, variety TEXT, grade TEXT, pack TEXT, spec_g REAL,
  unit_price_500g REAL, net_neutral REAL, snapshot_date TEXT, anomaly_class TEXT,
  rule TEXT, note TEXT, robust_keep INTEGER
);
CREATE INDEX idx_o_sku ON outliers(sku_key);
CREATE INDEX idx_o_class ON outliers(anomaly_class);

CREATE TABLE shops (
  sku_key TEXT PRIMARY KEY, title TEXT, unit_price_500g REAL, match_status TEXT,
  rating_status TEXT, dsr_mean_10 REAL, dsr_n INTEGER, evidence TEXT, usable INTEGER,
  shop_tier TEXT
);

CREATE TABLE robust (
  scope TEXT, rule TEXT, n_valid INTEGER, n_kept INTEGER, n_excluded INTEGER,
  excluded_pct REAL, mean REAL, median REAL, PRIMARY KEY (scope, rule)
);

CREATE TABLE monthly (
  month TEXT PRIMARY KEY, price REAL, index_value REAL, volume_ton REAL,
  suspect_unit INTEGER
);

CREATE TABLE daily (
  date TEXT, platform TEXT, n INTEGER, skus INTEGER, unit_median REAL,
  net_median REAL, net_p10 REAL, net_p90 REAL, neg_pct REAL,
  PRIMARY KEY (date, platform)
);

CREATE TABLE region_prior (
  province TEXT, variety TEXT, variety_cn TEXT, prior REAL, prior_source TEXT,
  news_n INTEGER, news_share_pct REAL, pi_score REAL, confidence TEXT,
  usable_for_reco INTEGER, logistics_delta_cny REAL, PRIMARY KEY (province, variety)
);

CREATE TABLE reco (
  profile TEXT, variety TEXT, variety_cn TEXT, grade TEXT, rank INTEGER, platform TEXT,
  province TEXT, state TEXT, total_score REAL, net_neutral_500g REAL, income_500jin REAL,
  region_pi REAL, region_confidence TEXT, pay_days INTEGER, n_quotes INTEGER,
  same_channel INTEGER, reason TEXT, need_prep TEXT, shop_quality_available INTEGER,
  shop_quality_note TEXT, PRIMARY KEY (profile, variety, grade, rank)
);

CREATE TABLE feasible (
  profile TEXT, variety TEXT, variety_cn TEXT, grade TEXT, platform TEXT, province TEXT,
  state TEXT, n_quotes INTEGER, net_neutral_500g REAL, logistics_delta REAL,
  net_score REAL, region_score REAL, region_confidence TEXT, payback_score REAL,
  pay_days INTEGER, barrier_score REAL, stability_score REAL, total_score REAL,
  income_500jin REAL, need_prep TEXT,
  PRIMARY KEY (profile, variety, grade, platform, province)
);

CREATE TABLE reco_weights (
  scheme TEXT PRIMARY KEY, w_cat REAL, w_price REAL, w_taste REAL, w_shop REAL,
  hard_filter INTEGER, legacy_def INTEGER, price_hit6 REAL, rank1_hit REAL,
  purity6 REAL, taste_hit6 REAL, avg_gap REAL, coverage REAL, stability REAL,
  tie_profile_pct REAL
);

CREATE TABLE pairs (
  pair_id TEXT PRIMARY KEY, sku_key TEXT, variety TEXT, spec_g REAL, platform_hi TEXT,
  platform_lo TEXT, price_hi REAL, price_lo REAL, spread REAL, in_7day_set INTEGER,
  spec_equal INTEGER, price_positive INTEGER, in_1113_table INTEGER,
  price_table_matches INTEGER, pass INTEGER
);

CREATE TABLE season (
  month INTEGER PRIMARY KEY, seasonal_index REAL, mean_price REAL, n_years INTEGER
);

CREATE TABLE poi (
  record_key TEXT PRIMARY KEY, poi_id TEXT, name TEXT, region_id TEXT, region_name TEXT,
  longitude REAL, latitude REAL, poi_type TEXT, tags TEXT, tea_relevance TEXT,
  provider TEXT, license TEXT, source_url TEXT
);
CREATE INDEX idx_poi_region ON poi(region_id);

CREATE TABLE regions (
  region_id TEXT PRIMARY KEY, region_name TEXT, poi_count INTEGER, tea_poi_count INTEGER,
  longitude REAL, latitude REAL
);

CREATE TABLE news_monthly (
  month TEXT, region TEXT, news_n REAL, news_neg_n REAL, news_sent_mean REAL,
  news_production_n REAL, news_weather_disaster_n REAL, news_policy_n REAL,
  news_trade_price_n REAL, news_culture_tourism_n REAL,
  PRIMARY KEY (month, region)
);

CREATE TABLE kb_docs (
  doc_id TEXT PRIMARY KEY, title TEXT, source_path TEXT, chunk_n INTEGER
);
CREATE TABLE kb_chunks (
  chunk_id TEXT PRIMARY KEY, doc_id TEXT, doc_title TEXT, section TEXT,
  content TEXT, source_path TEXT
);
CREATE INDEX idx_kb_doc ON kb_chunks(doc_id);

CREATE TABLE agent_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, question TEXT,
  intent TEXT, tools TEXT, answer TEXT, steps_json TEXT, elapsed_ms REAL
);

CREATE TABLE prefs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  region TEXT, variety TEXT, budget REAL, crafts TEXT
);

-- E2：两县每日天气（B3 采集，Open-Meteo 模型日值，非气象站实测）
CREATE TABLE weather_daily (
  date TEXT, region TEXT, region_name TEXT, latitude REAL, longitude REAL,
  timezone TEXT, weather_code INTEGER, temperature_max_c REAL, temperature_min_c REAL,
  precipitation_mm REAL, rain_mm REAL, precipitation_hours REAL,
  wind_speed_max_kmh REAL, wind_gusts_max_kmh REAL, shortwave_radiation_mj_m2 REAL,
  et0_mm REAL, source TEXT, data_type TEXT, collected_at_utc TEXT, source_url TEXT,
  PRIMARY KEY (date, region)
);

-- E3：8 个产区点与图片素材（图片未到位时 region_media 为空，前端显示占位）
CREATE TABLE tea_region (
  id TEXT PRIMARY KEY, name TEXT, city TEXT, county TEXT, level TEXT,
  latitude REAL, longitude REAL, tea_types TEXT, intro TEXT,
  cover_img TEXT, source_url TEXT
);
CREATE TABLE region_media (
  id INTEGER PRIMARY KEY AUTOINCREMENT, region_id TEXT, path TEXT, caption TEXT,
  credit TEXT, license TEXT, sort INTEGER,
  source_url TEXT  -- E3 补图：图片原始页面，用于注明来源可追溯
);

CREATE VIEW channel_prices AS
SELECT q.sku_key, q.platform, '公开聚合页' AS channel_type, q.snapshot_date,
       q.title,
       CASE q.variety WHEN 'tieguanyin' THEN '铁观音'
                      WHEN 'rock_tea' THEN '岩茶' ELSE '其他茶' END AS variety,
       CASE q.variety WHEN 'tieguanyin' THEN 'tieguanyin'
                      WHEN 'rock_tea' THEN 'rock_tea' ELSE 'other' END AS variety_code,
       q.grade, q.craft, q.pack, q.spec_g, q.list_price, q.unit_price_500g,
       q.net_neutral,
       NULL AS original_price, NULL AS sales_30d, q.sales_n AS sales_n,
       q.sales_n_display AS sales_n_display, q.sales_n_basis AS sales_n_basis,
       q.sales_n_source AS sales_n_source, q.sales_n_captured_at AS sales_n_captured_at,
       q.reviews_n AS reviews_n, q.reviews_n_display AS reviews_n_display,
       q.reviews_n_basis AS reviews_n_basis, q.reviews_n_source AS reviews_n_source,
       q.reviews_n_captured_at AS reviews_n_captured_at,
       NULL AS rating, NULL AS rating_count,
       NULL AS region_province, q.commission_rate_used AS commission_rate,
       q.pay_days_used AS pay_days, q.logistics_used AS logistics_cost,
       NULL AS barrier, q.freshness_flag, NULL AS source_age_days, q.url,
       q.anomaly_class, q.shop_rating_status, q.shop_dsr_mean_10, q.shop_tier,
       q.is_latest
FROM quotes q;

CREATE VIEW net_prices AS
SELECT q.sku_key, q.platform, q.snapshot_date, q.title, q.pack, q.spec_g, q.list_price,
       q.unit_price_500g,
       q.net_opt AS net_optimistic, q.net_neutral, q.net_cons AS net_conservative,
       q.pack_cost_500g AS pack_cost, q.cost_breakdown,
       q.commission_cny, q.pack_cost_500g, q.logistics_cny, q.capital_cny,
       q.pay_days_used, q.commission_rate_used, q.is_latest,
       COALESCE(q.scenario_note, '') AS assumption_note
FROM quotes q;

CREATE VIEW features AS
SELECT i.sku_key, i.title, i.variety, i.grade, i.craft, i.pack, i.spec_g,
       i.price_min, i.price_max, i.price_med, i.spread, i.net_neutral AS net_neutral_med,
       COALESCE(w.news_n, 0) AS news_n, w.news_neg_n, w.news_sent_mean,
       i.n_quotes, i.days
FROM items i
LEFT JOIN (
  SELECT sku_key, AVG(news_n) AS news_n, AVG(news_neg_n) AS news_neg_n,
         AVG(news_sent_mean) AS news_sent_mean
  FROM wide_865 GROUP BY sku_key
) w ON w.sku_key = i.sku_key;

CREATE VIEW anomalies AS
SELECT o.sku_key, it.title, o.variety,
       GROUP_CONCAT(DISTINCT o.platform) AS platforms,
       MIN(o.unit_price_500g) AS price_min, MAX(o.unit_price_500g) AS price_max,
       ROUND((MIN(o.unit_price_500g) + MAX(o.unit_price_500g)) / 2.0, 2) AS price_med,
       ROUND(MAX(o.unit_price_500g) / MIN(o.unit_price_500g), 2) AS spread,
       GROUP_CONCAT(DISTINCT o.anomaly_class) AS rules,
       o.anomaly_class,
       CASE o.anomaly_class WHEN '极端报价' THEN 3 WHEN '规格存疑' THEN 2 ELSE 1 END AS severity,
       GROUP_CONCAT(DISTINCT o.note) AS evidence,
       MAX(o.rule) AS rules_detail,
       MAX(it.url) AS url, MAX(o.grade) AS grade, MAX(o.pack) AS pack,
       MAX(o.spec_g) AS spec_g, COUNT(DISTINCT o.platform) AS platform_n,
       MAX(o.robust_keep) AS robust_keep
FROM outliers o LEFT JOIN items it ON it.sku_key = o.sku_key
WHERE o.anomaly_class <> '正常'
GROUP BY o.sku_key, o.anomaly_class;

CREATE VIEW monthly_index AS
SELECT month AS month_key, index_value, volume_ton,
       price AS avg_price_yuan_per_jin, suspect_unit
FROM monthly;
"""

QUOTE_COLS = [
    ("sku_key", "sku_key", T), ("platform", "platform", T), ("snapshot_date", "snapshot_date", T),
    ("title", "title", T), ("variety", "variety", T), ("variety_raw", "variety_raw", T),
    ("grade", "grade", T), ("craft", "craft", T), ("pack", "pack", T), ("pack_row", "pack_row", T),
    ("spec_g", "spec_g", F), ("list_price", "list_price", F),
    ("unit_price_500g", "unit_price_500g", F), ("url", "url", T), ("trace_id", "trace_id", T),
    ("freshness_flag", "freshness_flag", T),
    ("net_opt", "net_乐观", F), ("net_neutral", "net_中性", F), ("net_cons", "net_保守", F),
    ("commission_cny", "commission_cny", F), ("pack_cost_500g", "pack_cost_500g", F),
    ("logistics_cny", "logistics_cny", F), ("capital_cny", "capital_cny", F),
    ("cost_breakdown", "cost_breakdown", T), ("pay_days_used", "pay_days_used", F),
    ("commission_rate_used", "commission_rate_used", F),
    ("return_rate_used", "return_rate_used", F), ("logistics_used", "logistics_used", F),
    ("net_negative", "net_negative", I), ("scenario_note", "scenario_note", T),
    ("u", "u", F), ("net", "net", F), ("spec", "spec", F), ("robust_keep", "robust_keep", I),
    ("anomaly_class", "anomaly_class", T), ("shop_rating_status", "shop_rating_status", T),
    ("shop_dsr_mean_10", "shop_dsr_mean_10", F), ("shop_tier", "shop_tier", T),
    ("sales_n", "sales_n", F), ("sales_n_display", "sales_n_display", T),
    ("sales_n_basis", "sales_n_basis", T), ("sales_n_source", "sales_source", T),
    ("sales_n_captured_at", "captured_at", T),
    ("reviews_n", "reviews_n", F), ("reviews_n_display", "reviews_display", T),
    ("reviews_n_basis", "reviews_n_basis", T), ("reviews_n_source", "sales_source", T),
    ("reviews_n_captured_at", "captured_at", T),
]

ITEM_COLS = [
    ("sku_key", "sku_key", T), ("title", "title", T), ("variety", "variety", T),
    ("variety_cn", "variety_cn", T), ("grade", "grade", T), ("craft", "craft", T),
    ("pack", "pack", T), ("spec_g", "spec_g", F), ("platform_n", "platform_n", I),
    ("platforms", "platforms", T), ("price_min", "price_min", F), ("price_max", "price_max", F),
    ("price_med", "price_med", F), ("spread", "spread", F),
    ("net_opt", "net_opt_med", F), ("net_neutral", "net_neutral_med", F),
    ("net_cons", "net_cons_med", F), ("best_platform", "net_best_platform", T),
    ("net_best", "net_best", F), ("net_worst", "net_worst", F), ("days", "days", I),
    ("n_quotes", "n_quotes", I), ("price_first", "price_first", F), ("price_last", "price_last", F),
    ("price_change_pct", "price_change_pct", F), ("url", "url", T), ("negative", "negative", I),
]

TABLES = {
    "outliers": ("异常分类.csv", [
        ("sku_key", "sku_key", T), ("platform", "platform", T), ("variety", "variety", T),
        ("grade", "grade", T), ("pack", "pack", T), ("spec_g", "spec_g", F),
        ("unit_price_500g", "unit_price_500g", F), ("net_neutral", "net_neutral", F),
        ("snapshot_date", "snapshot_date", T), ("anomaly_class", "anomaly_class", T),
        ("rule", "rule", T), ("note", "note", T), ("robust_keep", "robust_keep", I),
    ]),
    "shops": ("店铺评分可用性.csv", [
        ("sku_key", "sku_key", T), ("title", "title", T),
        ("unit_price_500g", "unit_price_500g", F), ("match_status", "match_status", T),
        ("rating_status", "rating_status", T), ("dsr_mean_10", "dsr_mean_10", F),
        ("dsr_n", "dsr_n", I), ("evidence", "evidence", T), ("usable", "usable", I),
        ("shop_tier", "shop_tier", T),
    ]),
    "robust": ("稳健统计.csv", [
        ("scope", "scope", T), ("rule", "rule", T), ("n_valid", "n_valid", I),
        ("n_kept", "n_kept", I), ("n_excluded", "n_excluded", I),
        ("excluded_pct", "excluded_pct", F), ("mean", "mean", F), ("median", "median", F),
    ]),
    "monthly": ("月度行情.csv", [
        ("month", "month", T), ("price", "price_yuan_per_jin", F),
        ("index_value", "index_value", F), ("volume_ton", "volume_ton", F),
        ("suspect_unit", "suspect_unit", I),
    ]),
    "daily": ("日汇总.csv", [
        ("date", "date", T), ("platform", "platform", T), ("n", "n", I), ("skus", "skus", I),
        ("unit_median", "unit_median", F), ("net_median", "net_median", F),
        ("net_p10", "net_p10", F), ("net_p90", "net_p90", F), ("neg_pct", "neg_pct", F),
    ]),
    "region_prior": ("区域先验.csv", [
        ("province", "province", T), ("variety", "variety", T), ("variety_cn", "variety_cn", T),
        ("prior", "prior", F), ("prior_source", "prior_source", T), ("news_n", "news_n", I),
        ("news_share_pct", "news_share_pct", F), ("pi_score", "pi_score", F),
        ("confidence", "confidence", T), ("usable_for_reco", "usable_for_reco", I),
        ("logistics_delta_cny", "logistics_delta_cny", F),
    ]),
    "reco": ("推荐Top3.csv", [
        ("profile", "profile", T), ("variety", "variety", T), ("variety_cn", "variety_cn", T),
        ("grade", "grade", T), ("rank", "rank", I), ("platform", "platform", T),
        ("province", "province", T), ("state", "state", T), ("total_score", "total_score", F),
        ("net_neutral_500g", "net_neutral_500g", F), ("income_500jin", "income_500jin", F),
        ("region_pi", "region_pi", F), ("region_confidence", "region_confidence", T),
        ("pay_days", "pay_days", I), ("n_quotes", "n_quotes", I),
        ("same_channel", "same_channel", I), ("reason", "reason", T), ("need_prep", "need_prep", T),
        ("shop_quality_available", "shop_quality_available", I),
        ("shop_quality_note", "shop_quality_note", T),
    ]),
    "feasible": ("可行集打分.csv", [
        ("profile", "profile", T), ("variety", "variety", T), ("variety_cn", "variety_cn", T),
        ("grade", "grade", T), ("platform", "platform", T), ("province", "province", T),
        ("state", "state", T), ("n_quotes", "n_quotes", I),
        ("net_neutral_500g", "net_neutral_500g", F), ("logistics_delta", "logistics_delta", F),
        ("net_score", "net_score", F), ("region_score", "region_score", F),
        ("region_confidence", "region_confidence", T), ("payback_score", "payback_score", F),
        ("pay_days", "pay_days", I), ("barrier_score", "barrier_score", F),
        ("stability_score", "stability_score", F), ("total_score", "total_score", F),
        ("income_500jin", "income_500jin", F), ("need_prep", "need_prep", T),
    ]),
    "reco_weights": ("推荐权重评估.csv", [
        ("scheme", "scheme", T), ("w_cat", "w_cat", F), ("w_price", "w_price", F),
        ("w_taste", "w_taste", F), ("w_shop", "w_shop", F), ("hard_filter", "hard_filter", I),
        ("legacy_def", "legacy_def", I), ("price_hit6", "price_hit6", F),
        ("rank1_hit", "rank1_hit", F), ("purity6", "purity6", F), ("taste_hit6", "taste_hit6", F),
        ("avg_gap", "avg_gap", F), ("coverage", "coverage", F), ("stability", "stability", F),
        ("tie_profile_pct", "tie_profile_pct", F),
    ]),
    "pairs": ("配对质检.csv", [
        ("pair_id", "pair_id", T), ("sku_key", "sku_key", T), ("variety", "variety", T),
        ("spec_g", "spec_g", F), ("platform_hi", "platform_hi", T),
        ("platform_lo", "platform_lo", T), ("price_hi", "price_hi", F),
        ("price_lo", "price_lo", F), ("spread", "spread", F),
        ("in_7day_set", "in_7day_set", I), ("spec_equal", "spec_equal", I),
        ("price_positive", "price_positive", I), ("in_1113_table", "in_1113_table", I),
        ("price_table_matches", "price_table_matches", I), ("pass", "pass", I),
    ]),
    "poi": ("s8_poi.csv", [
        ("record_key", "record_key", T), ("poi_id", "poi_id", T), ("name", "name", T),
        ("region_id", "region_id", T), ("region_name", "region_name", T),
        ("longitude", "longitude_wgs84", F), ("latitude", "latitude_wgs84", F),
        ("poi_type", "poi_type", T), ("tags", "tags", T), ("tea_relevance", "tea_relevance", T),
        ("provider", "provider", T), ("license", "license", T), ("source_url", "source_url", T),
    ]),
    "news_monthly": ("monthly_text_features.csv", [
        ("month", "month", T), ("region", "region", T), ("news_n", "news_n", F),
        ("news_neg_n", "news_neg_n", F), ("news_sent_mean", "news_sent_mean", F),
        ("news_production_n", "news_production_n", F),
        ("news_weather_disaster_n", "news_weather_disaster_n", F),
        ("news_policy_n", "news_policy_n", F), ("news_trade_price_n", "news_trade_price_n", F),
        ("news_culture_tourism_n", "news_culture_tourism_n", F),
    ]),
}

# E3：8 个产区点（县/区级）；图片与简介来源未到位时 cover_img 留空
TEA_REGION_COLS = [
    ("id", "id", T), ("name", "name", T), ("city", "city", T), ("county", "county", T),
    ("level", "level", T), ("latitude", "latitude", F), ("longitude", "longitude", F),
    ("tea_types", "tea_types", T), ("intro", "intro", T),
    ("cover_img", "cover_img", T), ("source_url", "source_url", T),
]
# E3：产区图片（CC BY-SA，credit/license 必须随图展示）
REGION_MEDIA_COLS = [
    ("id", "id", I), ("region_id", "region_id", T), ("path", "path", T),
    ("caption", "caption", T), ("credit", "credit", T), ("license", "license", T),
    ("sort", "sort", I), ("source_url", "source_url", T),
]
# E2：Open-Meteo 日值（B3 采集），字段与 B 的 weather_daily.csv 一致
WEATHER_COLS = [
    ("date", "date", T), ("region", "region", T), ("region_name", "region_name", T),
    ("latitude", "latitude", F), ("longitude", "longitude", F), ("timezone", "timezone", T),
    ("weather_code", "weather_code", I),
    ("temperature_max_c", "temperature_max_c", F),
    ("temperature_min_c", "temperature_min_c", F),
    ("precipitation_mm", "precipitation_mm", F), ("rain_mm", "rain_mm", F),
    ("precipitation_hours", "precipitation_hours", F),
    ("wind_speed_max_kmh", "wind_speed_max_kmh", F),
    ("wind_gusts_max_kmh", "wind_gusts_max_kmh", F),
    ("shortwave_radiation_mj_m2", "shortwave_radiation_mj_m2", F), ("et0_mm", "et0_mm", F),
    ("source", "source", T), ("data_type", "data_type", T),
    ("collected_at_utc", "collected_at_utc", T), ("source_url", "source_url", T),
]


def load_mapped(con, table, path, cols):
    rows = rd(path)
    names = [c[0] for c in cols]
    sql = "INSERT INTO %s (%s) VALUES (%s)" % (table, ",".join(names), ",".join("?" * len(names)))
    con.executemany(sql, [[conv(r.get(src)) for _, src, conv in cols] for r in rows])
    return len(rows)


def load_auto(con, table, path):
    rows = rd(path)
    if not rows:
        return 0
    cols = list(rows[0].keys())
    con.execute('CREATE TABLE %s (%s)' % (table, ",".join('"%s"' % c for c in cols)))
    sql = 'INSERT INTO %s (%s) VALUES (%s)' % (
        table, ",".join('"%s"' % c for c in cols), ",".join("?" * len(cols)))
    con.executemany(sql, [[v for v in r.values()] for r in rows])
    return len(rows)


def build_regions(con):
    rows = con.execute(
        "SELECT region_id, region_name, COUNT(*) n, "
        "SUM(CASE WHEN tea_relevance IN ('explicit_tea_category','tea_name_match') THEN 1 ELSE 0 END) tea, "
        "AVG(longitude), AVG(latitude) FROM poi GROUP BY region_id, region_name"
    ).fetchall()
    con.executemany(
        "INSERT INTO regions VALUES (?,?,?,?,?,?)",
        [(r[0], r[1], r[2], r[3], round(r[4], 6), round(r[5], 6)) for r in rows],
    )
    return len(rows)


def main(force=False):
    if DB_PATH.exists() and not force:
        print("数据库已存在：%s（加 --force 重建）" % DB_PATH)
        return
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)

    counts = {}
    counts["quotes"] = load_mapped(con, "quotes", SOURCE_D / "净价表.csv", QUOTE_COLS)
    # 平台采集日不同：淘宝/京东 2026-11-17、天猫 2026-12-05。按平台各自取最新，避免跨日混算。
    # “最新”按 (平台, SKU) 取，不按平台采集日取：
    # 天猫 75 条在 2026-12-05、1 条在 2026-11-24，按采集日会漏掉后者，使该 SKU 从比价表消失。
    con.execute("UPDATE quotes SET is_latest = CASE WHEN snapshot_date = "
                "(SELECT MAX(snapshot_date) FROM quotes q2 "
                " WHERE q2.platform = quotes.platform AND q2.sku_key = quotes.sku_key) "
                "THEN 1 ELSE 0 END")
    con.commit()
    counts["items"] = load_mapped(con, "items", SOURCE_D / "SKU净价宽表.csv", ITEM_COLS)
    for table, (fname, cols) in TABLES.items():
        counts[table] = load_mapped(con, table, SOURCE_E / fname if fname == "s8_poi.csv"
                                    else SOURCE_E / fname if fname == "monthly_text_features.csv"
                                    else SOURCE_D / fname, cols)
    counts["wide_865"] = load_auto(con, "wide_865", SOURCE_D / "宽表_865.csv")

    season = json.load(open(SOURCE_D / "季节指数.json", encoding="utf-8"))
    for row in season.get("seasonal", []):
        con.execute("INSERT OR REPLACE INTO season VALUES (?,?,?,?)",
                    (i(row.get("month")), f(row.get("seasonal_index")),
                     f(row.get("mean_price")), i(row.get("n_years"))))

    counts["regions"] = build_regions(con)
    counts["tea_region"] = load_mapped(
        con, "tea_region", SOURCE_E / "tea_regions.csv", TEA_REGION_COLS)
    media_path = SOURCE_E / "region_media.csv"
    counts["region_media"] = (
        load_mapped(con, "region_media", media_path, REGION_MEDIA_COLS)
        if media_path.exists() else 0)
    weather_path = SOURCE_D.parent / "b" / "weather_daily.csv"
    counts["weather_daily"] = (
        load_mapped(con, "weather_daily", weather_path, WEATHER_COLS)
        if weather_path.exists() else 0)

    key = json.load(open(SOURCE_D / "key_numbers.json", encoding="utf-8"))
    weights = json.load(open(SOURCE_D / "推荐权重_推荐.json", encoding="utf-8"))
    latest = con.execute(
        "SELECT snapshot_date FROM quotes GROUP BY snapshot_date "
        "ORDER BY COUNT(*) DESC, snapshot_date DESC LIMIT 1").fetchone()[0]
    latest_by_platform = {}
    for _p, _d in con.execute(
            "SELECT platform, MAX(snapshot_date) FROM quotes GROUP BY platform").fetchall():
        latest_by_platform[_p] = _d
    usable = con.execute("SELECT COUNT(*) FROM shops WHERE usable = 1").fetchone()[0]
    shop_n = con.execute("SELECT COUNT(*) FROM shops").fetchone()[0]
    # 评分覆盖率分平台入库：京东核验表比例不能代表全平台
    rating_cov = {}
    for plat, n, rated in con.execute(
        "SELECT platform, COUNT(*), SUM(CASE WHEN shop_dsr_mean_10 IS NOT NULL THEN 1 ELSE 0 END) "
        "FROM quotes WHERE is_latest = 1 GROUP BY platform"
    ).fetchall():
        rating_cov[plat] = (int(n or 0), int(rated or 0))
    eff = [(p, rating_cov[p]) for p in ("淘宝", "天猫", "京东") if p in rating_cov]
    eff_n = sum(x[1][0] for x in eff)
    eff_rated = sum(x[1][1] for x in eff)
    all_n = sum(v[0] for v in rating_cov.values())
    all_rated = sum(v[1] for v in rating_cov.values())

    def _pct(num, den):
        return "%.1f" % (num / den * 100) if den else "0.0"

    meta = {
        "data_version": "v8 / 2026-11-17（主快照·淘宝京东七日序列 + 天猫 2026-12-05 单日样本；12-10 渠道切换）",
        "package": "07_统一平台_融合版_20261210",
        "platforms": "淘宝 / 天猫 / 京东（2026-12-10 起，拼多多已下线）",
        "latest_snapshot": latest,
        "snapshot_by_platform": json.dumps(latest_by_platform, ensure_ascii=False),
        "quotes_all": str(counts["quotes"]),
        "quotes_latest": str(con.execute(
            "SELECT COUNT(*) FROM quotes WHERE is_latest = 1").fetchone()[0]),
        "items": str(counts["items"]),
        "price_basis": "公开聚合页挂牌参考价，非成交价",
        "fee_basis": "佣金/退货/账期/物流为三档情景假设，源站未公开",
        "region_basis": "省份字段覆盖率 0，区域为先验指数，不参与定价",
        "fund_rate": "0.045",
        "robust_rule": "默认中位3倍（648.81 元/500g）；MAD3.5 与 IQR1.5 作敏感性对照",
        "rating_note": "京东+天猫核验表 %d/%d = %s%%（未达 70%% 门槛，推荐权重保守回退为 0）；"
                       "淘宝 %s%%、天猫 %s%%、京东 %s%%；三平台合计 %s%%"
                       % (usable, shop_n, _pct(usable, shop_n),
                          _pct(*reversed(rating_cov.get("淘宝", (0, 0)))),
                          _pct(*reversed(rating_cov.get("天猫", (0, 0)))),
                          _pct(*reversed(rating_cov.get("京东", (0, 0)))),
                          _pct(eff_rated, eff_n)),
        "shop_coverage_pct": "%.1f" % (usable / shop_n * 100 if shop_n else 0),
        "rating_coverage_tb_pct": _pct(*reversed(rating_cov.get("淘宝", (0, 0)))),
        "rating_coverage_jd_pct": _pct(*reversed(rating_cov.get("京东", (0, 0)))),
        "rating_coverage_tmall_pct": _pct(*reversed(rating_cov.get("天猫", (0, 0)))),
        "rating_coverage_effective_pct": _pct(eff_rated, eff_n),
        "rating_coverage_all_pct": _pct(all_rated, all_n),
        "rating_scope_note": "评分覆盖率按平台分别统计；有效平台为淘宝+天猫+京东（各平台最新快照）；"
                             "天猫评分来自 B6 一一匹配的商品页，未采集店铺为 0 行",
        "synthetic": "consumer prefs 由前端本地收集；无真实问卷样本",
        "key_numbers": json.dumps(key, ensure_ascii=False),
        "consumer_weights": json.dumps(weights, ensure_ascii=False),
        "season": json.dumps(season, ensure_ascii=False),
        "pairs_note": "%d 组配对来自 2026-11-13 全量抓取（已剔除拼多多同款），其中 %d 组在 7 日序列内"
                      % (con.execute("SELECT COUNT(*) FROM pairs").fetchone()[0],
                         con.execute("SELECT COUNT(*) FROM pairs WHERE in_7day_set = 1").fetchone()[0]),
    }
    con.executemany("INSERT INTO meta VALUES (?,?)", list(meta.items()))
    con.commit()

    from services import rag
    kb_info = rag.index_knowledge_base(con)
    counts["kb_chunks"] = kb_info.get("chunks", 0) if kb_info.get("status") == "built" else con.execute(
        "SELECT COUNT(*) FROM kb_chunks").fetchone()[0]

    print("db:", DB_PATH, round(os.path.getsize(DB_PATH) / 1048576, 2), "MB")
    for k, v in counts.items():
        print("  %-14s %6d" % (k, v))
    for label, sql in (("最新快照报价", "SELECT COUNT(*) FROM quotes WHERE is_latest = 1"),
                       ("最新快照 SKU", "SELECT COUNT(DISTINCT sku_key) FROM quotes WHERE is_latest = 1"),
                       ("三类异常", "SELECT COUNT(*) FROM outliers WHERE anomaly_class != '正常'")):
        print("  %-14s %6d" % (label, con.execute(sql).fetchone()[0]))
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    main(force=args.force)
