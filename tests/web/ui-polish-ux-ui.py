"""T12 独立账本页头回归；所有 API 与 WebSocket 均使用本地隔离模拟。"""
import argparse
import asyncio
import importlib.util
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect


ROOT = Path(__file__).resolve().parents[2]
BASELINE_SPEC = importlib.util.spec_from_file_location(
    "appearance_baseline", Path(__file__).with_name("appearance-ui.py")
)
baseline = importlib.util.module_from_spec(BASELINE_SPEC)
BASELINE_SPEC.loader.exec_module(baseline)
BOOK = baseline.BOOK
TIMEOUT = baseline.TIMEOUT
LONG_NAME = "这是用于验证账本页头自然换行的超长名称" * 5


async def new_page(browser, origin, *, socket_mode="connecting", api_mode="normal"):
    context = await browser.new_context(
        viewport={"width": 1440, "height": 1000}, service_workers="block"
    )
    context.set_default_timeout(TIMEOUT)
    api = baseline.MockApi(origin, api_mode)
    await context.route("**/*", api.route)

    async def route_socket(socket):
        path = urlsplit(socket.url).path
        if path == "/":
            socket.send('{"type":"connected"}')
            return
        if socket_mode == "offline":
            await socket.close(code=1011, reason="simulated offline")
            return

        def on_message(message):
            if socket_mode == "live" and '"type":"SUBSCRIBE"' in message:
                socket.send(
                    '{"type":"SUBSCRIBED","bookId":"' + BOOK + '"}'
                )

        socket.on_message(on_message)

    await context.route_web_socket("**/*", route_socket)
    page = await context.new_page()
    page.ui_errors = []
    page.on("pageerror", lambda error: page.ui_errors.append(str(error)))
    return context, page, api


async def open_book(page, origin, tab="overview"):
    await page.goto(
        f"{origin}/books/{BOOK}?tab={tab}&keep=original",
        wait_until="networkidle",
        timeout=10000,
    )
    await expect(page.get_by_role("heading", name=re.compile("模拟合租账本|验证账本"))).to_be_visible()


async def set_interface(page, interface):
    await page.evaluate(
        "(value) => { localStorage.setItem('heji.interface', value); document.documentElement.dataset.interface = value; }",
        interface,
    )


async def no_overflow(page, label):
    dimensions = await page.evaluate(
        """() => ({width: document.documentElement.clientWidth,
          scroll: document.documentElement.scrollWidth,
          body: document.body.scrollWidth})"""
    )
    assert dimensions["scroll"] <= dimensions["width"], f"{label} 横向溢出：{dimensions}"
    return dimensions


async def assert_header_order(page, interface, tab, width):
    utility = page.locator(".book-utility-bar")
    heading = page.locator(".book-heading")
    content = page.locator(".book-content")
    boxes = [await node.bounding_box() for node in (utility, heading, content)]
    assert all(boxes), f"{interface}/{tab}/{width} 页头或正文缺少布局盒"
    assert boxes[0]["y"] + boxes[0]["height"] <= boxes[1]["y"] + 1, f"{interface}/{tab}/{width} 辅助条未在标题上方"
    assert boxes[1]["y"] + boxes[1]["height"] <= boxes[2]["y"] + 1, f"{interface}/{tab}/{width} 标题未在正文上方"
    if tab == "overview":
        overview = await page.locator(".ledger-overview").bounding_box()
        assert overview, f"{interface}/{tab}/{width} 缺少总览概览盒"
        if interface == "b" and width >= 1001:
            tabs = await page.locator(".book-tabs").bounding_box()
            assert tabs, f"{interface}/{tab}/{width} 缺少页签盒"
            assert overview["x"] > tabs["x"] + tabs["width"] - 1, "B 桌面总览未位于左栏右侧"
            assert abs(overview["y"] - tabs["y"]) < 3, "B 桌面总览顶部未与页签区对齐"
            assert tabs["y"] - (boxes[1]["y"] + boxes[1]["height"]) < 60, "B 桌面页头与页签间有明显空行"
            assert boxes[2]["y"] - (tabs["y"] + tabs["height"]) < 60, "B 桌面页签与正文间有明显空行"
        else:
            assert overview["y"] >= boxes[1]["y"] + boxes[1]["height"] - 1, f"{interface}/{width} 总览未位于标题下方"
            assert overview["y"] - (boxes[1]["y"] + boxes[1]["height"]) < 60, f"{interface}/{width} 标题与总览间有明显空行"
            assert overview["y"] + overview["height"] <= boxes[2]["y"] + 1, f"{interface}/{width} 总览未位于正文上方"
    else:
        assert boxes[2]["y"] - (boxes[1]["y"] + boxes[1]["height"]) < 140, f"{interface}/{tab}/{width} 非总览页头与正文间有明显空行"


