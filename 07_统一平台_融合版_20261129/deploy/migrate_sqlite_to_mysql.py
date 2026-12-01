import argparse
import json
import os
import pathlib
import sqlite3
import sys

try:
    import pymysql
except ImportError:
    pymysql = None

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SQLITE_PATH = ROOT / "data" / "tea_platform.sqlite"
SCHEMA_PATH = HERE / "schema_mysql.sql"

AUTO_ID_TABLES = {"quotes", "agent_logs", "prefs"}
JSON_COLUMNS = {"cost_breakdown", "tags", "steps_json", "crafts"}
VIEWS = ["channel_prices", "net_prices", "features", "anomalies", "monthly_index"]


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def connect_mysql():
    return pymysql.connect(
        host=env("TEA_DB_HOST", "127.0.0.1"),
        port=int(env("TEA_DB_PORT", "3306")),
        user=env("TEA_DB_USER", "tea_user"),
        password=env("TEA_DB_PASSWORD"),
        database=env("TEA_DB_NAME", "tea_platform"),
        charset="utf8mb4",
        autocommit=False,
    )


def run_schema(cur) -> int:
    text = SCHEMA_PATH.read_text(encoding="utf-8")
    statements = [s.strip() for s in text.split(";") if s.strip() and not s.strip().startswith("--")]
    for stmt in statements:
        cur.execute(stmt)
    return len(statements)


def table_names(conn) -> list[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [r[0] for r in rows]


def main() -> int:
    ap = argparse.ArgumentParser(description="把统一平台 SQLite 迁移到 MySQL 8")
    ap.add_argument("--schema-only", action="store_true", help="只建表与视图，不导数据")
    ap.add_argument("--truncate", action="store_true", help="导入前清空目标表")
    args = ap.parse_args()

    if pymysql is None:
        print("缺少依赖：pip install 'PyMySQL>=1.1,<2'")
        return 2
    if not SQLITE_PATH.exists():
        print("缺少 %s，请先运行 python init_db.py --force" % SQLITE_PATH)
        return 1
    if not env("TEA_DB_PASSWORD"):
        print("请先设置 TEA_DB_PASSWORD（可写入 .env）")
        return 1

    src = sqlite3.connect(SQLITE_PATH)
    src.row_factory = sqlite3.Row
    tables = table_names(src)
    dst = connect_mysql()

    total = 0
    with dst.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        print("建表/视图：%d 条语句" % run_schema(cur))
        if args.schema_only:
            dst.commit()
            print("仅建结构完成（未导数据）")
            return 0

        if args.truncate:
            for t in reversed(tables):
                cur.execute("TRUNCATE TABLE `%s`" % t)

        for t in tables:
            rows = src.execute("SELECT * FROM `%s`" % t).fetchall()
            if not rows:
                print("%-14s 0 行" % t)
                continue
            cols = [k for k in rows[0].keys() if not (t in AUTO_ID_TABLES and k == "id")]
            placeholders = ",".join(["%s"] * len(cols))
            sql = "INSERT INTO `%s` (%s) VALUES (%s)" % (
                t, ",".join("`%s`" % c for c in cols), placeholders)
            payload = []
            for r in rows:
                values = []
                for c in cols:
                    v = r[c]
                    if c in JSON_COLUMNS and isinstance(v, str) and v:
                        try:
                            json.loads(v)
                        except ValueError:
                            v = json.dumps({"raw": v}, ensure_ascii=False)
                    if isinstance(v, bool):
                        v = int(v)
                    values.append(v)
                payload.append(values)
            cur.executemany(sql, payload)
            total += len(payload)
            print("%-14s %6d 行" % (t, len(payload)))

        dst.commit()

        print("\n校验：")
        for t in tables:
            sqlite_n = src.execute("SELECT COUNT(*) FROM `%s`" % t).fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM `%s`" % t)
            mysql_n = cur.fetchone()[0]
            flag = "OK" if sqlite_n == mysql_n else "不一致"
            if t in AUTO_ID_TABLES and args.truncate is False:
                flag += "（重复导入会累加，可加 --truncate）"
            print("  %-14s sqlite=%d mysql=%d %s" % (t, sqlite_n, mysql_n, flag))
        for v in VIEWS:
            cur.execute("SELECT COUNT(*) FROM `%s`" % v)
            print("  view %-14s %d 行" % (v, cur.fetchone()[0]))

    src.close()
    dst.close()
    print("\n完成，共写入 %d 行。连接参数来自 TEA_DB_* 环境变量。" % total)
    return 0


if __name__ == "__main__":
    sys.exit(main())