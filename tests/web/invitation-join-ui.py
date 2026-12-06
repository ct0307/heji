"""T7 加入入口回归；由调用者启动本地 Vue，HTTP/WS 全 Mock，不连接真实服务。

仅输出固定场景摘要，不保存请求体、浏览器日志、截图或邀请凭证。
后续 T8/T10 可在此隔离基础上递增覆盖分享及邀请状态。
"""
import argparse
import asyncio
import importlib.util
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect


SPEC = importlib.util.spec_from_file_location(
    "appearance_baseline", Path(__file__).with_name("appearance-ui.py")
)
baseline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(baseline)
BOOK = baseline.BOOK
BASE = "/books/" + BOOK
TOKEN = "t7_" + "a" * 40


class CheckFailure(AssertionError):
    pass


def require(condition, message):
    if not condition:
        raise CheckFailure(message)


def local_origin(value):
    try:
        parsed = urlsplit(value)
        valid = (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")
                 and parsed.port is not None and 0 < parsed.port <= 65535
                 and parsed.username is None and parsed.password is None
                 and parsed.path in ("", "/") and not parsed.query and not parsed.fragment)
    except ValueError:
        valid = False
    if not valid:
        raise argparse.ArgumentTypeError("只允许带明确端口的本地 HTTP 源")
    return value.rstrip("/")


class JoinMockApi(baseline.MockApi):
    """所有数据请求先经过严格白名单；未知地址只记固定摘要并阻断。"""
    def __init__(self, origin, mode="normal", anonymous=False):
        super().__init__(origin, mode)
        self.anonymous = anonymous
        self.violations = []
        self.books_requested = asyncio.Event()
        self.release_books = asyncio.Event()
        self.allowed_reads = {"/auth/csrf", "/auth/me", "/books", BASE}
        self.allowed_reads.update(BASE + suffix for suffix in (
            "/members", "/balances", "/expenses", "/transfer-requests", "/transfers",
            "/reports", "/audit-events", "/settlement-window"
        ))

    async def route(self, route):
        request = route.request
        parsed = urlsplit(request.url)
        if parsed.scheme + "://" + parsed.netloc != self.origin:
            self.external.append("已阻断外部请求")
            await route.abort("blockedbyclient")
            return
        if parsed.path == "/api" or parsed.path.startswith("/api/"):
            path = parsed.path.removeprefix("/api/v1")
            if parsed.fragment or (parsed.query and not (request.method == "GET"
                    and path == BASE + "/expenses" and parsed.query == "limit=20")):
                await self.block(route)
                return
            if request.method == "GET" and path in self.allowed_reads:
                if path == "/books" and self.mode == "loading":
                    self.books_requested.set()
                    await self.release_books.wait()
                if path == "/auth/me" and self.anonymous:
                    self.requests.append(dict(method="GET", path=path))
                    await route.fulfill(status=401, json={"error": {
                        "code": "UNAUTHENTICATED", "message": "请先登录"
                    }})
                    return
                await super().route(route)
                return
            if request.method == "POST" and path in (
                "/invitations/preview", "/invitations/accept", "/auth/login"
            ):
                self.requests.append(dict(method="POST", path=path))
                try:
                    body = request.post_data_json
                    valid = isinstance(body, dict)
                    if path.startswith("/invitations/"):
                        valid = valid and body == {"token": TOKEN}
                    else:
                        valid = valid and set(body) == {"email", "password"}
                except (ValueError, TypeError):
                    valid = False
                if not valid or (path == "/invitations/accept" and self.anonymous):
                    self.violations.append("模拟请求契约不符")
                    await route.fulfill(status=422, json={"error": {
                        "code": "MOCK_BODY", "message": "模拟请求契约不符"
                    }})
                    return
                if path == "/invitations/preview":
                    if self.mode == "preview-failure":
                        await route.fulfill(status=410, json={"error": {
                            "code": "INVITATION_GONE", "message": "邀请已过期"
                        }})
                        return
                    data = dict(bookId=BOOK, bookName=self.data["book"]["name"],
                                alreadyJoined=False, rejoining=False)
                elif path == "/invitations/accept":
                    data = self.data["book"]
                else:
                    self.anonymous = False
                    data = dict(user=dict(id=baseline.USER, email="mock@example.invalid",
                                          displayName="模拟界面用户"), csrfToken="mock-csrf-only")
                await route.fulfill(status=200, json={"data": data})
                return
            await self.block(route)
            return
        if (parsed.path == "/ws" or request.method != "GET"
                or request.resource_type in ("fetch", "xhr", "eventsource")):
            await self.block(route)
            return
        await route.continue_()

    async def block(self, route):
        self.unhandled.append("已阻断未列入白名单的请求")
        await route.abort("blockedbyclient")

    async def websocket(self, socket):
        parsed = urlsplit(socket.url)
        if (parsed.scheme + "://" + parsed.netloc != "ws://" + urlsplit(self.origin).netloc
                or parsed.path not in ("/", "/ws")):
            self.external.append("已阻断外部 WebSocket")
            await socket.close()
            return
        # 不调用 connect_to_server；Vite 与业务 WS 都只在内存应答。
        if parsed.path == "/":
            socket.send(json.dumps(dict(type="connected")))
            return

        def message(raw):
            try:
                payload = json.loads(raw)
                if payload.get("type") == "SUBSCRIBE" and payload.get("bookId") == BOOK:
                    socket.send(json.dumps(dict(type="SUBSCRIBED", bookId=BOOK)))
                else:
                    self.violations.append("未安排的 WebSocket 消息")
            except (ValueError, TypeError, AttributeError):
                self.violations.append("无效 WebSocket 消息")
        socket.on_message(message)


