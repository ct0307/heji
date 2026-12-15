"""T12–T15 账本界面回归；所有 API 与 WebSocket 均使用本地隔离模拟。"""
import argparse
import asyncio
import csv
import importlib.util
import io
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import copy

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


async def new_page(browser, origin, *, socket_mode="connecting", api_mode="normal",
                   api_class=baseline.MockApi, timezone_id=None):
    context = await browser.new_context(
        viewport={"width": 1440, "height": 1000}, service_workers="block",
        timezone_id=timezone_id,
    )
    context.set_default_timeout(TIMEOUT)
    api = api_class(origin, api_mode)
    await context.route("**/*", api.route)

    async def route_socket(socket):
        path = urlsplit(socket.url).path
        if path == "/":
            socket.send('{"type":"connected"}')
            return
        if socket_mode == "offline":
            await socket.close(code=1011, reason="simulated offline")
            return

        if socket_mode == "revoked":
            page.test_socket = socket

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
    topbar = page.locator(".app-topbar")
    heading = page.locator(".book-heading")
    content = page.locator(".book-content")
    boxes = [await node.bounding_box() for node in (topbar, heading, content)]
    assert all(boxes), f"{interface}/{tab}/{width} 顶栏、页头或正文缺少布局盒"
    assert boxes[0]["y"] + boxes[0]["height"] <= boxes[1]["y"] + 2, f"{interface}/{tab}/{width} 顶栏未在标题上方"
    assert boxes[1]["y"] + boxes[1]["height"] <= boxes[2]["y"] + 2, f"{interface}/{tab}/{width} 标题未在正文上方"
    switcher = await page.locator(".topbar-left .book-switcher").bounding_box()
    sync = await page.locator(".topbar-right .topbar-sync").bounding_box()
    assert switcher and sync and switcher["x"] + switcher["width"] + 3 <= sync["x"], (
        f"{interface}/{tab}/{width} 账本切换与同步按钮重叠"
    )
    if width > 700:
        tabs_nav = page.locator(".book-tabs")
        await expect(tabs_nav).to_be_visible()
        await expect(page.locator(".mobile-book-nav")).to_be_hidden()
        await expect(tabs_nav.get_by_role("button")).to_have_count(5)
        tabs = await tabs_nav.bounding_box()
        assert tabs, f"{interface}/{tab}/{width} 缺少五平级页签盒"
        assert boxes[1]["y"] + boxes[1]["height"] <= tabs["y"] + 2, f"{interface}/{tab}/{width} 页签未在标题下方"
        assert tabs["y"] - (boxes[1]["y"] + boxes[1]["height"]) < 60, f"{interface}/{tab}/{width} 页头与页签间有明显空行"
        assert tabs["y"] + tabs["height"] <= boxes[2]["y"] + 2, f"{interface}/{tab}/{width} 正文未在页签下方"
        assert boxes[2]["y"] - (tabs["y"] + tabs["height"]) < 60, f"{interface}/{tab}/{width} 页签与正文间有明显空行"
    else:
        await expect(page.locator(".book-tabs")).to_be_hidden()
        await expect(page.locator(".mobile-book-nav")).to_be_visible()
        assert boxes[2]["y"] - (boxes[1]["y"] + boxes[1]["height"]) < 80, f"{interface}/{tab}/{width} 手机页头与正文间有明显空行"
    if tab == "overview":
        overview = await page.locator(".overview-page .ledger-overview").bounding_box()
        assert overview, f"{interface}/{tab}/{width} 总览概览盒未位于总览内容区内"
        assert overview["y"] >= boxes[2]["y"] - 2, f"{interface}/{width} 总览概览盒未位于正文区内"


async def layout_cases(browser, origin, shots_dir):
    for interface in ("a", "b", "c", "d"):
        context, page, api = await new_page(browser, origin, socket_mode="live")
        try:
            await open_book(page, origin)
            await set_interface(page, interface)
            for width in (1440, 701, 700, 360, 390):
                await page.set_viewport_size({"width": width, "height": 1000 if width >= 701 else 844})
                await page.goto(f"{origin}/books/{BOOK}?tab=overview&keep=original", wait_until="networkidle")
                await expect(page.locator(".book-heading")).to_be_visible()
                if width > 700:
                    tabs_to_click = (("overview", "总览"), ("expenses", "开销明细"), ("settlement", "结算与确认"), ("reports", "统计分析"), ("members", "成员与记录"))
                    tab_y_positions = []
                    heading_y_positions = []
                    for tab_id, label in tabs_to_click:
                        await page.locator(".book-tabs").get_by_role("button", name=re.compile(re.escape(label))).click()
                        await expect(page).to_have_url(re.compile(rf"[?&]tab={tab_id}(?:&|$)"))
                        await assert_header_order(page, interface, tab_id, width)
                        await no_overflow(page, f"{interface}/{width}/{tab_id}")
                        heading_y_positions.append((await page.locator(".book-heading").bounding_box())["y"])
                        tab_y_positions.append((await page.locator(".book-tabs").bounding_box())["y"])
                        if tab_id == "overview" and width == 1440 and shots_dir:
                            await page.screenshot(path=str(shots_dir / f"{interface}-1440-overview-header.png"), full_page=True)
                    assert max(heading_y_positions) - min(heading_y_positions) < 2, f"{interface}/{width} 切换 Tab 时页头纵向跳动：{heading_y_positions}"
                    assert max(tab_y_positions) - min(tab_y_positions) < 2, f"{interface}/{width} 切换 Tab 时导航栏纵向跳动：{tab_y_positions}"
                else:
                    for tab_id in ("overview", "expenses", "settlement", "members"):
                        await page.goto(f"{origin}/books/{BOOK}?tab={tab_id}&keep=original", wait_until="networkidle")
                        await expect(page.locator(".book-heading")).to_be_visible()
                        await assert_header_order(page, interface, tab_id, width)
                        await no_overflow(page, f"{interface}/{width}/{tab_id}")
                await expect(page).to_have_url(re.compile(r"[?&]keep=original(?:&|$)"))
            baseline.assert_isolated(api, page)
        finally:
            await context.close()


async def sync_states(browser, origin):
    for mode, expected, visible_text, tooltip_text in (
        ("connecting", "connecting", "连接中", "正在连接账本更新"),
        ("live", "live", "已同步", "正在接收账本更新"),
        ("offline", "offline", "连接中断", "实时连接中断"),
    ):
        context, page, api = await new_page(browser, origin, socket_mode=mode)
        try:
            await open_book(page, origin)
            refresh_btn = page.locator(".app-topbar").get_by_role("button", name=re.compile(re.escape(tooltip_text)))
            await expect(refresh_btn).to_be_visible()
            await expect(refresh_btn).to_have_attribute("data-state", expected)
            await expect(refresh_btn).to_contain_text(visible_text)
            status = page.locator(".app-topbar [role='status']")
            await expect(status).to_have_attribute("data-state", expected)
            await expect(status).to_contain_text(tooltip_text)
            baseline.assert_isolated(api, page)
        finally:
            await context.close()


    # 完成加载后再撤销订阅，避免初次请求覆盖被移除状态。
    context, page, api = await new_page(browser, origin, socket_mode="revoked")
    try:
        await open_book(page, origin)
        page.test_socket.send('{"type":"SUBSCRIPTION_REVOKED","bookId":"' + BOOK + '"}')
        await expect(page.get_by_role("alert")).to_contain_text("你已不在这个账本中")
        await expect(page.locator(".book-heading")).to_have_count(0)
        refresh = page.locator(".app-topbar .topbar-sync")
        await expect(refresh).to_have_attribute("data-state", "stopped")
        await expect(refresh).to_contain_text("同步已停止")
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

    for interface in ("a", "b", "c", "d"):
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

    for interface in ("a", "b", "c", "d"):
        for width in (1440, 360, 390):
            context, page, api = await new_page(browser, origin, api_mode="error")
            try:
                await context.add_init_script(f"localStorage.setItem('heji.interface', '{interface}');")
                await page.set_viewport_size({"width": width, "height": 1000 if width == 1440 else 844})
                await page.goto(f"{origin}/books/{BOOK}?tab=overview&keep=original", wait_until="networkidle", timeout=10000)
                await expect(page.locator(".app-topbar")).to_be_visible()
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
            await expect(page.locator(".app-topbar .topbar-sync")).to_be_visible()
            await expect(page.get_by_role("button", name=re.compile("记一笔"))).to_have_count(0)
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
        modal = page.get_by_role("dialog", name="记一笔", exact=True)
        await expect(modal).to_be_visible()
        await expect(page).to_have_url(re.compile(r"[?&]tab=overview(?:&|$)"))
        await expect(page).to_have_url(re.compile(r"[?&]keep=original(?:&|$)"))
        await page.keyboard.press("Escape")
        await expect(modal).to_be_hidden()
        baseline.assert_isolated(api, page, mutations=0)
    finally:
        await context.close()


async def focus_case(browser, origin):
    context, page, api = await new_page(browser, origin)
    try:
        await open_book(page, origin, "expenses")
        back = page.locator(".app-topbar .brand")
        for _ in range(10):
            await page.keyboard.press("Tab")
            if await back.evaluate("el => document.activeElement === el"):
                break
        await expect(back).to_be_focused()
        await expect(back).to_have_css("outline-style", "solid")
        refresh = page.locator(".app-topbar .topbar-sync")
        await refresh.focus()
        await expect(refresh).to_be_focused()
        await no_overflow(page, "keyboard-focus")
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


class ReportMockApi(baseline.MockApi):
    """仅在本脚本扩展查询、报表数据和错误；其余接口沿用隔离白名单。"""
    def __init__(self, origin, mode="normal"):
        super().__init__(origin, mode)
        self.report_queries = []
        self.report_error = False
        self.report_gate = None

    async def route(self, route):
        request = route.request
        parsed = urlsplit(request.url)
        if parsed.path == f"/api/v1/books/{BOOK}/reports" and request.method == "GET":
            query = parse_qs(parsed.query)
            self.requests.append(dict(method="GET", path=f"/books/{BOOK}/reports"))
            self.report_queries.append(query)
            if self.report_gate:
                await self.report_gate.wait()
            if self.report_error:
                await route.fulfill(status=503, json={"error": {
                    "code": "MOCK_UNAVAILABLE", "message": "模拟统计暂不可用"}})
                return
            report = copy.deepcopy(self.data["report"])
            report["period"] = {key: query.get(key, [None])[0] for key in ("from", "to")}
            await route.fulfill(json={"data": report})
            return
        await super().route(route)


async def report_page(browser, origin, *, timezone="America/Los_Angeles", date=None):
    context, page, api = await new_page(
        browser, origin, socket_mode="live", api_class=ReportMockApi, timezone_id=timezone)
    if date:
        # 数值构造器使用上下文时区；同时覆盖 Date()、new Date() 和 Date.now()。
        await context.add_init_script("""(() => {
          const NativeDate = Date;
          const fixed = new NativeDate(DATE_PARTS).getTime();
          function FixedDate(...args) {
            if (!new.target) return new NativeDate(fixed).toString();
            return Reflect.construct(NativeDate, args.length ? args : [fixed], new.target);
          }
          Object.setPrototypeOf(FixedDate, NativeDate);
          FixedDate.prototype = NativeDate.prototype;
          FixedDate.now = () => fixed;
          globalThis.Date = FixedDate;
        })();""".replace("DATE_PARTS", ", ".join(map(str, date))))
    return context, page, api


async def choose_period(page, api, label, start, end):
    before = len(api.report_queries)
    async with page.expect_response(lambda response: urlsplit(response.url).path == f"/api/v1/books/{BOOK}/reports"):
        await page.get_by_role("button", name=label, exact=True).click()
    await expect(page.get_by_role("button", name="查看期间统计", exact=True)).to_be_enabled()
    await expect(page.get_by_label("统计开始日期", exact=True)).to_have_value(start)
    await expect(page.get_by_label("统计结束日期", exact=True)).to_have_value(end)
    assert len(api.report_queries) == before + 1, "快捷项应只发一次统计请求"
    assert api.report_queries[-1] == ({"from": [start], "to": [end]} if start else {})
    selected = page.locator('.report-presets button[aria-pressed="true"]')
    await expect(selected).to_have_count(1)
    await expect(selected).to_have_text(label)


async def report_dates(browser, origin):
    for timezone, date, cases in (
        ("America/Los_Angeles", (2024, 2, 1, 23, 30), (
            ("本月", "2024-03-01", "2024-03-31"),
            ("上月", "2024-02-01", "2024-02-29"),
            ("近30天", "2024-02-01", "2024-03-01"))),
        ("Asia/Shanghai", (2025, 0, 15, 0, 30), (
            ("上月", "2024-12-01", "2024-12-31"),
            ("近30天", "2024-12-17", "2025-01-15"))),
    ):
        context, page, api = await report_page(browser, origin, timezone=timezone, date=date)
        try:
            await open_book(page, origin, "reports")
            await expect(page.get_by_role("button", name="全部日期", exact=True)).to_have_attribute("aria-pressed", "true")
            for label, start, end in cases:
                await choose_period(page, api, label, start, end)
            await choose_period(page, api, "全部日期", "", "")
            await choose_period(page, api, "本月", cases[0][1] if date[0] == 2024 else "2025-01-01",
                                "2024-03-31" if date[0] == 2024 else "2025-01-31")
            start = page.get_by_label("统计开始日期", exact=True)
            end = page.get_by_label("统计结束日期", exact=True)
            original = (await start.input_value(), await end.input_value())
            for field, value in ((start, original[0]), (end, original[1])):
                await field.fill("2024-01-02")
                await expect(page.locator('.report-presets [aria-pressed="true"]')).to_have_count(0)
                await field.fill(value)
                await expect(page.locator('.report-presets [aria-pressed="true"]')).to_have_count(0)
            await start.fill("2025-02-10")
            await end.fill("2025-02-01")
            before = len(api.report_queries)
            await page.get_by_role("button", name="查看期间统计", exact=True).click()
            await expect(page.get_by_role("alert")).to_contain_text("开始日期不能晚于结束日期")
            await expect(start).to_have_value("2025-02-10")
            await expect(end).to_have_value("2025-02-01")
            # 给意外异步请求一个事件循环窗口，不能仅在点击同一时刻检查计数。
            await page.wait_for_timeout(150)
            assert len(api.report_queries) == before, "非法区间发送了统计请求"
            await expect(page.get_by_role("button", name="查看全部日期", exact=True)).to_have_count(0)
            await choose_period(page, api, "全部日期", "", "")
            api.report_gate = asyncio.Event()
            await page.get_by_role("button", name="本月", exact=True).click()
            await expect(page.get_by_role("status").filter(has_text="正在核对消费统计")).to_be_visible()
            for button in await page.locator(".report-period button").all():
                await expect(button).to_be_disabled()
            api.report_gate.set()
            await expect(page.get_by_role("button", name="本月", exact=True)).to_be_enabled()
            baseline.assert_isolated(api, page)
        finally:
            if api.report_gate:
                api.report_gate.set()
            await context.close()