async def layout_cases(browser, origin, shots_dir):
    for interface in ("a", "b"):
        context, page, api = await new_page(browser, origin, socket_mode="live")
        try:
            await open_book(page, origin)
            await set_interface(page, interface)
            for width in (1440, 1001, 1000, 701, 700, 360, 390):
                if interface == "a" and width not in (1440, 360, 390):
                    continue
                await page.set_viewport_size({"width": width, "height": 1000 if width >= 1000 else 844})
                tabs_to_check = ("overview", "expenses", "members", "settlement") if width in (1440, 360, 390) else ("overview", "members")
                for tab in tabs_to_check:
                    await page.goto(f"{origin}/books/{BOOK}?tab={tab}&keep=original", wait_until="networkidle")
                    await expect(page.locator(".book-heading")).to_be_visible()
                    await assert_header_order(page, interface, tab, width)
                    await no_overflow(page, f"{interface}/{width}/{tab}")
                    if tab == "overview" and width == 1440 and shots_dir:
                        await page.screenshot(path=str(shots_dir / f"{interface}-1440-overview-header.png"), full_page=True)
                    if tab == "members" and width == 390 and shots_dir and interface == "b":
                        await page.screenshot(path=str(shots_dir / "b-390-members-header.png"), full_page=True)
                await expect(page).to_have_url(re.compile(r"[?&]keep=original(?:&|$)"))
            baseline.assert_isolated(api, page)
        finally:
            await context.close()


async def sync_states(browser, origin):
    for mode, expected, text in (
        ("connecting", "connecting", "正在连接账本更新"),
        ("live", "live", "正在接收账本更新"),
        ("offline", "offline", "实时连接中断"),
    ):
        context, page, api = await new_page(browser, origin, socket_mode=mode)
        try:
            await open_book(page, origin)
            status = page.get_by_role("status").filter(has_text=text)
            await expect(status).to_have_attribute("data-state", expected)
            await expect(status).to_contain_text(text)
            baseline.assert_isolated(api, page)
        finally:
            await context.close()


