"""T7–T10 加入入口、邀请分享及本地二维码回归；由调用者启动本地 Vue，HTTP/WS 全 Mock。

默认仅输出固定场景摘要；可选截图保存在仓库外。
"""
import argparse
import asyncio
import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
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
TOKEN_B = "t10_" + "b" * 39
MOCK_APIS = []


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
        self.websockets_total = 0
        self.invitation_statuses = []
        self.invitations_created = 0
        self.books_requested = asyncio.Event()
        self.release_books = asyncio.Event()
        self.allowed_reads = {"/auth/csrf", "/auth/me", "/books", BASE, "/books/mock-book-b"}
        for prefix in (BASE, "/books/mock-book-b"):
            self.allowed_reads.update(prefix + suffix for suffix in (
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
                    and path in (BASE + "/expenses", "/books/mock-book-b/expenses")
                    and parsed.query == "limit=20")):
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
                if path == "/books/mock-book-b" or path.startswith("/books/mock-book-b/"):
                    self.requests.append(dict(method="GET", path=path))
                    suffix = path.removeprefix("/books/mock-book-b")
                    if suffix == "":
                        payload = {**self.data["book"], "id": "mock-book-b", "name": "模拟旅行账本"}
                    elif suffix == "/members":
                        payload = self.data["members"]
                    elif suffix == "/balances":
                        payload = self.data["snapshot"]
                    elif suffix == "/expenses":
                        payload = dict(items=self.data["expenses"], nextCursor=None)
                    elif suffix == "/transfer-requests":
                        payload = self.data["requests"]
                    elif suffix == "/transfers":
                        payload = []
                    elif suffix == "/reports":
                        payload = self.data["report"]
                    elif suffix == "/audit-events":
                        payload = []
                    else:
                        payload = self.window()
                    await route.fulfill(status=200, json={"data": payload})
                    return
                await super().route(route)
                return
            if request.method == "POST" and path == BASE + "/invitations":
                self.invitations_created += 1
                invitation_id, token = ("mock-invitation-id-b", TOKEN_B) if self.invitations_created == 2 else (
                    "mock-invitation-id", TOKEN
                )
                self.requests.append(dict(method="POST", path=path))
                await route.fulfill(status=201, json={"data": {"id": invitation_id, "token": token}})
                return
            if request.method == "POST" and path == BASE + "/invitations/mock-invitation-id/revoke":
                self.requests.append(dict(method="POST", path=path))
                await route.fulfill(status=200, json={"data": {"revoked": True}})
                return
            if request.method == "POST" and path in (
                "/invitations/preview", "/invitations/accept", "/auth/login"
            ):
                try:
                    body = request.post_data_json
                    valid = isinstance(body, dict)
                    if path.startswith("/invitations/"):
                        valid = valid and isinstance(body.get("token"), str) and body["token"] in (TOKEN, TOKEN_B)
                    else:
                        valid = valid and set(body) == {"email", "password"}
                except (ValueError, TypeError):
                    valid = False
                    body = {}
                record = dict(method="POST", path=path)
                if path.startswith("/invitations/") and isinstance(body, dict):
                    record["token"] = body.get("token")
                self.requests.append(record)
                if not valid or (path == "/invitations/accept" and self.anonymous):
                    self.violations.append("模拟请求契约不符")
                    await route.fulfill(status=422, json={"error": {
                        "code": "MOCK_BODY", "message": "模拟请求契约不符"
                    }})
                    return
                if path == "/invitations/preview":
                    failures = {
                        "not-found": (404, "INVITATION_NOT_FOUND", "邀请不存在或已失效"),
                        "expired": (410, "INVITATION_EXPIRED", "邀请已过期，请联系创建者"),
                        "revoked": (410, "INVITATION_REVOKED", "邀请已撤销，请联系创建者"),
                        "used": (409, "INVITATION_USED", "邀请已使用，请联系创建者"),
                    }
                    if self.mode in ("preview-failure", *failures):
                        status, code, message = (410, "INVITATION_EXPIRED", "邀请已过期，请联系创建者") if self.mode == "preview-failure" else failures[self.mode]
                        self.invitation_statuses.append((status, code, message))
                        await route.fulfill(status=status, json={"error": {"code": code, "message": message}})
                        return
                    is_b = body["token"] == TOKEN_B
                    data = dict(bookId=BOOK if not is_b else "mock-book-b",
                                bookName="模拟合租账本" if not is_b else "模拟旅行账本",
                                alreadyJoined=self.mode == "already-joined",
                                rejoining=self.mode == "rejoining")
                elif path == "/invitations/accept":
                    data = dict(self.data["book"])
                    if body["token"] == TOKEN_B:
                        data["id"], data["name"] = "mock-book-b", "模拟旅行账本"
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
        self.websockets_total += 1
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
                if payload.get("type") == "SUBSCRIBE" and payload.get("bookId") in (BOOK, "mock-book-b"):
                    socket.send(json.dumps(dict(type="SUBSCRIBED", bookId=payload.get("bookId"))))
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
    MOCK_APIS.append(api)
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
        if any(marker in message.text for marker in (TOKEN, TOKEN[:-1], TOKEN[1:], TOKEN_B, TOKEN_B[:-1], TOKEN_B[1:])):
            page.leaked = True
        if message.type not in ("error", "warning"):
            return
        parsed = urlsplit(message.location.get("url", ""))
        expected = ((mode == "error" and parsed.path == "/api/v1/books"
                     and message.text == "Failed to load resource: the server responded with a status of 503 (Service Unavailable)")
                    or (anonymous and parsed.path == "/api/v1/auth/me"
                        and message.text == "Failed to load resource: the server responded with a status of 401 (Unauthorized)")
                    or (mode in ("preview-failure", "expired", "revoked", "not-found", "used")
                        and parsed.path == "/api/v1/invitations/preview"
                        and message.text == "Failed to load resource: the server responded with a status of " +
                        str({"not-found":404,"expired":410,"revoked":410,"used":409}.get(mode,410)) +
                        " (" + {"not-found":"Not Found","expired":"Gone","revoked":"Gone","used":"Conflict"}.get(mode,"Gone") + ")"))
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
        await expect(page.get_by_role("button", name=re.compile("新建一本账"))).to_be_visible()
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


