import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
SOURCE = ROOT / "outputs" / "01a1542a-7244-7601-928a-489fef0b7592"
SCORE_EVIDENCE = ROOT / "work" / "tea-platform-b1" / "outputs" / "b6" / "detail.json"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def clean_name(name):
    name = str(name or "").strip().rstrip(">＞ ")
    name = re.sub(r"\s+", "", name)
    return name


def normalize_score(value):
    if value in (None, "", "无", "无评分"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def score_status(text, score):
    if score is not None:
        return "有评分"
    if re.search(r"暂无评分|无评分|未评分", text):
        return "截图显示无评分"
    return "截图未识别到数值"


def score_tier(name, score):
    """Apply the requested B6 labels to a score or an unrated store."""
    if score is not None:
        if score > 4:
            return "高分"
        if score < 4:
            return "低分"
        return "4分"
    if "官方旗舰店" in str(name or ""):
        return "官方"
    return "杂牌"


def get_old30_rows():
    ocr_rows = read_json(SOURCE / "filled_screenshots_ocr_2026-11-30.json")
    ws = load_workbook(SOURCE / "待补评分商品截图填写表_2026-11-30.xlsx", data_only=True).active
    output = []
    for entry in ocr_rows:
        excel_row = int(re.search(r"(\d+)", entry["file"]).group(1))
        text_parts = [x["text"].strip() for x in entry.get("ocr", [])]
        text = " | ".join(text_parts)
        if not re.search(r"天猫|天貓|tmall", text, re.I):
            continue
        candidates = [
            x.rstrip(">＞") for x in text_parts
            if len(x) <= 50 and any(s in x for s in ("店", "专卖", "旗舰", "直营", "茶庄"))
        ]
        store = max(candidates, key=len) if candidates else (text_parts[0] if text_parts else "")
        match = re.search(r"(?<!\d)([45]\.\d)(?!\d)", text)
        score = normalize_score(match.group(1)) if match else None
        product_id = ws.cell(excel_row, 3).value
        output.append({
            "店铺名称": clean_name(store),
            "平台": "天猫",
            "店铺评分（5分制）": score,
            "评分档位": score_tier(store, score),
            "来源批次": "待补评分商品截图填写表（2026-11-30）",
            "核验日期": "2026-11-30",
            "商品SKU/ID": str(product_id or ""),
            "截图行号": str(excel_row),
            "截图文件": entry["file"],
            "OCR依据": text,
            "截图结果": score_status(text, score),
        })
    return output


def get_old25_rows():
    data = read_json(SOURCE / "taobao_rating_ocr_2026-11-25.json")
    output = []
    for x in data:
        platform = str(x.get("platform", ""))
        if not re.search(r"天猫|天貓|tmall", platform, re.I):
            continue
        score = normalize_score(x.get("score"))
        output.append({
            "店铺名称": clean_name(x.get("shop_name")),
            "平台": "天猫",
            "店铺评分（5分制）": score,
            "评分档位": score_tier(x.get("shop_name"), score),
            "来源批次": "淘宝新采集555条评分截图表识别记录（2026-11-25）",
            "核验日期": "2026-11-25",
            "商品SKU/ID": str(x.get("product_id", "")),
            "截图行号": str(x.get("row", "")),
            "截图文件": "原始评分截图OCR记录",
            "OCR依据": str(x.get("ocr_text", "")),
            "截图结果": "有评分" if score is not None else str(x.get("status", "截图未识别到数值")),
        })
    return output


def get_current_rows():
    detail = read_json(SCORE_EVIDENCE)
    source_ocr = read_json(SOURCE / "B6_tmall_ocr.json")
    ocr_by_row = defaultdict(list)
    for item in source_ocr:
        ocr_by_row[str(item.get("row", ""))].append(item)
    output = []
    for row in detail["rows"]:
        sku, title, store, kind, raw_score, tier, image_row = row
        score = normalize_score(raw_score)
        candidates = ocr_by_row.get(str(image_row), [])
        candidates = [
            item for item in candidates
            if re.search(r"天猫|天貓|tmall", " ".join(o["text"] for o in item.get("ocr", [])), re.I)
        ] or candidates
        def candidate_rank(item):
            texts = [o["text"] for o in item.get("ocr", [])]
            joined = " ".join(texts)
            points = 0
            if clean_name(store) and any(clean_name(store) in clean_name(t) for t in texts):
                points += 10
            if score is not None and re.search(rf"(?<!\d){score:.1f}(?!\d)", joined):
                points += 5
            return points
        evidence = max(candidates, key=candidate_rank) if candidates else None
        evidence_text = " | ".join(o["text"] for o in evidence.get("ocr", [])) if evidence else ""
        output.append({
            "店铺名称": clean_name(store),
            "平台": "天猫",
            "店铺评分（5分制）": score,
            "评分档位": score_tier(store, score),
            "来源批次": "B1/B4人工店铺评分及销量评价截图表（2026-12-04）",
            "核验日期": "2026-12-04",
            "商品SKU/ID": str(sku),
            "截图行号": str(image_row),
            "截图文件": evidence.get("file", f"店铺评分截图第{image_row}行") if evidence else f"店铺评分截图第{image_row}行",
            "OCR依据": evidence_text,
            "截图结果": "有评分" if score is not None else "截图未识别到数值",
        })
    return output


def write_csv(path, headers, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def style_sheet(ws, widths, freeze="A2"):
    ws.freeze_panes = freeze
    ws.auto_filter.ref = ws.dimensions
    header_fill = PatternFill("solid", fgColor="17365D")
    thin = Side(style="thin", color="D9E2F3")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = Border(bottom=thin)
    ws.row_dimensions[1].height = 32
    for col, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = Font(name="Microsoft YaHei", size=10, color="1F1F1F")
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        ws.row_dimensions[row[0].row].height = 30


def main():
    observations = get_old25_rows() + get_old30_rows() + get_current_rows()
    observations = [r for r in observations if r["店铺名称"]]
    observations.sort(key=lambda x: (x["店铺名称"], x["核验日期"], x["来源批次"], x["商品SKU/ID"]))

    by_store = defaultdict(list)
    for row in observations:
        if row["店铺名称"]:
            by_store[row["店铺名称"]].append(row)

    summary = []
    for name, records in sorted(by_store.items(), key=lambda kv: kv[0]):
        records.sort(key=lambda x: (x["核验日期"], x["来源批次"]), reverse=True)
        latest = records[0]
        scored_records = [r for r in records if r["店铺评分（5分制）"] is not None]
        adopted = scored_records[0] if scored_records else latest
        adopted_score = adopted["店铺评分（5分制）"]
        adopted_tier = score_tier(name, adopted_score)
        scores = [r["店铺评分（5分制）"] for r in scored_records]
        dates = sorted({r["核验日期"] for r in records})
        summary.append({
            "平台": "天猫",
            "店铺名称": name,
            "采用评分（5分制）": adopted_score,
            "评分档位": adopted_tier,
            "评分来源日期": adopted["核验日期"] if adopted_score is not None else "",
            "评分来源批次": adopted["来源批次"] if adopted_score is not None else "",
            "最近核验日期": latest["核验日期"],
            "最近核验来源": latest["来源批次"],
            "最近截图结果": latest["截图结果"],
            "出现商品数": len(records),
            "可识别评分记录数": len(scores),
            "历史评分范围": (f"{min(scores):.1f}–{max(scores):.1f}" if scores else ""),
            "核验日期范围": f"{dates[0]} 至 {dates[-1]}",
            "代表SKU/ID": latest["商品SKU/ID"],
            "截图行号": latest["截图行号"],
            "截图文件": latest["截图文件"],
        })

    by_source = defaultdict(list)
    for row in observations:
        by_source[row["核验日期"]].append(row)
    stats = {
        "说明": "天猫平台按店铺评分截图中的‘天猫/天貓/Tmall’字样确认；记录以店铺名去重，截图观察保留在明细。未要求凑满原拼多多数量。",
        "来源批次统计": [
            {"核验日期": d, "天猫截图记录数": len(rs), "识别到店铺名记录数": sum(bool(r["店铺名称"]) for r in rs), "有数值评分记录数": sum(r["店铺评分（5分制）"] is not None for r in rs), "独立店铺数": len({r["店铺名称"] for r in rs if r["店铺名称"]})}
            for d, rs in sorted(by_source.items())
        ],
        "天猫截图观察总数": len(observations),
        "天猫独立店铺数": len(summary),
        "独立店铺评分分类": dict(Counter(r["评分档位"] for r in summary)),
        "输入工作簿记录": {
            "B1/B4_2026-12-04": 314,
            "待补评分截图_2026-11-30": 250,
            "淘宝新采集评分截图_2026-11-25": 555,
        },
        "平台纳入原则": "仅纳入截图或人工整理记录明确标记天猫的平台记录。",
        "去重原则": "店铺名去除首尾空格与截图识别的末尾箭头后精确去重；详情页链接未纳入，避免保留已失效商品链接。",
        "评分档位原则": "按本次任务口径：5分制评分 >4 为高分，<4 为低分；恰好 4 分单列为 4分；无评分或截图未识别到评分标为杂牌；无评分且店名含‘官方旗舰店’标为官方。",
    }

    summary_fields = list(summary[0].keys()) if summary else []
    detail_fields = ["平台", "店铺名称", "店铺评分（5分制）", "评分档位", "核验日期", "来源批次", "商品SKU/ID", "截图行号", "截图文件", "截图结果", "OCR依据"]
    write_csv(OUT / "天猫店铺核验表_B6.csv", summary_fields, summary)
    write_csv(OUT / "天猫核验截图明细_B6.csv", detail_fields, observations)
    (OUT / "B6统计.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "B6_口径说明.md").write_text(
        "# B6 天猫店铺核验说明\n\n"
        "本交付将原拼多多核验平台替换为天猫，按用户确认的截图标识规则识别平台。纳入 B1/B4 2026-12-04、待补评分截图 2026-11-30、淘宝新采集评分截图 2026-11-25 三批资料中有明确天猫标识且能读出店名的记录；不为达到原拼多多 147 条数量而补造记录。\n\n"
        "店铺核验表按店铺名去重，采用该店铺最近日期的评分；截图明细保留全部识别到的天猫观测、来源批次、SKU/ID、截图行号和 OCR 依据。原商品链接不放入交付表，避免携带已失效链接。未识别到数值的记录保留空评分。\n\n"
        "评分标签按本次任务口径：5 分制评分大于 4 为高分，小于 4 为低分；恰好 4 分单列为 4分；无评分或截图未识别到评分标为杂牌；无评分且店名含‘官方旗舰店’标为官方。当前数据中无恰好 4 分记录。\n",
        encoding="utf-8",
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "店铺核验"
    ws.append(summary_fields)
    for r in summary:
        ws.append([r.get(k, "") for k in summary_fields])
    style_sheet(ws, [12, 32, 15, 13, 15, 42, 15, 42, 15, 42, 20, 13, 15, 18, 25, 22, 12, 30])
    detail = wb.create_sheet("截图明细")
    detail.append(detail_fields)
    for r in observations:
        detail.append([r.get(k, "") for k in detail_fields])
    style_sheet(detail, [10, 32, 16, 13, 15, 48, 20, 12, 26, 21, 72])
    stats_ws = wb.create_sheet("汇总")
    stats_ws.append(["统计项", "数值"])
    stats_ws.append(["天猫截图观察总数", stats["天猫截图观察总数"]])
    stats_ws.append(["天猫独立店铺数", stats["天猫独立店铺数"]])
    for tier, count in stats["独立店铺评分分类"].items():
        stats_ws.append([f"独立店铺：{tier}", count])
    for row in stats["来源批次统计"]:
        stats_ws.append([f"来源 {row['核验日期']} 天猫截图记录数", row["天猫截图记录数"]])
        stats_ws.append([f"来源 {row['核验日期']} 独立店铺数", row["独立店铺数"]])
        stats_ws.append([f"来源 {row['核验日期']} 有数值评分记录数", row["有数值评分记录数"]])
    stats_ws.append(["纳入原则", stats["平台纳入原则"]])
    stats_ws.append(["去重原则", stats["去重原则"]])
    stats_ws.append(["评分档位原则", stats["评分档位原则"]])
    style_sheet(stats_ws, [42, 110])
    wb.save(OUT / "天猫店铺核验表_B6.xlsx")
    print(json.dumps({
        "observations": len(observations),
        "unique_stores": len(summary),
        "tier_counts": stats["独立店铺评分分类"],
        "source_counts": stats["来源批次统计"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