def isolated(api, page):
    require(not api.unhandled, "存在未列入白名单的请求（已阻断）")
    require(not api.external, "存在非本地源请求（已阻断）")
    require(not api.violations, "模拟契约检查失败")
    require(not page.ui_errors, "页面或控制台出现意外错误（原文不记录）")
    require(not page.leaked, "控制台出现测试凭证（原文不记录）")


async def new_page(browser, origin, mode="normal", anonymous=False, interface="a", width=1440):
    context = await browser.new_context(
        viewport=dict(width=width, height=1000 if width == 1440 else 844), service_workers="block"
    )
    context.set_default_timeout(baseline.TIMEOUT)
    api = JoinMockApi(origin, mode, anonymous)
    await context.route("**/*", api.route)
    await context.route_web_socket("**/*", api.websocket)
    await context.add_init_script("localStorage.setItem('heji.interface', " + json.dumps(interface) + ");" + """
      window.__t7StorageWrites = 0;
      const originalSet = Storage.prototype.setItem;
      Storage.prototype.setItem = function(key, value) {
        window.__t7StorageWrites++;
        return originalSet.call(this, key, value);
      };
    """)
    page = await context.new_page()
    page.ui_errors = []
    page.leaked = False
    page.console_count = 0
    page.on("pageerror", lambda error: page.ui_errors.append("pageerror"))

    def console(message):
        page.console_count += 1
        if any(marker in message.text for marker in (TOKEN, TOKEN[:-1], TOKEN[1:])):
            page.leaked = True
        if message.type not in ("error", "warning"):
            return
        parsed = urlsplit(message.location.get("url", ""))
        expected = ((mode == "error" and parsed.path == "/api/v1/books"
                     and message.text == "Failed to load resource: the server responded with a status of 503 (Service Unavailable)")
                    or (anonymous and parsed.path == "/api/v1/auth/me"
                        and message.text == "Failed to load resource: the server responded with a status of 401 (Unauthorized)")
                    or (mode == "preview-failure" and parsed.path == "/api/v1/invitations/preview"
                        and message.text == "Failed to load resource: the server responded with a status of 410 (Gone)"))
        if not expected:
            page.ui_errors.append("console")
    page.on("console", console)
    return context, page, api