async def check_join_card(browser, origin):
    for interface in ("a", "b", "c", "d"):
        context, page, api = await new_page(browser, origin, interface=interface)
        try:
            await page.goto(origin + "/join#" + TOKEN, wait_until="networkidle")
            await expect(page).to_have_url(origin + "/join")
            card = page.get_by_role("region", name="模拟合租账本", exact=True)
            for width in (1440, 390, 360):
                await page.set_viewport_size(dict(width=width, height=844))
                await expect(card.get_by_role("button", name="确认加入账本")).to_be_visible()
                await no_overflow(page)
            require(not any(r["path"] == "/invitations/accept" for r in api.requests), "预览不应自动加入")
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
                        await expect(page.get_by_role("button", name=re.compile("新建一本账"))).to_be_visible()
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


async def open_invitation(browser, origin, width=1440, interface="a"):
    context, page, api = await new_page(browser, origin, interface=interface, width=width)
    try:
        await page.goto(origin + BASE + "?tab=members", wait_until="networkidle")
        await expect(page.get_by_role("heading", name="邀请朋友加入", exact=True)).to_be_visible()
        await page.get_by_role("button", name="生成一次性邀请", exact=True).click()
        link = page.get_by_role("textbox", name="邀请链接", exact=True)
        await expect(link).to_be_visible()
        value = await link.input_value()
        require(value == origin + "/join#" + TOKEN, "模拟邀请链接不符")
        for name in ("复制邀请链接", "分享邀请", "撤销邀请"):
            button = page.get_by_role("button", name=name, exact=True)
            await expect(button).to_be_visible()
            require((await button.bounding_box())["height"] >= 44, "邀请操作按钮高度不足")
        await expect(page.locator(".journal-members .member-avatar").first).to_be_visible()
        await expect(page.locator(".invitation-panel")).to_contain_text("24小时")
        await expect(page.locator(".invitation-panel")).to_contain_text("一人一条")
        return context, page, api, value
    except BaseException:
        await context.close()
        raise


