import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "screenshots"
BASE = "http://127.0.0.1:5000"
SHOTS = []
errors = []


def shot(pg, name: str, full: bool = False):
    path = OUT / (name + ".png")
    pg.screenshot(path=str(path), full_page=full)
    SHOTS.append(path)
    print("  已保存", path.name)


def main() -> int:
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1500, "height": 1000}, device_scale_factor=2)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
        pg.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)

        print("[1] 入口")
        pg.goto(BASE + "/app/")
        pg.wait_for_selector("#conn-pill")
        pg.wait_for_timeout(1200)
        shot(pg, "01_入口_双端总览")

        print("[2] F 端估价")
        pg.goto(BASE + "/app#/f/estimate")
        pg.wait_for_timeout(900)
        pg.fill("#e-spec", "500")
        pg.fill("#e-qty", "100")
        pg.click("#e-run")
        pg.wait_for_timeout(1600)
        shot(pg, "02_F端_估价结果")

        print("[3] F 端行情（概览）")
        pg.goto(BASE + "/app#/f/market")
        pg.wait_for_function("!document.querySelector('#view').textContent.includes('加载中')", timeout=15000)
        pg.wait_for_timeout(1500)
        shot(pg, "03_F端_行情概览")

        print("[4] F 端行情（稳健与异常）")
        pg.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.55)")
        pg.wait_for_timeout(800)
        shot(pg, "04_F端_稳健与异常")

        print("[5] F 端消费者画像")
        pg.goto(BASE + "/app#/f/consumers")
        pg.wait_for_timeout(1400)
        shot(pg, "05_F端_消费者画像")

        print("[6] C 端推荐")
        pg.goto(BASE + "/app#/c/setup")
        pg.wait_for_timeout(700)
        pg.click("#p-save")
        pg.wait_for_timeout(2200)
        pg.select_option("#r-variety", "")
        pg.fill("#r-region", "福建")
        pg.click("#r-run")
        pg.wait_for_timeout(2200)
        shot(pg, "06_C端_推荐卡片")

        print("[7] C 端比价")
        pg.goto(BASE + "/app#/c/compare")
        pg.wait_for_timeout(2000)
        shot(pg, "07_C端_跨平台比价")

        print("[8] 成本拆解抽屉")
        pg.locator("[data-sku]").first.click()
        pg.wait_for_timeout(1400)
        shot(pg, "08_成本拆解抽屉")
        pg.click("#drawer-close")

        print("[9] 产区地图")
        pg.goto(BASE + "/app#/tools/map")
        pg.wait_for_timeout(2400)
        shot(pg, "09_产区地图")

        print("[10] 智能体")
        pg.goto(BASE + "/app#/tools/agent")
        pg.wait_for_timeout(900)
        pg.fill("#agent-q", "铁观音跨平台净价差多少")
        pg.click("#agent-send")
        pg.wait_for_timeout(2600)
        shot(pg, "10_智能体问答")

        print("[11] 经典视图（渠道推荐，备用）")
        pg.goto(BASE + "/classic")
        pg.wait_for_timeout(1600)
        shot(pg, "11_经典视图_渠道推荐")

        browser.close()

    print("\n共 %d 张，输出目录：%s" % (len(SHOTS), OUT))
    if errors:
        print("页面错误：")
        for e in errors:
            print(" ", e)
        return 1
    print("页面无 JS / console 错误")
    return 0


if __name__ == "__main__":
    sys.exit(main())