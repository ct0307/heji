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
                await ctx.add_init_script("""(() => {
                  const listeners = { resize: new Set(), scroll: new Set() };
                  const vv = {
                    height: 844,
                    offsetTop: 0,
                    scale: 1,
                    addEventListener(type, fn) { listeners[type]?.add(fn); },
                    removeEventListener(type, fn) { listeners[type]?.delete(fn); },
                  };
                  Object.defineProperty(window, 'visualViewport', { configurable: true, get: () => vv });
                  window.__mockVv = (next) => {
                    Object.assign(vv, next);
                    for (const fn of listeners.resize) fn();
                  };
                })();""")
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

                # 3. 手机端输入框 >= 16px（含记一笔弹窗分摊输入框、日期交互及真实 visualViewport 事件链）
                await page.get_by_role("button", name="记一笔").click()
                modal = page.get_by_role("dialog", name="记一笔")
                await expect(modal).to_be_visible()
                await modal.locator('input[type="date"]').fill("2026-12-10")
                await expect(modal).to_contain_text("12月10日")
                await modal.get_by_role("button", name="调整分摊").click()
                await modal.get_by_role("button", name="指定金额").click()
                note_fs = await modal.get_by_label("用途").evaluate("el => parseFloat(getComputedStyle(el).fontSize)")
                exact_fs = await modal.locator(".exact-input-wrap input").first.evaluate("el => parseFloat(getComputedStyle(el).fontSize)")
                assert note_fs >= 16.0, f"用途输入框字号 {note_fs} < 16"
                assert exact_fs >= 16.0, f"指定金额输入框字号 {exact_fs} < 16"

                # 4. 真实 visualViewport 事件链：键盘弹出隐藏底栏且提交钮在视口内；双指缩放不隐藏底栏
                root = page.locator("html")
                root_max_height = await root.evaluate("el => getComputedStyle(el).maxHeight")
                await page.evaluate("window.__mockVv({ height: 520, offsetTop: 0, scale: 1 })")
                await expect(page.locator("html")).to_have_attribute("data-keyboard-open", "true")
                assert await page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--kb-inset').trim()") == "324px"
                await expect(page.get_by_role("navigation", name="手机快捷导航", exact=True)).to_be_hidden()
                await expect(root).to_have_css("max-height", root_max_height)
                submit = modal.locator(".expense-submit-btn")
                await expect(submit).to_be_visible()
                bounds = await submit.evaluate("""async el => {
                  await Promise.all(el.closest('.ui-modal').getAnimations({ subtree: true })
                    .filter(a => a.effect.getTiming().iterations !== Infinity).map(a => a.finished));
                  const { top, bottom } = el.getBoundingClientRect();
                  const { offsetTop, height } = window.visualViewport;
                  return [offsetTop, top, bottom, offsetTop + height];
                }""")
                start, top, bottom, end = bounds
                assert start <= top < bottom <= end, f"提交按钮超出键盘上方可视区域 {bounds}"

                # 恢复键盘并测试双指放大 scale=2 不误判为软键盘
                await page.keyboard.press("Escape")
                await modal.get_by_role("button", name="放弃").click()
                await expect(modal).to_have_count(0)
                await page.evaluate("window.__mockVv({ height: 422, offsetTop: 0, scale: 2 })")
                await expect(page.locator("html")).to_have_attribute("data-keyboard-open", "false")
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