def report_fixture(api, zero):
    third = "mock-report-zero-member"
    api.data["members"][0]["displayName"] = "超长成员姓名用于检验自然换行" * 5
    api.data["members"][1]["status"] = "LEFT"
    api.data["members"].append(dict(id=third, userId="mock-zero", displayName="零消费成员", status="ACTIVE"))
    ids = [baseline.OWN, baseline.OTHER, third]
    amount = "0" if zero else "100000000000000001"
    api.data["report"] = dict(
        expenseTotalFen="0" if zero else "300000000000000003",
        categories=[dict(category=category, amountFen=amount) for category in ("FOOD", "TRANSPORT", "OTHER")],
        members=[dict(memberId=id, paidFen=amount, shareFen=amount if index < 2 else "0")
                 for index, id in enumerate(ids)],
        ranking=[dict(memberId=id, amountFen=amount if index < 2 else "0", rankNo=rank)
                 for index, (id, rank) in enumerate(zip(ids, ("1", "1", "3")))],
        period={"from": None, "to": None})


async def assert_report_visuals(page, zero):
    await expect(page.locator(".category-percentage")).to_have_text(["0.0%" if zero else "33.3%"] * 3)
    assert await page.locator(".category-bar-fill").evaluate_all(
        "nodes => nodes.map(node => node.style.width)") == (["0%"] * 3 if zero else ["33.3%"] * 3)
    assert await page.locator(".rank-bar").evaluate_all(
        "nodes => nodes.map(node => node.style.width)") == (["0%"] * 3 if zero else ["100%", "100%", "0%"])
    await expect(page.locator(".consumption-ranking .rank-number")).to_have_text(["1", "1", "3"])
    await expect(page.locator(".consumption-ranking > li").nth(1)).to_contain_text("· 已退出")
    await expect(page.locator(".report-members > li").nth(1)).to_contain_text("（已退出）")
    await expect(page.locator(".consumption-ranking > li").nth(2)).to_contain_text("¥0.00")
    await expect(page.locator(".report-total .hero-number")).to_have_text("¥0.00" if zero else "¥3000000000000000.03")
    total = page.locator(".report-total .hero-number")
    await expect(total).to_have_css("white-space", "nowrap")
    assert await total.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    await expect(page.locator(".category-percentage").first).to_have_css("font-size", "13px")
    for preset in await page.locator(".report-presets > button").all():
        box = await preset.bounding_box()
        assert box and box["height"] >= 44
    if zero:
        await expect(page.get_by_text("这段时间没有共同消费，可调整日期或录入开销。", exact=True)).to_be_visible()
    else:
        await expect(page.locator(".report-category-amount")).to_have_text(["¥1000000000000000.01"] * 3)
    assert not re.search(r"NaN|Infinity", await page.locator(".book-content").inner_text())
    # 每个金额的行高与布局高度比较，同时校验文本 Range 仅占一行且未裁切。
    metrics = await page.locator(".report-amount").evaluate_all("""nodes => nodes.map(node => {
      const style = getComputedStyle(node), range = document.createRange();
      range.selectNodeContents(node);
      const rects = [...range.getClientRects()];
      return {text: node.textContent, height: node.getBoundingClientRect().height,
        line: parseFloat(style.lineHeight), nowrap: style.whiteSpace,
        fits: node.scrollWidth <= node.clientWidth + 1,
        rows: new Set(rects.map(rect => Math.round(rect.top))).size};
    })""")
    assert metrics and all(item["nowrap"] == "nowrap" and item["fits"] and item["rows"] == 1
                           and item["height"] <= item["line"] + 1 for item in metrics), metrics


async def report_layouts(browser, origin, shots_dir):
    for interface in ("a", "b", "c", "d"):
        for width in (1440, 360, 390):
            for zero in (False, True):
                context, page, api = await report_page(browser, origin)
                try:
                    report_fixture(api, zero)
                    snapshot = copy.deepcopy(api.data["snapshot"])
                    await context.add_init_script(f"localStorage.setItem('heji.interface', '{interface}');")
                    await page.set_viewport_size(dict(width=width, height=1000 if width == 1440 else 844))
                    await open_book(page, origin, "reports")
                    await assert_report_visuals(page, zero)
                    await no_overflow(page, f"reports/{interface}/{width}/zero={zero}")
                    if not zero and shots_dir and (interface, width) in (("a", 1440), ("b", 360)):
                        await page.screenshot(path=str(shots_dir / f"{interface}-{width}-reports-polish.png"), full_page=True)
                    await expect(page.locator(".ledger-overview")).to_have_count(0)
                    balance_reads = sum(item["path"].endswith("/balances") for item in api.requests)
                    await choose_period(page, api, "本月", *await page.evaluate("""() => {
                      const today = new Date(), y = today.getFullYear(), m = today.getMonth();
                      const format = d => [d.getFullYear(), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-');
                      return [format(new Date(y,m,1)), format(new Date(y,m+1,0))];
                    }"""))
                    await expect(page.locator(".ledger-overview")).to_have_count(0)
                    assert api.data["snapshot"] == snapshot
                    assert sum(item["path"].endswith("/balances") for item in api.requests) == balance_reads
                    api.report_error = True
                    await choose_period(page, api, "全部日期", "", "")
                    await expect(page.get_by_role("alert")).to_contain_text("模拟统计暂不可用")
                    await no_overflow(page, f"reports-error/{interface}/{width}/zero={zero}")
                    api.report_error = False
                    await page.get_by_role("button", name="重新加载统计", exact=True).click()
                    await expect(page.get_by_role("alert")).to_have_count(0)
                    await expect(page.get_by_role("button", name="查看期间统计", exact=True)).to_be_enabled()
                    await assert_report_visuals(page, zero)
                    await no_overflow(page, f"reports-retry/{interface}/{width}/zero={zero}")
                    baseline.assert_isolated(api, page)
                finally:
                    await context.close()


class SettlementMockApi(baseline.MockApi):
    """T14 的读取、冲突和短时窗口均在内存模拟，未知请求仍由基类拒绝。"""
    def __init__(self, origin, mode="normal"):
        super().__init__(origin, mode)
        self.list_error = False
        self.preview_error = False
        self.stale = False
        self.confirms = []
        self.preview_reads = 0
        self.preview_gate = None
        self.window_read_gate = None
        self.window_gate = None
        self.window_posts = 0
        self.window_closed = False
        if mode != "empty":
            self.data["snapshot"]["suggestions"].append(dict(
                fromMemberId=baseline.OWN, toMemberId=baseline.OTHER, amountFen="12345"))
            original = self.data["requests"][0]
            self.data["requests"] = [dict(original, id=original["id"] if i == 0 else f"pending-{i}",
                kind="NORMAL" if i < 2 else "REVERSAL",
                counterpartyMemberId=baseline.OWN if i % 2 == 0 else baseline.OTHER,
                initiatorMemberId=baseline.OTHER if i % 2 == 0 else baseline.OWN,
                note="用于核对长说明自然换行与手机操作区域" * 3) for i in range(4)]
            self.data["members"][1]["displayName"] = "用于结算核对的长姓名成员"

    def window(self):
        result = super().window()
        if self.window_started:
            now = baseline.datetime.now(baseline.timezone.utc)
            expires = self.window_started + baseline.timedelta(seconds=6)
            result["expiresAt"] = expires.isoformat()
            if self.window_closed or now >= expires:
                result.update(state="CLOSED" if self.window_closed else "EXPIRED", canClose=False)
        return result

    async def route(self, route):
        request = route.request
        path = urlsplit(request.url).path.removeprefix("/api/v1")
        base = f"/books/{BOOK}"
        preview_path = f"{base}/transfer-requests/{baseline.REQUEST}/preview"
        confirm_path = preview_path.removesuffix("preview") + "confirm"
        window_path = preview_path.removesuffix("preview") + "settlement-window"
        if request.method == "GET" and path == base + "/settlement-window" and self.window_read_gate:
            await self.window_read_gate.wait()
        handled = (request.method == "GET" and path == preview_path or
                   request.method == "GET" and path == base + "/transfer-requests" and self.list_error or
                   request.method == "GET" and path == base + "/transfers" and "transfers" in self.data or
                   request.method == "POST" and path in (confirm_path, window_path, base + "/settlement-windows/mock-window/close"))
        if not handled:
            await super().route(route)
            return
        self.requests.append(dict(method=request.method, path=path))
        if request.method == "GET" and path == base + "/transfer-requests" or path == preview_path and self.preview_error:
            await route.fulfill(status=503, json={"error": {"code": "MOCK_UNAVAILABLE", "message": "模拟加载转账失败"}})
            return
        if request.method == "GET" and path == base + "/transfers":
            data = self.data["transfers"]
        elif path == preview_path:
            self.preview_reads += 1
            if self.preview_gate:
                await self.preview_gate.wait()
            data = self.data["preview"]
        elif path == confirm_path:
            self.confirms.append(dict(body=request.post_data_json, key=request.headers.get("idempotency-key")))
            if self.stale and len(self.confirms) == 1:
                self.data["preview"] = copy.deepcopy(self.data["preview"])
                self.data["preview"].update(expectedRequestRevision="2", expectedFinancialVersion="8")
                self.data["preview"]["request"]["revision"] = "2"
                self.data["preview"]["beforeBalances"][0]["balanceFen"] = "6050"
                await route.fulfill(status=409, json={"error": {"code": "PREVIEW_STALE", "message": "预览已过期"}})
                return
            self.data["requests"] = []
            data = {}
        elif path == window_path:
            self.window_posts += 1
            if self.window_gate:
                await self.window_gate.wait()
            self.window_started = baseline.datetime.now(baseline.timezone.utc)
            data = dict(window=self.window(), preview=self.data["preview"])
        else:
            self.window_closed = True
            data = self.window()
        await route.fulfill(json={"data": copy.deepcopy(data)})


async def settlement_page(browser, origin, mode="normal"):
    context, page, api = await new_page(browser, origin, api_mode=mode, api_class=SettlementMockApi)
    await context.add_init_script("""(() => {
      window.previewScrolls = [];
      const original = Element.prototype.scrollIntoView;
      Element.prototype.scrollIntoView = function(options) {
        if (this.matches('[aria-label="转账确认预览"]')) window.previewScrolls.push(options);
        return original.call(this, options);
      };
    })();""")
    return context, page, api


async def settlement_layout(page, label):
    await no_overflow(page, label)
    # 文本及操作自身不裁切；只查可见的结算内容，保留长姓名自然换行。
    nodes = page.locator('.book-content > :is(div, section):visible '
                         ':is(h2, .row-amount, .status-pill, button, .window-controls p):visible')
    assert await nodes.evaluate_all("""nodes => nodes.length > 0 && nodes.every(el =>
        el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1)"""), label
    nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
    if await nav.is_visible():
        await page.evaluate("scrollTo(0, document.documentElement.scrollHeight)")
        last = page.get_by_text("双方确认后，记录会出现在这里。", exact=True)
        content_box, nav_box = await last.bounding_box(), await nav.bounding_box()
        assert content_box and nav_box and content_box["y"] + content_box["height"] <= nav_box["y"], label