def entry(page):
    return page.locator("header.page-heading").get_by_role("button", name="加入账本", exact=True)


def dialog(page):
    return page.get_by_role("dialog", name="加入账本", exact=True)


async def open_dialog(page, keyboard=False):
    trigger = entry(page)
    await expect(trigger).to_be_visible()
    await expect(trigger).to_have_attribute("type", "button")
    await expect(trigger).to_have_attribute("aria-haspopup", "dialog")
    require((await trigger.bounding_box())["height"] >= 44, "入口点击高度不足")
    if keyboard:
        await trigger.focus()
        await page.keyboard.press("Enter")
    else:
        await trigger.click()
    modal = dialog(page)
    await expect(modal).to_be_visible()
    field = modal.get_by_role("textbox", name="邀请链接", exact=True)
    await expect(field).to_be_focused()
    for key, value in (("type", "text"), ("inputmode", "url"),
                       ("autocomplete", "off"), ("spellcheck", "false")):
        await expect(field).to_have_attribute(key, value)
    return modal, field


async def no_overflow(page):
    require(await page.evaluate("""() => document.documentElement.scrollWidth <= document.documentElement.clientWidth
      && document.body.scrollWidth <= document.documentElement.clientWidth"""), "页面横向溢出")
    for locator in (entry(page), dialog(page)):
        if not await locator.is_visible():
            continue
        require(await locator.evaluate("""element => {
          const r = element.getBoundingClientRect();
          return r.left >= 0 && r.right <= innerWidth && r.top >= 0 && r.bottom <= innerHeight
            && element.scrollWidth <= element.clientWidth;
        }"""), "入口或对话框溢出视口")


async def storage_snapshot(page):
    return await page.evaluate("""() => ({local: {...localStorage}, session: {...sessionStorage}})""")


