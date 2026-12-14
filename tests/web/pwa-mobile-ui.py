"""T36 PWA Manifest、动态 theme-color、手机输入 16px 及软键盘防遮挡隔离 UI 回归。"""
import argparse
import asyncio
import importlib.util
from pathlib import Path

from playwright.async_api import async_playwright, expect

SPEC = importlib.util.spec_from_file_location(
    "appearance_baseline", Path(__file__).with_name("appearance-ui.py")
)
baseline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(baseline)

EXPECTED_THEME_COLORS = {
    "a": "#0e3b32",
    "b": "#f4f4f6",
    "c": "#fff6e9",
    "d": "#09090a",
}


async def run_suite(origin):
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            ctx, page, api = await baseline.new_page(browser, origin)
            try:
                await page.set_viewport_size({"width": 390, "height": 844})
                await baseline.visit_book(page, origin, "overview")

                # 1. Manifest 与图标可达
                manifest_resp = await page.request.get(f"{origin}/manifest.webmanifest")
                assert manifest_resp.status == 200
                manifest_json = await manifest_resp.json()
                assert manifest_json["display"] == "standalone"
                for icon_path in ["/icons/icon.svg", "/icons/icon-192.png", "/icons/icon-512.png", "/icons/apple-touch-icon.png"]:
                    r = await page.request.get(f"{origin}{icon_path}")
                    assert r.status == 200, f"{icon_path} 返回 {r.status}"

                # 2. 四主题动态同步 <meta name="theme-color">
                for theme, expected_color in EXPECTED_THEME_COLORS.items():
                    await baseline.choose(page, theme)
                    actual_color = await page.locator('meta[name="theme-color"]').get_attribute("content")
                    assert actual_color == expected_color, f"theme {theme} theme-color={actual_color}"

                # 3. 手机端输入框 >= 16px（含记一笔弹窗与明细抽屉的指定分摊输入框）
                await page.get_by_role("button", name="记一笔").click()
                modal = page.get_by_role("dialog", name="记一笔")
                await expect(modal).to_be_visible()
                await modal.get_by_role("button", name="调整分摊").click()
                await modal.get_by_role("button", name="指定金额").click()
                note_fs = await modal.get_by_label("用途").evaluate("el => parseFloat(getComputedStyle(el).fontSize)")
                exact_fs = await modal.locator(".exact-input-wrap input").first.evaluate("el => parseFloat(getComputedStyle(el).fontSize)")
                assert note_fs >= 16.0, f"用途输入框字号 {note_fs} < 16"
                assert exact_fs >= 16.0, f"指定金额输入框字号 {exact_fs} < 16"
                await page.keyboard.press("Escape")
                await modal.get_by_role("button", name="放弃").click()
                await expect(modal).to_have_count(0)

                # 4. 模拟软键盘弹出（visualViewport 缩小 / dataset.keyboardOpen=true）时手机底栏自动隐藏防遮挡
                await page.evaluate("document.documentElement.dataset.keyboardOpen = 'true'")
                await expect(page.get_by_role("navigation", name="手机快捷导航", exact=True)).to_be_hidden()
                await page.evaluate("document.documentElement.dataset.keyboardOpen = 'false'")
                await expect(page.get_by_role("navigation", name="手机快捷导航", exact=True)).to_be_visible()

                baseline.assert_isolated(api, page)
            finally:
                await ctx.close()
        finally:
            await browser.close()
    print("PWA_MOBILE_UI_PASS")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", default="http://127.0.0.1:5174")
    args = parser.parse_args()
    asyncio.run(run_suite(args.origin))


if __name__ == "__main__":
    main()
