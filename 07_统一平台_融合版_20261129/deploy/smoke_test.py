import argparse
import json
import sys
import time
import urllib.error
import urllib.request

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import PORT  # noqa: E402

BASE = "http://127.0.0.1:%d" % PORT
CHECKS = [
    ("/api/health", lambda d: d.get("status") == "ok"),
    ("/api/summary", lambda d: d.get("counts", {}).get("cp_n") == 567),
    ("/api/caliber", lambda d: d.get("keep_ratio", {}).get("median_pct") == 74.5),
    ("/app", None),
    ("/", lambda d: "茶链数智" in d),
    ("/classic", lambda d: "经典视图" in d),
]


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=5) as r:
        body = r.read()
        if path.endswith(".js") or path.endswith(".css"):
            return body
        try:
            return json.loads(body.decode("utf-8"))
        except ValueError:
            return body.decode("utf-8", "ignore")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wait", type=int, default=0, help="最多等待多少秒直到服务可用")
    ap.add_argument("--base-url", default=None, help="覆盖默认地址（生产 gunicorn 用 http://127.0.0.1:8000）")
    args = ap.parse_args()
    global BASE
    if args.base_url:
        BASE = args.base_url.rstrip("/")

    deadline = time.time() + args.wait
    while True:
        try:
            get("/api/health")
            break
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            if args.wait and time.time() < deadline:
                time.sleep(1)
                continue
            print("FAIL 服务未启动：%s/api/health" % BASE)
            return 1

    failed = 0
    for path, check in CHECKS:
        try:
            data = get(path)
            if check is None:
                ok = bool(data)
                note = "%d bytes" % len(data) if isinstance(data, (bytes, str)) else "ok"
            else:
                ok = check(data)
                note = "ok" if ok else "未通过断言"
            print("%s %-16s %s" % ("PASS" if ok else "FAIL", path, note))
            failed += 0 if ok else 1
        except Exception as err:  # noqa: BLE001
            print("FAIL %-16s %s" % (path, err))
            failed += 1

    print("冒烟测试：%d 项通过 / %d 项失败" % (len(CHECKS) - failed, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())