async def setup_share(page, mode):
    await page.evaluate("""mode => {
      window.__shareCalls = []; window.__clipboardWrites = [];
      Object.defineProperty(navigator, 'clipboard', {configurable:true, value:{writeText: async value => window.__clipboardWrites.push(value)}});
      Object.defineProperty(navigator, 'share', {configurable:true, value: payload => {
        window.__shareCalls.push(payload);
        if (mode === 'pending') return new Promise(resolve => window.__shareResolve = resolve);
        if (mode === 'abort') return Promise.reject(Object.assign(new Error('private token ' + payload.url), {name:'AbortError'}));
        if (mode === 'failure') return Promise.reject(new Error('private token ' + payload.url));
        return Promise.resolve();
      }});
      Object.defineProperty(navigator, 'canShare', {configurable:true, value: payload => mode !== 'unsupported'});
    }""", mode)


async def storage_and_token_clean(page, value):
    storage = await storage_snapshot(page)
    forbidden = (value, TOKEN, TOKEN[:-1], TOKEN[1:], TOKEN_B, TOKEN_B[:-1], TOKEN_B[1:])
    require(all(secret not in str(key) and secret not in str(item)
                for secret in forbidden for store in storage.values()
                for key, item in store.items()), "浏览器存储泄露邀请凭证")
    require(not page.leaked, "日志泄露邀请凭证")


async def invitation_status(page, value, message):
    status = page.locator(".success-note[role='status']")
    await expect(status).to_contain_text(message)
    text = await status.inner_text()
    require(TOKEN not in text and value not in text, "邀请状态提示泄露凭证")


async def check_sharing(browser, origin):
    for mode in ("success", "abort", "failure", "unsupported"):
        context, page, api, value = await open_invitation(browser, origin)
        try:
            await setup_share(page, mode)
            before = len(api.requests)
            await page.get_by_role("button", name="复制邀请链接", exact=True).click()
            await page.wait_for_function("() => window.__clipboardWrites.length === 1")
            require(await page.evaluate("window.__clipboardWrites[0]") == value, "复制内容与邀请链接不同")
            require(len(api.requests) == before, "复制邀请触发额外 API 请求")
            await page.get_by_role("button", name="分享邀请", exact=True).click()
            if mode == "success":
                await invitation_status(page, value, "已打开系统分享")
                payload = await page.evaluate("window.__shareCalls[0]")
                require(payload["url"] == value and payload["title"] == "加入共享账本：模拟合租账本"
                        and payload["text"] == "邀请你加入「模拟合租账本」共享账本（一次性链接，24小时内有效）", "系统分享载荷不符")
            elif mode == "abort":
                await invitation_status(page, value, "已取消系统分享")
                require(await page.evaluate("window.__clipboardWrites.length") == 1, "取消分享意外写入剪贴板")
            elif mode == "failure":
                await invitation_status(page, value, "请点击「复制邀请链接」")
                require("private" not in await page.locator(".success-note[role='status']").inner_text(), "提示透出底层异常")
                require(await page.evaluate("window.__clipboardWrites.length") == 1, "分享失败意外写入剪贴板")
                await page.get_by_role("button", name="复制邀请链接", exact=True).click()
                await page.wait_for_function("() => window.__clipboardWrites.length === 2")
            else:
                await invitation_status(page, value, "不支持系统分享")
                require(await page.evaluate("window.__shareCalls.length === 0 && window.__clipboardWrites.length === 1"), "能力检测失败仍调用分享或剪贴板")
                await page.get_by_role("button", name="复制邀请链接", exact=True).click()
                await page.wait_for_function("() => window.__clipboardWrites.length === 2")
            require(not any(r["path"] in ("/invitations/preview", "/invitations/accept") for r in api.requests), "分享触发预览或消费邀请")
            await storage_and_token_clean(page, value)
            isolated(api, page)
        finally:
            await context.close()

    context, page, api, value = await open_invitation(browser, origin)
    try:
        require(await page.evaluate("""() => { Object.defineProperty(navigator, 'share', {configurable:true, value:undefined}); window.__clipboardWrites=[]; Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async v=>window.__clipboardWrites.push(v)}}); return typeof navigator.share !== 'function'; }"""), "navigator.share 模拟仍可调用")
        await page.get_by_role("button", name="分享邀请", exact=True).click()
        await invitation_status(page, value, "不支持系统分享")
        require(await page.evaluate("window.__clipboardWrites.length") == 0, "缺少 share 时意外复制")
        await page.get_by_role("button", name="复制邀请链接", exact=True).click()
        await page.wait_for_function("() => window.__clipboardWrites.length === 1")
        require(await page.evaluate("window.__clipboardWrites[0]") == value, "缺少 share 时复制内容不符")
        await storage_and_token_clean(page, value)
        isolated(api, page)
    finally:
        await context.close()