async def content_states(browser, origin, shots_dir):
    context, page, api = await new_page(browser, origin)
    try:
        api.data["book"]["name"] = LONG_NAME
        await open_book(page, origin)
        await set_interface(page, "b")
        for width in (1440, 360, 390):
            await page.set_viewport_size({"width": width, "height": 844})
            await expect(page.get_by_role("heading", name=LONG_NAME, exact=True)).to_be_visible()
            heading_box = await page.locator(".book-heading h1").bounding_box()
            assert heading_box and heading_box["height"] > 40, "长账本标题没有自然换行"
            await no_overflow(page, f"long-title/{width}")
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

    for interface in ("a", "b"):
        context, page, api = await new_page(browser, origin, api_mode="empty")
        try:
            await open_book(page, origin)
            await set_interface(page, interface)
            for width in (1440, 360, 390):
                await page.set_viewport_size({"width": width, "height": 1000 if width == 1440 else 844})
                await page.goto(f"{origin}/books/{BOOK}?tab=overview&keep=original", wait_until="networkidle")
                await expect(page.locator(".personal-balance")).to_contain_text("暂时没有共同开销")
                await assert_header_order(page, interface, "overview", width)
                await no_overflow(page, f"empty-book/{interface}/{width}")
            baseline.assert_isolated(api, page)
        finally:
            await context.close()

    for interface in ("a", "b"):
        for width in (1440, 360, 390):
            context, page, api = await new_page(browser, origin, api_mode="error")
            try:
                await context.add_init_script(f"localStorage.setItem('heji.interface', '{interface}');")
                await page.set_viewport_size({"width": width, "height": 1000 if width == 1440 else 844})
                await page.goto(f"{origin}/books/{BOOK}?tab=overview&keep=original", wait_until="networkidle", timeout=10000)
                await expect(page.locator(".book-utility-bar")).to_be_visible()
                await expect(page.get_by_role("alert")).to_contain_text("模拟账本暂不可用")
                await no_overflow(page, f"error-book/{interface}/{width}")
                api.mode = "normal"
                await page.get_by_role("button", name="重新加载", exact=True).click()
                await expect(page.locator(".book-heading")).to_be_visible()
                await assert_header_order(page, interface, "overview", width)
                await no_overflow(page, f"retry-restored/{interface}/{width}")
                baseline.assert_isolated(api, page)
            finally:
                await context.close()

    context, page, api = await new_page(browser, origin)
    try:
        api.data["book"]["isArchived"] = True
        await open_book(page, origin)
        for interface, width in (("b", 390), ("a", 360)):
            await set_interface(page, interface)
            await page.set_viewport_size({"width": width, "height": 844})
            nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
            await expect(nav.get_by_role("button")).to_have_count(4)
            await expect(page.get_by_role("button", name="刷新账本", exact=True)).to_be_visible()
            await expect(page.get_by_role("button", name="＋ 记一笔", exact=True)).to_have_count(0)
            await no_overflow(page, f"archived/{interface}/{width}")
            if shots_dir and interface == "a" and width == 360:
                await page.screenshot(path=str(shots_dir / "a-360-archived-header.png"), full_page=True)
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

    context, page, api = await new_page(browser, origin)
    try:
        await page.set_viewport_size({"width": 390, "height": 844})
        await open_book(page, origin)
        nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
        await expect(nav.get_by_role("button")).to_have_count(5)
        await expect(page.get_by_role("button", name="＋ 记一笔", exact=True)).to_be_hidden()
        await expect(nav.get_by_role("button", name="记一笔开销", exact=True)).to_be_visible()
        await nav.get_by_role("button", name="记一笔开销", exact=True).click()
        await expect(page.locator('section[aria-label="开销录入表单"]')).to_be_visible()
        await expect(page).to_have_url(re.compile(r"[?&]keep=original(?:&|$)"))
        baseline.assert_isolated(api, page, mutations=0)
    finally:
        await context.close()


async def focus_case(browser, origin):
    context, page, api = await new_page(browser, origin)
    try:
        await open_book(page, origin, "expenses")
        back = page.get_by_role("link", name="← 我的账本", exact=True)
        for _ in range(10):
            await page.keyboard.press("Tab")
            if await back.evaluate("el => document.activeElement === el"):
                break
        await expect(back).to_be_focused()
        await expect(back).to_have_css("outline-style", "solid")
        refresh = page.get_by_role("button", name="刷新账本", exact=True)
        await refresh.focus()
        await expect(refresh).to_be_focused()
        await no_overflow(page, "keyboard-focus")
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:5174")
    parser.add_argument("--shots-dir", type=Path, default=None, help="可选截图目录；不得位于仓库内或仓库上级")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    assert urlsplit(origin).hostname in ("127.0.0.1", "localhost"), "只允许本地前端地址"
    shots_dir = args.shots_dir.resolve() if args.shots_dir else None
    if shots_dir:
        assert not shots_dir.is_relative_to(ROOT) and not ROOT.is_relative_to(shots_dir), "截图目录不得位于仓库内或仓库上级"
        shots_dir.mkdir(parents=True, exist_ok=True)
    expect.set_options(timeout=TIMEOUT)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            await layout_cases(browser, origin, shots_dir)
            await sync_states(browser, origin)
            await content_states(browser, origin, shots_dir)
            await focus_case(browser, origin)
        finally:
            await browser.close()
    print("T12 isolated browser regression passed: A/B headers, states, routes and mobile navigation.")


if __name__ == "__main__":
    asyncio.run(main())
