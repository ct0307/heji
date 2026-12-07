"""T12 独立账本页头回归；所有 API 与 WebSocket 均使用本地隔离模拟。"""
import argparse
import asyncio
import importlib.util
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
    await expect(selected).to_have_text("全部日期" if label == "查看全部日期" else label)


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
            await choose_period(page, api, "查看全部日期", "", "")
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
    for interface in ("a", "b"):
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
                   request.method == "POST" and path in (confirm_path, window_path, base + "/settlement-windows/mock-window/close"))
        if not handled:
            await super().route(route)
            return
        self.requests.append(dict(method=request.method, path=path))
        if request.method == "GET" and path == base + "/transfer-requests" or path == preview_path and self.preview_error:
            await route.fulfill(status=503, json={"error": {"code": "MOCK_UNAVAILABLE", "message": "模拟加载转账失败"}})
            return
        if path == preview_path:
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
    for interface in ("a", "b"):
        for width in (1440, 360, 390):
            for mode in ("normal", "empty", "error", "archived"):
                context, page, api = await settlement_page(browser, origin, "empty" if mode == "empty" else "normal")
                try:
                    api.list_error = mode == "error"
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
                        await expect(page.get_by_text("当前净余额已平。没有需要结清的金额。", exact=True)).to_be_visible()
                        await expect(page.get_by_text("没有待确认的转账或冲正请求。", exact=True)).to_be_visible()
                    elif mode == "archived":
                        await expect(page.locator(".settlement-columns form")).to_have_count(0)
                        await expect(page.get_by_role("button", name="填入登记表", exact=True)).to_have_count(0)
                    else:
                        rows = page.locator(".suggestion-list > li")
                        await expect(rows.nth(0)).to_contain_text("待对方付款")
                        await expect(rows.nth(0).get_by_role("button")).to_have_count(0)
                        await rows.nth(1).get_by_role("button", name="填入登记表", exact=True).click()
                        await expect(page.locator(".settlement-columns select")).to_have_value(baseline.OTHER)
                        await expect(page.get_by_label("转账金额（元）", exact=True)).to_have_value("123.45")
                        await expect(page.get_by_label("转账金额（元）", exact=True)).to_be_focused()
                        await expect(page.get_by_role("status").filter(has_text="已填入建议金额")).to_be_visible()
                        pending = page.locator(".transfer-list > li")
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
    async with page.expect_response(lambda response: is_settlement_get(response.request, "settlement-window")) as window:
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
    assert await (await window.value).finished() is None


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
        refresh = page.get_by_role("button", name="刷新账本", exact=True)
        async with page.expect_response(lambda response: is_settlement_get(response.request, "settlement-window")) as window:
            async with page.expect_response(lambda response: is_settlement_get(response.request, "transfer-requests")) as requests:
                await refresh.evaluate("el => el.click()")
        for response in (await window.value, await requests.value):
            assert await response.finished() is None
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
            await report_dates(browser, origin)
            await report_layouts(browser, origin, shots_dir)
            await settlement_layouts(browser, origin, shots_dir)
            await settlement_delayed_preview_focus(browser, origin)
            await settlement_focus_and_guards(browser, origin)
        finally:
            await browser.close()
    print("T12 isolated browser regression passed: A/B headers, states, routes and mobile navigation.")
    print("T13 isolated browser regression passed: local periods, BigInt ratios and A/B report states.")
    print("T14 isolated browser regression passed: A/B settlement states, focus, stale recovery and window guards.")


if __name__ == "__main__":
    asyncio.run(main())