async def settlement_layouts(browser, origin, shots_dir):
    for interface in ("a", "b", "c", "d"):
        for width in (1440, 360, 390):
            for mode in ("normal", "empty", "error", "archived"):
                context, page, api = await settlement_page(browser, origin, "empty" if mode == "empty" else "normal")
                try:
                    api.list_error = mode == "error"
                    if mode == "normal":
                        api.data["members"].append(dict(id="second-recipient", userId="mock-second",
                                                        displayName="另一位收款人", status="ACTIVE"))
                    api.data["book"]["isArchived"] = mode == "archived"
                    await context.add_init_script(f"localStorage.setItem('heji.interface', '{interface}');")
                    await page.set_viewport_size(dict(width=width, height=1000 if width == 1440 else 844))
                    await open_book(page, origin, "settlement")
                    if mode == "error":
                        await expect(page.get_by_role("alert")).to_contain_text("模拟加载转账失败")
                        await settlement_layout(page, f"{interface}/{width}/error")
                        api.list_error = False
                        await page.get_by_role("button", name="刷新登记", exact=True).click()
                        await expect(page.locator(".transfer-list > li")).to_have_count(4)
                    elif mode == "empty":
                        await expect(page.get_by_text("账目已平，大家谁也不欠谁啦", exact=True)).to_be_visible()
                        await expect(page.get_by_text("暂无待确认的收款或冲正", exact=True)).to_be_visible()
                    elif mode == "archived":
                        await expect(page.locator(".settlement-columns form")).to_have_count(0)
                        await expect(page.get_by_role("button", name="填入登记表", exact=True)).to_have_count(0)
                    else:
                        await expect(page.locator(".pending-transfers h2")).to_contain_text("待确认收款")
                        await expect(page.locator(".settlement-suggestions h2")).to_contain_text("推荐这样结清")
                        await expect(page.get_by_role("button", name="确认已转出", exact=True)).to_be_visible()
                        rows = page.locator(".suggestion-list > li")
                        await expect(rows.nth(0)).to_contain_text("待对方付款")
                        await expect(rows.nth(0).get_by_role("button")).to_have_count(0)
                        picker = page.get_by_role("group", name="收款人", exact=True)
                        await expect(picker.get_by_role("radio")).to_have_count(2)
                        await expect(picker.locator("input:checked")).to_have_count(0)
                        alternative = picker.get_by_role("radio", name="另一位收款人", exact=True)
                        if width == 390:
                            await picker.locator("label").filter(has_text="另一位收款人").locator(".member-avatar").click()
                            await expect(alternative).to_be_checked()
                            await expect(page.get_by_label("转账金额（元）", exact=True)).to_have_value("")
                        await rows.nth(1).get_by_role("button", name="填入登记表", exact=True).click()
                        recipient = page.get_by_role("radio", name="用于结算核对的长姓名成员", exact=True)
                        await expect(alternative).not_to_be_checked()
                        await expect(recipient).to_be_checked()
                        assert api.mutations() == [], "点选收款人或回填建议不应提交登记"
                        await expect(recipient).to_have_value(baseline.OTHER)
                        await expect(page.get_by_label("转账金额（元）", exact=True)).to_have_value("123.45")
                        await expect(page.get_by_label("转账金额（元）", exact=True)).to_be_focused()
                        await expect(page.get_by_role("status").filter(has_text="已填入建议金额")).to_be_visible()
                        pending = page.locator(".transfer-list > li")
                        for row in await pending.all():
                            title = row.locator("h3")
                            await expect(title).to_have_css("font-size", "17px")
                            assert await row.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                            for action in await row.get_by_role("button").all():
                                box = await action.bounding_box()
                                assert box and box["height"] >= 44, (interface, width, await action.inner_text())
                            amount = row.locator(".row-amount")
                            await expect(amount).to_have_css("white-space", "nowrap")
                            assert await amount.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                        for i in range(4):
                            row = pending.nth(i)
                            await expect(row).to_contain_text("待自己核对" if i % 2 == 0 else "待对方核对")
                            if i >= 2:
                                await expect(row).to_contain_text("撤销错误登记")
                            await expect(row.get_by_role("button", name="核对并预览", exact=True)).to_have_count(1 if i % 2 == 0 else 0)
                            await expect(row.get_by_role("button", name="拒绝登记", exact=True)).to_have_count(1 if i % 2 == 0 else 0)
                            await expect(row.get_by_role("button", name="取消登记", exact=True)).to_have_count(i % 2)
                        assert await pending.nth(0).evaluate("el => getComputedStyle(el).borderLeftWidth") != await pending.nth(1).evaluate("el => getComputedStyle(el).borderLeftWidth")
                        if interface == "a" and width == 1440:
                            left, right = [await page.locator(".settlement-columns > section").nth(i).bounding_box() for i in (0, 1)]
                            assert abs(left["y"] - right["y"]) < 1 and left["height"] < right["height"]
                            await expect(page.locator(".settlement-columns")).to_have_css("align-items", "start")
                            report_columns = page.locator(".report-columns")
                            await expect(report_columns).to_have_count(1)
                            assert await report_columns.evaluate("el => getComputedStyle(el).alignItems") != "start"
                            if shots_dir:
                                await page.screenshot(path=str(shots_dir / "a-1440-settlement-polish.png"), full_page=True)
                        if interface == "b" and width == 360:
                            await pending.nth(0).get_by_role("button", name="核对并预览", exact=True).click()
                            await expect(page.locator('[aria-label="转账确认预览"] h2')).to_be_focused()
                            if shots_dir:
                                await page.screenshot(path=str(shots_dir / "b-360-settlement-preview.png"), full_page=True)
                    await settlement_layout(page, f"{interface}/{width}/{mode}")
                    baseline.assert_isolated(api, page)
                finally:
                    await context.close()


async def open_settlement_preview(page):
    await page.locator(".transfer-list > li").first.get_by_role("button", name="核对并预览", exact=True).click()
    panel = page.get_by_role("region", name="转账确认预览", exact=True)
    await expect(panel.locator("h2")).to_be_focused()
    await expect(panel.locator("h2")).to_have_attribute("tabindex", "-1")
    return panel


def is_settlement_get(request, resource):
    return request.method == "GET" and urlsplit(request.url).path == f"/api/v1/books/{BOOK}/{resource}"


async def hide_and_restore_settlement(page):
    async with page.expect_event("requestfinished", lambda req: is_settlement_get(req, "settlement-window")) as window:
        await page.evaluate("""() => {
          const original = Object.getOwnPropertyDescriptor(document, 'visibilityState');
          try {
            for (const state of ['hidden', 'visible']) {
              Object.defineProperty(document, 'visibilityState', { configurable: true, value: state });
              document.dispatchEvent(new Event('visibilitychange'));
            }
          } finally {
            if (original) Object.defineProperty(document, 'visibilityState', original);
            else delete document.visibilityState;
          }
        }""")
    response = await (await window.value).response()
    assert response and response.ok


async def settlement_delayed_preview_focus(browser, origin):
    context, page, api = await settlement_page(browser, origin)
    try:
        await open_book(page, origin, "settlement")
        trigger = page.locator(".transfer-list > li").first.get_by_role("button", name="核对并预览", exact=True)
        amount = page.get_by_label("转账金额（元）", exact=True)
        panel = page.get_by_role("region", name="转账确认预览", exact=True)
        dismiss = panel.get_by_role("button", name="暂不确认", exact=True)
        nav = page.get_by_role("navigation", name="账本导航", exact=True)
        preview_resource = f"transfer-requests/{baseline.REQUEST}/preview"
        scrolls = await page.evaluate("previewScrolls.length")

        for switch_tab in (False, True):
            api.preview_gate = asyncio.Event()
            try:
                async with page.expect_request(lambda request: is_settlement_get(request, preview_resource)):
                    await trigger.click()
                await expect(panel).to_be_hidden()
                if switch_tab:
                    await nav.get_by_role("button", name="总览", exact=True).click()
                    await expect(amount).to_be_hidden()
                    await nav.get_by_role("button", name=re.compile("^结算")).click()
                    await expect(amount).to_be_visible()
                    # 清除导航按钮焦点，单独验证切页代次的保护。
                    await page.evaluate("document.activeElement.blur()")
                    assert await page.evaluate("document.activeElement === document.body")
                else:
                    await amount.focus()
                    await expect(amount).to_be_focused()
            finally:
                api.preview_gate.set()

            await expect(panel).to_be_visible()
            await expect(trigger).to_be_enabled()
            if switch_tab:
                assert await page.evaluate("document.activeElement === document.body")
            else:
                await expect(amount).to_be_focused()
            assert await page.evaluate("previewScrolls.length") == scrolls
            await dismiss.click()

        api.window_read_gate = asyncio.Event()
        try:
            async with page.expect_request(lambda request: is_settlement_get(request, "settlement-window")):
                await trigger.click()
            await expect(panel.locator("h2")).to_be_focused()
            await expect(dismiss).to_be_disabled()
            assert await page.evaluate("previewScrolls.length") == scrolls + 1
        finally:
            api.window_read_gate.set()
        await expect(dismiss).to_be_enabled()
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


async def settlement_focus_and_guards(browser, origin):
    context, page, api = await settlement_page(browser, origin)
    try:
        await open_book(page, origin, "settlement")
        for motion, behavior in (("no-preference", "smooth"), ("reduce", "auto")):
            await page.emulate_media(reduced_motion=motion)
            panel = await open_settlement_preview(page)
            assert await page.evaluate("previewScrolls.at(-1).behavior") == behavior
            await panel.get_by_role("button", name="暂不确认", exact=True).click()
        api.preview_error = True
        # 原生 disabled 按钮会失去焦点，用稳定的金额输入记录是否被主动抢焦点。
        amount = page.get_by_label("转账金额（元）", exact=True)
        await amount.focus()
        await page.locator(".transfer-list > li").first.get_by_role("button", name="核对并预览", exact=True).evaluate("el => el.click()")
        await expect(page.get_by_role("alert")).to_contain_text("模拟加载转账失败")
        await expect(amount).to_be_focused()
        assert await page.evaluate("previewScrolls.length") == 2
        api.preview_error = False
        panel = await open_settlement_preview(page)
        check = panel.get_by_role("checkbox")
        confirm = panel.get_by_role("button", name="确认收到款项", exact=True)
        await check.check()
        await amount.focus()
        scrolls = await page.evaluate("previewScrolls.length")
        refresh = page.locator(".app-topbar .topbar-sync")
        async with page.expect_event("requestfinished", lambda req: is_settlement_get(req, "settlement-window")) as window:
            async with page.expect_event("requestfinished", lambda req: is_settlement_get(req, "transfer-requests")) as requests:
                await refresh.evaluate("el => el.click()")
        for request in (await window.value, await requests.value):
            response = await request.response()
            assert response and response.ok
        await expect(page.get_by_role("button", name="刷新登记", exact=True)).to_be_enabled()
        await expect(amount).to_be_focused()
        assert await page.evaluate("previewScrolls.length") == scrolls
        await expect(check).to_be_checked()
        await expect(confirm).to_be_enabled()
        await hide_and_restore_settlement(page)
        await expect(check).not_to_be_checked()
        await expect(confirm).to_be_disabled()
        await expect(amount).to_be_focused()
        assert await page.evaluate("previewScrolls.length") == scrolls
        api.stale = True
        before = await panel.locator(".preview-balances").inner_text()
        await check.check()
        await amount.focus()
        reads = api.preview_reads
        await confirm.evaluate("el => el.click()")
        await expect(panel.get_by_role("status").filter(has_text="以下是最新预览，请重新核对后确认。")).to_be_visible()
        await expect(check).not_to_be_checked()
        await expect(confirm).to_be_disabled()
        assert await panel.locator(".preview-balances").inner_text() != before
        await expect(panel.locator(".preview-balances")).to_contain_text("60.50")
        await expect(amount).to_be_focused()
        await page.wait_for_timeout(150)
        assert len(api.confirms) == 1 and api.preview_reads == reads + 1
        assert await page.evaluate("previewScrolls.length") == scrolls
        await check.check()
        await confirm.click()
        await expect(page.get_by_role("status").filter(has_text="双方确认已保存")).to_be_visible()
        assert [item["body"] for item in api.confirms] == [
            dict(expectedRequestRevision="1", expectedFinancialVersion="7"),
            dict(expectedRequestRevision="2", expectedFinancialVersion="8")]
        assert all(item["key"] for item in api.confirms) and api.confirms[0]["key"] != api.confirms[1]["key"]
        baseline.assert_isolated(api, page, mutations=2)
    finally:
        await context.close()

    context, page, api = await settlement_page(browser, origin)
    try:
        await open_book(page, origin, "settlement")
        panel = await open_settlement_preview(page)
        api.window_gate = asyncio.Event()
        toggle = page.get_by_role("button", name=re.compile("高并发核对保护"))
        await expect(toggle).to_have_attribute("aria-expanded", "false")
        await expect(panel.get_by_role("button", name="申请短时结算窗口", exact=True)).to_have_count(0)
        await toggle.click()
        await expect(toggle).to_have_attribute("aria-expanded", "true")
        apply = panel.get_by_role("button", name="申请短时结算窗口", exact=True)
        await apply.evaluate("el => { el.click(); el.click(); }")
        await expect(panel.get_by_role("button", name="重试原窗口申请", exact=True)).to_be_disabled()
        await expect(panel.get_by_role("checkbox")).to_be_disabled()
        await page.wait_for_timeout(150)
        assert api.window_posts == 1
        api.window_gate.set()
        await expect(panel.get_by_role("status").filter(has_text="窗口剩余")).to_be_visible()
        await expect(panel.locator(".window-controls")).to_contain_text("窗口不会自动续期")
        check = panel.get_by_role("checkbox")
        confirm = panel.get_by_role("button", name="确认收到款项", exact=True)
        await expect(check).to_be_enabled()
        await check.check()
        amount = page.get_by_label("转账金额（元）", exact=True)
        await amount.focus()
        scrolls = await page.evaluate("previewScrolls.length")
        await hide_and_restore_settlement(page)
        await expect(check).not_to_be_checked()
        await expect(confirm).to_be_disabled()
        await expect(amount).to_be_focused()
        assert await page.evaluate("previewScrolls.length") == scrolls
        await check.check()
        # 同一 Vue 组件切页隐藏/恢复：不重新导航或重建实例。
        await page.get_by_role("navigation", name="账本导航", exact=True).get_by_role("button", name="总览", exact=True).click()
        await page.get_by_role("navigation", name="账本导航", exact=True).get_by_role("button", name=re.compile("^结算")).click()
        await expect(check).not_to_be_checked()
        await expect(confirm).to_be_disabled()
        assert await page.evaluate("document.activeElement.tagName") != "H2"
        await check.check()
        await expect(check).to_be_disabled(timeout=10000)
        await expect(check).not_to_be_checked()
        await expect(confirm).to_be_disabled()
        await expect(panel.get_by_role("button", name="重新打开预览", exact=True)).to_be_visible()
        assert await page.evaluate("previewScrolls.length") == scrolls
        await panel.get_by_role("button", name="关闭窗口", exact=True).click()
        await expect(panel.get_by_role("status").filter(has_text="结算窗口已结束。请重新打开预览")).to_be_visible()
        assert api.window_closed and api.window_posts == 1 and not api.confirms
        baseline.assert_isolated(api, page, mutations=2)
    finally:
        await context.close()


