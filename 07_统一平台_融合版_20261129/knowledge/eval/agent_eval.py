import csv
import json
import pathlib
import re
import sys

EVAL_DIR = pathlib.Path(__file__).resolve().parent
APP_DIR = EVAL_DIR.parents[1]
sys.path.insert(0, str(APP_DIR))

import db
from services import agent, caliber

CASES = [
    ("a01", "预算 300 元/斤买铁观音，福建，推荐哪款", "top3", "consumer_top3"),
    ("a02", "福建买岩茶预算 500 元，推荐哪个", "top3", "consumer_top3"),
    ("a03", "铁观音跨平台净价差多少", "net_compare", "cross_platform_net"),
    ("a04", "岩茶扣完佣金和物流，到手还有多少", "net_compare", "cross_platform_net"),
    ("a05", "有哪些高风险极端报价", "high_risk", "high_risk_alerts"),
    ("a06", "规格存疑的 SKU 有多少", "high_risk", "high_risk_alerts"),
    ("a07", "产区季节行情和核心汇总指标", "region_season", "region_season"),
    ("a08", "5 月季节指数是多少", "region_season", "region_season"),
    ("a09", "最新快照有多少条报价", "summary", "core_summary"),
    ("a10", "店铺评分覆盖多少", "summary", "core_summary"),
    ("a11", "净价怎么算", "kb_search", "kb_search"),
    ("a12", "1.8 倍价差算异常吗", "kb_search", "kb_search"),
    ("a13", "铁观音在淘宝和拼多多的价差有多大", "compare", "compare_price"),
    ("a14", "500 斤一级铁观音没有 SC，卖哪个渠道合适", "recommend", "recommend_channels"),
    ("a15", "安溪产区的价格上涨了吗", "region", "region_profile"),
    ("a16", "最近有哪些价格异常和风险提醒", "high_risk", "high_risk_alerts"),
    ("a17", "武夷山产区的 POI 和 SKU 有多少", "region", "region_profile"),
    ("a18", "山东销区卖岩茶净收入多少", "net_compare", "cross_platform_net"),
    ("a19", "1000 斤特级铁观音有 SC，选哪个平台", "recommend", "recommend_channels"),
    ("a20", "京东和淘宝的中性净价差多少", "net_compare", "cross_platform_net"),
    ("a21", "拼多多卖 300 斤铁观音到手多少", "net_compare", "cross_platform_net"),
    ("a22", "图像特征能不能按历史月份查询", "kb_search", "kb_search"),
    ("a23", "同款同档价差怎么判断", "kb_search", "kb_search"),
    ("a24", "有没有费率缺失的提醒", "alerts", "list_alerts"),
    ("a25", "福建产区地图上有哪些茶相关 POI", "region", "region_profile"),
    ("a26", "预算 800 元买岩茶，推荐哪款", "top3", "consumer_top3"),
    ("a27", "店铺档位里高分和杂牌怎么分", "tier", "tier_stats"),
    ("a28", "这次推荐里为什么没有官方旗舰店", "tier", "tier_stats"),
    ("a29", "杂牌店最多能进几个", "tier", "tier_stats"),
    ("a30", "高分店和低分店的评分线是多少", "tier", "tier_stats"),
    ("a31", "官方旗舰店就是自营吗", "tier", "tier_stats"),
    ("a32", "现在每个档位各有多少条报价", "tier", "tier_stats"),
]

FALLBACK = "没有匹配到可回答的数据"
STALE_PATTERNS = ["78.3%", "2.03×"]


def _footer_of(answer: str) -> str:
    if "——" not in answer:
        return ""
    return answer.split("——")[-1]


def _numbers_ok(answer: str, c: dict) -> tuple[bool, list[str]]:
    footer = _footer_of(answer)
    if not footer or "数据来源：" not in footer or "口径日期：" not in footer:
        return False, ["缺少口径页脚"]
    problems: list[str] = []
    m = re.search(r"报价 (\d+) 条", footer)
    if m and int(m.group(1)) != c["quotes"]["n"]:
        problems.append("报价数与库不一致: %s" % m.group(1))
    m = re.search(r"可用 (\d+)/(\d+)", footer)
    if m and (int(m.group(1)) != c["shop"]["usable"] or int(m.group(2)) != c["shop"]["quotes"]):
        problems.append("评分可用数不一致: %s/%s" % (m.group(1), m.group(2)))
    m = re.search(r"中性净价中位 ([\d.]+)", footer)
    if m and abs(float(m.group(1)) - float(c["price"]["median"]["neutral"])) > 0.06:
        problems.append("中性净价中位不一致: %s" % m.group(1))
    m = re.search(r"价差中位 ([\d.]+)×", footer)
    if m and abs(float(m.group(1)) - float(c["spread_median"])) > 0.06:
        problems.append("价差中位不一致: %s" % m.group(1))
    return (not problems), problems


