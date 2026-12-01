import csv
import json
import pathlib
import sys

EVAL_DIR = pathlib.Path(__file__).resolve().parent
APP_DIR = EVAL_DIR.parents[1]
sys.path.insert(0, str(APP_DIR))

import db
from services import rag

QUESTIONS = [
    ("q01", "口径文档里最新快照的报价条数和 SKU 数分别是多少", "01_口径与数字.md", "新口径"),
    ("q02", "中性净价的保留率按哪个口径算，值是多少", "01_口径与数字.md", "新口径"),
    ("q03", "稳健统计默认用哪个口径，保留和剔除多少条", "01_口径与数字.md", "新口径"),
    ("q04", "MAD 3.5 倍和 IQR 1.5 倍为什么只能当一条敏感性口径", "01_口径与数字.md", "新口径"),
    ("q05", "极端报价、规格存疑、价格扰动各多少条", "01_口径与数字.md", "新口径"),
    ("q06", "异常判定顺序是什么，会改原值吗", "01_口径与数字.md", "新口径"),
    ("q07", "店铺评分可用的条数和覆盖率是多少", "01_口径与数字.md", "新口径"),
    ("q08", "淘宝评分为什么覆盖率算作 0", "01_口径与数字.md", "新口径"),
    ("q09", "区域先验覆盖多少省，可用几省", "01_口径与数字.md", "新口径"),
    ("q10", "季节指数 5 月和 3 月分别是多少", "01_口径与数字.md", "新口径"),
    ("q11", "月度行情 66 个月里 10 月为什么被剔除", "01_口径与数字.md", "新口径"),
    ("q12", "C 包和 D 包的净价中位差在哪，包装怎么算", "给C_并表回执与口径.md", "新口径"),
    ("q13", "报告里只能出现一个净价口径，建议用哪个", "给A_报告用哪些数.md", "新口径"),
    ("q14", "推荐权重最终定为价位、口味、店铺各多少", "给E_推荐权重优化.md", "新口径"),
    ("q15", "为什么店铺权重必须取 0", "给E_推荐权重优化.md", "新口径"),
    ("q16", "推荐同分平手时按什么顺序排序", "给E_推荐权重优化.md", "新口径"),
    ("q17", "改权重和改分量定义哪个更有效", "给E_推荐权重优化.md", "新口径"),
    ("q18", "品类硬过滤和冷启动分别怎么处理", "给E_推荐权重优化.md", "新口径"),
    ("q19", "渠道价的佣金率拿不到时应该留空还是填 0", "channel_price_字段字典.csv", "旧口径"),
    ("q20", "半斤等于多少克，规格克数怎么换算", "channel_price_字段字典.csv", "旧口径"),
    ("q21", "渠道类型只能是哪四种", "channel_price_字段字典.csv", "旧口径"),
    ("q22", "按 C 的 865 清单补采，B 最要紧的是哪件事", "给B_补采清单.md", "旧口径"),
    ("q23", "前端交接的红线有哪几条", "前端交接说明.md", "旧口径"),
    ("q24", "E 平台应该提供哪些接口和页面", "给E_接口与页面.md", "旧口径"),
    ("q25", "指标调整说明里改了哪些指标的口径", "指标调整说明.md", "旧口径"),
    ("q26", "交付包里包含哪些文件，各做什么", "README_交付包说明.md", "旧口径"),
    ("q27", "B 部分怎么安装依赖并复跑采集", "README_B部分.md", "旧口径"),
    ("q28", "先读我里列了哪几个关键数字", "00_先读我.md", "新口径"),
    ("q29", "11-17 检查报告里包装口径冲突的结论是什么", "02_检查报告_1117.md", "新口径"),
    ("q30", "C 部分总交付包面向哪些角色，先看哪一页", "README.md", "旧口径"),
]


def resolve_doc(rows, key: str) -> str:
    matches = [r for r in rows if key in r["source_path"]]
    if len(matches) != 1:
        raise ValueError(f"文档定位不唯一或不存在: {key} -> {[m['source_path'] for m in matches]}")
    return matches[0]["doc_id"]


