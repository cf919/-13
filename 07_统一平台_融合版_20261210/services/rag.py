import hashlib
import math
import pathlib
import re
import sqlite3
import zipfile
from collections import Counter

import jieba

from config import KB_DIR

KB_EXTENSIONS = {".md", ".txt", ".csv", ".docx"}


def knowledge_sources() -> list[pathlib.Path]:
    if not KB_DIR.exists():
        return []
    return sorted(p for p in KB_DIR.rglob("*")
                  if p.is_file() and p.suffix.lower() in KB_EXTENSIONS
                  and "eval" not in p.relative_to(KB_DIR).parts)


MAX_CHUNK = 520
MIN_CHUNK = 80

QUERY_EXPANSIONS = {
    "图像": ["image", "图片", "向量"],
    "图片": ["image", "图像"],
    "历史": ["historical", "月份", "当期"],
    "分组": ["group", "group_id", "泄漏"],
    "泄漏": ["group", "泄漏"],
    "依赖": ["requirements", "安装", "pip"],
    "模型": ["npz", "json", "模型产物"],
    "佣金": ["commission_rate", "佣金率", "费率"],
    "净价": ["net", "净收益", "到手"],
    "价差": ["spread", "同款价差"],
    "标注": ["manual_status", "reviewed", "ai_assisted"],
    "降级": ["S7", "模态"],
    "交付包": ["交接", "目录", "文件"],
}


def _docx_text(path: pathlib.Path) -> str:
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
    except Exception:
        return ""
    xml = xml.replace("</w:p>", "\n").replace("</w:tc>", "\t").replace("</w:tr>", "\n")
    return re.sub(r"<[^>]+>", "", xml)


def _read_text(path: pathlib.Path) -> str:
    if path.suffix.lower() == ".docx":
        return _docx_text(path)
    return path.read_text(encoding="utf-8", errors="ignore")


def tokenize(text: str) -> list[str]:
    return [w.lower() for w in jieba.cut(text) if w.strip() and len(w.strip()) >= 2]


def _split_markdown(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    current_title = "正文"
    buf: list[str] = []
    for line in text.splitlines():
        if re.match(r"^#{1,4}\s+", line):
            if buf:
                sections.append((current_title, "\n".join(buf).strip()))
                buf = []
            current_title = re.sub(r"^#{1,4}\s+", "", line).strip() or current_title
        else:
            buf.append(line)
    if buf:
        sections.append((current_title, "\n".join(buf).strip()))

    chunks: list[tuple[str, str]] = []
    for title, body in sections:
        if len(body) <= MAX_CHUNK:
            if body:
                chunks.append((title, body))
            continue
        paragraphs = [p for p in re.split(r"\n\s*\n|\n(?=\s*[-|*])", body) if p.strip()]
        acc = ""
        for p in paragraphs:
            if len(acc) + len(p) > MAX_CHUNK and len(acc) >= MIN_CHUNK:
                chunks.append((title, acc.strip()))
                acc = p
            else:
                acc = f"{acc}\n{p}" if acc else p
        if acc.strip():
            chunks.append((title, acc.strip()))

    fixed: list[tuple[str, str]] = []
    for title, body in chunks:
        if len(body) <= MAX_CHUNK * 1.6:
            fixed.append((title, body))
            continue
        for start in range(0, len(body), MAX_CHUNK):
            piece = body[start:start + MAX_CHUNK].strip()
            if piece:
                fixed.append((title, piece))
    return fixed


def index_knowledge_base(conn: sqlite3.Connection, force: bool = False) -> dict:
    if not force:
        n = conn.execute("SELECT COUNT(*) n FROM kb_chunks").fetchone()["n"]
        if n:
            return {"status": "exists", "chunks": n}
    conn.execute("DELETE FROM kb_chunks")
    conn.execute("DELETE FROM kb_docs")

    doc_n = 0
    chunk_n = 0
    skipped = []
    for path in knowledge_sources():
        if not path.exists():
            skipped.append(path.name)
            continue
        text = _read_text(path)
        if not text.strip():
            skipped.append(path.name)
            continue
        rel = path.relative_to(KB_DIR).as_posix()
        doc_id = hashlib.sha1(rel.encode("utf-8")).hexdigest()[:12]
        parts = _split_markdown(text)
        doc_n += 1
        conn.execute(
            "INSERT OR REPLACE INTO kb_docs (doc_id,title,source_path,chunk_n) VALUES (?,?,?,?)",
            (doc_id, path.stem, rel, len(parts)),
        )
        for i, (section, content) in enumerate(parts):
            chunk_id = f"{doc_id}-{i:03d}"
            conn.execute(
                "INSERT OR REPLACE INTO kb_chunks "
                "(chunk_id,doc_id,doc_title,section,content,source_path) VALUES (?,?,?,?,?,?)",
                (chunk_id, doc_id, path.stem, section, content, rel),
            )
            chunk_n += 1
    conn.commit()
    return {"status": "built", "docs": doc_n, "chunks": chunk_n, "skipped": skipped}


def _bm25_search(rows: list[sqlite3.Row], query: str, top_k: int = 5) -> list[dict]:
    k1, b = 1.5, 0.75
    docs = []
    for r in rows:
        text = (
            f"{r['source_path']} {r['doc_title']} {r['doc_title']} "
            f"{r['section']} {r['section']} {r['content']}"
        )
        docs.append((r, Counter(tokenize(text))))
    if not docs:
        return []
    avg_len = sum(sum(tf.values()) for _, tf in docs) / len(docs)
    df = Counter()
    for _, tf in docs:
        for term in tf:
            df[term] += 1
    n_docs = len(docs)
    q_terms = tokenize(query)
    for key, extras in QUERY_EXPANSIONS.items():
        if key in query:
            for extra in extras:
                q_terms.extend(tokenize(extra))
    scored = []
    for r, tf in docs:
        score = 0.0
        length = sum(tf.values())
        for term in q_terms:
            if term not in tf:
                continue
            idf = math.log(1 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * (tf[term] * (k1 + 1)) / (tf[term] + k1 * (1 - b + b * length / avg_len))
        if score > 0:
            scored.append((score, r))
    scored.sort(key=lambda x: x[0], reverse=True)
    out = []
    for score, r in scored[:top_k]:
        out.append({
            "score": round(score, 4),
            "doc_id": r["doc_id"],
            "doc_title": r["doc_title"],
            "section": r["section"],
            "content": r["content"][:300],
            "source_path": r["source_path"],
        })
    return out


def search(conn: sqlite3.Connection, query: str, top_k: int = 5) -> dict:
    rows = conn.execute("SELECT * FROM kb_chunks").fetchall()
    hits = _bm25_search(rows, query, top_k)
    return {"query": query, "hits": hits, "hit_n": len(hits), "corpus": len(rows)}