"""T11手机账本导航回归；所有API与WebSocket均由既有本地模拟器隔离。"""
import argparse
import asyncio
import importlib.util
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect


SPEC = importlib.util.spec_from_file_location(
    "appearance_baseline", Path(__file__).with_name("appearance-ui.py")
)
baseline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(baseline)
BOOK = baseline.BOOK


async def check_nav(browser, origin, interface, width):
    context, page, api = await baseline.new_page(browser, origin)
    try:
        await baseline.visit_book(page, origin, "overview")
        await baseline.choose(page, interface)
        await page.set_viewport_size({"width": width, "height": 844})
        mobile = width <= 700
        nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
        tabs = page.get_by_role("navigation", name="账本导航", exact=True)
        if mobile:
            await expect(nav).to_be_visible()
            await expect(tabs).to_be_hidden()
            await expect(nav.get_by_role("button")).to_have_count(5)
            await expect(nav.locator(".count-badge")).to_have_text("1")
            nav_height = (await nav.bounding_box())["height"]
            bottom_padding = await page.locator(".book-content").evaluate(
                "element => parseFloat(getComputedStyle(element).paddingBottom)"
            )
            assert bottom_padding >= nav_height, (
                f"{interface}/{width} 内容底部留白 {bottom_padding}px 小于导航高度 {nav_height}px"
            )
            # 在 Chromium 中模拟有手势条的设备，检查实际生效的安全区与内容留白。
            cdp = await context.new_cdp_session(page)
            await cdp.send("Emulation.setSafeAreaInsetsOverride", {"insets": {"bottom": 34}})
            await expect(nav).to_have_css("padding-bottom", "34px")
            padded = await page.locator(".book-content").evaluate(
                "element => parseFloat(getComputedStyle(element).paddingBottom)"
            )
            assert padded >= (await nav.bounding_box())["height"]
            assert padded >= bottom_padding + 34
        else:
            await expect(nav).to_be_hidden()
            await expect(tabs).to_be_visible()
        await baseline.no_overflow(page, f"{interface}/{width}/overview")
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


async def check_routes(browser, origin, interface):
    context, page, api = await baseline.new_page(browser, origin)
    try:
        await page.set_viewport_size({"width": 390, "height": 844})
        await baseline.visit_book(page, origin, "overview")
        await baseline.choose(page, interface)
        nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
        await expect(page.locator(".ledger-overview")).to_be_visible()
        await expect(nav.get_by_role("button", name="结算", exact=False)).to_contain_text("1")

        await nav.get_by_role("button", name="结算", exact=False).click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=settlement(?:&|$)"))
        await expect(nav.locator("[aria-current='page']")).to_contain_text("结算")
        await expect(page.locator(".ledger-overview")).to_have_count(0)

        await nav.get_by_role("button", name="总览").click()
        await expect(page.locator(".ledger-overview")).to_be_visible()
        await nav.get_by_role("button", name="更多").click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=more(?:&|$)"))
        await page.get_by_role("button", name=re.compile("统计分析")).click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=reports(?:&|$)"))
        await expect(nav.locator("button[aria-current='page']")).to_have_text("更多")

        await nav.get_by_role("button", name="更多").click()
        await page.get_by_role("button", name=re.compile("成员与记录")).click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=members(?:&|$)"))
        await expect(nav.locator("button[aria-current='page']")).to_have_text("更多")

        await nav.get_by_role("button", name="明细").click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=expenses(?:&|$)"))
        await expect(nav.locator("button[aria-current='page']")).to_have_text("明细")
        await expect(page.locator(".ledger-overview")).to_have_count(0)

        await nav.get_by_role("button", name=re.compile("记一笔")).click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=expenses(?:&|$)"))
        modal = page.get_by_role("dialog", name="记一笔", exact=True)
        await expect(modal).to_be_visible()
        await page.keyboard.press("Escape")
        await expect(modal).to_be_hidden()
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


async def check_empty_archived_and_error(browser, origin):
    context, page, api = await baseline.new_page(browser, origin, mode="empty")
    try:
        await page.goto(origin + "/books/" + BOOK, wait_until="networkidle")
        await baseline.choose(page, "b")
        await page.set_viewport_size({"width": 390, "height": 844})
        await expect(page.locator(".personal-balance")).to_contain_text("暂时没有共同开销")
        await expect(page.get_by_text("已结清", exact=True)).to_have_count(0)
        nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
        await expect(nav.get_by_role("button")).to_have_count(5)
        await expect(nav.locator(".count-badge")).to_have_count(0)
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

    context, page, api = await baseline.new_page(browser, origin)
    try:
        api.data["book"]["isArchived"] = True
        await page.goto(origin + "/books/" + BOOK, wait_until="networkidle")
        await baseline.choose(page, "b")
        await page.set_viewport_size({"width": 390, "height": 844})
        nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
        await expect(nav.get_by_role("button")).to_have_count(4)
        await expect(nav.get_by_role("button", name=re.compile("记一笔"))).to_have_count(0)
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

    context, page, api = await baseline.new_page(browser, origin, mode="error")
    try:
        await page.goto(origin + "/books/" + BOOK, wait_until="networkidle")
        alert = page.get_by_role("alert")
        await expect(alert).to_contain_text("模拟账本暂不可用")
        await page.get_by_role("button", name="重新加载").click()
        await expect(alert).to_contain_text("模拟账本暂不可用")
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


async def check_appearance(browser, origin):
    context, page, api = await baseline.new_page(browser, origin)
    try:
        await page.set_viewport_size({"width": 360, "height": 800})
        await baseline.visit_book(page, origin, "expenses")
        root = page.locator("html")
        await expect(root).to_have_attribute("data-interface", "a")
        await page.locator(".date-filter-toggle").click()
        draft = page.get_by_label("开始日期", exact=True)
        await draft.fill("2026-11-01")
        for theme in ("b", "c", "a", "d"):
            dialog = await baseline.choose(page, theme, close=False)
            await expect(dialog.get_by_role("radio")).to_have_count(4)
            await baseline.no_overflow(page, f"设置/{theme}")
            await page.keyboard.press("Escape")
            await expect(page.locator(".appearance-trigger")).to_be_focused()
            await expect(draft).to_have_value("2026-11-01")
            await expect(root).to_have_css("color-scheme", "dark" if theme == "d" else "light")
        await page.reload(wait_until="networkidle")
        await expect(root).to_have_attribute("data-interface", "d")
        await expect(page.locator(".mobile-add-shortcut > span:first-child")).to_have_css(
            "color", "rgb(16, 16, 17)"
        )
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:5174")
    origin = parser.parse_args().origin.rstrip("/")
    assert urlsplit(origin).hostname in ("127.0.0.1", "localhost"), "只允许本地前端地址"
    expect.set_options(timeout=baseline.TIMEOUT)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            await check_appearance(browser, origin)
            for interface in ("a", "b", "c", "d"):
                for width in (1440, 390, 360):
                    await check_nav(browser, origin, interface, width)
                await check_routes(browser, origin, interface)
            await check_empty_archived_and_error(browser, origin)
        finally:
            await browser.close()
    print("T11/T21 browser regression passed: A/B/C/D, desktop/mobile, routes/states, zero business writes.")


if __name__ == "__main__":
    asyncio.run(main())