T15_LONG_NAME = "ABCDEFGHIJ" * 4
T15_LONG_NOTE = "用于核对换行的超长共同开销用途" * 6
T15_AUDIT_EMPTY = "还没有操作记录。成员变动、开销修改和转账确认都会按时间记录在这里。"
T15_AUDIT_LOADING = "正在读取操作历史…"
T15_AUDIT_ERROR = "模拟加载操作历史失败"
T15_EXPENSE_ERROR = "模拟加载开销失败"


class ExpenseAuditMockApi(baseline.MockApi):
    def __init__(self, origin, mode="normal"):
        super().__init__(origin, mode)
        self.data["members"][1]["displayName"] = T15_LONG_NAME
        self.expenses_fail = False
        self.detail_gate = asyncio.Event()
        self.audit_gate = asyncio.Event()
        self.audit_fail = False
        self.audit_events = []
        if self.data["expenses"]:
            own = self.data["expenses"][0]
            self.data["expenses"] += [
                dict(own, id="mock-proxy", paidByMemberId=baseline.OTHER,
                     occurredOn="2026-11-17", note="代录的交通费", category="TRANSPORT"),
                dict(own, id="mock-large", paidByMemberId=baseline.OTHER,
                     occurredOn="2026-11-16", note=T15_LONG_NOTE, amountFen="100000000",
                     shares=[dict(memberId=member, amountFen="50000000")
                             for member in (baseline.OWN, baseline.OTHER)]),
                dict(own, id="mock-voided", occurredOn="2026-11-15", note="已撤销的晚餐",
                     isVoided=True, revision="2"),
            ]

    async def route(self, route):
        request = route.request
        path = urlsplit(request.url).path
        base = f"/api/v1/books/{BOOK}/"
        if request.method != "GET" or not path.startswith(base):
            await super().route(route)
            return
        resource = path.removeprefix(base)
        message = ""
        if resource == "expenses" and self.expenses_fail:
            message = T15_EXPENSE_ERROR
        elif resource == "expenses/mock-expense":
            await self.detail_gate.wait()
            data = self.data["expenses"][0]
        elif resource == "expenses/mock-expense/history":
            data = self.data["expenses"][:1]
        elif resource == "audit-events":
            gate, failed, events = self.audit_gate, self.audit_fail, self.audit_events
            await gate.wait()
            message = T15_AUDIT_ERROR if failed else ""
            data = events
        else:
            await super().route(route)
            return
        self.requests.append(dict(method="GET", path=path.removeprefix("/api/v1")))
        if message:
            await route.fulfill(status=503, json={"error": {"code": "MOCK_UNAVAILABLE", "message": message}})
        else:
            await route.fulfill(json={"data": copy.deepcopy(data)})


async def expense_audit_page(browser, origin, interface, width, mode="normal"):
    context, page, api = await new_page(browser, origin, api_mode=mode, api_class=ExpenseAuditMockApi)
    await context.add_init_script(f"localStorage.setItem('heji.interface', '{interface}');")
    await page.set_viewport_size(dict(width=width, height=1000 if width == 1440 else 844))
    return context, page, api


T15_TEXT_LAYOUT = """el => {
    const rows = new Set();
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const bounds = el.getBoundingClientRect();
    let fits = el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1;
    while (walker.nextNode()) {
      if (!walker.currentNode.textContent.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(walker.currentNode);
      for (const rect of range.getClientRects()) {
        if (!rect.width) continue;
        rows.add(Math.round(rect.top));
        fits &&= rect.left >= bounds.left - 1 && rect.right <= bounds.right + 1 &&
                 rect.top >= bounds.top - 1 && rect.bottom <= bounds.bottom + 1;
      }
    }
    return { rows: rows.size, fits, nowrap: getComputedStyle(el).whiteSpace === 'nowrap' };
}"""


T15_AMOUNT_LAYOUT = """el => {
    const tops = [];
    const bottoms = [];
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    const bounds = el.getBoundingClientRect();
    let fits = el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1;
    while (walker.nextNode()) {
      if (!walker.currentNode.textContent.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(walker.currentNode);
      for (const rect of range.getClientRects()) {
        if (!rect.width) continue;
        tops.push(rect.top);
        bottoms.push(rect.bottom);
        fits &&= rect.left >= bounds.left - 1 && rect.right <= bounds.right + 1 &&
                 rect.top >= bounds.top - 1 && rect.bottom <= bounds.bottom + 1;
      }
    }
    // 货币符号、整数和小数字号不同，同一行的文字矩形应有共同的纵向交集。
    const singleLine = tops.length > 0 && Math.max(...tops) < Math.min(...bottoms);
    return { singleLine, fits, nowrap: getComputedStyle(el).whiteSpace === 'nowrap' };
}"""


async def assert_t15_amounts(amounts, expected, label):
    await expect(amounts).to_have_text(expected)
    for amount in await amounts.all():
        layout = await amount.evaluate(T15_AMOUNT_LAYOUT)
        assert layout == dict(singleLine=True, fits=True, nowrap=True), f"{label} 金额折行或裁切：{layout}"


async def assert_t15_clearance(page, last, label):
    dimensions = await no_overflow(page, label)
    assert dimensions["body"] <= dimensions["width"], f"{label} 正文横向溢出：{dimensions}"
    nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
    if await nav.is_visible():
        await page.evaluate("scrollTo(0, document.documentElement.scrollHeight)")
        content_box, nav_box = await last.bounding_box(), await nav.bounding_box()
        assert content_box and nav_box and content_box["y"] + content_box["height"] <= nav_box["y"] + 1, (
            f"{label} 正文末尾被底部导航遮挡"
        )


async def expense_row_layout(page, width, label):
    rows = page.locator(".expense-rows > li:visible")
    await expect(rows).to_have_count(4)
    await expect(rows.nth(0).locator(".expense-byline")).to_contain_text("林清（模拟）垫付")
    await expect(rows.nth(0).locator(".expense-byline")).not_to_contain_text("录入")
    await expect(rows.nth(1).locator(".expense-byline")).to_contain_text(
        f"{T15_LONG_NAME}垫付 · 林清（模拟）录入"
    )
    await expect(rows.nth(1).locator(".expense-category")).to_have_text("交通")
    await expect(rows.last.locator(".status-pill")).to_have_text("已作废")
    await expect(rows.last.locator(".row-amount.voided")).to_have_count(1)
    await assert_t15_amounts(rows.locator(".row-amount"),
                             ["¥120.00", "¥120.00", "¥1000000.00", "¥120.00"], label)
    assert await rows.nth(2).locator(".expense-description > strong").evaluate(
        """el => { const range = document.createRange(); range.selectNodeContents(el);
                   return range.getClientRects().length; }"""
    ) > 1, f"{label} 长用途未换行"
    for row in await rows.all():
        detail = row.locator(".expense-row-trigger")
        await expect(detail).to_have_attribute("type", "button")
        await expect(detail).to_be_enabled()
        trigger_box = await detail.bounding_box()
        assert trigger_box and trigger_box["height"] >= 44, f"{label} 明细行触控高度不足 44px"
        description, amount = [
            await node.bounding_box() for node in (
                row.locator(".expense-description"), row.locator(".row-amount")
            )
        ]
        assert description and amount, label
        assert description["x"] + description["width"] <= amount["x"] + 1, label
    await assert_t15_clearance(page, rows.last, label)


async def expense_details_keyboard(page, api):
    details = page.locator(".expense-rows > li:visible .expense-row-trigger")
    await page.locator(".date-filter-toggle:visible").focus()
    await page.keyboard.press("Tab")
    await expect(details.first).to_be_focused()
    drawer = page.get_by_role("dialog", name="开销详情", exact=True)
    try:
        async with page.expect_request(lambda request: is_settlement_get(request, "expenses/mock-expense")):
            await page.keyboard.press("Enter")
        await expect(drawer).to_be_visible()
        await expect(drawer.get_by_role("status").filter(has_text="正在读取开销详情")).to_be_visible()
    finally:
        api.detail_gate.set()
    await expect(drawer.get_by_role("heading", name="开销详情", exact=True)).to_be_visible()
    await expect(drawer.get_by_label("开销金额（元）", exact=True)).to_have_value("120.00")
    await page.keyboard.press("Escape")
    await expect(drawer).to_be_hidden()
    await expect(details.first).to_be_focused()


async def overview_expense_layout(page, recent, width, label):
    rows = recent.locator(".overview-expense-list > li")
    await expect(rows).to_have_count(3)
    await expect(rows.nth(0)).to_contain_text("林清（模拟）垫付")
    await expect(rows.nth(0)).not_to_contain_text("录入")
    await expect(rows.nth(1)).to_contain_text(f"{T15_LONG_NAME}垫付 · 林清（模拟）录入")
    await assert_t15_amounts(rows.locator(".overview-expense-amount"),
                             ["¥120.00", "¥120.00", "¥1000000.00"], label)
    copy = rows.nth(2).locator(".overview-expense-copy")
    for selector, minimum_rows in (("strong", 2), (".overview-expense-byline", 2 if width <= 700 else 1)):
        node = copy.locator(selector)
        layout = await node.evaluate(T15_TEXT_LAYOUT)
        assert layout["rows"] >= minimum_rows and layout["fits"], f"{label} 最近开销长文本排布异常：{layout}"
    for row in await rows.all():
        summary, amount = [await row.locator(selector).bounding_box() for selector in
                           (".overview-expense-copy", ".overview-expense-amount")]
        assert summary and amount and summary["x"] + summary["width"] <= amount["x"] + 1, label
    view_all = recent.get_by_role("button", name="查看全部 →", exact=True)
    button = await view_all.bounding_box()
    first = await rows.first.bounding_box()
    assert button and first and button["y"] + button["height"] <= first["y"] + 1, label
    assert (await view_all.evaluate(T15_TEXT_LAYOUT))["fits"], label
    await assert_t15_clearance(page, page.locator(".overview-columns:visible"), label)
    return view_all


async def expense_and_overview_states(browser, origin, interface, width, shots_dir):
    for tab in ("expenses", "overview"):
        for mode in ("normal", "empty", "error"):
            label = f"{interface}/{width}/{tab}/{mode}"
            context, page, api = await expense_audit_page(
                browser, origin, interface, width, "empty" if mode == "empty" else "normal"
            )
            api.audit_gate.set()
            api.expenses_fail = mode == "error"
            try:
                await open_book(page, origin, tab)
                await expect(page.locator("html")).to_have_attribute("data-interface", interface)
                is_expenses = tab == "expenses"
                panel = page.locator(".expense-list:visible" if is_expenses else ".overview-recent:visible")
                if mode == "empty":
                    await expect(panel.get_by_text("还没有共同开销", exact=True)).to_be_visible()
                    await expect(panel.locator("li")).to_have_count(0)
                    await expect(page.get_by_role("alert")).to_have_count(0)
                    await assert_t15_clearance(page, panel, label)
                elif mode == "error":
                    alert = page.get_by_role("alert").filter(has_text=T15_EXPENSE_ERROR)
                    await expect(alert).to_be_visible()
                    await expect(panel.locator("li")).to_have_count(0)
                    await assert_t15_clearance(page, panel, label)
                    api.expenses_fail = False
                    await alert.get_by_role("button", name="重新加载明细" if is_expenses else "重新加载",
                                            exact=True).click()
                    await expect(alert).to_have_count(0)
                    await expect(panel.locator("li")).to_have_count(4 if is_expenses else 3)
                    await assert_t15_clearance(page, panel, label + "/恢复")
                elif is_expenses:
                    await expense_row_layout(page, width, label)
                    if shots_dir and (interface, width) == ("a", 390):
                        await page.evaluate("scrollTo(0, 0)")
                        await page.screenshot(path=str(shots_dir / "a-390-expenses-polish.png"), full_page=True)
                    await expense_details_keyboard(page, api)
                else:
                    view_all = await overview_expense_layout(page, panel, width, label)
                    if shots_dir and (interface, width) == ("b", 360):
                        await page.evaluate("scrollTo(0, 0)")
                        await page.screenshot(path=str(shots_dir / "b-360-overview-polish.png"), full_page=True)
                    await view_all.click()
                    await expect(page.locator(".expense-list:visible")).to_be_visible()
                    await expect(page).to_have_url(re.compile(r"[?&]tab=expenses(?:&|$)"))
                baseline.assert_isolated(api, page)
            finally:
                await context.close()