async def check_share_revoke_race(browser, origin):
    context, page, api, value = await open_invitation(browser, origin)
    try:
        await setup_share(page, "pending")
        await page.get_by_role("button", name="分享邀请", exact=True).click()
        await page.wait_for_function("() => window.__shareCalls.length === 1")
        await page.get_by_role("button", name="撤销邀请", exact=True).click()
        await invitation_status(page, value, "邀请已撤销")
        await page.evaluate("window.__shareResolve()")
        await page.wait_for_timeout(50)
        await invitation_status(page, value, "邀请已撤销")
        await expect(page.get_by_role("button", name="生成一次性邀请", exact=True)).to_be_visible()
        await storage_and_token_clean(page, value)
        isolated(api, page)
    finally:
        await context.close()


async def check_invitation_layouts(browser, origin):
    for interface in ("a", "b"):
        for width in (1440, 360, 390):
            context, page, api, value = await open_invitation(browser, origin, width, interface)
            try:
                await setup_share(page, "success")
                await page.get_by_role("button", name="分享邀请", exact=True).click()
                await invitation_status(page, value, "已打开系统分享")
                await no_overflow(page)
                for name in ("复制邀请链接", "分享邀请", "撤销邀请"):
                    await expect(page.get_by_role("button", name=name, exact=True)).to_be_visible()
                    box = await page.get_by_role("button", name=name, exact=True).bounding_box()
                    require(box["x"] >= 0 and box["x"] + box["width"] <= width, "邀请操作按钮被遮挡或越界")
                await storage_and_token_clean(page, value)
                isolated(api, page)
            finally:
                await context.close()


def expected_qr(value):
    # 模拟链接通过 stdin 交给 Node；输出仅包含尺寸和矩阵路径。
    script = """
      import { encode } from 'uqr';
      const { size, data } = encode(LINK, { ecc: 'M', border: 4 });
      const path = data.flatMap((row, y) => row.flatMap((black, x) =>
        black ? [`M${x} ${y}h1v1h-1z`] : [])).join('');
      process.stdout.write(JSON.stringify({size, path}));
    """
    result = subprocess.run(["node", "--input-type=module", "-"],
                            cwd=Path(__file__).resolve().parents[2],
                            input="const LINK = " + json.dumps(value) + ";\n" + script,
                            capture_output=True, encoding="utf-8", timeout=10)
    require(result.returncode == 0, "Node 无法生成基准二维码")
    return json.loads(result.stdout)