def run() -> dict:
    conn = db.connect()
    rag.index_knowledge_base(conn)
    rows = conn.execute("SELECT doc_id,source_path FROM kb_docs").fetchall()
    details = []
    hit5 = 0
    mrr = 0.0
    new_hit = new_total = 0
    for qid, question, key, topic in QUESTIONS:
        expected = resolve_doc(rows, key)
        result = rag.search(conn, question, top_k=5)
        ids = [h["doc_id"] for h in result["hits"]]
        rank = ids.index(expected) + 1 if expected in ids else 0
        if rank:
            hit5 += 1
            mrr += 1.0 / rank
        if topic == "新口径":
            new_total += 1
            new_hit += 1 if rank else 0
        details.append({
            "id": qid, "topic": topic, "question": question, "expected_key": key,
            "expected_doc": expected, "rank": rank,
            "top1": result["hits"][0]["doc_title"] if result["hits"] else "",
            "top1_section": result["hits"][0]["section"] if result["hits"] else "",
            "hit_n": result["hit_n"],
        })
    n = len(QUESTIONS)
    summary = {
        "n_questions": n,
        "recall_at_5": round(hit5 / n, 4),
        "mrr": round(mrr / n, 4),
        "new_caliber_questions": new_total,
        "new_caliber_recall_at_5": round(new_hit / new_total, 4) if new_total else None,
        "corpus_chunks": conn.execute("SELECT COUNT(*) n FROM kb_chunks").fetchone()["n"],
        "corpus_docs": conn.execute("SELECT COUNT(*) n FROM kb_docs").fetchone()["n"],
        "pass_threshold": 0.8,
        "passed": hit5 / n >= 0.8,
    }
    conn.close()

    (EVAL_DIR / "kb_eval_result.json").write_text(
        json.dumps({"summary": summary, "details": details}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with open(EVAL_DIR / "kb_eval_detail.csv", "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(details[0].keys()))
        writer.writeheader()
        writer.writerows(details)

    misses = [d for d in details if d["rank"] == 0]
    lines = [
        "# RAG 知识库评测报告", "",
        "- 题数：%d（其中新口径 %d 题）" % (summary["n_questions"], summary["new_caliber_questions"]),
        "- 知识库：%d 篇文档 / %d 个片段" % (summary["corpus_docs"], summary["corpus_chunks"]),
        "- Recall@5：**%s**（门槛 0.8，%s）" % (
            summary["recall_at_5"], "通过" if summary["passed"] else "未通过"),
        "- 新口径 Recall@5：%s" % summary["new_caliber_recall_at_5"],
        "- MRR：%s" % summary["mrr"], "",
        "## 覆盖的新口径主题", "",
        "- 净价中位 167.60 / 保留率 74.5%（中位）与 79.2%（均值）",
        "- 稳健四口径（median3x 保留 473、剔除 94）",
        "- 三类异常 94 / 91 / 102 / 280 与判定顺序",
        "- 店铺评分 35/106 = 33.0% 与淘宝 0 覆盖的根因",
        "- 区域先验 16 省 × 2 品种、可用 8+7",
        "- 季节指数 5 月 138.5 / 3 月 68.7",
        "- 推荐权重目标 45:25:30（覆盖不足回退 60:40）、店铺质量三因子、平手规则",
        "", "## 未命中题目", "",
    ]
    if misses:
        for d in misses:
            lines.append("- %s [%s] %s（期望：%s，首位：%s）" % (
                d["id"], d["topic"], d["question"], d["expected_key"], d["top1"]))
    else:
        lines.append("- 无")
    lines += ["", "## 口径", "",
              "评测集为项目自建的 %d 题，问题按知识库文档手写，期望文档为题目设计的来源文档；" % n,
              "Recall@5 指正确文档出现在前 5 条检索结果中的比例，不是人工标注的金标准评测。",
              "新口径题用于确认 2026-11-29 的统一口径（74.5% / 2.05× / 33%）能被检索到。", "",
              "## 复现命令", "", "```bash", "python knowledge/eval/kb_eval.py", "```"]
    (EVAL_DIR / "kb_eval_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))