async def audit_history_states(browser, origin, interface, width, shots_dir):
    context, page, api = await expense_audit_page(browser, origin, interface, width)
    panel = page.locator("section.panel:visible").filter(has=page.get_by_role("heading", name="操作历史", exact=True))
    loading = panel.get_by_role("status").filter(has_text=T15_AUDIT_LOADING)
    error = panel.get_by_role("alert")
    empty = panel.locator(".empty-inline")
    events = panel.locator(".audit-list")

    async def check_state(current, label):
        for state in (loading, error, empty, events):
            if state is current:
                await expect(state).to_be_visible()
            else:
                await expect(state).to_have_count(0)
        await assert_t15_clearance(page, panel, f"{interface}/{width}/audit/{label}")

    try:
        # 门控请求仍在进行时进入页面，避免等待 networkidle。
        await page.goto(f"{origin}/books/{BOOK}?tab=members", wait_until="domcontentloaded")
        await check_state(loading, "loading")
        await expect(loading).to_have_text(T15_AUDIT_LOADING)
        api.audit_gate.set()
        await check_state(empty, "empty")
        await expect(empty).to_have_text(T15_AUDIT_EMPTY)
        if shots_dir and (interface, width) == ("a", 390):
            await page.screenshot(path=str(shots_dir / "a-390-members-audit-empty.png"), full_page=True)

        api.audit_fail = True
        await page.locator(".app-topbar .topbar-sync").click()
        await check_state(error, "error")
        await expect(error).to_contain_text(T15_AUDIT_ERROR)
        retry = error.get_by_role("button", name="重新读取历史", exact=True)
        await expect(retry).to_have_attribute("type", "button")
        api.audit_fail = False
        api.audit_gate = asyncio.Event()
        api.audit_events = [dict(id="mock-audit-event", actorUserId=baseline.USER,
                                 eventType="EXPENSE_UPDATED", createdAt="2026-11-18T12:00:00Z")]
        async with page.expect_request(lambda request: is_settlement_get(request, "audit-events")):
            await retry.click()
        await check_state(loading, "retry-loading")
        api.audit_gate.set()
        await check_state(events, "success")
        await expect(events.locator("time")).to_have_css("font-size", "13px")
        members = page.locator(".journal-members .member-list > li")
        assert await members.count() > 0
        for member in await members.all():
            assert await member.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            for action in await member.get_by_role("button").all():
                bounds = await action.bounding_box()
                assert bounds and bounds["height"] >= 44
        await no_overflow(page, f"T28.3/{interface}/{width}/members")
        await expect(events.locator("time")).to_have_attribute("datetime", api.audit_events[0]["createdAt"])
        await expect(events.locator("li")).to_have_text([re.compile(r"林清（模拟） · 修改开销")])
        baseline.assert_isolated(api, page)
    finally:
        api.audit_gate.set()
        await context.close()


async def expense_and_audit_regression(browser, origin, shots_dir):
    for interface in ("a", "b", "c", "d"):
        for width in (1440, 360, 390):
            await expense_and_overview_states(browser, origin, interface, width, shots_dir)
            await audit_history_states(browser, origin, interface, width, shots_dir)


async def t17_layout_cases(browser, origin):
    for interface in ("a", "b", "c", "d"):
        context, page, api = await new_page(browser, origin)
        try:
            async def anonymous_session(route):
                await route.fulfill(status=401, json={"error": {"code": "UNAUTHENTICATED", "message": "请先登录"}})

            await context.route("**/api/v1/auth/me", anonymous_session)
            for width in (1440, 360, 390):
                await page.set_viewport_size({"width": width, "height": 900})
                await page.goto(f"{origin}/login", wait_until="networkidle")
                await set_interface(page, interface)
                await expect(page.get_by_role("heading", name="欢迎回来", exact=True)).to_be_visible()
                await expect(page.get_by_role("button", name="登录", exact=True)).to_be_in_viewport()
                receipt = page.locator(".auth-sample-receipt")
                if width > 700:
                    await expect(receipt).to_be_visible()
                    await expect(receipt).to_contain_text("示例票据 · 仅作界面示意")
                    await expect(receipt).to_contain_text("已核对")
                else:
                    await expect(receipt).to_be_hidden()
                await no_overflow(page, f"T21/{interface}/login/{width}")
                await page.get_by_role("link", name="创建账号", exact=True).click()
                await expect(page.get_by_role("heading", name="创建你的账号", exact=True)).to_be_visible()
                await expect(page.get_by_role("button", name="注册并登录")).to_be_in_viewport()
                await expect(page.get_by_label("密码", exact=True)).to_have_attribute("aria-describedby", "password-hint")
                await no_overflow(page, f"T24/{interface}/register/{width}")
            baseline.assert_isolated(api, page)
        finally:
            await context.close()

        for width in (1440, 360, 390):
            context, page, api = await new_page(browser, origin)
            try:
                await page.set_viewport_size({"width": width, "height": 900})
                await page.goto(f"{origin}/books", wait_until="networkidle")
                await set_interface(page, interface)
                cards = page.locator(".book-card")
                await expect(cards).to_have_count(1)
                create_btn = page.locator(".book-grid > .create-book-trigger")
                await expect(create_btn).to_be_visible()
                await expect(create_btn).to_contain_text("新建一本账")
                if width == 1440:
                    book_box = await cards.first.bounding_box()
                    create_box = await create_btn.bounding_box()
                    assert book_box and create_box, f"T21/{interface}/{width} 无法测量账本卡片"
                    for field in ("y", "height"):
                        assert abs(book_box[field] - create_box[field]) < 2, (
                            f"T21/{interface}/{width} 两张卡片的 {field} 未对齐：{book_box}，{create_box}"
                        )
                await create_btn.click()
                create_dialog = page.get_by_role("dialog", name="新建一本账", exact=True)
                await expect(create_dialog).to_be_visible()
                await expect(create_dialog.get_by_role("textbox", name="账本名称", exact=True)).to_be_focused()
                assert await page.evaluate("() => document.body.style.overflowY") == "hidden", "打开弹窗未锁定滚动"
                await page.keyboard.press("Escape")
                await expect(create_dialog).to_be_hidden()
                await expect(create_btn).to_be_focused()
                assert await page.evaluate("() => document.body.style.overflowY") == "", "关闭弹窗未释放滚动锁"
                await no_overflow(page, f"T21/{interface}/books/{width}")
                baseline.assert_isolated(api, page)
            finally:
                await context.close()

        for width in (360, 390):
            context, page, api = await new_page(browser, origin, socket_mode="live")
            try:
                await page.set_viewport_size({"width": width, "height": 844})
                await open_book(page, origin)
                await set_interface(page, interface)
                topbar = page.locator(".app-topbar")
                box = await topbar.bounding_box()
                assert box and box["height"] <= 66, f"T21/{interface}/{width} 吸顶顶栏高度异常：{box}"
                switcher = topbar.locator(".book-switcher")
                await expect(switcher).to_be_visible()
                await switcher.click()
                await expect(topbar.locator(".book-switcher-menu")).to_be_visible()
                await page.keyboard.press("Escape")
                await expect(topbar.locator(".book-switcher-menu")).to_be_hidden()
                sync_pill = topbar.get_by_role("button", name=re.compile("正在接收账本更新"))
                await expect(sync_pill).to_be_visible()
                await expect(sync_pill).to_contain_text("已同步")
                theme_btn = topbar.get_by_role("button", name="界面设置", exact=True)
                account_btn = topbar.locator(".account-trigger")
                for btn in (theme_btn, account_btn):
                    await expect(btn).to_be_visible()
                    btn_box = await btn.bounding_box()
                    assert btn_box and btn_box["height"] >= 44, f"T21/{interface}/{width} 顶栏按钮触控高度不足 44px：{btn_box}"
                await account_btn.click()
                await expect(topbar.get_by_role("button", name="退出登录", exact=True)).to_be_visible()
                await page.keyboard.press("Escape")
                await no_overflow(page, f"T21/{interface}/book/{width}")
                baseline.assert_isolated(api, page)
            finally:
                await context.close()


async def t18_settlement_toast_cases(browser, origin):
    for interface in ("a", "b"):
        for width in (1440, 360, 390):
            context, page, api = await settlement_page(browser, origin)
            try:
                api.data["transfers"] = [{
                    "id": "mock-confirmed-transfer",
                    "kind": "NORMAL",
                    "fromMemberId": baseline.OTHER,
                    "toMemberId": baseline.OWN,
                    "amountFen": "5000",
                    "occurredOn": "2026-12-01",
                    "confirmedByMemberId": baseline.OWN,
                    "reversalOfTransferId": None,
                }]
                await page.set_viewport_size({"width": width, "height": 1000 if width == 1440 else 844})
                await open_book(page, origin, "settlement")
                await set_interface(page, interface)
                await page.locator(".suggestion-list > li").nth(1).get_by_role(
                    "button", name="填入登记表", exact=True
                ).click()
                toast = page.locator('.toast-item[role="status"]').filter(has_text="已填入建议金额")
                await expect(toast).to_be_visible()
                await expect(page.get_by_label("转账金额（元）", exact=True)).to_have_class(re.compile("is-prefill-highlight"))
                if width <= 700:
                    nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
                    toast_box, nav_box = await toast.bounding_box(), await nav.bounding_box()
                    assert toast_box and nav_box and toast_box["y"] + toast_box["height"] <= nav_box["y"] + 1, (
                        f"T18/{interface}/{width} Toast 遮挡底栏"
                    )
                await expect(page.locator(".confirmed-transfers .confirmed-transfer-list > li")).to_have_count(1)
                await expect(page.locator(".transfer-list > li")).to_have_count(4)
                await page.locator(".transfer-list > li").first.get_by_role(
                    "button", name="核对并预览", exact=True
                ).click()
                toggle = page.get_by_role("button", name=re.compile("高并发核对保护"))
                await expect(toggle).to_have_attribute("aria-expanded", "false")
                await toggle.click()
                await expect(toggle).to_have_attribute("aria-expanded", "true")
                await page.get_by_role("button", name="申请短时结算窗口", exact=True).click()
                await expect(toggle).to_be_disabled()
                progress_fill = page.locator(".window-progress-fill")
                await expect(progress_fill).to_be_visible()
                progress_width = await progress_fill.evaluate("(el) => el.style.width")
                assert re.fullmatch(r"[0-9]+%", progress_width) and 0 < int(progress_width[:-1]) <= 100, (
                    f"T18/{interface}/{width} 结算窗口进度条宽度无效：{progress_width!r}"
                )
                await no_overflow(page, f"T18/{interface}/{width}")
                baseline.assert_isolated(api, page, mutations=1)
            finally:
                await context.close()


async def t42_settlement_relief_cases(browser, origin):
    """T42：锁窗默认折叠/活跃自动展开、结清方案一键复制、填入登记表滚动与四主题无溢出。"""
    for interface in ("a", "b", "c", "d"):
        for width in (1440, 360):
            context, page, api = await settlement_page(browser, origin)
            try:
                await context.add_init_script(f"localStorage.setItem('heji.interface', '{interface}');")
                await page.set_viewport_size({"width": width, "height": 1000 if width == 1440 else 844})
                await open_book(page, origin, "settlement")
                await set_interface(page, interface)
                await no_overflow(page, f"T42/{interface}/{width}/initial")

                copy = page.get_by_role("button", name="复制结清方案", exact=True)
                await expect(copy).to_be_visible()
                await page.evaluate("""() => {
                  window.__copiedTexts = [];
                  Object.defineProperty(navigator, 'clipboard', {
                    configurable: true,
                    value: { writeText: (text) => { window.__copiedTexts.push(text); return Promise.resolve(); } },
                  });
                }""")
                await copy.click()
                await expect(page.get_by_role("status").filter(has_text="已复制结清方案")).to_be_visible()
                texts = await page.evaluate("window.__copiedTexts")
                assert len(texts) == 1, f"T42/{interface}/{width} 复制次数异常: {texts!r}"
                text = texts[0]
                assert text.startswith("【合记结清方案】模拟合租账本\n"), text
                assert "1. 用于结算核对的长姓名成员 → 林清（模拟）：¥60.00" in text, text
                assert "2. 林清（模拟） → 用于结算核对的长姓名成员：¥123.45" in text, text
                assert "提示：以上结清方案仅作参考，以实际线下转账并双边确认为准。" in text, text
                assert not re.search(r"https?://|@|00000000-0000|token|cookie|Bearer|csrf|password", text, re.I), text
                assert api.mutations() == [], "复制结清方案不得发起任何写请求"
                await no_overflow(page, f"T42/{interface}/{width}/copy")

                await page.evaluate("""() => {
                  window.__registerScrolls = [];
                  const original = Element.prototype.scrollIntoView;
                  Element.prototype.scrollIntoView = function(options) {
                    if (this.matches('.settlement-register')) window.__registerScrolls.push(options);
                    return original.call(this, options);
                  };
                }""")
                for motion, behavior in (("no-preference", "smooth"), ("reduce", "auto")):
                    await page.emulate_media(reduced_motion=motion)
                    await page.evaluate("window.__registerScrolls = []")
                    await page.locator(".suggestion-list > li").nth(1).get_by_role(
                        "button", name="填入登记表", exact=True).click()
                    await expect(page.get_by_label("转账金额（元）", exact=True)).to_have_value("123.45")
                    await expect(page.get_by_label("转账金额（元）", exact=True)).to_be_focused()
                    scrolls = await page.evaluate("window.__registerScrolls")
                    assert len(scrolls) >= 1 and scrolls[-1]["behavior"] == behavior, (
                        f"T42/{interface}/{width}/{motion} 登记区滚动行为异常: {scrolls!r}")
                    assert scrolls[-1]["block"] == "nearest", scrolls
                    assert api.mutations() == [], "填入登记表不得自动提交登记"
                await no_overflow(page, f"T42/{interface}/{width}/register")

                panel = await open_settlement_preview(page)
                toggle = page.get_by_role("button", name=re.compile("高并发核对保护"))
                await expect(toggle).to_have_attribute("aria-expanded", "false")
                await expect(panel.get_by_role("button", name="申请短时结算窗口", exact=True)).to_have_count(0)
                await toggle.click()
                await expect(toggle).to_have_attribute("aria-expanded", "true")
                await expect(panel.get_by_role("button", name="申请短时结算窗口", exact=True)).to_be_visible()
                await no_overflow(page, f"T42/{interface}/{width}/window-open")
                baseline.assert_isolated(api, page)
            finally:
                await context.close()

    # 空建议时不显示复制按钮
    context, page, api = await settlement_page(browser, origin, "empty")
    try:
        await open_book(page, origin, "settlement")
        await expect(page.get_by_text("账目已平，大家谁也不欠谁啦", exact=True)).to_be_visible()
        await expect(page.get_by_role("button", name="复制结清方案", exact=True)).to_have_count(0)
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

    # 已有 ACTIVE 窗口时打开预览自动展开，折叠头禁用
    context, page, api = await settlement_page(browser, origin)
    try:
        api.window_started = baseline.datetime.now(baseline.timezone.utc)
        await open_book(page, origin, "settlement")
        panel = await open_settlement_preview(page)
        toggle = page.get_by_role("button", name=re.compile("高并发核对保护"))
        await expect(toggle).to_have_attribute("aria-expanded", "true")
        await expect(toggle).to_be_disabled()
        await expect(panel.locator(".window-controls-body")).to_be_visible()
        await expect(panel.get_by_role("button", name="申请短时结算窗口", exact=True)).to_be_visible()
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

    # 申请窗口进入 windowMode 后倒计时与关闭入口始终可见，禁用折叠头无法隐藏
    context, page, api = await settlement_page(browser, origin)
    try:
        await open_book(page, origin, "settlement")
        panel = await open_settlement_preview(page)
        toggle = page.get_by_role("button", name=re.compile("高并发核对保护"))
        await expect(toggle).to_have_attribute("aria-expanded", "false")
        await toggle.click()
        await panel.get_by_role("button", name="申请短时结算窗口", exact=True).click()
        await expect(panel.get_by_role("status").filter(has_text="窗口剩余")).to_be_visible()
        await expect(toggle).to_be_disabled()
        await expect(toggle).to_have_attribute("aria-expanded", "true")
        await expect(panel.get_by_role("button", name="关闭窗口", exact=True)).to_be_visible()
        await expect(panel.locator(".window-progress-fill")).to_be_visible()
        await toggle.evaluate("el => el.click()")
        await expect(panel.get_by_role("status").filter(has_text="窗口剩余")).to_be_visible()
        await expect(panel.get_by_role("button", name="关闭窗口", exact=True)).to_be_visible()
        baseline.assert_isolated(api, page, mutations=1)
    finally:
        await context.close()


