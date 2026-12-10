# -*- coding: utf-8 -*-
"""把《天猫商品信息.docx》的 76 条记录接成平台口径的报价行。

背景：
- 2026-12-10 起渠道口径由「淘宝 / 京东 / 拼多多」改为「淘宝 / 天猫 / 京东」。
- 天猫数据来自 B6 严格一一匹配的 76 条商品页记录（75 条 2026-12-05 采集 + 1 条 2026-11-24 人工核验）。
- 净价口径沿用平台既有三档情景模型，天猫参数见 TMALL_SCENARIO，全部为假设值，源站未公开。

产出：
- data/source/d/天猫商品信息_20261205.csv  原始 76 条（可追溯）
- data/source/d/净价表.csv                 去掉拼多多、并入天猫后的新表
- data/source/d/_archive/                  原表归档（可回滚）
"""
from __future__ import annotations

import csv
import json
import re
import shutil
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SRC_D = BASE / "data" / "source" / "d"
ARCHIVE = SRC_D / "_archive"
RAW_JSON = Path(r"D:\数据采集大作业\_incoming\tmall76.json")

FUND_RATE = 0.045
PACK_COST = {"gift_box": 10.2, "can": 4.8, "bag": 1.1, "loose": 1.1, "未标": 1.1}
# 天猫三档情景：佣金+退货、账期、单均物流（元/单）
TMALL_SCENARIO = {
    "乐观": {"fee": 0.04, "return": 0.03, "pay": 7, "logistics": 3.0},
    "中性": {"fee": 0.06, "return": 0.08, "pay": 15, "logistics": 5.0},
    "保守": {"fee": 0.09, "return": 0.15, "pay": 30, "logistics": 8.0},
}
VARIETY_MAP = {
    "铁观音": ("tieguanyin", "铁观音"),
    "武夷岩茶": ("rock_tea", "岩茶"),
    "绿茶": ("other", "绿茶"),
    "红茶": ("other", "红茶"),
    "黑茶": ("other", "黑茶"),
    "其他茶类": ("other", "其他茶"),
}
SPEC_ASSUMED = 500.0


def parse_spec(text: str) -> tuple[float, bool]:
    """返回 (克重, 是否为假设值)。"""
    t = (text or "").replace(" ", "")
    if not t or t in ("未标注", "无", "-"):
        return SPEC_ASSUMED, True
    m = re.match(r"^(\d+(?:\.\d+)?)(?:g|克|G)$", t)
    if m:
        return float(m.group(1)), False
    m = re.match(r"^(\d+(?:\.\d+)?)(?:kg|千克|KG)$", t)
    if m:
        return float(m.group(1)) * 1000, False
    m = re.match(r"^(\d+(?:\.\d+)?)(?:斤)$", t)
    if m:
        return float(m.group(1)) * 500, False
    m = re.match(r"^(\d+(?:\.\d+)?)(?:g|克|G|kg)×(\d+)$", t)
    if m:
        per = float(m.group(1)) * (1000 if "k" in t.lower() else 1)
        return per * float(m.group(2)), False
    m = re.search(r"(\d+(?:\.\d+)?)(?:斤)、(?:(\d+(?:\.\d+)?)(?:g|克))", t)
    if m:
        return float(m.group(1)) * 500, False
    m = re.search(r"(\d+(?:\.\d+)?)(?:g|克)", t)
    if m:
        return float(m.group(1)), False
    return SPEC_ASSUMED, True


def parse_grade(title: str) -> str:
    for g in ("特级", "一级", "二级", "三级"):
        if g in title:
            return g
    return "未标"


def parse_craft(title: str) -> str:
    if "焙火" in title or "炭焙" in title or "碳培" in title or "柴烧" in title:
        return "焙火"
    if "浓香" in title:
        return "浓香型"
    if "清香" in title:
        return "清香型"
    return "未标"


def parse_pack(title: str) -> str:
    if "礼盒" in title or "盒装" in title or "礼装" in title:
        return "gift_box"
    if "罐" in title:
        return "can"
    if "袋" in title or "小包装" in title or "独立包" in title:
        return "bag"
    if "散装" in title or "散茶" in title:
        return "loose"
    return "未标"


def money(s: str) -> float:
    return float((s or "0").replace(",", "").replace("元", "").strip())


def tier_of(score_text: str, title: str) -> tuple[str, str, float | None]:
    """返回 (档位, 评分状态, DSR 10 分制)。"""
    s = (score_text or "").strip()
    if not s or s == "无评分":
        tier = "官方" if "官方旗舰店" in title else "杂牌"
        return tier, "无评分", None
    v = float(s)
    dsr = round(v * 2, 2)
    if v > 4:
        return "高分", "可用", dsr
    if v < 4:
        return "低分", "可用", dsr
    return "4分", "可用", dsr


def net_of(unit: float, spec: float, pack: str, sc: dict) -> tuple[float, float, float, float, float]:
    pack_cost = PACK_COST[pack] * (500.0 / spec)
    logistics = sc["logistics"] * (500.0 / spec)
    fee_cny = unit * (sc["fee"] + sc["return"])
    capital = unit * sc["pay"] / 365.0 * FUND_RATE
    net = unit - fee_cny - pack_cost - logistics - capital
    return round(net, 2), round(fee_cny, 2), round(pack_cost, 2), round(logistics, 2), round(capital, 3)