async def check_local_qr(browser, origin, shots_dir):
    qr_link = origin + "/join#" + TOKEN
    next_qr_link = origin + "/join#" + TOKEN_B
    expected = expected_qr(qr_link)
    expected_next = expected_qr(next_qr_link)
    for interface in ("a", "b"):
        for width in (1440, 360, 390):
            context, page, api, value = await open_invitation(browser, origin, width, interface)
            try:
                box = page.locator("#invitation-qr-box")
                show = page.get_by_role("button", name="显示二维码", exact=True)
                hide = page.get_by_role("button", name="收起二维码", exact=True)
                revoke = page.get_by_role("button", name="撤销邀请", exact=True)
                field = page.get_by_role("textbox", name="邀请链接", exact=True)
                await expect(revoke).to_be_enabled()
                created = dict(method="POST", path=BASE + "/invitations")
                audit = dict(method="GET", path=BASE + "/audit-events")
                require(api.requests.count(created) == 1 and
                        api.requests[api.requests.index(created):] == [created, audit],
                        "生成邀请的模拟请求序列不符")
                before = len(api.requests)
                await expect(box).to_have_count(0)
                for attr, expected_value in (("type", "button"), ("aria-expanded", "false"),
                                             ("aria-controls", "invitation-qr-box")):
                    await expect(show).to_have_attribute(attr, expected_value)
                await setup_share(page, "success")
                await page.get_by_role("button", name="复制邀请链接", exact=True).click()
                await page.wait_for_function("() => window.__clipboardWrites.length === 1")
                require(await page.evaluate("window.__clipboardWrites[0]") == qr_link,
                        "复制内容与二维码基准链接不符")

                await show.click()
                await expect(hide).to_have_attribute("aria-expanded", "true")
                svg = box.get_by_role("img", name="邀请加入账本二维码", exact=True)
                await expect(svg).to_be_visible()
                require(await svg.evaluate("e => e instanceof SVGSVGElement"), "二维码不是原生 SVG")
                size = expected["size"]
                await expect(svg).to_have_attribute("viewBox", f"0 0 {size} {size}")
                await expect(svg).to_have_attribute("shape-rendering", "crispEdges")
                rect = svg.locator("rect")
                for attr, expected_value in (("width", "100%"), ("height", "100%"), ("fill", "#ffffff")):
                    await expect(rect).to_have_attribute(attr, expected_value)
                path = await svg.locator("path").get_attribute("d")
                require(bool(path) and path == expected["path"], "页面二维码路径与基准矩阵不一致")
                await expect(box).to_contain_text("与上方邀请链接完全一致，供一次性加入（24小时内有效）")
                await expect(box.locator(".notice")).to_have_text(
                    "当前地址为本机回环地址，此二维码仅本机可用；跨设备扫码请使用可达的局域网地址或部署域名。"
                )
                await expect(box).not_to_contain_text("当面扫码即可打开同一邀请确认页")
                html = await box.evaluate("e => e.outerHTML")
                require(TOKEN not in html and value not in html, "二维码区域包含明文邀请凭证")
                await no_overflow(page)
                for control in (box, svg, *await page.locator(".invitation-actions button").all()):
                    bounds = await control.bounding_box()
                    require(bounds is not None and bounds["x"] >= 0
                            and bounds["x"] + bounds["width"] <= width, "二维码或操作按钮横向越界")
                if (interface, width) in (("a", 390), ("b", 1440)):
                    # 矩阵已精确比对；截图仅用于仓库外临时人工目检，使用模拟凭证，非真实邀请。
                    await take_shot(page, shots_dir, f"{interface}-{width}-members-qr.png", mask=[field])
                await storage_and_token_clean(page, value)

                await hide.click()
                await expect(box).to_have_count(0)
                await expect(show).to_have_attribute("aria-expanded", "false")
                await show.focus()
                await page.keyboard.press("Enter")
                await expect(svg).to_be_visible()
                await expect(hide).to_have_attribute("aria-expanded", "true")
                require(len(api.requests) == before, "复制或切换二维码触发额外 API 请求")

                await revoke.click()
                await invitation_status(page, value, "邀请已撤销")
                await expect(box).to_have_count(0)
                generate = page.get_by_role("button", name="生成一次性邀请", exact=True)
                await expect(generate).to_be_enabled()
                require(api.requests[before:] == [
                    dict(method="POST", path=BASE + "/invitations/mock-invitation-id/revoke"), audit,
                ], "撤销邀请的模拟请求序列不符")
                await storage_and_token_clean(page, value)

                await generate.click()
                await expect(revoke).to_be_enabled()
                await expect(field).to_have_value(next_qr_link)
                await expect(svg).to_have_count(0)
                await expect(show).to_have_attribute("aria-expanded", "false")
                await show.click()
                await expect(svg).to_be_visible()
                next_path = await svg.locator("path").get_attribute("d")
                require(next_path == expected_next["path"] and next_path != path,
                        "重新生成的二维码未精确匹配第二条邀请链接")
                await storage_and_token_clean(page, next_qr_link)

                next_book = "/books/mock-book-b?tab=members"
                await page.evaluate("async path => (await import('/src/router.ts')).router.push(path)", next_book)
                await expect(page).to_have_url(origin + next_book)
                await expect(generate).to_be_enabled()
                await expect(field).to_have_count(0)
                await expect(svg).to_have_count(0)
                await expect(box).to_have_count(0)
                await expect(show).to_have_count(0)
                require(api.external == [], "二维码流程触发外部请求")
                isolated(api, page)
            finally:
                await context.close()