async def check_dialog(browser, origin, mode):
    context, page, api = await new_page(browser, origin, mode)
    try:
        await page.goto(origin + "/books", wait_until="networkidle")
        await expect(page.get_by_role("heading", name="我的账本", exact=True)).to_be_visible()
        await expect(page.get_by_role("heading", name="创建新账本", exact=True)).to_be_visible()
        await expect(page.locator(".book-card")).to_have_count(0 if mode == "empty" else 1)
        modal, field = await open_dialog(page, keyboard=True)
        await field.fill("保留尚未提交的文字")
        # 原生模态的 Tab / Shift+Tab 不得离开对话框，并有可见焦点。
        for key in ("Tab", "Shift+Tab"):
            for _ in range(5):
                await page.keyboard.press(key)
                # Chromium 在原生模态循环边界可暂时把焦点交给浏览器；下一步应回到弹层。
                if await page.evaluate("document.activeElement === document.body"):
                    await page.keyboard.press(key)
                require(await modal.evaluate("e => e.contains(document.activeElement)"), "焦点逃出模态对话框")
                require(await page.evaluate("""() => {
                  const e=document.activeElement, s=getComputedStyle(e);
                  return e.matches(':focus-visible') && s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0;
                }"""), "键盘焦点不可见")
        await page.keyboard.press("Escape")
        await expect(modal).to_be_hidden()
        await expect(entry(page)).to_be_focused()
        modal, field = await open_dialog(page, keyboard=True)
        await expect(field).to_have_value("保留尚未提交的文字")
        await modal.get_by_role("button", name="取消", exact=True).click()
        await expect(entry(page)).to_be_focused()
        modal, field = await open_dialog(page)
        await expect(field).to_have_value("保留尚未提交的文字")
        box = await modal.bounding_box()
        await page.mouse.click(box["x"] - 5, box["y"] + 10)
        await expect(modal).to_be_hidden()
        await expect(entry(page)).to_be_focused()
        modal, field = await open_dialog(page)
        await expect(field).to_have_value("保留尚未提交的文字")
        await modal.get_by_role("button", name="关闭加入账本", exact=True).click()
        await expect(entry(page)).to_be_focused()

        requests = list(api.requests)
        storage = await storage_snapshot(page)
        storage_writes = await page.evaluate("window.__t7StorageWrites")
        console_count = page.console_count
        invalid = ("", "   ", "https://example.invalid/join#" + TOKEN,
                   origin + "/books#" + TOKEN, origin + "/join?x=1#" + TOKEN,
                   origin + "/join#" + TOKEN[:-1], origin + "/join#" + TOKEN + "a",
                   origin + "/join#" + "!" + TOKEN[1:])
        modal, field = await open_dialog(page)
        for value in invalid:
            await field.fill(value)
            await field.press("Enter")
            alert = modal.get_by_role("alert")
            await expect(alert).to_be_visible()
            text = await alert.inner_text()
            fragment = value.rsplit("#", 1)[-1] if "#" in value else ""
            require("邀请链接" in text and TOKEN not in text
                    and (not fragment or fragment not in text)
                    and (not value.strip() or value not in text),
                    "校验反馈缺失或泄露输入")
            require(await field.input_value() == value, "校验失败清空了输入")
            await expect(field).to_have_attribute("aria-invalid", "true")
            await expect(page).to_have_url(origin + "/books")
            await page.wait_for_timeout(100)
            require(api.requests == requests, "无效输入触发了额外接口请求")
            require(await storage_snapshot(page) == storage
                    and await page.evaluate("window.__t7StorageWrites") == storage_writes,
                    "无效输入写入了浏览器存储")
            require(page.console_count == console_count, "无效输入写入了控制台")
        await page.keyboard.press("Escape")
        modal, field = await open_dialog(page)
        require(await field.input_value() == invalid[-1], "关闭后未保留失败输入")
        isolated(api, page)
    finally:
        await context.close()


async def confirm_join(page, api, origin):
    await expect(page).to_have_url(origin + "/join")
    await expect(page.get_by_role("heading", name="模拟合租账本", exact=True)).to_be_visible()
    invitations = [r["path"] for r in api.requests if r["path"].startswith("/invitations/")]
    require(invitations and set(invitations) == {"/invitations/preview"}, "预览前自动消费了邀请")
    before = len(invitations)
    await page.get_by_role("button", name="确认加入账本", exact=True).click()
    await expect(page).to_have_url(origin + BASE)
    await expect(page.get_by_role("heading", name="模拟合租账本", exact=True)).to_be_visible()
    invitations = [r["path"] for r in api.requests if r["path"].startswith("/invitations/")]
    require(invitations[before:] == ["/invitations/accept"], "明确确认后未恰好消费一次邀请")
    require(await page.evaluate("sessionStorage.getItem('heji.pendingInvitation') === null"), "确认后未清理待处理邀请")
    isolated(api, page)


async def check_valid(browser, origin):
    context, page, api = await new_page(browser, origin)
    try:
        await page.goto(origin + "/books", wait_until="networkidle")
        modal, field = await open_dialog(page, keyboard=True)
        await field.fill(origin + "/join#" + TOKEN)
        # Enter 走真实默认行为；同一事件轮追加两次提交以检查防重复保护。
        await modal.locator("form").evaluate("""form => form.addEventListener(
          'submit', () => queueMicrotask(() => {form.requestSubmit(); form.requestSubmit();}), {once:true})""")
        await field.press("Enter")
        await expect(modal).to_be_hidden()
        await confirm_join(page, api, origin)
        require(sum(r["path"] == "/invitations/preview" for r in api.requests) == 1,
                "入口产生了重复预览请求")
    finally:
        await context.close()


