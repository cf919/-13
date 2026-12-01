# -*- coding: utf-8 -*-
"""从 04_数据 生成 web/assets/js/data.js，并重建 standalone.html。

页面（11/26 版 app.js）需要的字段：id, sku, brand, title, variety, grade, craft, pack,
spec, pdd, tb, jd, low, high, spread, anomaly（rating/ship/net/days 保留但页面不用）。
价格单位：元/斤 = 元/500g。
"""
from __future__ import annotations

import json
import os
import re
from statistics import median

import d_core as dc

WEB = os.path.join(dc.PKG, "web")
PACK_CN = {"gift_box": "礼盒", "can": "罐装", "bag": "袋装", "loose": "散茶",
           "未标": "未标", "unknown": "未标"}
CRAFT_CN = {"清香型": "清香型", "浓香型": "浓香型", "陈香型": "陈香型",
            "岩茶（焙火）": "岩茶（焙火）", "焙火": "岩茶（焙火）", "未标": "未标"}
ICON = [(0.0, "☀️"), (2.0, "⛅"), (8.0, "🌧️"), (999.0, "⛈️")]


def rd(p):
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


import csv  # noqa: E402


def js(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return ("%g" % v) if isinstance(v, float) else str(v)
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


PROMO = ("赠", "包邮", "拍", "到手", "券", "折", "特价", "秒杀", "自产自销", "旗舰店", "正品",
         "茶业", "茶叶", "茶行", "茶庄", "礼盒")
KNOWN = ("华祥苑", "八马", "中茶", "天福茗茶", "天福", "吴裕泰", "小罐茶", "武夷星", "曦瓜",
         "日春", "中闽魏氏", "中闽峰州", "戏球", "茶人岭", "张一元", "品品香", "绿雪芽",
         "广诚行", "苏文峰", "绿大师", "万山红", "正宗安溪", "中茶海堤")


def brand_of(title):
    """品牌：已知品牌优先；否则取标题里第一个不带数字/促销词的短词；都没有就给 —。"""
    t = title or ""
    for b in KNOWN:
        if b in t:
            return b
    clean = re.sub(r"[【\[（(][^】\]）)]*[】\]）)]", " ", t)
    for tok in re.split(r"[\s　·|,，、]+", clean):
        tok = tok.strip(" -_/")
        if not (2 <= len(tok) <= 8):
            continue
        if re.search(r"\d", tok) or any(w in tok for w in PROMO):
            continue
        return tok
    return "—"


def main():
    sku = rd(os.path.join(dc.OUT, "SKU净价宽表.csv"))
    net = [r for r in rd(os.path.join(dc.OUT, "净价表.csv")) if r["snapshot_date"] == dc.LATEST]
    monthly = rd(os.path.join(dc.OUT, "月度行情.csv"))
    weather = rd(os.path.join(dc.DATA_IN, "s5_records.csv"))

    price = {}
    for r in net:
        price.setdefault(r["sku_key"], {})[r["platform"]] = float(r["unit_price_500g"])

    items = []
    for s in sku:
        k = s["sku_key"]
        pr = price.get(k, {})
        if not pr:
            continue
        vals = [v for v in pr.values() if v]
        low, high = min(vals), max(vals)
        variety = "武夷岩茶" if s["variety"] == "rock_tea" else ("铁观音" if s["variety"] == "tieguanyin" else s["variety_cn"])
        items.append({
            "id": int(k.split(":")[-1]), "sku": k, "brand": brand_of(s["title"]),
            "title": s["title"][:40], "variety": variety, "grade": s["grade"],
            "craft": CRAFT_CN.get(s["craft"], s["craft"]), "pack": PACK_CN.get(s["pack"], "未标"),
            "spec": dc.fnum(s["spec_g"]), "pdd": pr.get("拼多多"), "tb": pr.get("淘宝"),
            "jd": pr.get("京东"), "low": low, "high": high,
            "spread": round(high / low, 2) if low else 1.0,
            "anomaly": (high / low) >= 1.8 if low else False,
            "net": dc.fnum(s["net_neutral_med"]), "days": int(s["days"]),
        })

    months = [r for r in monthly if r["suspect_unit"] == "0"][-24:]
    mon = [["%s" % r["month"], dc.fnum(r["price_yuan_per_jin"])] for r in months]

    by_reg = {}
    for r in weather:
        if r.get("date") and r.get("temp_min_c") and r.get("temp_max_c"):
            by_reg.setdefault(r["region_id"], []).append(r)
    reg = max(by_reg, key=lambda k: max(x["date"] for x in by_reg[k])) if by_reg else "wuyishan"
    wx = sorted(by_reg.get(reg, []), key=lambda r: r["date"])[-7:]
    wrows = []
    for r in wx:
        p = dc.fnum(r.get("precipitation_mm"), 0.0)
        ic = next(i for lim, i in ICON if p < lim)
        wrows.append([r["date"][5:], ic, round(dc.fnum(r.get("temp_max_c"), 0) or 0),
                      round(dc.fnum(r.get("temp_min_c"), 0) or 0), "%.1f mm" % p])

    # 模型参数：品种中位 × 等级系数（品种内算再平均）× 季节指数
    base = {}
    for vk, vcn in (("tieguanyin", "铁观音"), ("rock_tea", "武夷岩茶")):
        vv = [i for i in items if i["variety"] == vcn]
        if vv:
            base[vcn] = round(median(i["low"] for i in vv), 1)
    coef = {}
    pool = {}
    for vk, vcn in (("tieguanyin", "铁观音"), ("rock_tea", "武夷岩茶")):
        sub = [r for r in net if r["variety"] == vk]
        if len(sub) < 20:
            continue
        vm = median(float(r["unit_price_500g"]) for r in sub)
        for g in ("特级", "一级", "二级", "未标"):
            gg = [float(r["unit_price_500g"]) for r in sub if r["grade"] == g]
            if len(gg) >= 20 and vm:
                pool.setdefault(g, []).append(median(gg) / vm)
    coef = {g: round(sum(v) / len(v), 2) for g, v in pool.items()}
    seas = {"spring": 1.08, "autumn": 1.05, "other": 1.0}
    idx = {r["month"][5:7]: dc.fnum(r["price_yuan_per_jin"]) for r in monthly if r["suspect_unit"] == "0"}
    if idx:
        mm = median(list(idx.values()))
        seas = {"spring": round(idx.get("05", mm) / mm, 2),
                "autumn": round(idx.get("09", mm) / mm, 2),
                "other": round(idx.get("12", mm) / mm, 2)}

    L = []
    L.append("/* 茶链数智 · 数据层（D v6 / 2026-11-17）")
    L.append(" * 由 05_脚本/build_web_data.py 从 04_数据 生成，不要手改。")
    L.append(" * 价格：公开聚合页挂牌参考价（元/斤 = 元/500g），非成交价；")
    L.append(" * 净价：中性情景（佣金/退货/账期/物流为假设）；")
    L.append(" * 气象：GHCND 实况（截至 %s），不是预报；" % (wrows[-1][0] if wrows else "—"))
    L.append(" * CONSUMER_SAMPLE 仍是演示样本，未接真实问卷。 */")
    L.append("")
    L.append("export const MONTHLY = [%s].map(([m,v]) => ({m,v}));" % ",".join(
        "[\"%s\",%s]" % (m, v) for m, v in mon))
    L.append("")
    L.append("export const ITEMS = [")
    for i in items:
        L.append("  { id:%s, sku:%s, brand:%s, title:%s, variety:%s, grade:%s, craft:%s, pack:%s, "
                 "spec:%s, pdd:%s, tb:%s, jd:%s, rating:null, ship:null, low:%s, high:%s, spread:%s, "
                 "anomaly:%s, net:%s, days:%s }," % (
                     i["id"], js(i["sku"]), js(i["brand"]), js(i["title"]), js(i["variety"]),
                     js(i["grade"]), js(i["craft"]), js(i["pack"]), js(i["spec"]),
                     js(i["pdd"]), js(i["tb"]), js(i["jd"]), js(i["low"]), js(i["high"]),
                     js(i["spread"]), js(i["anomaly"]), js(i["net"]), i["days"]))
    L.append("];")
    L.append("")
    L.append('export const REGIONS = ["广东","山东","福建","北京","江浙沪","其他"];')
    L.append('export const CRAFTS = ["清香型","浓香型","岩茶（焙火）","送礼礼盒","口粮散茶"];')
    L.append('export const VARIETIES = ["武夷岩茶","铁观音"];')
    L.append("")
    L.append("export const WEATHER = [")
    for d, ic, hi, lo, rain in wrows:
        L.append('  { d:"%s", ic:"%s", hi:%s, lo:%s, rain:"%s" },' % (d, ic, hi, lo, rain))
    L.append("];")
    L.append("")
    L.append("/* 演示样本：非真实调研，仅用于展示“侧写”效果 */")
    L.append("function seed(n){ let a = n; return () => { a = (a * 9301 + 49297) % 233280; return a / 233280; }; }")
    L.append("const rnd = seed(20261127);")
    L.append("const pick = arr => arr[Math.floor(rnd() * arr.length)];")
    L.append("export const CONSUMER_SAMPLE = Array.from({ length: 42 }, () => ({")
    L.append("  region: pick(REGIONS), variety: pick(VARIETIES),")
    L.append("  budget: Math.round((150 + rnd() * 650) / 10) * 10,")
    L.append("  crafts: [pick(CRAFTS), ...(rnd() > 0.6 ? [pick(CRAFTS)] : [])],")
    L.append('  date: "11 月", demo: true')
    L.append("}));")
    L.append("")
    L.append("export const MODEL = {")
    L.append("  base: %s," % ("{ " + ", ".join('"%s": %s' % (k, v) for k, v in base.items()) + " }"))
    L.append("  grade: %s," % ("{ " + ", ".join('"%s": %s' % (k, v) for k, v in coef.items()) + " }"))
    L.append("  season: %s," % ("{ " + ", ".join('"%s": %s' % (k, v) for k, v in seas.items()) + " }"))
    L.append("  band: 0.06")
    L.append("};")
    L.append("")
    L.append("export const DATA_META = {")
    L.append('  version: "v6/2026-11-17", items: %d, quotes: %d, months: %d,' % (
        len(items), len(net), len(mon)))
    L.append('  price_basis: "公开聚合页挂牌参考价，非成交价",')
    L.append('  fee_basis: "佣金/退货/账期/物流为三档情景假设"')
    L.append("};")

    out = os.path.join(WEB, "assets", "js", "data.js")
    open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("items", len(items), "quotes", len(net), "months", len(mon), "weather", len(wrows))

    # 重建单文件版
    css = open(os.path.join(WEB, "assets", "css", "app.css"), encoding="utf-8").read()
    data = open(out, encoding="utf-8").read()
    app = open(os.path.join(WEB, "assets", "js", "app.js"), encoding="utf-8").read()
    html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()

    def strip(code):
        code = re.sub(r"^\s*import\s+.*?;\s*$", "", code, flags=re.M)
        return re.sub(r"^export\s+", "", code, flags=re.M)

    bundle = "(function(){\n'use strict';\n" + strip(data) + "\n" + strip(app) + "\n})();"
    html = html.replace('<link rel="stylesheet" href="assets/css/app.css" />', "<style>\n" + css + "\n</style>")
    html = re.sub(r'<script type="module" src="assets/js/app.js"></script>',
                  "<script>\n" + bundle + "\n</script>", html)
    html = html.replace("<title>", "<title>[单文件] ")
    open(os.path.join(WEB, "standalone.html"), "w", encoding="utf-8").write(html)
    print("standalone rebuilt", round(os.path.getsize(os.path.join(WEB, "standalone.html")) / 1024), "KB")


if __name__ == "__main__":
    main()