async def check_status_matrix(browser, origin):
    cases = (("not-found",404,"邀请不存在或已失效"),("expired",410,"邀请已过期，请联系创建者"),
             ("revoked",410,"邀请已撤销，请联系创建者"),("used",409,"邀请已使用，请联系创建者"))
    for mode, status, message in cases:
        context, page, api = await new_page(browser, origin, mode=mode)
        try:
            await page.goto(origin + "/books", wait_until="networkidle")
            modal, field = await open_dialog(page)
            value = origin + "/join#" + TOKEN
            await field.fill(value); await field.press("Enter")
            await expect(page).to_have_url(origin + "/join")
            alert = page.get_by_role("alert")
            await expect(alert).to_have_text(message)
            require(TOKEN not in await alert.inner_text() and value not in await alert.inner_text(), "服务端错误提示泄露凭证")
            requests = [r["path"] for r in api.requests]
            require(api.invitation_statuses == [(status, {
                "not-found":"INVITATION_NOT_FOUND", "expired":"INVITATION_EXPIRED",
                "revoked":"INVITATION_REVOKED", "used":"INVITATION_USED"}[mode], message)],
                "模拟服务端状态码或错误契约不符")
            require(requests.count("/invitations/preview") == 1 and requests.count("/invitations/accept") == 0,
                    "失效邀请请求次数不符")
            require(await page.evaluate("sessionStorage.getItem('heji.pendingInvitation') === null"), "服务端失效后未清除待处理邀请")
            await page.get_by_role("button", name="取消", exact=True).click()
            await expect(page).to_have_url(origin + "/books")
            modal, field = await open_dialog(page); await expect(field).to_have_value(value)
            storage = await storage_snapshot(page)
            require(all(secret not in str(key) and secret not in str(item)
                        for secret in (value,TOKEN,TOKEN[:-1],TOKEN[1:],TOKEN_B,TOKEN_B[:-1],TOKEN_B[1:])
                        for store in storage.values() for key,item in store.items()), "邀请输入泄露至浏览器存储")
            require(not page.leaked, "控制台出现邀请凭证")
            isolated(api, page)
        finally:
            await context.close()


async def check_membership_paths(browser, origin):
    for mode, message, button in (("already-joined","你已经是账本成员，可以直接进入。","进入账本"),
                                  ("rejoining","你曾加入过此账本","确认加入账本")):
        context, page, api = await new_page(browser, origin, mode=mode)
        try:
            await page.goto(origin + "/join#" + TOKEN, wait_until="networkidle")
            await expect(page.get_by_text(message, exact=False)).to_be_visible()
            action = page.get_by_role("button", name=button, exact=True)
            await expect(action).to_be_visible()
            require(sum(r["path"] == "/invitations/accept" for r in api.requests) == 0, "预览自动消费邀请")
            await action.click()
            await expect(page).to_have_url(origin + BASE)
            require(sum(r["path"] == "/invitations/accept" for r in api.requests) == 1, "明确操作后未消费邀请一次")
            isolated(api, page)
        finally:
            await context.close()