class T19MockApi(ReportMockApi):
    async def route(self, route):
        request = route.request
        parsed = urlsplit(request.url)
        if request.method == "GET" and parsed.path == f"/api/v1/books/{BOOK}/expenses":
            self.requests.append(dict(method="GET", path=f"/books/{BOOK}/expenses"))
            if getattr(self, "fail_expenses", False):
                await route.fulfill(status=503, json={"error": {"code": "MOCK_UNAVAILABLE", "message": "模拟加载明细失败"}})
                return
            next_page = "mock-next-month-page" if len(self.data["expenses"]) > 4 else None
            pages = {
                None: (self.data["expenses"][:4], next_page),
                "mock-next-month-page": (self.data["expenses"][4:], None),
            }
            items, cursor = pages[parse_qs(parsed.query).get("cursor", [None])[0]]
            await route.fulfill(json={"data": {"items": items, "nextCursor": cursor}})
            return
        if request.method == "GET" and parsed.path.startswith(f"/api/v1/books/{BOOK}/expenses/"):
            suffix = parsed.path[len(f"/api/v1/books/{BOOK}/expenses/"):]
            self.requests.append(dict(method="GET", path=f"/books/{BOOK}/expenses/{suffix}"))
            if suffix.endswith("/history"):
                await route.fulfill(json={"data": []})
                return
            item = next((row for row in self.data["expenses"] if row["id"] == suffix), self.data["expenses"][0])
            detail = dict(
                item,
                shares=[{"memberId": item["paidByMemberId"], "amountFen": item["amountFen"]}],
                canEdit=True,
                canEditFinancial=True,
                canVoid=True,
                isFrozen=False,
            )
            await route.fulfill(headers={"ETag": '"v1"'}, json={"data": detail})
            return
        await super().route(route)


async def t19_expense_report_cases(browser, origin):
    context, page, api = await new_page(browser, origin, api_class=T19MockApi)
    try:
        own = api.data["expenses"][0]
        api.data["expenses"] = [
            dict(own, occurredOn="2026-11-18", amountFen="100000000000000001"),
            dict(own, id="t19-nov", occurredOn="2026-11-17", amountFen="1200", category="TRANSPORT"),
            dict(own, id="t19-void", occurredOn="2026-11-16", isVoided=True),
            dict(own, id="t19-oct", occurredOn="2026-10-30", amountFen="345", category="HOUSING"),
            dict(own, id="t19-oct-more", occurredOn="2026-10-29", amountFen="55", category="OTHER"),
        ]
        for interface in ("a", "b"):
            for width in (1440, 360, 390):
                await page.set_viewport_size(dict(width=width, height=1000 if width == 1440 else 844))
                await open_book(page, origin, "expenses")
                await set_interface(page, interface)
                label = f"t19/{interface}/{width}"
                await expect(page.locator(".expense-rows")).to_have_count(1)
                await expect(page.locator(".expense-rows > li")).to_have_count(4)
                headers = page.locator(".expense-rows > li > .expense-month-header")
                november = re.compile(r"^2026年11月\s*已加载 2 笔 · 小计 ¥1000000000000012\.01$")
                await expect(headers).to_have_text([november, re.compile(r"^2026年10月\s*已加载 1 笔有效$")])
                await expect(page.locator(".expense-rows > li").nth(1).locator(".category-badge[data-kind='TRANSPORT']")).to_be_visible()
                await no_overflow(page, f"{label}/expenses")
                if width <= 700:
                    first = page.locator(".expense-row-trigger").first
                    await assert_t15_amounts(first.locator(".row-amount"), ["¥1000000000000000.01"], label)
                    heading = page.locator(".expense-rows > li").first.locator(".expense-day-header")
                    await expect(heading).to_be_visible()
                    await expect(heading).to_have_attribute("datetime", "2026-11-18")
                    date = await heading.evaluate(T15_AMOUNT_LAYOUT)
                    hb, rb = await heading.bounding_box(), await first.bounding_box()
                    assert hb and rb and hb["y"] + hb["height"] <= rb["y"] + 1, label
                    assert date["singleLine"] and date["fits"], f"{label} 大额开销日期折行或裁切"
                    desc = await first.locator(".expense-description").bounding_box()
                    amount = await first.locator(".row-amount").bounding_box()
                    assert desc and amount and (
                        desc["x"] + desc["width"] <= amount["x"] + 1
                        or desc["y"] + desc["height"] <= amount["y"] + 1
                    ), f"{label} 大额开销遮挡描述"
                await page.get_by_role("button", name="加载更多", exact=True).click()
                await expect(page.locator(".expense-rows > li")).to_have_count(5)
                await expect(headers).to_have_text([november, re.compile(r"^2026年10月\s*已加载 2 笔 · 小计 ¥4\.00$")])
                await no_overflow(page, f"{label}/expenses-appended")

        report_fixture(api, False)
        for state, expected_arcs, center in (("normal", 3, "3 项分类"), ("single", 1, "1 项分类"), ("zero", 0, "暂无消费")):
            report = api.data["report"]
            if state == "single":
                report["categories"] = [dict(category="FOOD", amountFen=report["expenseTotalFen"])]
            if state == "zero":
                report["expenseTotalFen"] = "0"
                report["categories"][0]["amountFen"] = "0"
                for member in report["members"]:
                    member.update(paidFen="0", shareFen="0")
                for item in report["ranking"]:
                    item["amountFen"] = "0"
            await open_book(page, origin, "reports")
            donut = page.locator(".report-donut-svg")
            await expect(donut).to_be_visible()
            await expect(page.locator(".report-category-list .category-dot").first).to_be_visible()
            await expect(page.locator(".donut-center")).to_contain_text(center)
            await expect(donut.locator(".donut-segment")).to_have_count(expected_arcs)
            assert not re.search(r"NaN|Infinity", await donut.evaluate("node => node.outerHTML"))
            if state == "single":
                assert await donut.locator(".donut-segment").get_attribute("stroke-dasharray") is None
            for metric in ("paid", "share"):
                fills = page.locator(f".member-bar-fill.is-{metric}")
                await expect(fills).to_have_count(len(report["members"]))
                expected = ["0%"] * 3 if state == "zero" else ["100%", "100%", "100%" if metric == "paid" else "0%"]
                assert await fills.evaluate_all("nodes => nodes.map(node => node.style.width)") == expected
            for interface in ("a", "b", "c", "d"):
                await set_interface(page, interface)
                for width in (1440, 360, 390):
                    await page.set_viewport_size(dict(width=width, height=1000 if width == 1440 else 844))
                    await no_overflow(page, f"t19/{interface}/{width}/reports/{state}")
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


async def t26_books_overview(browser, origin):
    """验证真实组件的长账本名、归档提示、极大金额与结算入口。"""
    context, page, api = await new_page(browser, origin, socket_mode="live")
    try:
        api.data = baseline.fixtures(empty=True)
        api.data["book"].update(name="共享账本" * 20, isArchived=True)
        await page.goto(origin + "/books", wait_until="networkidle")
        card = page.locator(".book-card")
        await expect(card).to_contain_text("已归档")
        await expect(card.locator("h2")).to_have_text(api.data["book"]["name"])
        for width in (1440, 390, 360):
            await page.set_viewport_size({"width": width, "height": 844})
            await no_overflow(page, f"T26/books/{width}")
            title = await card.locator("h2").evaluate(T15_TEXT_LAYOUT)
            assert title["fits"] and title["rows"] >= 2
            assert await card.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        await card.click()
        await expect(page.locator(".book-meta")).to_contain_text("已归档")
        await expect(page.locator(".personal-balance .overview-caption")).to_have_text("暂无应收与应付")
        await expect(page.locator(".overview-recent")).to_contain_text("账本已归档，只能查看已有记录。")
        await expect(page.get_by_role("button", name=re.compile("记一笔"))).to_have_count(0)
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

    context, page, api = await new_page(browser, origin)
    try:
        snapshot = api.data["snapshot"]
        huge = "100000000000000001"
        snapshot["expenseTotalFen"] = huge
        snapshot["balances"][0].update(balanceFen=huge, paidFen=huge, shareFen="0")
        snapshot["balances"][1].update(balanceFen="-" + huge, paidFen="0", shareFen=huge)
        api.data["members"][1]["displayName"] = T15_LONG_NAME
        await open_book(page, origin)
        for theme in ("a", "b", "c", "d"):
            await set_interface(page, theme)
            for width in (1440, 801, 701, 390, 360):
                await page.set_viewport_size({"width": width, "height": 844})
                label = f"T26/{theme}/{width}"
                await no_overflow(page, label)
                for selector in (".personal-balance .hero-number", ".overview-detail:not(button) > strong"):
                    amount = page.locator(selector)
                    await expect(amount).to_have_text("¥1000000000000000.01")
                    layout = await amount.evaluate(T15_AMOUNT_LAYOUT)
                    assert layout["fits"] and layout["singleLine"], f"{label} 总览金额折行或裁切：{selector}"
                await expect(page.locator(".overview-member-name").first).to_contain_text("你")
        await page.locator(".pending-shortcut").click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=settlement(?:&|$)"))
        await expect(page).to_have_url(re.compile(r"[?&]keep=original(?:&|$)"))
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


async def t27_daily_rows(browser, origin):
    context, page, api = await new_page(
        browser, origin, api_class=T19MockApi, timezone_id="America/Los_Angeles"
    )
    try:
        sample = api.data["expenses"][0]
        days = ["2026-12-13", "2026-12-13", "2026-12-12", "2026-11-30", "2026-11-30"]
        api.data["expenses"] = [
            dict(sample, id=f"daily-{i}", occurredOn=day, amountFen="125", isVoided=i == 1)
            for i, day in enumerate(days)
        ]
        for theme in "abcd":
            await page.set_viewport_size(dict(width=390, height=844))
            await open_book(page, origin, "expenses")
            await set_interface(page, theme)
            items = page.locator(".expense-rows > li")
            labels = items.locator(".expense-day-header:visible")
            months = items.locator(".expense-month-header")
            await expect(items).to_have_count(4)
            await expect(labels).to_have_text(["12月13日 周日", "12月12日 周六", "11月30日 周一"])
            await expect(months.first).to_contain_text("已加载 2 笔 · 小计 ¥2.50")
            await expect(months.last).to_contain_text("已加载 1 笔有效")
            await expect(months.last).not_to_contain_text("小计")
            await expect(items.nth(1)).to_contain_text("已作废")
            await page.get_by_role("button", name="加载更多", exact=True).click()
            await expect(items).to_have_count(5)
            await expect(months).to_have_count(2)
            await expect(months.last).to_contain_text("已加载 2 笔 · 小计 ¥2.50")
            for width in (360, 390, 700, 701, 1440):
                await page.set_viewport_size(dict(width=width, height=844))
                await expect(labels).to_have_count(3 if width <= 700 else 0)
                for i, day in enumerate(days):
                    date = items.nth(i).locator(".expense-row-trigger .expense-date")
                    await expect(date).to_have_attribute("datetime", day)
                    await expect(date).to_have_text(day)
                    if width > 700:
                        await expect(date).to_be_visible()
                if width <= 700:
                    await expect(items.nth(4).locator(".expense-day-header")).to_have_count(0)
                    await expect(labels.first).to_have_attribute("datetime", days[0])
                    if width in (360, 390):
                        hb = await labels.first.bounding_box()
                        rb = await items.first.locator(".expense-row-trigger").bounding_box()
                        assert hb and rb and hb["y"] >= 0 and rb["y"] + rb["height"] <= 844, f"T27.1/{theme}/{width} 首屏不可见"
                await no_overflow(page, f"T27.1/{theme}/{width}")
        await page.set_viewport_size(dict(width=390, height=844))
        first_trigger = page.locator(".expense-rows > li").first.locator(".expense-row-trigger")
        await page.locator(".date-filter-toggle").focus()
        await page.keyboard.press("Tab")
        await expect(first_trigger).to_be_focused()
        await page.keyboard.press("Enter")
        drawer = page.locator("dialog.ui-drawer[open]")
        await expect(drawer).to_be_visible()
        await page.keyboard.press("Escape")
        await expect(drawer).to_be_hidden()
        await expect(first_trigger).to_be_focused()

        api.data["expenses"] = [dict(sample, id="daily-only", occurredOn="2026-12-13", amountFen="125", category="FOOD")]
        await page.locator(".expense-category-filter-pills").get_by_role("button", name="餐饮").click()
        await expect(page.locator(".expense-rows > li")).to_have_count(1)
        await expect(page.locator(".expense-day-header:visible")).to_have_text(["12月13日 周日"])

        api.data["expenses"] = []
        await page.locator(".expense-category-filter-pills").get_by_role("button", name="交通").click()
        await expect(page.locator(".expense-day-header")).to_have_count(0)

        api.fail_expenses = True
        await page.locator(".expense-category-filter-pills").get_by_role("button", name="全部").click()
        await expect(page.locator(".expense-list [role='alert']")).to_be_visible()
        await expect(page.locator(".expense-day-header")).to_have_count(0)
        api.fail_expenses = False
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