async def check_preview_failure_draft(browser, origin):
    context, page, api = await new_page(browser, origin, mode="preview-failure")
    try:
        await page.goto(origin + "/books", wait_until="networkidle")
        modal, field = await open_dialog(page)
        value = origin + "/join#" + TOKEN
        await field.fill(value)
        await field.press("Enter")
        await expect(page).to_have_url(origin + "/join")
        await expect(page.get_by_role("alert")).to_contain_text("邀请已过期")
        require(sum(r["path"] == "/invitations/preview" for r in api.requests) == 1,
                "预览失败场景未恰好请求一次")
        await page.get_by_role("button", name="取消", exact=True).click()
        await expect(page).to_have_url(origin + "/books")
        modal, field = await open_dialog(page)
        await expect(field).to_have_value(value)
        storage = await storage_snapshot(page)
        # 既有 /join 按契约暂存 heji.pendingInvitation 供登录恢复，并在 410/取消时清除；T7 内存草稿不得新增浏览器存储持久化。
        forbidden = (value, TOKEN, TOKEN[:-1], TOKEN[1:])
        require(all(secret not in item for secret in forbidden
                    for store in storage.values() for item in store.values()),
                "邀请草稿写入了 sessionStorage 或 localStorage")
        require(not page.leaked, "控制台出现邀请凭证")
        isolated(api, page)
    finally:
        await context.close()


async def check_account_draft_isolation(browser, origin):
    context, page, api = await new_page(browser, origin)
    try:
        await page.goto(origin + "/books", wait_until="networkidle")
        modal, field = await open_dialog(page)
        value = origin + "/join#" + TOKEN
        await field.fill(value)
        await field.press("Enter")
        await expect(page).to_have_url(origin + "/join")
        # 路由切换期间模拟当前会话换成另一位用户，再由 JoinView 返回账本页。
        await page.evaluate("""async () => {
          const {session} = await import('/src/api.ts');
          session.user = {...session.user, id: 'different-user'};
        }""")
        await page.get_by_role("button", name="取消", exact=True).click()
        await expect(page).to_have_url(origin + "/books")
        modal, field = await open_dialog(page)
        await expect(field).to_have_value("")
        storage = await storage_snapshot(page)
        forbidden = (TOKEN, TOKEN[:-1], TOKEN[1:], value)
        require(all(secret not in item for secret in forbidden
                    for store in storage.values() for item in store.values()),
                "账号切换后的邀请凭证写入了 sessionStorage 或 localStorage")
        require(not page.leaked, "控制台出现邀请凭证")
        isolated(api, page)
    finally:
        await context.close()


async def check_path_variant_navigation_failure(browser, origin):
    for path in ("/books/", "/Books"):
        context, page, api = await new_page(browser, origin)
        try:
            await page.goto(origin + path, wait_until="networkidle")
            await expect(page.get_by_role("heading", name="我的账本", exact=True)).to_be_visible()
            modal, field = await open_dialog(page, keyboard=True)
            value = origin + "/join#" + TOKEN
            await field.fill(value)
            await page.evaluate("""async () => {
              const {router} = await import('/src/router.ts');
              window.__removeJoinGuard = router.beforeEach(to => to.path === '/join' ? false : true);
            }""")
            await field.press("Enter")
            modal = dialog(page)
            await expect(modal).to_be_visible()
            await expect(modal.get_by_role("alert")).to_contain_text("暂时无法打开邀请")
            await expect(modal.get_by_role("textbox", name="邀请链接", exact=True)).to_have_value(value)
            await expect(modal.get_by_role("textbox", name="邀请链接", exact=True)).to_be_focused()
            await page.evaluate("window.__removeJoinGuard?.()")
            await page.keyboard.press("Escape")
            await expect(modal).to_be_hidden()
            await expect(entry(page)).to_be_focused()
            require(not api.requests or not any(r["path"] == "/invitations/preview" for r in api.requests),
                    "取消导航错误触发了邀请预览")
            isolated(api, page)
        finally:
            await context.close()