async def check_same_page_refresh(browser, origin):
    context, page, api = await new_page(browser, origin)
    try:
        await page.goto(origin + "/join#" + TOKEN, wait_until="networkidle")
        await expect(page.get_by_role("heading", name="模拟合租账本", exact=True)).to_be_visible()
        await page.evaluate("async () => (await import('/src/router.ts')).router.push('/join#" + TOKEN_B + "')")
        await expect(page).to_have_url(origin + "/join")
        await expect(page.get_by_role("heading", name="模拟旅行账本", exact=True)).to_be_visible()
        await page.get_by_role("button", name="确认加入账本", exact=True).click()
        await expect(page).to_have_url(origin + "/books/mock-book-b")
        accepts = [r for r in api.requests if r["path"] == "/invitations/accept"]
        require(len(accepts) == 1 and accepts[0].get("token") == TOKEN_B, "刷新路径消费了错误邀请")
        require(not page.leaked, "刷新路径日志泄露凭证")
        isolated(api, page)
    finally:
        await context.close()


def shots_directory(value):
    root = Path(__file__).resolve().parents[2]
    try:
        directory = Path(value).expanduser().resolve()
        valid = (directory != directory.parent and directory != root
                 and root not in directory.parents and directory not in root.parents
                 and (not directory.exists() or directory.is_dir()))
    except (OSError, RuntimeError, ValueError):
        valid = False
    if not valid:
        raise argparse.ArgumentTypeError("截图目录必须位于仓库外，且不能是仓库路径的上级目录")
    return directory


async def take_shot(page, directory, name, mask=None):
    if directory is None:
        return
    require(re.fullmatch(r"[ab]-(1440|360|390)-[a-z0-9-]+\.png", name) is not None,
            "截图文件名不在固定白名单内")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    require(not path.exists(), "截图已存在，拒绝覆盖")
    await page.screenshot(path=str(path), full_page=True, mask=mask)


def make_evidence(scenarios, layouts, api_calls, websockets):
    return dict(status="passed", task="T10", scope="本地 Vue；全部 API/WS 隔离；无 MySQL/真实账号/真实邀请写入",
                t9LocalQr="passed",
                scenarios=scenarios, layouts=layouts, isolation="passed",
                finishedAt=datetime.now(timezone.utc).isoformat(), mockApiCallsTotal=api_calls,
                mockWebsocketsTotal=websockets)


def write_evidence(path, evidence):
    serialized = json.dumps(evidence, ensure_ascii=False, indent=2) + "\n"
    forbidden = (TOKEN, TOKEN_B, "/join#", "cookie", "password", "csrfToken")
    require(not any(item.lower() in serialized.lower() for item in forbidden), "脱敏证据自检失败，拒绝落盘")
    try:
        with path.open("x", encoding="utf-8", newline="\n") as output:
            output.write(serialized)
    except OSError:
        raise CheckFailure("证据路径不可写、父目录不存在或文件已存在；拒绝覆盖") from None


async def capture_representative_shots(browser, origin, directory):
    if directory is None:
        return
    for interface, width, mode, name in (("a",1440,"normal","a-1440-books-dialog.png"),
            ("a",360,"empty","a-360-books-empty-dialog-error.png"),
            ("b",1440,"normal","b-1440-members-share.png"),
            ("b",390,"normal","b-390-members-share.png")):
        context, page, api = await new_page(browser, origin, mode=mode, interface=interface, width=width)
        try:
            await page.goto(origin + "/books", wait_until="networkidle")
            if "members-share" in name:
                await page.goto(origin + BASE + "?tab=members", wait_until="networkidle")
                await page.get_by_role("button", name="生成一次性邀请", exact=True).click()
                await expect(page.get_by_role("textbox", name="邀请链接", exact=True)).to_be_visible()
            else:
                await open_dialog(page)
                if "error" in name:
                    await dialog(page).get_by_role("textbox", name="邀请链接", exact=True).fill("无效链接")
                    await dialog(page).get_by_role("textbox", name="邀请链接", exact=True).press("Enter")
                    await expect(dialog(page).get_by_role("alert")).to_be_visible()
            await take_shot(page, directory, name)
            isolated(api, page)
        finally:
            api.release_books.set()
            await context.close()
    for mode, interface, width, name in (("normal","a",390,"a-390-join-preview.png"),
                                          ("revoked","b",360,"b-360-join-revoked.png")):
        context, page, api = await new_page(browser, origin, mode=mode, interface=interface, width=width)
        try:
            await page.goto(origin + "/join#" + TOKEN, wait_until="networkidle")
            if mode == "normal":
                await expect(page.get_by_role("heading", name="模拟合租账本", exact=True)).to_be_visible()
            else:
                await expect(page.get_by_role("alert")).to_contain_text("邀请已撤销")
            await take_shot(page, directory, name)
            isolated(api, page)
        finally:
            await context.close()