def t43_expense_reads(api):
    return len([item for item in api.requests
                if item["method"] == "GET" and item["path"] == f"/books/{BOOK}/expenses"])


def t43_fixture(api):
    own = api.data["expenses"][0]
    api.data["members"].append(dict(id="t43-left", userId="mock-t43-left",
                                    displayName="已退出成员", status="LEFT"))
    api.data["expenses"] = [
        dict(own, id="t43-dinner", occurredOn="2026-11-18", amountFen="1200", category="FOOD",
             note="周末晚餐", isVoided=False,
             shares=[dict(memberId=baseline.OWN, amountFen="600"),
                     dict(memberId=baseline.OTHER, amountFen="600")]),
        dict(own, id="t43-taxi", occurredOn="2026-11-17", amountFen="2000", category="TRANSPORT",
             note="打车去机场", isVoided=False, paidByMemberId=baseline.OTHER,
             shares=[dict(memberId=baseline.OWN, amountFen="2000")]),
        dict(own, id="t43-rent", occurredOn="2026-11-16", amountFen="300", category="HOUSING",
             note="房租水电", isVoided=True,
             shares=[dict(memberId=baseline.OTHER, amountFen="300")]),
        dict(own, id="t43-fruit", occurredOn="2026-10-30", amountFen="500", category="OTHER",
             note="买水果", isVoided=False, paidByMemberId=baseline.OTHER,
             shares=[dict(memberId=baseline.OTHER, amountFen="500")]),
        dict(own, id="t43-history", occurredOn="2026-10-29", amountFen="700", category="FOOD",
             note="历史早餐", isVoided=False,
             shares=[dict(memberId=baseline.OWN, amountFen="700")]),
    ]


async def t43_expense_local_filter_cases(browser, origin):
    """T43：明细快捷日期与本地即时筛选（零 API 请求、分页与末月残缺保护）。"""
    for interface in ("a", "b", "c", "d"):
        for width in (1440, 360):
            context, page, api = await new_page(browser, origin, api_class=T19MockApi)
            try:
                t43_fixture(api)
                await context.add_init_script(f"localStorage.setItem('heji.interface', '{interface}');")
                await page.set_viewport_size({"width": width, "height": 1000 if width == 1440 else 844})
                await open_book(page, origin, "expenses")
                await set_interface(page, interface)
                label = f"T43/{interface}/{width}"
                rows = page.locator(".expense-rows > li")
                await expect(rows).to_have_count(4)
                await expect(page.locator(".expense-local-filters")).to_be_visible()
                payer = page.get_by_label("按垫付人筛选", exact=True)
                await expect(payer.locator("option")).to_have_count(4)
                await expect(payer.locator("option", has_text="已退出成员")).to_have_text("已退出成员（已退出）")
                await expect(page.locator(".expense-local-filter-notice")).to_have_count(0)
                await expect(page.locator(".expense-month-header").last).to_contain_text("已加载 1 笔有效")
                await no_overflow(page, f"{label}/initial")
                before = t43_expense_reads(api)

                keyword = page.get_by_label("搜索已加载明细", exact=True)
                await keyword.fill("晚餐")
                await expect(rows).to_have_count(1)
                await expect(rows.first).to_contain_text("周末晚餐")
                assert t43_expense_reads(api) == before, "关键词本地筛选不得发起 API 请求"
                await keyword.fill("")
                await expect(rows).to_have_count(4)

                await payer.select_option(value=baseline.OTHER)
                await expect(rows).to_have_count(2)
                assert t43_expense_reads(api) == before, "垫付人本地筛选不得发起 API 请求"
                await payer.select_option(value="")
                await expect(rows).to_have_count(4)

                only_mine = page.get_by_role("button", name="只看与我相关", exact=True)
                await only_mine.click()
                await expect(only_mine).to_have_attribute("aria-pressed", "true")
                # 本人垫付（含作废房租）、或本人份额 > 0 的打车：共 3 笔。
                await expect(rows).to_have_count(3)
                assert t43_expense_reads(api) == before, "只看与我相关不得发起 API 请求"
                await only_mine.click()
                await expect(rows).to_have_count(4)

                hide_voided = page.get_by_role("button", name="隐藏已作废", exact=True)
                await hide_voided.click()
                await expect(hide_voided).to_have_attribute("aria-pressed", "true")
                await expect(rows).to_have_count(3)
                await expect(page.locator(".expense-local-filter-notice")).to_contain_text("已加载的 4 笔（命中 3 笔）")
                await expect(page.locator(".expense-month-header").last).to_contain_text("已匹配 1 笔有效（该月仍有未加载记录）")
                await expect(page.locator(".expense-month-header").last).not_to_contain_text("小计")
                await expect(page.locator(".expense-month-header").first).to_contain_text("已匹配 2 笔 · 小计 ¥32.00")
                assert t43_expense_reads(api) == before, "隐藏已作废不得发起 API 请求"
                await no_overflow(page, f"{label}/filtered")

                await keyword.fill("周末")
                await expect(rows).to_have_count(1)
                await keyword.fill("不存在的用途")
                await expect(page.locator(".expense-rows")).to_have_count(0)
                empty = page.locator(".empty-state")
                await expect(empty).to_contain_text("当前本地筛选没有匹配的开销")
                await expect(empty).to_contain_text("仅在已加载记录中筛选，可放宽条件或清除筛选")
                assert t43_expense_reads(api) == before, "零命中空态不得发起 API 请求"
                await no_overflow(page, f"{label}/empty")
                await empty.get_by_role("button", name="清除筛选", exact=True).click()
                await expect(rows).to_have_count(4)
                await expect(keyword).to_have_value("")
                await expect(payer).to_have_value("")
                await expect(hide_voided).to_have_attribute("aria-pressed", "false")
                assert t43_expense_reads(api) == before + 1, "清除筛选应重新加载一次明细"

                # 快捷日期：填充本地自然日区间，且只发一次服务端日期查询
                await page.locator(".date-filter-toggle").click()
                presets = page.locator(".expense-date-presets")
                await expect(presets.get_by_role("button")).to_have_count(4)
                await expect(presets.get_by_role("button", name="全部日期", exact=True)).to_have_attribute("aria-pressed", "true")
                expected = await page.evaluate("""() => {
                  const now = new Date(), y = now.getFullYear(), m = now.getMonth();
                  const f = d => [d.getFullYear(), String(d.getMonth()+1).padStart(2,'0'), String(d.getDate()).padStart(2,'0')].join('-');
                  return [f(new Date(y, m, 1)), f(new Date(y, m+1, 0))];
                }""")
                reads = t43_expense_reads(api)
                async with page.expect_response(lambda r: r.request.method == "GET" and urlsplit(r.url).path == f"/api/v1/books/{BOOK}/expenses"):
                    await presets.get_by_role("button", name="本月", exact=True).click()
                assert t43_expense_reads(api) == reads + 1, "快捷日期应只发一次明细查询"
                # applyDateFilter 会收起面板；重开核对已填充的自然日区间与高亮。
                await page.locator(".date-filter-toggle").click()
                await expect(presets.get_by_role("button", name="本月", exact=True)).to_have_attribute("aria-pressed", "true")
                await expect(page.get_by_label("开始日期", exact=True)).to_have_value(expected[0])
                await expect(page.get_by_label("结束日期", exact=True)).to_have_value(expected[1])
                await no_overflow(page, f"{label}/date-preset")

                # 手动改日期取消高亮且不发请求，直到点「应用日期」
                reads = t43_expense_reads(api)
                await page.get_by_label("开始日期", exact=True).fill("2026-01-02")
                await expect(presets.locator("button[aria-pressed='true']")).to_have_count(0)
                await page.wait_for_timeout(150)
                assert t43_expense_reads(api) == reads, "手动改日期不得发起 API 请求"
                async with page.expect_response(lambda r: r.request.method == "GET" and urlsplit(r.url).path == f"/api/v1/books/{BOOK}/expenses"):
                    await page.get_by_role("button", name="应用日期", exact=True).click()
                assert t43_expense_reads(api) == reads + 1, "应用日期应发一次明细查询"
                baseline.assert_isolated(api, page)
            finally:
                await context.close()

    # 闰年/跨月：固定本地时钟 2024-02-29 验证快捷区间
    context, page, api = await new_page(browser, origin, api_class=T19MockApi,
                                        timezone_id="America/Los_Angeles")
    try:
        t43_fixture(api)
        await context.add_init_script("""(() => {
          const NativeDate = Date;
          const fixed = new NativeDate(2024, 1, 29, 12, 30).getTime();
          function FixedDate(...args) {
            if (!new.target) return new NativeDate(fixed).toString();
            return Reflect.construct(NativeDate, args.length ? args : [fixed], new.target);
          }
          Object.setPrototypeOf(FixedDate, NativeDate);
          FixedDate.prototype = NativeDate.prototype;
          FixedDate.now = () => fixed;
          globalThis.Date = FixedDate;
        })();""")
        await open_book(page, origin, "expenses")
        for name, start, end in (
            ("本月", "2024-02-01", "2024-02-29"),
            ("上月", "2024-01-01", "2024-01-31"),
            ("近30天", "2024-01-31", "2024-02-29"),
            ("全部日期", "", ""),
        ):
            await page.locator(".date-filter-toggle").click()
            reads = t43_expense_reads(api)
            async with page.expect_response(lambda r: r.request.method == "GET" and urlsplit(r.url).path == f"/api/v1/books/{BOOK}/expenses"):
                await page.locator(".expense-date-presets").get_by_role("button", name=name, exact=True).click()
            assert t43_expense_reads(api) == reads + 1, f"{name} 应只发一次明细查询"
            await page.locator(".date-filter-toggle").click()
            await expect(page.get_by_label("开始日期", exact=True)).to_have_value(start)
            await expect(page.get_by_label("结束日期", exact=True)).to_have_value(end)
            await page.locator(".date-filter-toggle").click()
        baseline.assert_isolated(api, page)
    finally:
        await context.close()


class T45GateMockApi(baseline.MockApi):
    """按路径挂起 GET，稳定捕获首次加载骨架屏；其余沿用隔离白名单。"""
    def __init__(self, origin, mode="normal"):
        super().__init__(origin, mode)
        self.gate = None
        self.gate_paths = ()

    async def route(self, route):
        request = route.request
        parsed = urlsplit(request.url)
        path = parsed.path.removeprefix("/api/v1")
        if (self.gate is not None and request.method == "GET"
                and parsed.path.startswith("/api/") and path in self.gate_paths):
            await self.gate.wait()
        await super().route(route)


async def t45_skeleton_appearance(page, label, *, reduced=False):
    block = page.locator(".skeleton-block:visible").first
    await expect(block).to_be_visible()
    style = await block.evaluate(
        "el => ({ image: getComputedStyle(el).backgroundImage, animation: getComputedStyle(el).animationName })"
    )
    assert "linear-gradient" in style["image"], f"{label} 骨架块未使用主题渐变：{style}"
    assert style["animation"] == ("none" if reduced else "skeleton-shimmer"), f"{label} 骨架动画不符：{style}"
    await no_overflow(page, label)