def run() -> dict:
    conn = db.connect()
    conn.execute("DELETE FROM agent_logs")
    conn.commit()
    c = caliber.snapshot_caliber(conn)
    details = []
    passed_n = footer_n = caliber_n = 0

    for cid, question, exp_intent, exp_tool in CASES:
        result = agent.ask(conn, question)
        first_tool = result["tools"][0] if result["tools"] else ""
        answer = result["answer"]
        footer_ok = bool(_footer_of(answer)) and "数据来源：" in answer and c["snapshot"] in answer
        numbers_ok, problems = _numbers_ok(answer, c)
        stale = [p for p in STALE_PATTERNS if p in answer]
        passed = (result["intent"] == exp_intent and first_tool == exp_tool
                  and FALLBACK not in answer and answer.strip() != ""
                  and footer_ok and numbers_ok and not stale)
        passed_n += passed
        footer_n += footer_ok
        caliber_n += numbers_ok and not stale
        details.append({
            "id": cid, "question": question,
            "expected_intent": exp_intent, "actual_intent": result["intent"],
            "expected_tool": exp_tool, "actual_tools": " -> ".join(result["tools"]),
            "engine": result["engine"],
            "footer_ok": footer_ok, "numbers_ok": numbers_ok,
            "stale_numbers": ";".join(stale), "problems": ";".join(problems),
            "passed": passed, "elapsed_ms": result["elapsed_ms"],
            "answer_head": answer.replace("\n", " ")[:100],
        })

    n = len(CASES)
    summary = {
        "n": n,
        "completion_rate": round(passed_n / n, 4),
        "footer_rate": round(footer_n / n, 4),
        "caliber_consistency_rate": round(caliber_n / n, 4),
        "pass_threshold": 0.85,
        "passed": passed_n / n >= 0.85,
        "avg_elapsed_ms": round(sum(d["elapsed_ms"] for d in details) / n, 1),
        "tools_covered": sorted({d["actual_tools"].split(" -> ")[0] for d in details}),
        "caliber_snapshot": c["snapshot"],
        "caliber_neutral_median": c["price"]["median"]["neutral"],
        "caliber_keep_ratio_pct": c["keep_ratio"]["median_pct"],
        "caliber_shop_coverage_pct": c["shop"]["coverage_pct"],
        "key_mismatch": len(c["key_mismatch"]),
    }
    conn.close()

    (EVAL_DIR / "agent_eval_result.json").write_text(
        json.dumps({"summary": summary, "details": details}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    with open(EVAL_DIR / "agent_eval_detail.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(details[0].keys()))
        writer.writeheader()
        writer.writerows(details)

    fails = [d for d in details if not d["passed"]]
    lines = [
        "# 风险智能体评测报告", "",
        "- 题数：%d" % summary["n"],
        "- 完成率：**%s**（门槛 0.85，%s）" % (
            summary["completion_rate"], "通过" if summary["passed"] else "未通过"),
        "- 口径页脚覆盖率：%s" % summary["footer_rate"],
        "- 数字与库一致率：%s" % summary["caliber_consistency_rate"],
        "- 平均耗时：%s ms" % summary["avg_elapsed_ms"],
        "- 覆盖工具：%s" % ", ".join(summary["tools_covered"]),
        "- 口径快照：%s ｜ 中性净价中位 %s ｜ 保留率 %s%% ｜ 店铺覆盖 %s%%" % (
            summary["caliber_snapshot"], summary["caliber_neutral_median"],
            summary["caliber_keep_ratio_pct"], summary["caliber_shop_coverage_pct"]),
        "- key_numbers 差异：%d 处" % summary["key_mismatch"], "",
        "## 未通过题目", "",
    ]
    if fails:
        for d in fails:
            lines.append("- %s %s（期望 %s / %s，实际 %s / %s；footer=%s，数字=%s，旧口径=%s）" % (
                d["id"], d["question"], d["expected_intent"], d["expected_tool"],
                d["actual_intent"], d["actual_tools"], d["footer_ok"], d["numbers_ok"],
                d["stale_numbers"] or "无"))
    else:
        lines.append("- 无")
    lines += [
        "", "## 判定口径", "",
        "完成率 = 意图正确 + 首个工具正确 + 回答非兜底 + 回答带「数据来源/口径日期」页脚",
        "+ 页脚中的关键数字与 `services/caliber.py` 一致 + 全文不出现旧口径（78.3% / 2.03×）。",
        "正文里的子集数字（如某品种价差 2.49×）不参与全局口径判定。", "",
        "## 复现命令", "",
        "```bash",
        "cd 07_统一平台_融合版_20261129",
        "python knowledge/eval/agent_eval.py",
        "python -m pytest tests/test_agent.py -q",
        "```",
    ]
    (EVAL_DIR / "agent_eval_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))