async def main(origin, shots_dir):
    expect.set_options(timeout=baseline.TIMEOUT)
    scenarios = {}
    layouts = []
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
            await check_join_card(browser, origin)
            await check_login_restore(browser, origin)
            print("PASS 匿名邀请登录恢复与明确确认", flush=True)
            await check_layouts(browser, origin)
            print("PASS A/B × 1440/360/390：已有、空、错、加载、对话框及反馈无溢出", flush=True)
            await check_sharing(browser, origin)
            print("PASS T8 复制、系统分享成功/取消/失败及能力降级，剪贴板与存储隔离", flush=True)
            await check_share_revoke_race(browser, origin)
            print("PASS T8 分享挂起期间撤销不被旧结果覆盖", flush=True)
            await check_invitation_layouts(browser, origin)
            print("PASS T8 A/B × 1440/360/390：邀请操作及状态无溢出", flush=True)
            for key in ("existing_books_dialog", "empty_books_dialog", "valid_join_and_single_use",
                        "preview_failure_draft", "account_draft_isolation", "path_variant_navigation",
                        "anonymous_login_restore", "books_responsive_layouts", "share_modes",
                        "share_revoke_race", "members_responsive_layouts"):
                scenarios["T7_T8_" + key] = "passed"
            scenarios["T10_invalid_links_and_dialogs"] = "passed"
            await check_status_matrix(browser, origin)
            scenarios["T10_server_invitation_status_matrix"] = "passed"
            print("PASS T10 服务端 404/410/409 完整状态矩阵、取消后草稿及脱敏", flush=True)
            await check_membership_paths(browser, origin)
            scenarios["T10_already_joined_and_rejoining"] = "passed"
            print("PASS T10 已加入与重新加入均由明确按钮触发消费", flush=True)
            await check_same_page_refresh(browser, origin)
            scenarios["T10_same_page_invitation_refresh"] = "passed"
            print("PASS T10 同页邀请刷新从 A 切换至 B 并消费 B", flush=True)
            scenarios["T10_layouts_books_and_members"] = "passed"
            await check_local_qr(browser, origin, shots_dir)
            scenarios["T9_local_qr"] = "passed"
            print("PASS T9 A/B × 1440/360/390：本地二维码与复制链接逐模块一致，撤销清理及请求隔离", flush=True)
            for interface in ("a", "b"):
                for width in (1440,360,390):
                    layouts.append(dict(interface=interface,width=width,books={state:"passed" for state in ("existing","empty","error","loading","dialog")},members="passed"))
            await capture_representative_shots(browser, origin, shots_dir)
        finally:
            await browser.close()
    return make_evidence(scenarios, layouts, sum(len(api.requests) for api in MOCK_APIS),
                         sum(api.websockets_total for api in MOCK_APIS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", type=local_origin, default="http://127.0.0.1:5174")
    parser.add_argument("--evidence", type=Path, help="显式写入脱敏 JSON；默认不落盘")
    parser.add_argument("--shots-dir", type=shots_directory, help="只向仓库外目录写少量 PNG")
    try:
        args = parser.parse_args()
        evidence = asyncio.run(main(args.origin, args.shots_dir))
        if args.evidence:
            write_evidence(args.evidence, evidence)
        print(json.dumps(evidence, ensure_ascii=False, indent=2), flush=True)
    except CheckFailure as error:
        print("FAIL T7–T10：" + str(error), file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        # Playwright 异常可能携带输入值、地址和 DOM；只输出固定摘要，不打印 traceback。
        print("FAIL T7–T10 隔离回归：" + type(error).__name__ + "；异常原文已隐藏，避免输出邀请凭证。", file=sys.stderr)
        sys.exit(1)