async def t45_mobile_segmented_skeleton_cases(browser, origin):
    # A. 手机「更多」分段直达：保留 ?tab=more，可见「统计分析/成员与记录」各唯一匹配。
    for interface in ("a", "b", "c", "d"):
        context, page, api = await new_page(browser, origin, socket_mode="live")
        try:
            for width in (1440, 360):
                await page.set_viewport_size({"width": width, "height": 1000 if width > 700 else 844})
                await page.goto(f"{origin}/books/{BOOK}?tab=more&keep=original", wait_until="networkidle")
                await set_interface(page, interface)
                await expect(page.locator(".book-heading")).to_be_visible()
                await expect(page).to_have_url(re.compile(r"[?&]tab=more(?:&|$)"))
                await expect(page.locator(".more-menu")).to_have_count(0)
                segmented = page.locator(".mobile-more-segmented")
                if width <= 700:
                    await expect(segmented).to_be_visible()
                    await expect(segmented.get_by_role("button")).to_have_count(2)
                    await expect(page.get_by_role("button", name=re.compile("统计分析"))).to_have_count(1)
                    await expect(page.get_by_role("button", name=re.compile("成员与记录"))).to_have_count(1)
                    await segmented.get_by_role("button", name="统计分析", exact=True).click()
                    await expect(page).to_have_url(re.compile(r"[?&]tab=reports(?:&|$)"))
                    await expect(page.locator(".mobile-book-nav button[aria-current='page']")).to_have_text("更多")
                    await expect(segmented.get_by_role("button", name="统计分析", exact=True)).to_have_attribute("aria-pressed", "true")
                    await segmented.get_by_role("button", name="成员与记录", exact=True).click()
                    await expect(page).to_have_url(re.compile(r"[?&]tab=members(?:&|$)"))
                    await expect(page.locator(".mobile-book-nav button[aria-current='page']")).to_have_text("更多")
                    await expect(segmented.get_by_role("button", name="成员与记录", exact=True)).to_have_attribute("aria-pressed", "true")
                else:
                    await expect(segmented).to_be_hidden()
                    await expect(page.locator(".report-presets")).to_be_visible()
                await no_overflow(page, f"t45/{interface}/{width}/segmented")
            baseline.assert_isolated(api, page)
        finally:
            await context.close()

    # B1. BooksView 首次加载 3 张卡片骨架；sr-only role=status 保留既有文案。
    context, page, api = await new_page(browser, origin, socket_mode="live", api_class=T45GateMockApi)
    try:
        api.gate_paths = ("/books",)
        api.gate = asyncio.Event()
        await page.set_viewport_size({"width": 360, "height": 844})
        await page.goto(f"{origin}/books", wait_until="commit")
        grid = page.locator(".skeleton-book-grid")
        await expect(grid).to_be_visible()
        await expect(grid.locator(".skeleton-book-card")).to_have_count(3)
        await expect(page.get_by_role("status").filter(has_text="正在加载账本")).to_have_count(1)
        assert await grid.locator("[aria-hidden='true']").count() >= 3, "骨架卡片缺少 aria-hidden"
        await t45_skeleton_appearance(page, "t45/books/skeleton")
        api.gate.set()
        await expect(grid).to_have_count(0)
        await expect(page.locator(".book-grid")).to_be_visible()
        baseline.assert_isolated(api, page)
    finally:
        api.gate.set()
        await context.close()

    # B2. BookView 页头/概览骨架 + 刷新已有数据不闪白屏。
    context, page, api = await new_page(browser, origin, socket_mode="live", api_class=T45GateMockApi)
    try:
        api.gate_paths = (f"/books/{BOOK}",)
        api.gate = asyncio.Event()
        await page.goto(f"{origin}/books/{BOOK}?tab=overview", wait_until="commit")
        workspace = page.locator(".skeleton-book-workspace")
        await expect(workspace).to_be_visible()
        await expect(page.get_by_role("status").filter(has_text="正在核对账本与余额")).to_have_count(1)
        assert await workspace.locator("[aria-hidden='true']").count() >= 2, "页头骨架缺少 aria-hidden"
        await t45_skeleton_appearance(page, "t45/workspace/skeleton")
        api.gate.set()
        await expect(workspace).to_have_count(0)
        await expect(page.locator(".book-heading")).to_be_visible()
        # 顶栏刷新触发 reload()：loading=true 但 book 仍有值，骨架不得重现。
        api.gate = asyncio.Event()
        await page.locator(".app-topbar .topbar-sync").click()
        await expect(workspace).to_have_count(0)
        await expect(page.locator(".book-heading")).to_be_visible()
        api.gate.set()
        baseline.assert_isolated(api, page)
    finally:
        api.gate.set()
        await context.close()

    # B3. 三个面板骨架分 tab 可见性 + sr-only role=status + 装饰块 aria-hidden。
    for tab, skeleton_sel, status_text, rows_sel, rows_count in (
        ("overview", ".overview-recent .skeleton-rows", "正在读取最近开销", ".overview-recent .skeleton-row", 4),
        ("expenses", ".expense-list .skeleton-rows", "正在读取开销", ".expense-list .skeleton-row", 5),
        ("reports", ".skeleton-report", "正在核对消费统计", None, None),
    ):
        context, page, api = await new_page(browser, origin, socket_mode="live", api_class=T45GateMockApi)
        try:
            api.gate_paths = (f"/books/{BOOK}/expenses", f"/books/{BOOK}/reports")
            api.gate = asyncio.Event()
            await page.goto(f"{origin}/books/{BOOK}?tab={tab}", wait_until="commit")
            skeleton = page.locator(skeleton_sel)
            await expect(skeleton).to_be_visible()
            await expect(page.get_by_role("status").filter(has_text=status_text)).to_have_count(1)
            if rows_sel:
                assert await page.locator(rows_sel).count() == rows_count, f"{tab} 骨架行数不符"
            assert await page.locator(".skeleton-block[aria-hidden='true']").count() >= 10, "装饰骨架块缺少 aria-hidden"
            await t45_skeleton_appearance(page, f"t45/panels/{tab}")
            api.gate.set()
            await expect(skeleton).to_have_count(0)
            baseline.assert_isolated(api, page)
        finally:
            api.gate.set()
            await context.close()

    # B4. 四主题 × 1440/360 无溢出 + reduced-motion 静默 + 语义变量随主题变化。
    subtle_values = []
    for interface in ("a", "b", "c", "d"):
        context, page, api = await new_page(browser, origin, socket_mode="live", api_class=T45GateMockApi)
        try:
            api.gate_paths = (f"/books/{BOOK}/expenses", f"/books/{BOOK}/reports")
            api.gate = asyncio.Event()
            await page.goto(f"{origin}/books/{BOOK}?tab=overview", wait_until="commit")
            await set_interface(page, interface)
            await page.wait_for_function(
                "() => getComputedStyle(document.documentElement).getPropertyValue('--bg-subtle').trim().length > 0"
            )
            subtle_values.append(await page.evaluate(
                "getComputedStyle(document.documentElement).getPropertyValue('--bg-subtle').trim()"
            ))
            for width in (1440, 360):
                await page.set_viewport_size({"width": width, "height": 1000 if width > 700 else 844})
                await expect(page.locator(".overview-recent .skeleton-rows")).to_be_visible()
                await t45_skeleton_appearance(page, f"t45/{interface}/{width}/panels")
                await page.emulate_media(reduced_motion="reduce")
                await t45_skeleton_appearance(page, f"t45/{interface}/{width}/reduced", reduced=True)
                await page.emulate_media(reduced_motion="no-preference")
            api.gate.set()
            await expect(page.locator(".skeleton-rows")).to_have_count(0)
            await expect(page.locator(".skeleton-report")).to_have_count(0)
            baseline.assert_isolated(api, page)
        finally:
            api.gate.set()
            await context.close()
    assert len(set(subtle_values)) >= 3, f"骨架屏语义变量未随主题变化：{subtle_values}"


async def t28_member_roles(browser, origin):
    for owner in (True, False):
        for archived in (False, True):
            context, page, api = await new_page(browser, origin, socket_mode="live")
            try:
                api.data = baseline.fixtures(empty=archived)
                other = api.data["members"][1]
                other["displayName"] = "长姓名成员" * 8
                api.data["book"].update(
                    createdByUserId=baseline.USER if owner else other["userId"],
                    isArchived=archived,
                )
                await open_book(page, origin, "members")
                await expect(page.locator(".journal-members .member-list > li")).to_have_count(2)
                for label, allowed in (
                    ("生成一次性邀请", owner and not archived),
                    ("移除成员", owner and not archived),
                    ("保存名称", owner and not archived),
                    ("恢复账本", owner and archived),
                    ("归档账本", owner and not archived),
                    ("退出账本", not owner and not archived),
                ):
                    action = page.get_by_role("button", name=label, exact=True)
                    await expect(action).to_have_count(int(allowed))
                for theme in "abcd":
                    await set_interface(page, theme)
                    for width in (360, 390, 1440):
                        await page.set_viewport_size(dict(width=width, height=844))
                        await no_overflow(page, f"T28.3/{owner}/{archived}/{theme}/{width}")
                        row = page.locator(".journal-members .member-list > li").last
                        assert await row.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
                baseline.assert_isolated(api, page)
            finally:
                await context.close()


class T38MockApi(baseline.MockApi):
    async def route(self, route):
        request = route.request
        if request.url.startswith("blob:") or request.url.startswith("data:"):
            await route.continue_()
            return
        parsed = urlsplit(request.url)
        if parsed.path == "/api/v1/books/" + BOOK + "/expenses" and request.method == "GET" and "expensesCursor" in self.data:
            self.requests.append(dict(method="GET", path="/books/" + BOOK + "/expenses"))
            await route.fulfill(status=200, json={"data": copy.deepcopy(dict(items=self.data["expenses"], nextCursor=self.data["expensesCursor"]))})
            return
        await super().route(route)


async def t38_export_and_print(browser, origin):
    # 1. 空状态：无支出时不渲染 CSV 导出按钮
    context, page, api = await new_page(browser, origin, socket_mode="live", api_mode="empty", api_class=T38MockApi)
    try:
        await open_book(page, origin, "expenses")
        await expect(page.locator(".expense-export-btn")).to_have_count(0)
        baseline.assert_isolated(api, page, mutations=0)
    finally:
        await context.close()

    # 2. 正常状态 + 公式注入防护 + hasMore 截断提示 + A4 @media print 对账单
    context, page, api = await new_page(browser, origin, socket_mode="live", api_class=T38MockApi)
    try:
        api.data["expenses"][0]["note"] = "=CMD|' /C calc'!A0"
        api.data["expensesCursor"] = "cursor_next_page"
        await open_book(page, origin, "expenses")
        export_btn = page.get_by_role("button", name="导出 CSV", exact=True)
        await expect(export_btn).to_be_visible()

        async with page.expect_download() as dl_info:
            await export_btn.click()
        download = await dl_info.value
        assert download.suggested_filename.startswith("合记-") and download.suggested_filename.endswith(".csv")
        csv_bytes = Path(await download.path()).read_bytes()
        assert csv_bytes.startswith(b"\xef\xbb\xbf"), "CSV 缺少 UTF-8 BOM"
        csv_text = csv_bytes.decode("utf-8-sig")
        parsed_rows = list(csv.reader(io.StringIO(csv_text)))
        assert parsed_rows[3][1].endswith("仍有未加载历史记录，非全库导出）"), "分页截断时缺少提示"
        assert parsed_rows[6][2] == "'=CMD|' /C calc'!A0", "未防御 CSV 公式注入"
        assert not re.search(r"heji_sid|cookie|token", csv_text, re.I)

        await page.get_by_role("button", name="统计分析", exact=True).click()
        await expect(page.locator(".report-total")).to_be_visible()
        print_btn = page.get_by_role("button", name="打印 / 存为 PDF 对账单", exact=True)
        await expect(print_btn).to_be_visible()
        await expect(page.locator(".print-statement-header")).to_be_hidden()
        await expect(page.locator(".print-balance-statement")).to_be_hidden()

        await page.emulate_media(media="print")
        await expect(page.locator(".app-topbar")).to_be_hidden()
        await expect(page.locator(".book-tabs")).to_be_hidden()
        await expect(page.locator(".toast-stack")).to_be_hidden()
        await expect(print_btn).to_be_hidden()
        await expect(page.locator(".print-statement-header")).to_be_visible()
        await expect(page.locator(".report-total")).to_be_visible()
        balance_stmt = page.locator(".print-balance-statement")
        await expect(balance_stmt).to_be_visible()
        await expect(balance_stmt).to_contain_text(f"锚定账本财务版本：v{api.data['snapshot']['financialVersion']}")
        await expect(balance_stmt).to_contain_text("守恒校验通过")
        await expect(balance_stmt.locator("tfoot tr th")).to_have_text("合计核对（守恒行）")
        await expect(balance_stmt.locator("tfoot tr td").last).to_have_text("¥0.00")
        await page.emulate_media(media="screen")
        baseline.assert_isolated(api, page, mutations=0)
    finally:
        await context.close()


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:5174")
    parser.add_argument("--shots-dir", type=Path, default=None, help="可选截图目录；不得位于仓库内或仓库上级")
    parser.add_argument("--only", default="", help="仅运行指定用例前缀，如 t38")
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
            if args.only == "t38":
                await t38_export_and_print(browser, origin)
                print("T38 isolated browser regression passed: CSV BOM/formula-guard export and A4 print statement.")
                return
            if args.only == "t45":
                await t45_mobile_segmented_skeleton_cases(browser, origin)
                print("T45 isolated browser regression passed: mobile segmented more-view and theme-aware loading skeletons.")
                return
            await t26_books_overview(browser, origin)
            await t27_daily_rows(browser, origin)
            await layout_cases(browser, origin, shots_dir)
            await sync_states(browser, origin)
            await content_states(browser, origin, shots_dir)
            await focus_case(browser, origin)
            await report_dates(browser, origin)
            await report_layouts(browser, origin, shots_dir)
            await settlement_layouts(browser, origin, shots_dir)
            await settlement_delayed_preview_focus(browser, origin)
            await settlement_focus_and_guards(browser, origin)
            await expense_and_audit_regression(browser, origin, shots_dir)
            await t28_member_roles(browser, origin)
            await t17_layout_cases(browser, origin)
            await t18_settlement_toast_cases(browser, origin)
            await t19_expense_report_cases(browser, origin)
            await t38_export_and_print(browser, origin)
            await t42_settlement_relief_cases(browser, origin)
            await t43_expense_local_filter_cases(browser, origin)
            await t45_mobile_segmented_skeleton_cases(browser, origin)
        finally:
            await browser.close()
    print("T12 isolated browser regression passed: A/B headers, states, routes and mobile navigation.")
    print("T13 isolated browser regression passed: local periods, BigInt ratios and A/B report states.")
    print("T14 isolated browser regression passed: A/B settlement states, focus, stale recovery and window guards.")
    print("T15 isolated browser regression passed: expense rows, overview amounts and audit states.")
    print("T19 isolated browser regression passed: paginated month groups, donut and member bars.")
    print("T38 isolated browser regression passed: CSV BOM/formula-guard export and A4 print statement.")
    print("T42 isolated browser regression passed: settlement window collapse, plan copy and register scroll.")
    print("T43 isolated browser regression passed: expense date presets and zero-request local instant filters.")
    print("T45 isolated browser regression passed: mobile segmented more-view and theme-aware loading skeletons.")


if __name__ == "__main__":
    asyncio.run(main())