async def check_login_restore(browser, origin):
    context, page, api = await new_page(browser, origin, anonymous=True)
    try:
        await page.goto(origin + "/join#" + TOKEN, wait_until="networkidle")
        await expect(page).to_have_url(origin + "/join")
        await page.get_by_role("link", name="登录后确认加入", exact=True).click()
        await expect(page).to_have_url(origin + "/login")
        await page.get_by_role("textbox", name="邮箱", exact=True).fill("mock@example.invalid")
        await page.get_by_label("密码", exact=True).fill("mock-password-only")
        await page.get_by_role("button", name="登录", exact=True).click()
        await confirm_join(page, api, origin)
        require(sum(r["path"] == "/auth/login" for r in api.requests) == 1, "模拟登录次数不符")
    finally:
        await context.close()


async def check_layouts(browser, origin):
    for interface in ("a", "b"):
        for width in (1440, 360, 390):
            for mode in ("normal", "empty", "error", "loading"):
                context, page, api = await new_page(browser, origin, mode, interface=interface, width=width)
                try:
                    await page.goto(origin + "/books", wait_until="domcontentloaded")
                    if mode == "loading":
                        await asyncio.wait_for(api.books_requested.wait(), timeout=10)
                        await expect(page.get_by_role("status")).to_contain_text("正在加载账本")
                    elif mode == "error":
                        await expect(page.get_by_role("alert")).to_contain_text("模拟账本暂不可用")
                    else:
                        await expect(page.get_by_role("heading", name="创建新账本", exact=True)).to_be_visible()
                    await no_overflow(page)
                    modal, field = await open_dialog(page)
                    await no_overflow(page)
                    await field.fill("无效链接")
                    await field.press("Enter")
                    await expect(modal.get_by_role("alert")).to_be_visible()
                    await no_overflow(page)
                    for control in (field, modal.get_by_role("button", name="继续", exact=True),
                                    modal.get_by_role("alert")):
                        require(await control.evaluate("""e => {
                          const r=e.getBoundingClientRect(), d=e.closest('dialog').getBoundingClientRect();
                          return r.left >= d.left && r.right <= d.right && r.top >= d.top && r.bottom <= d.bottom;
                        }"""), "对话框内容遮挡或越界")
                    isolated(api, page)
                finally:
                    api.release_books.set()
                    await context.close()


async def main(origin):
    expect.set_options(timeout=baseline.TIMEOUT)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            for mode in ("normal", "empty"):
                await check_dialog(browser, origin, mode)
                print("PASS 入口、键盘焦点、保留输入及非法链接零请求：" + mode, flush=True)
            await check_valid(browser, origin)
            print("PASS 合法链接预览、hash 清理与明确确认", flush=True)
            await check_preview_failure_draft(browser, origin)
            print("PASS 预览 410 后返回账本仍保留内存输入", flush=True)
            await check_account_draft_isolation(browser, origin)
            print("PASS 切换账号后不泄露旧账号邀请草稿", flush=True)
            await check_path_variant_navigation_failure(browser, origin)
            print("PASS 路径变体的取消导航反馈与键盘焦点", flush=True)
            await check_login_restore(browser, origin)
            print("PASS 匿名邀请登录恢复与明确确认", flush=True)
            await check_layouts(browser, origin)
            print("PASS A/B × 1440/360/390：已有、空、错、加载、对话框及反馈无溢出", flush=True)
        finally:
            await browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", type=local_origin, default="http://127.0.0.1:5174")
    try:
        asyncio.run(main(parser.parse_args().origin))
    except CheckFailure as error:
        print("FAIL T7：" + str(error), file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        # Playwright 异常可能携带输入值、地址和 DOM；只输出固定摘要，不打印 traceback。
        print("FAIL T7 隔离回归：" + type(error).__name__ + "；异常原文已隐藏，避免输出邀请凭证。", file=sys.stderr)
        sys.exit(1)