def main() -> None:
    rows = json.loads(RAW_JSON.read_text(encoding="utf-8"))
    header, data = rows[0], rows[1:]
    assert header[0] == "序号" and len(data) == 76, (header, len(data))

    ARCHIVE.mkdir(parents=True, exist_ok=True)
    raw_csv = SRC_D / "天猫商品信息_20261205.csv"
    with raw_csv.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerows(rows)

    net_csv = SRC_D / "净价表.csv"
    if not (ARCHIVE / "净价表_含拼多多_原始.csv").exists():
        shutil.copy2(net_csv, ARCHIVE / "净价表_含拼多多_原始.csv")
    with net_csv.open(encoding="utf-8-sig", newline="") as fh:
        r = csv.DictReader(fh)
        fields = list(r.fieldnames or [])
        old = list(r)

    kept = [x for x in old if x["platform"] != "拼多多"]
    dropped = len(old) - len(kept)

    tmall = []
    for rec in data:
        idx, pid, platform, title, cat, spec_text, price_text, date_src, score_text = rec[:9]
        date = date_src.split("\n")[0].strip()
        spec, assumed = parse_spec(spec_text)
        price = money(price_text)
        unit = round(price / spec * 500.0, 2)
        pack = parse_pack(title)
        variety, variety_raw = VARIETY_MAP.get(cat, ("other", cat or "其他茶"))
        nets = {}
        detail = {}
        for name, sc in TMALL_SCENARIO.items():
            n, fee, pk, lg, cap = net_of(unit, spec, pack, sc)
            nets[name] = n
            detail[name] = (fee, pk, lg, cap)
        tier, status, dsr = tier_of(score_text, title)
        # 异常判定：规格为假设值 → 规格存疑；单价越界 → 极端报价
        if unit >= 3000 or unit <= 8:
            anomaly = "极端报价"
        elif assumed:
            anomaly = "规格存疑"
        else:
            anomaly = "正常"
        mid = TMALL_SCENARIO["中性"]
        fee, pk, lg, cap = detail["中性"]
        tmall.append({
            "sku_key": f"tmall:{pid}",
            "platform": "天猫",
            "snapshot_date": date,
            "title": title,
            "variety": variety,
            "variety_raw": variety_raw,
            "grade": parse_grade(title),
            "craft": parse_craft(title),
            "pack": pack,
            "pack_row": pack,
            "spec_g": f"{spec:.1f}",
            "list_price": f"{price:.2f}",
            "unit_price_500g": f"{unit:.2f}",
            "url": f"https://detail.tmall.com/item.htm?id={pid}",
            "trace_id": f"TMALL|{date}|id={pid}|天猫",
            "freshness_flag": "fresh_7d",
            "net_乐观": f"{nets['乐观']:.2f}",
            "net_中性": f"{nets['中性']:.2f}",
            "net_保守": f"{nets['保守']:.2f}",
            "commission_cny": f"{fee:.2f}",
            "pack_cost_500g": f"{pk:.2f}",
            "logistics_cny": f"{lg:.2f}",
            "capital_cny": f"{cap:.3f}",
            "cost_breakdown": json.dumps(
                {"佣金退货": round(fee, 2), "包装": round(pk, 2),
                 "物流": round(lg, 2), "资金": round(cap, 3)}, ensure_ascii=False),
            "pay_days_used": str(mid["pay"]),
            "commission_rate_used": f"{mid['fee']:.2f}",
            "return_rate_used": f"{mid['return']:.2f}",
            "logistics_used": f"{mid['logistics']:.1f}",
            "net_negative": "1" if nets["中性"] < 0 else "0",
            "scenario_note": "费率/账期/物流为三档情景假设，源站未公开；天猫佣金按 6%+8% 中性档假设",
            "u": f"{unit:.2f}",
            "net": f"{nets['中性']:.2f}",
            "spec": f"{spec:.1f}",
            "robust_keep": "1",
            "anomaly_class": anomaly,
            "shop_rating_status": status,
            "shop_dsr_mean_10": "" if dsr is None else f"{dsr:.2f}",
            "shop_tier": tier,
            "sales_n": "", "sales_n_display": "", "sales_n_basis": "",
            "sales_n_source": "", "sales_n_captured_at": "",
            "reviews_n": "", "reviews_n_display": "", "reviews_n_basis": "",
            "reviews_n_source": "", "reviews_n_captured_at": "",
        })

    out = kept + tmall
    with net_csv.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)

    print(f"删除拼多多 {dropped} 行；天猫写入 {len(tmall)} 行；合并后 {len(out)} 行")
    print("天猫快照:", sorted({x['snapshot_date'] for x in tmall}))
    print("天猫档位:", {t: sum(1 for x in tmall if x['shop_tier'] == t) for t in ("官方", "高分", "4分", "低分", "杂牌")})
    print("天猫异常:", {c: sum(1 for x in tmall if x['anomaly_class'] == c) for c in ("正常", "规格存疑", "极端报价")})
    import statistics as st
    units = [float(x["unit_price_500g"]) for x in tmall]
    nets = [float(x["net_中性"]) for x in tmall]
    print(f"天猫单价中位 {st.median(units):.2f}；净价中位 {st.median(nets):.2f}；负净价 {sum(1 for n in nets if n < 0)} 条")


if __name__ == "__main__":
    main()
