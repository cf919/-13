# -*- coding: utf-8 -*-
"""茶链数智 · 数据后端（v5，2026-11-17 数据）。

只用 Python 标准库：http.server + sqlite3。
启动：python server.py [port]（默认 8083），浏览器打开 http://127.0.0.1:8083/

静态目录 = 同级的 web/（前端原型）；接口在 /api/*，返回 JSON：
  {"ok": true, "data": ..., "meta": {...}}
所有接口只读，唯写接口是 POST /api/consumers/prefs（本地 SQLite，脱敏聚合）。
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
WEB = os.path.join(PKG, "web")
DB = os.path.join(HERE, "data", "api.db")
LATEST = "2026-11-17"

PLATFORMS = ["淘宝", "京东", "拼多多"]
VARIETY_CN = {"tieguanyin": "铁观音", "rock_tea": "岩茶"}
VARIETY_ALIAS = {"铁观音": "tieguanyin", "tieguanyin": "tieguanyin", "岩茶": "rock_tea",
                 "rock_tea": "rock_tea", "大红袍": "rock_tea", "肉桂": "rock_tea", "水仙": "rock_tea"}


def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def norm_variety(v):
    return VARIETY_ALIAS.get((v or "").strip(), None)


def rows_to_dicts(rows, cols=None):
    return [dict(r) for r in rows]


def q_pairs(o):
    for p in PLATFORMS:
        o.setdefault(p, None)
    return o


class Api:
    """每个线程一条 SQLite 连接（ThreadingHTTPServer 会在新线程里处理请求）。"""

    def __init__(self):
        self._local = threading.local()
        c = sqlite3.connect(DB)
        c.execute("""CREATE TABLE IF NOT EXISTS prefs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            region TEXT, variety TEXT, budget REAL, crafts TEXT)""")
        c.commit()
        vals = [r[0] for r in c.execute(
            "SELECT unit_price_500g FROM quotes WHERE snapshot_date = ? AND unit_price_500g > 0",
            (LATEST,))]
        m = median(vals) if vals else 0
        mad = median([abs(v - m) for v in vals]) if vals else 0
        s = sorted(vals)
        q1 = s[int(len(s) * .25)] if s else 0
        q3 = s[int(len(s) * .75)] if s else 0
        iqr = q3 - q1
        self.thresholds = {
            "median_500g": round(m, 2),
            "median3x": round(3 * m, 2),
            "mad": round(mad, 3),
            "mad_limit_abs": round(3.5 * 1.4826 * mad, 2),
            "iqr_low": round(q1 - 1.5 * iqr, 2),
            "iqr_high": round(q3 + 1.5 * iqr, 2),
            "scope": "全部有效报价（不随筛选变化）",
        }
        c.close()

    @property
    def c(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(DB)
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
        return conn

    # ---------------- 基础 ----------------
    def meta(self):
        m = {r["k"]: r["v"] for r in self.c.execute("SELECT * FROM meta")}
        k = json.loads(m.get("key_numbers", "{}"))
        return {
            "data_version": m.get("data_version"),
            "items": int(m.get("items", 0)), "quotes": int(m.get("quotes", 0)),
            "dates": m.get("dates", "").split(","),
            "price_basis": m.get("price_basis"), "fee_basis": m.get("fee_basis"),
            "region_basis": m.get("region_basis"), "pair_note": m.get("pair_note"),
            "synthetic": m.get("synthetic"),
            "key_numbers": k,
            "endpoints": ["/api/health", "/api/meta", "/api/items", "/api/items/{sku}",
                          "/api/stats", "/api/robust-stats", "/api/outliers", "/api/shops",
                          "/api/history", "/api/weather", "/api/regions",
                          "/api/recommend", "/api/estimate", "/api/pairs/summary", "/api/reco/weights",
                          "/api/consumers/profile", "POST /api/consumers/prefs"],
        }

    # ---------------- 稳健统计 / 异常 / 店铺评分（v6） ----------------
    def robust_stats_v6(self, q):
        rule = q.get("rule") or ("median3x" if q.get("robust", "1") != "0" else "raw")
        if rule not in ("raw", "mad", "iqr", "median3x"):
            rule = "median3x"
        scope = "全部"
        if q.get("platform"):
            scope = "平台:" + q["platform"]
        elif q.get("variety"):
            v = norm_variety(q["variety"])
            if v:
                scope = "品种:" + VARIETY_CN[v]
        elif q.get("grade"):
            scope = "等级:" + q["grade"]
        row = self.c.execute("SELECT * FROM robust WHERE scope = ? AND rule = ?",
                             (scope, rule)).fetchone()
        if not row:
            return {"error": "没有该范围的统计", "scope": scope, "rule": rule}
        d = dict(row)
        d.update({
            "snapshot_date": LATEST, "unit": "元/500g", "price_basis": "挂牌参考价，非成交价",
            "rule_note": {"raw": "原始有效报价", "mad": "MAD 3.5 倍（健壮标准差）",
                          "iqr": "IQR 1.5 倍", "median3x": "全体中位数 3 倍上限"}[rule],
            "thresholds": self.thresholds,
            "platforms": [dict(self.c.execute(
                "SELECT * FROM robust WHERE scope = ? AND rule = ?", ("平台:" + p, rule)).fetchone())
                for p in PLATFORMS
                if self.c.execute("SELECT 1 FROM robust WHERE scope = ? AND rule = ?",
                                  ("平台:" + p, rule)).fetchone()],
        })
        return d

    def outliers(self, q):
        where, args = [], []
        if q.get("anomaly_class") and q["anomaly_class"] != "all":
            where.append("anomaly_class = ?")
            args.append(q["anomaly_class"])
        elif q.get("all") != "1":
            where.append("anomaly_class != '正常'")
        if q.get("platform"):
            where.append("platform = ?")
            args.append(q["platform"])
        if q.get("variety"):
            v = norm_variety(q["variety"])
            if v:
                where.append("variety = ?")
                args.append(v)
        sql = "SELECT * FROM outliers" + (" WHERE " + " AND ".join(where) if where else "")
        total = self.c.execute("SELECT COUNT(*) FROM (%s)" % sql, args).fetchone()[0]
        sql += " ORDER BY unit_price_500g DESC LIMIT ? OFFSET ?"
        limit = min(int(q.get("limit", 50)), 300)
        rows = [dict(r) for r in self.c.execute(sql, args + [limit, int(q.get("offset", 0))])]
        return {"total": total, "limit": limit, "rows": rows,
                "classes": ["价格扰动", "极端报价", "规格存疑"],
                "note": "异常是对报价的提示，不是对商品的判定；不改原始数据"}

    def shops(self, q):
        where, args = [], []
        if q.get("usable") in ("1", 1):
            where.append("usable = 1")
        sql = "SELECT * FROM shops" + (" WHERE " + " AND ".join(where) if where else "")
        rows = [dict(r) for r in self.c.execute(sql + " ORDER BY dsr_mean_10 DESC")]
        usable = sum(1 for r in rows if r["usable"] == 1)
        return {"rows": rows, "n": len(rows), "usable": usable,
                "coverage_pct": round(usable / len(rows) * 100, 1) if rows else 0,
                "target_pct": 70.0,
                "note": "京东四项 10 分制，与淘宝/天猫 5 分制不可混算；覆盖率未达 70%，不进入推荐权重"}

    def health(self):
        n = self.c.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        return {"ok": True, "items": n, "db": os.path.basename(DB)}

    # ---------------- 商品 ----------------
    def items(self, q):
        where, args = [], []
        v = norm_variety(q.get("variety"))
        if v:
            where.append("variety = ?")
            args.append(v)
        if q.get("grade"):
            where.append("grade = ?")
            args.append(q["grade"])
        if q.get("platform"):
            where.append("sku_key IN (SELECT sku_key FROM quotes WHERE platform = ? AND snapshot_date = ?)")
            args.extend([q["platform"], LATEST])
        if q.get("q"):
            where.append("title LIKE ?")
            args.append("%" + q["q"] + "%")
        if q.get("max_price"):
            where.append("price_med <= ?")
            args.append(float(q["max_price"]))
        sql = "SELECT * FROM items"
        if where:
            sql += " WHERE " + " AND ".join(where)
        total = self.c.execute("SELECT COUNT(*) FROM (%s)" % sql, args).fetchone()[0]
        sort = q.get("sort") or "n_quotes"
        if sort not in ("n_quotes", "price_med", "net_neutral", "spread", "days"):
            sort = "n_quotes"
        sql += " ORDER BY %s DESC, sku_key LIMIT ? OFFSET ?" % sort
        limit = min(int(q.get("limit", 50)), 200)
        offset = int(q.get("offset", 0))
        rows = [self._item_with_quotes(r) for r in self.c.execute(sql, args + [limit, offset])]
        return {"total": total, "limit": limit, "offset": offset, "items": rows}

    def item(self, sku):
        r = self.c.execute("SELECT * FROM items WHERE sku_key = ?", (sku,)).fetchone()
        if not r:
            return None
        return self._item_with_quotes(r)

    def _item_with_quotes(self, r):
        d = dict(r)
        qs = self.c.execute("SELECT platform, list_price, unit_price_500g, net_neutral, net_opt, "
                            "net_cons, spec_g, pack, url FROM quotes WHERE sku_key = ? AND snapshot_date = ?",
                            (d["sku_key"], LATEST)).fetchall()
        prices = {p: None for p in PLATFORMS}
        nets = {p: None for p in PLATFORMS}
        urls = {}
        for x in qs:
            prices[x["platform"]] = x["unit_price_500g"]
            nets[x["platform"]] = x["net_neutral"]
            urls[x["platform"]] = x["url"]
        d["prices"] = prices
        d["net_prices"] = nets
        d["urls"] = urls
        d["platform_n"] = sum(1 for v in prices.values() if v)
        return d

    # ---------------- 统计 ----------------
    def stats(self, q):
        where = ["snapshot_date = ?"]
        args = [LATEST]
        v = norm_variety(q.get("variety"))
        if v:
            where.append("variety = ?")
            args.append(v)
        if q.get("grade"):
            where.append("grade = ?")
            args.append(q["grade"])
        if q.get("platform"):
            where.append("platform = ?")
            args.append(q["platform"])
        sql = ("SELECT platform, COUNT(*) n, AVG(unit_price_500g) avg_u, AVG(net_neutral) avg_n, "
               "MIN(unit_price_500g) min_u, MAX(unit_price_500g) max_u FROM quotes WHERE "
               + " AND ".join(where) + " GROUP BY platform")
        out = []
        for r in self.c.execute(sql, args):
            units = [x[0] for x in self.c.execute(
                "SELECT unit_price_500g FROM quotes WHERE " + " AND ".join(where) + " AND platform = ?",
                args + [r["platform"]])]
            nets = [x[0] for x in self.c.execute(
                "SELECT net_neutral FROM quotes WHERE " + " AND ".join(where) + " AND platform = ?",
                args + [r["platform"]])]
            out.append({"platform": r["platform"], "n": r["n"],
                        "median_unit": round(median(units), 2) if units else None,
                        "median_net": round(median(nets), 2) if nets else None,
                        "min_unit": round(r["min_u"], 2), "max_unit": round(r["max_u"], 2),
                        "neg": sum(1 for x in nets if x < 0)})
        # 同款价差
        spreads = [x[0] for x in self.c.execute(
            "SELECT spread FROM items WHERE spread IS NOT NULL AND spread > 1")]
        return {"platforms": out, "n_quotes": sum(x["n"] for x in out),
                "spread_median": round(median(spreads), 2) if spreads else None,
                "spread_ge_1_8": sum(1 for s in spreads if s >= 1.8),
                "note": "中位数为元/500g；净价为中性情景，费用为假设"}

    def robust_stats(self, q):
        """Latest snapshot; fixed threshold over all platforms before any filters."""
        import math
        allrows = [dict(x) for x in self.c.execute(
            "SELECT sku_key, platform, variety, grade, unit_price_500g FROM quotes WHERE snapshot_date = ?", (LATEST,))]
        allrows = [r for r in allrows if isinstance(r['unit_price_500g'], (int, float))
                   and math.isfinite(r['unit_price_500g']) and r['unit_price_500g'] > 0]
        if not allrows:
            return {'snapshot_date': LATEST, 'threshold': None, 'n_valid': 0, 'n_kept': 0, 'n_excluded': 0, 'mean': None, 'median': None, 'platforms': []}
        threshold = 3 * median([r['unit_price_500g'] for r in allrows])
        variety = norm_variety(q.get('variety')) if q.get('variety') else None
        rows = [r for r in allrows if (not q.get('variety') or r['variety'] == variety)
                and (not q.get('platform') or r['platform'] == q['platform'])
                and (not q.get('grade') or r['grade'] == q['grade'])]
        robust = q.get('robust', '1') != '0'
        def summary(rs):
            vals=[r['unit_price_500g'] for r in rs if not robust or r['unit_price_500g'] <= threshold]
            return {'n_valid':len(rs),'n_kept':len(vals),'n_excluded':len(rs)-len(vals),
                    'mean':round(sum(vals)/len(vals),2) if vals else None,
                    'median':round(median(vals),2) if vals else None}
        result=summary(rows)
        result.update({'snapshot_date':LATEST,'threshold':threshold,'threshold_scope':'全部有效报价',
                       'rule':'中位数3倍上限' if robust else '原始有效报价',
                       'unit':'元/500g','price_basis':'挂牌参考价，非成交价',
                       'platforms':[dict(platform=p, **summary([r for r in rows if r['platform']==p])) for p in PLATFORMS]})
        return result

    # ---------------- 行情 ----------------
    def history(self, q):
        limit = min(int(q.get("months", 24)), 120)
        rows = [dict(r) for r in self.c.execute(
            "SELECT * FROM monthly ORDER BY month DESC LIMIT ?", (limit,))]
        rows.reverse()
        return {"months": len(rows), "series": rows,
                "note": "协会口径产地月均价（元/斤），含全部品类；10 月单价存疑已标记 suspect_unit"}

    def weather(self, q):
        region = q.get("region") or "anxi"
        n = min(int(q.get("days", 7)), 30)
        rows = [dict(r) for r in self.c.execute(
            "SELECT * FROM weather WHERE region_id = ? AND temp_min IS NOT NULL AND temp_max IS NOT NULL "
            "ORDER BY date DESC LIMIT ?", (region, n))]
        if not rows:
            rows = [dict(r) for r in self.c.execute(
                "SELECT * FROM weather WHERE region_id = ? ORDER BY date DESC LIMIT ?", (region, n))]
        rows.reverse()
        return {"region": region, "days": len(rows), "series": rows,
                "as_of": rows[-1]["date"] if rows else None,
                "note": "气象实况（GHCND 站点），不是预报"}

    def regions(self, q):
        v = norm_variety(q.get("variety"))
        sql = "SELECT * FROM region" + (" WHERE variety = ?" if v else "") + " ORDER BY pi_score DESC"
        rows = [dict(r) for r in self.c.execute(sql, (v,) if v else ())]
        return {"rows": rows, "note": "先验指数：方案行业说法 80% + 新闻提及 20%，非实测需求"}

    def recommend(self, q):
        where, args = [], []
        if q.get("profile"):
            where.append("profile = ?")
            args.append(q["profile"])
        else:
            where.append("profile = 'P1_小户茶农'")
        v = norm_variety(q.get("variety"))
        if v:
            where.append("variety = ?")
            args.append(v)
        if q.get("grade"):
            where.append("grade = ?")
            args.append(q["grade"])
        rows = [dict(r) for r in self.c.execute(
            "SELECT * FROM reco WHERE " + " AND ".join(where) + " ORDER BY variety, grade, rank", args)]
        return {"rows": rows,
                "note": "净价 45/区域 15/回款 15/门槛 15/稳定 10；稳定不可测给中性 60 分"}

    def pairs(self):
        r = self.c.execute("SELECT COUNT(*) n, SUM(pass) p, SUM(in_7day) w FROM pairs").fetchone()
        return {"pairs": r["n"], "passed": r["p"], "in_7day": r["w"],
                "note": "配对来自 2026-11-13 全量抓取；7 日序列只覆盖其中 57 个 SKU"}

    # ---------------- 个性化推荐权重 ----------------
    def reco_weights(self):
        p = os.path.join(PKG, "04_数据", "推荐权重_推荐.json")
        if not os.path.exists(p):
            return {"error": "缺少 推荐权重_推荐.json"}
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    # ---------------- 估价 ----------------
    def estimate(self, q):
        v = norm_variety(q.get("variety")) or "tieguanyin"
        grade = q.get("grade") or ""
        spec = float(q.get("spec_g") or 500)
        quantity = float(q.get("quantity_jin") or 500)
        season = q.get("season") or "other"

        def sample(grade_filter):
            w = ["snapshot_date = ?", "variety = ?"]
            a = [LATEST, v]
            if grade_filter:
                w.append("grade = ?")
                a.append(grade_filter)
            return [x[0] for x in self.c.execute(
                "SELECT unit_price_500g FROM quotes WHERE " + " AND ".join(w), a)], a, w

        units, a, w = sample(grade)
        used_grade = grade
        if len(units) < 10:
            units, a, w = sample("")
            used_grade = "全部等级"
        if not units:
            return {"error": "没有该品种的挂牌价"}
        units.sort()
        base = median(units)
        p25 = units[max(0, int(len(units) * .25) - 1)]
        p75 = units[min(len(units) - 1, int(len(units) * .75))]

        # 季节系数：用月均价季节指数
        idx = {r["month"][5:7]: r["price"] for r in self.c.execute(
            "SELECT month, price FROM monthly WHERE suspect_unit = 0")}
        allp = list(idx.values())
        season_map = {"spring": "05", "autumn": "09", "other": "12"}
        m = season_map.get(season, "12")
        factor = 1.0
        if idx and allp:
            factor = idx.get(m, median(allp)) / median(allp)

        mid = base * factor
        out_platforms = []
        for p in PLATFORMS:
            net = [x[0] for x in self.c.execute(
                "SELECT net_neutral FROM quotes WHERE " + " AND ".join(w) + " AND platform = ?",
                a + [p])]
            n = len(net)
            out_platforms.append({
                "platform": p, "n": n,
                "price_per_500g": round(median(net) / 0.78, 2) if n else None,
                "net_neutral": round(median(net), 2) if n else None,
                "pay_days": {"淘宝": 15, "京东": 30, "拼多多": 7}[p],
            })
        total_unit = quantity * 500 / spec
        return {
            "input": {"variety": v, "variety_cn": VARIETY_CN[v], "grade": grade or "未标",
                      "grade_used": used_grade, "spec_g": spec, "quantity_jin": quantity, "season": season},
            "reference_price_per_500g": {"low": round(mid * 0.94, 2), "mid": round(mid, 2),
                                         "high": round(mid * 1.06, 2)},
            "range_p25_p75": [round(p25, 2), round(p75, 2)],
            "season_factor": round(factor, 3),
            "sample": len(units),
            "platforms": out_platforms,
            "income_estimate": {
                "unit_500g": round(total_unit, 1),
                "gross": round(mid * total_unit, 0),
                "note": "按参考价中位 × 折算 500g 单位数估算，未扣费用；到手价见 net_neutral",
            },
            "method": "同款挂牌价中位 × 季节系数（月均价季节指数）",
            "disclaimer": "参考价，不构成交易承诺；挂牌价来自公开聚合页，非成交价",
        }

    # ---------------- 消费者偏好 ----------------
    def prefs_get(self):
        n = self.c.execute("SELECT COUNT(*) FROM prefs").fetchone()[0]
        if not n:
            return {"n": 0, "regions": [], "varieties": [], "budget": None,
                    "note": "还没有真实填写记录；前端示例样本是演示数据，不要当作调研结论"}
        regions = [dict(r) for r in self.c.execute(
            "SELECT region, COUNT(*) n FROM prefs GROUP BY region ORDER BY n DESC")]
        varieties = [dict(r) for r in self.c.execute(
            "SELECT variety, COUNT(*) n FROM prefs GROUP BY variety ORDER BY n DESC")]
        budget = self.c.execute("SELECT AVG(budget) FROM prefs").fetchone()[0]
        return {"n": n, "regions": regions, "varieties": varieties,
                "budget": round(budget, 0) if budget else None}

    def prefs_post(self, body):
        self.c.execute("INSERT INTO prefs (region, variety, budget, crafts) VALUES (?,?,?,?)",
                       (body.get("region"), body.get("variety"), body.get("budget"),
                        json.dumps(body.get("crafts", []), ensure_ascii=False)))
        self.c.commit()
        return {"saved": True, "n": self.c.execute("SELECT COUNT(*) FROM prefs").fetchone()[0]}


API = None


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=WEB, **kw)

    def log_message(self, fmt, *args):
        sys.stdout.write("  %s\n" % (fmt % args))

    def end_headers(self):
        # 原型阶段禁缓存：改完 assets/js 刷新即可生效
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        super().end_headers()


    def _json(self, obj, code=200):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        try:
            parsed = urllib.parse.urlparse(self.path)
            if not parsed.path.startswith("/api/"):
                return super().do_GET()
            q = dict(urllib.parse.parse_qsl(parsed.query))
            path = parsed.path.rstrip("/")
            api = API
            if path == "/api/health":
                return self._json({"ok": True, "data": api.health()})
            if path == "/api/meta":
                return self._json({"ok": True, "data": api.meta()})
            if path == "/api/items":
                return self._json({"ok": True, "data": api.items(q)})
            if path.startswith("/api/items/"):
                d = api.item(urllib.parse.unquote(path.split("/api/items/")[1]))
                return self._json({"ok": bool(d), "data": d}, 200 if d else 404)
            if path == "/api/robust-stats":
                return self._json({"ok": True, "data": api.robust_stats_v6(q)})
            if path == "/api/outliers":
                return self._json({"ok": True, "data": api.outliers(q)})
            if path == "/api/shops":
                return self._json({"ok": True, "data": api.shops(q)})
            if path == "/api/stats":
                return self._json({"ok": True, "data": api.stats(q)})
            if path == "/api/history":
                return self._json({"ok": True, "data": api.history(q)})
            if path == "/api/weather":
                return self._json({"ok": True, "data": api.weather(q)})
            if path == "/api/regions":
                return self._json({"ok": True, "data": api.regions(q)})
            if path == "/api/recommend":
                return self._json({"ok": True, "data": api.recommend(q)})
            if path == "/api/estimate":
                return self._json({"ok": True, "data": api.estimate(q)})
            if path == "/api/pairs/summary":
                return self._json({"ok": True, "data": api.pairs()})
            if path == "/api/reco/weights":
                return self._json({"ok": True, "data": api.reco_weights()})
            if path == "/api/consumers/profile":
                return self._json({"ok": True, "data": api.prefs_get()})
            return self._json({"ok": False, "error": "unknown endpoint", "path": path}, 404)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            sys.stderr.flush()
            return self._json({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, 500)

    def do_POST(self):
        try:
            parsed = urllib.parse.urlparse(self.path)
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            if parsed.path.rstrip("/") == "/api/consumers/prefs":
                return self._json({"ok": True, "data": API.prefs_post(body)})
            return self._json({"ok": False, "error": "unknown endpoint"}, 404)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            sys.stderr.flush()
            return self._json({"ok": False, "error": "%s: %s" % (type(e).__name__, e)}, 500)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()


def main():
    global API
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8083
    if not os.path.exists(DB):
        raise SystemExit("找不到 %s，先运行 python build_db.py" % DB)
    API = Api()
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("=" * 56)
    print("  茶链数智 · 后端 v5（2026-11-17 数据）")
    print("  前端：%s" % WEB)
    print("  接口：http://127.0.0.1:%d/api/meta" % port)
    print("  页面：http://127.0.0.1:%d/" % port)
    print("  停止：Ctrl + C")
    print("=" * 56)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
