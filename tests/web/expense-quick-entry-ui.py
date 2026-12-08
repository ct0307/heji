"""T22 记一笔极速弹窗与右侧详情抽屉回归：验证弹窗、Dirty Check、芯片点选、实时分摊、抽屉编辑/冻结/只读/412/作废、幂等与三主题响应式。

由调用者准备本地 Vue 服务；HTTP/WS 全部隔离，不启动 API、不连接数据库。
默认只输出脱敏报告；--evidence 写 JSON，--shots-dir 仅向仓库外写 PNG，不保存浏览器日志。
"""
import argparse
import asyncio
import copy
import importlib.util
import json
import re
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
THIRD = "00000000-0000-4000-8000-000000000103"
MEMBER_IDS = sorted((baseline.OWN, baseline.OTHER, THIRD))
TEST_NOTE = "快速录入隔离测试午餐"
BASE = "/books/" + BOOK


class CheckFailure(AssertionError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def require(condition, code, message):
    if not condition:
        raise CheckFailure(code, message)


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
        raise argparse.ArgumentTypeError("只允许不含用户信息、查询或片段的本地 HTTP 地址及明确端口")
    return value.rstrip("/")


def expected_body(today):
    return dict(amountFen="1200", paidByMemberId=baseline.OWN, splitMode="EQUAL",
                participantMemberIds=MEMBER_IDS, category="FOOD", occurredOn=today, note=TEST_NOTE)


class QuickEntryMockApi(baseline.MockApi):
    """继承隔离白名单；仅为本轮增加一次内存支出提交。"""
    def __init__(self, origin, today):
        super().__init__(origin, "empty")
        self.today = today
        self.submissions = []
        self.violations = []
        self.websockets = 0
        self.data["members"].append(dict(
            id=THIRD, userId="mock-third", displayName="周禾（模拟）", status="ACTIVE"
        ))
        self.data["members"] = [self.data["members"][2], *self.data["members"][:2]]
        self.data["snapshot"]["balances"].append(dict(
            memberId=THIRD, paidFen="0", shareFen="0", incomingFen="0", outgoingFen="0", balanceFen="0"
        ))
        self.data["report"]["members"].append(dict(memberId=THIRD, paidFen="0", shareFen="0"))
        self.read_paths = {"/auth/csrf", "/auth/me", "/books", BASE}
        self.read_paths.update(BASE + suffix for suffix in (
            "/members", "/balances", "/expenses", "/transfer-requests", "/transfers",
            "/reports", "/audit-events", "/settlement-window"
        ))

    async def route(self, route):
        request = route.request
        parsed = urlsplit(request.url)
        if parsed.scheme + "://" + parsed.netloc != self.origin:
            self.external.append("已阻断非当前本地源请求")
            await route.abort("blockedbyclient")
            return
        if parsed.path == "/api" or parsed.path.startswith("/api/"):
            path = parsed.path.removeprefix("/api/v1")
            if request.method == "POST" and path == BASE + "/expenses":
                await self.create_expense(route)
            elif request.method == "GET" and path in self.read_paths:
                await super().route(route)
            else:
                self.unhandled.append(dict(method="BLOCKED", path="未列入白名单的接口"))
                await route.fulfill(status=404, json={"error": {"code": "MOCK_ONLY", "message": "禁止该接口"}})
            return
        if (parsed.path == "/ws" or request.method != "GET"
                or request.resource_type in ("fetch", "xhr", "eventsource")):
            self.unhandled.append(dict(method="BLOCKED", path="未列入白名单的数据请求"))
            await route.abort("blockedbyclient")
            return
        await super().route(route)

    async def create_expense(self, route):
        self.requests.append(dict(method="POST", path=BASE + "/expenses"))
        try:
            content_type = await route.request.header_value("content-type")
            require(content_type is not None and content_type.split(";")[0].strip() == "application/json",
                    "POST_JSON", "提交必须使用 JSON")
            body = route.request.post_data_json
            require(isinstance(body, dict), "POST_JSON", "提交必须是 JSON 对象")
            expected = expected_body(self.today)
            self.submissions.append({
                key: copy.deepcopy(value) if type(body.get(key)) is type(value) and body.get(key) == value
                else "<不匹配，原值不记录>" for key, value in expected.items()
            })
            require(set(body) == set(expected) and self.submissions[-1] == expected,
                    "POST_CONTRACT", "提交字段、类型或默认值不符合契约")
        except (ValueError, CheckFailure) as error:
            self.violations.append(error.code if isinstance(error, CheckFailure) else "POST_JSON")
            await route.fulfill(status=422, json={"error": {"code": "MOCK_BODY", "message": "模拟提交契约不匹配"}})
            return
        expense = dict(
            id="00000000-0000-4000-8000-000000000301", bookId=BOOK,
            createdByMemberId=baseline.OWN, paidByMemberId=body["paidByMemberId"],
            amountFen=body["amountFen"], splitMode=body["splitMode"],
            shares=[dict(memberId=member, amountFen="400") for member in MEMBER_IDS],
            category=body["category"], occurredOn=body["occurredOn"], note=body["note"],
            revision="1", etag="mock-expense-revision-1", isVoided=False,
            changedByMemberId=baseline.OWN, createdAt="2026-12-01T04:00:00Z"
        )
        self.data["expenses"].insert(0, expense)
        snapshot = self.data["snapshot"]
        version = str(int(snapshot["financialVersion"]) + 1)
        snapshot.update(financialVersion=version, expenseTotalFen="1200", isSettled=False,
                        suggestions=[dict(fromMemberId=member, toMemberId=baseline.OWN, amountFen="400")
                                     for member in MEMBER_IDS if member != baseline.OWN])
        self.data["book"]["financialVersion"] = version
        for balance in snapshot["balances"]:
            own = balance["memberId"] == baseline.OWN
            balance.update(paidFen="1200" if own else "0", shareFen="400", balanceFen="800" if own else "-400")
        self.data["report"].update(
            expenseTotalFen="1200", categories=[dict(category="FOOD", amountFen="1200")],
            members=[{key: item[key] for key in ("memberId", "paidFen", "shareFen")}
                     for item in snapshot["balances"]]
        )
        await route.fulfill(status=201, json={"data": copy.deepcopy(expense)})

    async def websocket(self, socket):
        parsed = urlsplit(socket.url)
        expected = "ws://" + urlsplit(self.origin).netloc
        self.websockets += 1
        if parsed.scheme + "://" + parsed.netloc != expected or parsed.path not in ("/ws", "/"):
            self.external.append("已阻断非白名单 WebSocket")
            await socket.close()
            return
        if parsed.path == "/":
            socket.send(json.dumps(dict(type="connected")))
            return

        def message(raw):
            try:
                payload = json.loads(raw)
                if isinstance(payload, dict) and payload.get("type") == "SUBSCRIBE" and payload.get("bookId") == BOOK:
                    socket.send(json.dumps(dict(type="SUBSCRIBED", bookId=BOOK)))
                else:
                    self.violations.append("WS_MESSAGE")
            except (ValueError, TypeError):
                self.violations.append("WS_MESSAGE")

        socket.on_message(message)


class T2MockApi(QuickEntryMockApi):
    """仅对固定虚构记录开放详情、历史和显式预期的写请求。"""
    def __init__(self, origin, today):
        super().__init__(origin, today)
        self.left = "00000000-0000-4000-8000-000000000104"
        self.data["members"].append(dict(
            id=self.left, userId="mock-left", displayName="已退出成员（模拟）", status="LEFT"
        ))
        self.data["members"][2]["displayName"] = "许宁（模拟长姓名用于核对换行）"
        old = copy.deepcopy(baseline.fixtures()["expenses"][0])
        old.update(id="00000000-0000-4000-8000-000000000311")
        frozen = copy.deepcopy(old)
        frozen.update(id="00000000-0000-4000-8000-000000000312", note="冻结开销（模拟）",
                      paidByMemberId=self.left,
                      shares=[dict(memberId=baseline.OWN, amountFen="6000"),
                              dict(memberId=self.left, amountFen="6000")])
        readonly = dict(copy.deepcopy(old), id="00000000-0000-4000-8000-000000000313",
                        note="他人录入（模拟）", createdByMemberId=baseline.OTHER)
        voided = dict(copy.deepcopy(old), id="00000000-0000-4000-8000-000000000314",
                      note="已作废开销（模拟）", isVoided=True)
        self.data["expenses"] = [old, frozen, readonly, voided]
        self.histories = {item["id"]: [copy.deepcopy(item)] for item in self.data["expenses"]}
        self.expected_write = None
        self.writes = []

    async def route(self, route):
        request = route.request
        parsed = urlsplit(request.url)
        if parsed.scheme + "://" + parsed.netloc == self.origin:
            for item in self.data["expenses"]:
                target = "/api/v1" + BASE + "/expenses/" + item["id"]
                if request.method == "GET" and parsed.path in (target, target + "/history"):
                    self.requests.append(dict(method="GET", path=parsed.path.removeprefix("/api/v1")))
                    data = self.histories[item["id"]] if parsed.path.endswith("/history") else item
                    await route.fulfill(status=200, json={"data": copy.deepcopy(data)})
                    return
            if self.expected_write and (request.method, parsed.path) == self.expected_write[:2]:
                await self.write_expense(route)
                return
        await super().route(route)

    async def write_expense(self, route):
        method, target, expected, expense_id = self.expected_write
        self.expected_write = None
        self.requests.append(dict(method=method, path=target.removeprefix("/api/v1")))
        item = next((item for item in self.data["expenses"] if item["id"] == expense_id), None)
        try:
            content_type = await route.request.header_value("content-type")
            require(content_type == ("application/merge-patch+json" if method == "PATCH" else "application/json"),
                    "T2_WRITE_JSON", "写请求内容类型不符合既有契约")
            require(route.request.post_data_json == expected,
                    "T2_WRITE_CONTRACT", "常用输入或编辑提交未保持既有请求契约；不记录原值")
            if item:
                require(await route.request.header_value("if-match") == item["etag"],
                        "T2_EDIT_VERSION", "编辑或作废缺少正确的版本前置条件")
        except (ValueError, CheckFailure) as error:
            self.violations.append(error.code if isinstance(error, CheckFailure) else "T2_WRITE_JSON")
            await route.fulfill(status=422, json={"error": {"code": "MOCK_BODY", "message": "模拟契约不匹配"}})
            return
        if item is None:
            item = dict(copy.deepcopy(self.data["expenses"][0]), id=expense_id,
                        amountFen=expected["amountFen"], paidByMemberId=expected["paidByMemberId"],
                        splitMode=expected["splitMode"], shares=copy.deepcopy(expected.get("shares", [])),
                        category=expected["category"], occurredOn=expected["occurredOn"], note=expected["note"])
            self.data["expenses"].insert(0, item)
            self.histories[expense_id] = [copy.deepcopy(item)]
        else:
            if target.endswith("/void"):
                item.update(isVoided=True, note=expected["note"])
            else:
                item.update({key: value for key, value in expected.items() if key != "participantMemberIds"})
            item["revision"] = str(int(item["revision"]) + 1)
            item["etag"] = "mock-t2-revision-" + item["revision"]
            self.histories[expense_id].append(copy.deepcopy(item))
        self.writes.append(dict(method=method, body=copy.deepcopy(expected)))
        await route.fulfill(status=201 if method == "POST" and not target.endswith("/void") else 200,
                            json={"data": copy.deepcopy(item)})


class T4MockApi(T2MockApi):
    """仅放行显式安排的单次写入；失败也计数，敏感头仅驻留内存。"""
    def __init__(self, origin, today):
        super().__init__(origin, today)
        self.outcome = 200
        self.attempts = 0
        self.intent_keys = []
        self.expected_console_errors = {}

    def expected_http_console(self, message):
        parsed = urlsplit(message.location.get("url", ""))
        if parsed.scheme + "://" + parsed.netloc != self.origin:
            return False
        for status, phrase in ((503, "Service Unavailable"), (412, "Precondition Failed")):
            key = (parsed.path, status)
            if (message.text == f"Failed to load resource: the server responded with a status of {status} ({phrase})"
                    and self.expected_console_errors.get(key, 0) > 0):
                self.expected_console_errors[key] -= 1
                return True
        return False

    async def route(self, route):
        request = route.request
        parsed = urlsplit(request.url)
        if (parsed.scheme + "://" + parsed.netloc == self.origin
                and parsed.path.startswith("/api/") and request.method != "GET"
                and not (self.expected_write and (request.method, parsed.path) == self.expected_write[:2])):
            self.violations.append("T4_UNEXPECTED_WRITE")
            await route.fulfill(status=409, json={"error": {"code": "MOCK_ONLY", "message": "未安排的写请求"}})
            return
        await super().route(route)

    async def write_expense(self, route):
        self.attempts += 1
        self.intent_keys.append(await route.request.header_value("idempotency-key"))
        require(bool(self.intent_keys[-1]), "T4_INTENT", "写入缺少幂等意图")
        if self.outcome in (503, 412):
            method, target, expected, expense_id = self.expected_write
            self.expected_write = None
            self.requests.append(dict(method=method, path=target.removeprefix("/api/v1")))
            valid = route.request.post_data_json == expected
            if method == "PATCH" or target.endswith("/void"):
                item = next(item for item in self.data["expenses"] if item["id"] == expense_id)
                valid = valid and await route.request.header_value("if-match") == item["etag"]
            if not valid:
                self.violations.append("T4_FAILURE_CONTRACT")
            code, message = (("SERVICE_ERROR", "模拟服务暂时不可用") if self.outcome == 503
                             else ("PRECONDITION_FAILED", "记录已被更新"))
            key = (target, self.outcome)
            self.expected_console_errors[key] = self.expected_console_errors.get(key, 0) + 1
            await route.fulfill(status=self.outcome, json={"error": dict(code=code, message=message)})
            return
        expected = self.expected_write[2]
        expense_id = self.expected_write[3]
        if not any(item["id"] == expense_id for item in self.data["expenses"]):
            self.expected_write = None
            self.requests.append(dict(method="POST", path=BASE + "/expenses"))
            if (route.request.post_data_json != expected
                    or await route.request.header_value("content-type") != "application/json"):
                self.violations.append("T4_CREATE_CONTRACT")
                await route.fulfill(status=422, json={"error": dict(code="MOCK_BODY", message="模拟契约不匹配")})
                return
            item = dict(copy.deepcopy(self.data["expenses"][0]), id=expense_id,
                        **{key: value for key, value in expected.items() if key != "participantMemberIds"})
            if "participantMemberIds" in expected:
                item["shares"] = [dict(memberId=member, amountFen=value) for member, value in
                                  zip(expected["participantMemberIds"], ("5001", "5000"))]
            item.update(revision="1", etag="mock-t4-created", isVoided=False)
            self.data["expenses"].insert(0, item)
            self.histories[expense_id] = [copy.deepcopy(item)]
            self.writes.append(dict(method="POST", body=copy.deepcopy(expected)))
            await route.fulfill(status=201, json={"data": copy.deepcopy(item)})
            return
        await super().write_expense(route)

    def arrange(self, method, target, body, expense_id, status):
        self.expected_write = (method, target, copy.deepcopy(body), expense_id)
        self.outcome = status


def assert_isolated(api, page, mutations):
    require(not api.unhandled, "ISOLATION_API", "出现未处理接口，已阻断；不输出接口原文")
    require(not api.external, "ISOLATION_EXTERNAL", "出现非白名单网络请求，已阻断；不输出地址")
    require(not page.ui_errors, "ISOLATION_UI", "出现 console/page error；不输出错误原文")
    require(not api.violations, "MOCK_CONTRACT", "模拟接口或订阅消息不符合契约")
    baseline.assert_isolated(api, page, mutations=mutations)


async def new_page(browser, origin, api_type=QuickEntryMockApi):
    context = await browser.new_context(
        viewport=dict(width=1440, height=1000), service_workers="block", timezone_id="Asia/Shanghai"
    )
    context.set_default_timeout(baseline.TIMEOUT)
    page = await context.new_page()
    today = await page.evaluate("new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Shanghai'}).format(new Date())")
    api = api_type(origin, today)
    await context.route("**/*", api.route)
    await context.route_web_socket("**/*", api.websocket)
    page.ui_errors = []
    page.on("pageerror", lambda error: page.ui_errors.append("页面运行错误（内容不记录）"))
    page.on("console", lambda message: page.ui_errors.append("控制台错误（内容不记录）")
            if message.type == "error" and not (isinstance(api, T4MockApi) and api.expected_http_console(message)) else None)
    return context, page, api


async def open_expense_modal(page):
    desktop_btn = page.locator(".book-heading .record-expense")
    if await desktop_btn.is_visible():
        await desktop_btn.click()
    else:
        await page.locator(".mobile-book-nav .mobile-add-shortcut").click()
    modal = page.get_by_role("dialog", name="记一笔", exact=True)
    await expect(modal).to_be_visible()
    await expect(modal.get_by_role("textbox", name="开销金额（元）", exact=True)).to_be_focused()
    return modal


async def open_expense_drawer(page, note):
    row = page.locator(".expense-rows > li").filter(has_text=note)
    await row.locator(".expense-row-trigger").click()
    drawer = page.get_by_role("dialog", name="开销详情", exact=True)
    await expect(drawer).to_be_visible()
    await expect(drawer.get_by_label("开销金额（元）", exact=True)).to_be_visible()
    return drawer


async def baseline_and_submit(page, api, report):
    report["stage"] = "基线与极速弹窗提交检查"
    await baseline.visit_book(page, api.origin)
    await expect(page.locator(".expense-list").get_by_text("还没有共同开销", exact=True)).to_be_visible()
    modal = await open_expense_modal(page)
    amount = modal.get_by_role("textbox", name="开销金额（元）", exact=True)
    note = modal.get_by_role("textbox", name="用途", exact=True)
    save_btn = modal.get_by_role("button", name="保存这笔", exact=True)
    await expect(amount).to_have_value("")
    await expect(note).to_have_value("")
    await expect(save_btn).to_be_disabled()
    await expect(modal.get_by_role("group", name="消费分类").get_by_role("button", name="餐饮", exact=True)).to_have_attribute("aria-pressed", "true")
    await expect(modal.get_by_role("group", name="谁先垫付").get_by_role("button", name="林清（模拟）", exact=True)).to_have_attribute("aria-pressed", "true")
    await expect(modal.get_by_label("发生日期", exact=True)).to_have_value(api.today)
    participants_group = modal.get_by_role("group", name="谁参与分摊")
    for member in api.data["members"]:
        await expect(participants_group.get_by_role("button", name=member["displayName"], exact=True)).to_have_attribute("aria-pressed", "true")

    # 金额输入清洗：非法字符和第三位小数立即被清洗。
    await amount.fill("abc12.345")
    await expect(amount).to_have_value("12.34")
    await amount.fill("12.00")
    await note.fill(TEST_NOTE)
    await expect(modal.locator(".expense-preview-strip")).to_contain_text("3人平摊，每人 ¥4.00")
    await expect(save_btn).to_be_enabled()

    # Dirty Check：已输入时按 Escape 弹出内嵌确认条，不直接丢失草稿。
    await page.keyboard.press("Escape")
    discard_bar = modal.locator(".discard-bar")
    await expect(discard_bar).to_be_visible()
    await expect(discard_bar).to_contain_text("有未保存的记录，确定放弃吗？")
    await discard_bar.get_by_role("button", name="继续编辑", exact=True).click()
    await expect(discard_bar).to_be_hidden()
    await expect(amount).to_have_value("12.00")
    await expect(note).to_have_value(TEST_NOTE)
    assert_isolated(api, page, mutations=0)
    report["baseline"] = "passed"

    report["stage"] = "基线与极速弹窗提交检查：保存与刷新"
    before_reads = sum(item["path"] == BASE + "/expenses" for item in api.requests)
    async with page.expect_response(lambda response: response.request.method == "POST"
                                    and urlsplit(response.url).path == "/api/v1" + BASE + "/expenses") as response:
        await save_btn.click()
    require((await response.value).status == 201, "POST_CONTRACT", "模拟 POST 未返回规范的支出成功响应")
    await expect(modal).to_be_hidden()
    await expect(page.get_by_role("status").filter(has_text=f"已记下「{TEST_NOTE}」¥12.00")).to_be_visible()
    await expect(page.locator(".expense-rows > li")).to_have_count(1)
    await expect(page.locator(".expense-rows")).to_contain_text(TEST_NOTE)
    await expect(page.locator(".expense-rows .row-amount")).to_have_text("¥12.00")
    await page.wait_for_load_state("networkidle")
    require(api.submissions == [expected_body(api.today)], "POST_CONTRACT", "脱敏提交记录与契约不一致")
    require(sum(item["path"] == BASE + "/expenses" for item in api.requests) > before_reads,
            "LIST_REFRESH", "成功保存未刷新开销列表")
    assert_isolated(api, page, mutations=1)
    report["submission"] = "passed"
    print("[基线/提交] 极速弹窗聚焦、清洗、Dirty Check、POST 契约、Toast 与列表刷新通过。", flush=True)


async def t2_modal_and_drawer(page, api, interface, width):
    modal = await open_expense_modal(page)
    amount = modal.get_by_role("textbox", name="开销金额（元）", exact=True)
    note = modal.get_by_role("textbox", name="用途", exact=True)
    payer_group = modal.get_by_role("group", name="谁先垫付")
    participants_group = modal.get_by_role("group", name="谁参与分摊")
    cat_group = modal.get_by_role("group", name="消费分类")

    # 已退出成员不出现在新建付款人与参与者芯片中。
    await expect(payer_group.get_by_role("button", name="已退出成员（模拟）")).to_have_count(0)
    await expect(participants_group.get_by_role("button", name="已退出成员（模拟）")).to_have_count(0)

    # 快捷“仅自己”+ 最后 1 位参与者保护。
    await participants_group.get_by_role("button", name="仅自己", exact=True).click()
    await participants_group.get_by_role("button", name="林清（模拟）", exact=True).click()
    await expect(modal.locator(".expense-inline-hint")).to_contain_text("至少需要保留 1 位分摊成员")
    await participants_group.get_by_role("button", name="全选", exact=True).click()

    await amount.fill("100.01")
    await note.fill(TEST_NOTE + " T2")
    await modal.get_by_role("button", name="调整分摊", exact=True).click()
    split_rows = modal.locator(".split-detail-list > li")
    await expect(split_rows).to_have_count(3)
    for member_id, value in zip(MEMBER_IDS, ("33.34", "33.34", "33.33")):
        member = next(item for item in api.data["members"] if item["id"] == member_id)
        await expect(split_rows.filter(has_text=member["displayName"])).to_contain_text("¥" + value)

    payer = next(item for item in api.data["members"] if item["id"] == baseline.OTHER)
    await payer_group.get_by_role("button", name=payer["displayName"], exact=True).click()
    await modal.get_by_label("发生日期", exact=True).fill("2026-11-30")
    await cat_group.get_by_role("button", name="交通", exact=True).click()
    await participants_group.get_by_role("button", name=payer["displayName"], exact=True).click()
    await modal.get_by_role("button", name="指定金额", exact=True).click()

    await modal.get_by_role("textbox", name="林清（模拟）承担金额（元）", exact=True).fill("60.00")
    await modal.get_by_role("textbox", name="周禾（模拟）承担金额（元）", exact=True).fill("40.00")
    strip = modal.locator(".expense-preview-strip")
    await expect(strip).to_contain_text("还差 ¥0.01")
    await expect(modal.get_by_role("button", name="保存这笔", exact=True)).to_be_disabled()

    # 一键补齐剩余
    await strip.get_by_role("button", name="补齐剩余", exact=True).click()
    await expect(strip).to_contain_text("已全部分配")
    await expect(modal.get_by_role("textbox", name="林清（模拟）承担金额（元）", exact=True)).to_have_value("60.01")
    await modal.get_by_role("textbox", name="林清（模拟）承担金额（元）", exact=True).fill("60.00")
    await amount.fill("100.00")
    await expect(strip).to_contain_text("已全部分配")
    await baseline.no_overflow(page, f"T22/{interface}/{width}/modal")

    expected = dict(amountFen="10000", paidByMemberId=baseline.OTHER, splitMode="EXACT",
                    shares=[dict(memberId=THIRD, amountFen="4000"), dict(memberId=baseline.OWN, amountFen="6000")],
                    category="TRANSPORT", occurredOn="2026-11-30", note=TEST_NOTE + " T2")
    target = "/api/v1" + BASE + "/expenses"
    api.expected_write = ("POST", target, expected, "00000000-0000-4000-8000-000000000315")
    async with page.expect_response(lambda response: response.request.method == "POST"
                                    and urlsplit(response.url).path == target) as response:
        await modal.get_by_role("button", name="保存这笔", exact=True).click()
    require((await response.value).status == 201, "T2_POST_CONTRACT", "弹窗指定分摊提交未返回 201")
    await expect(modal).to_be_hidden()
    await expect(page.locator(".expense-rows")).to_contain_text(TEST_NOTE + " T2")

    # 抽屉编辑普通支出
    drawer = await open_expense_drawer(page, "周末晚餐（模拟）")
    await drawer.get_by_role("button", name="其他", exact=True).click()
    await drawer.get_by_label("用途与备注", exact=True).fill("编辑旧支出备注（模拟）")
    old = next(item for item in api.data["expenses"] if item["id"].endswith("311"))
    expected = dict(amountFen=old["amountFen"], paidByMemberId=old["paidByMemberId"], splitMode="EQUAL",
                    participantMemberIds=[baseline.OWN, baseline.OTHER], category="OTHER",
                    occurredOn=old["occurredOn"], note="编辑旧支出备注（模拟）")
    api.expected_write = ("PATCH", "/api/v1" + BASE + "/expenses/" + old["id"], expected, old["id"])
    await drawer.get_by_role("button", name="保存修改", exact=True).click()
    await expect(drawer).to_be_hidden()
    require(api.writes[-1] == dict(method="PATCH", body=expected), "T2_EDIT_SAVE", "抽屉编辑保存契约不符")

    # 冻结支出：财务字段禁用，仅可修改备注
    drawer = await open_expense_drawer(page, "冻结开销（模拟）")
    await expect(drawer.get_by_text("涉及已退出成员", exact=False)).to_be_visible()
    await expect(drawer.get_by_label("开销金额（元）", exact=True)).to_be_disabled()
    await expect(drawer.get_by_label("发生日期", exact=True)).to_be_disabled()
    await expect(drawer.get_by_label("用途与备注", exact=True)).to_be_enabled()
    await expect(drawer.locator("summary", has_text="作废这笔开销")).to_have_count(0)
    await drawer.get_by_label("用途与备注", exact=True).fill("冻结后仅补备注（模拟）")
    frozen = next(item for item in api.data["expenses"] if item["id"].endswith("312"))
    expected = dict(note="冻结后仅补备注（模拟）")
    api.expected_write = ("PATCH", "/api/v1" + BASE + "/expenses/" + frozen["id"], expected, frozen["id"])
    await drawer.get_by_role("button", name="保存修改", exact=True).click()
    await expect(drawer).to_be_hidden()
    require(api.writes[-1] == dict(method="PATCH", body=expected), "T2_FROZEN_NOTE", "冻结记录必须仅提交备注")

    # 非录入人与已作废只读
    for readonly_note in ("他人录入（模拟）", "已作废开销（模拟）"):
        drawer = await open_expense_drawer(page, readonly_note)
        await expect(drawer.get_by_label("开销金额（元）", exact=True)).to_be_disabled()
        await expect(drawer.get_by_label("用途与备注", exact=True)).to_be_disabled()
        await expect(drawer.get_by_role("button", name="保存修改", exact=True)).to_have_count(0)
        await expect(drawer.locator("summary", has_text="作废这笔开销")).to_have_count(0)
        await drawer.get_by_role("button", name="关闭开销详情", exact=True).click()
        await expect(drawer).to_be_hidden()

    # 历史版本 + 作废
    drawer = await open_expense_drawer(page, "编辑旧支出备注（模拟）")
    await drawer.locator("summary", has_text="历史版本").click()
    await expect(drawer.locator(".drawer-history-list li")).to_have_count(2)
    await drawer.locator("summary", has_text="作废这笔开销").click()
    await drawer.get_by_label("作废原因", exact=True).fill("重复录入作废（模拟）")
    expected = dict(note="重复录入作废（模拟）")
    api.expected_write = ("POST", "/api/v1" + BASE + "/expenses/" + old["id"] + "/void", expected, old["id"])
    await drawer.get_by_role("button", name="确认作废", exact=True).click()
    await expect(drawer).to_be_hidden()
    await expect(page.locator(".expense-rows > li").filter(has_text="重复录入作废（模拟）")).to_contain_text("已作废")
    require(old["isVoided"] and len(api.writes) == 4, "T2_VOID", "作废未保持原行为或出现多余写请求")


async def t2_common_fields_and_edit(browser, origin, report):
    report.update(stage="T22 弹窗与抽屉全路径检查", t2="failed", t2Layouts=[])
    for interface in ("a", "b", "c"):
        for width in (1440, 360, 390):
            report["stage"] = f"T22 {interface.upper()}/{width} 弹窗与抽屉检查"
            context, page, api = await new_page(browser, origin, T2MockApi)
            try:
                await page.set_viewport_size(dict(width=width, height=1000 if width == 1440 else 844))
                await baseline.visit_book(page, origin)
                await baseline.choose(page, interface)
                await t2_modal_and_drawer(page, api, interface, width)
                await page.wait_for_load_state("networkidle")
                assert_isolated(api, page, mutations=4)
                report["t2Layouts"].append(dict(interface=interface, width=width, status="passed"))
                print(f"[T22] {interface.upper()}/{width}：弹窗分摊/补齐 + 抽屉编辑/冻结/只读/作废通过。", flush=True)
            finally:
                try:
                    assert_isolated(api, page, mutations=len(api.writes))
                finally:
                    await context.close()
    report["t2"] = "passed"


async def t4_submit(page, api, container, button, method, target, body, expense_id, status):
    before = api.attempts
    api.arrange(method, target, body, expense_id, status)
    async with page.expect_response(lambda response: response.request.method == method
                                    and urlsplit(response.url).path == target) as response:
        await container.get_by_role("button", name=button, exact=True).click()
    require((await response.value).status == status, "T4_RESPONSE", "模拟响应状态不符")
    await page.wait_for_load_state("networkidle")
    await page.wait_for_timeout(300)
    require(api.attempts == before + 1 and api.expected_write is None,
            "T4_NO_RETRY", "单次点击必须严格只有一次写请求")
    if status >= 400:
        await expect(container).to_be_visible()
    else:
        await expect(container).to_be_hidden()


async def t4_regression(browser, origin, report):
    report.update(t4="failed", stage="T4 尾差/503/412/幂等/归档回归")
    context, page, api = await new_page(browser, origin, T4MockApi)
    target = "/api/v1" + BASE + "/expenses"
    try:
        await baseline.visit_book(page, origin)

        # 1) 两人尾差 + 503 草稿保留 + 同幂等键手动重试
        modal = await open_expense_modal(page)
        await modal.get_by_role("textbox", name="开销金额（元）", exact=True).fill("100.01")
        await modal.get_by_role("textbox", name="用途", exact=True).fill("T4 两人尾差")
        own = next(item for item in api.data["members"] if item["id"] == baseline.OWN)
        await modal.get_by_role("group", name="谁参与分摊").get_by_role("button", name=own["displayName"], exact=True).click()
        await modal.get_by_role("button", name="调整分摊", exact=True).click()
        participants = sorted(member for member in MEMBER_IDS if member != baseline.OWN)
        split_rows = modal.locator(".split-detail-list > li")
        await expect(split_rows).to_have_count(2)
        for index, (member_id, amount_text) in enumerate(zip(participants, ("¥50.01", "¥50.00"))):
            member = next(item for item in api.data["members"] if item["id"] == member_id)
            await expect(split_rows.nth(index)).to_contain_text(member["displayName"])
            await expect(split_rows.nth(index)).to_contain_text(amount_text)

        body = dict(amountFen="10001", paidByMemberId=baseline.OWN, splitMode="EQUAL",
                    participantMemberIds=participants, category="FOOD", occurredOn=api.today, note="T4 两人尾差")
        await t4_submit(page, api, modal, "保存这笔", "POST", target, body, "mock-t4-equal", 503)
        await expect(modal.get_by_role("alert").filter(has_text="模拟服务暂时不可用")).to_be_visible()
        await expect(modal.get_by_role("textbox", name="开销金额（元）", exact=True)).to_have_value("100.01")
        await expect(modal.get_by_role("textbox", name="用途", exact=True)).to_have_value("T4 两人尾差")
        await t4_submit(page, api, modal, "保存这笔", "POST", target, body, "mock-t4-equal", 201)
        require(api.intent_keys[-1] == api.intent_keys[-2], "T4_RETRY_INTENT", "同内容手动重试必须沿用幂等意图")

        # 2) 抽屉编辑 503 + 412 冲突恢复
        old = next(item for item in api.data["expenses"] if item["id"].endswith("311"))
        drawer = await open_expense_drawer(page, old["note"])
        await drawer.get_by_label("开销金额（元）", exact=True).fill("100.01")
        await drawer.get_by_label("用途与备注", exact=True).fill("T4 编辑草稿")
        await drawer.get_by_role("button", name="其他", exact=True).click()
        payer = next(item for item in api.data["members"] if item["id"] == baseline.OTHER)
        await drawer.get_by_role("button", name=payer["displayName"], exact=True).click()
        await drawer.get_by_label("发生日期", exact=True).fill("2026-11-28")
        await drawer.locator("summary", has_text="作废这笔开销").click()

        edit_body = dict(amountFen="10001", paidByMemberId=baseline.OTHER, splitMode="EQUAL",
                         participantMemberIds=sorted((baseline.OWN, baseline.OTHER)), category="OTHER",
                         occurredOn="2026-11-28", note="T4 编辑草稿")
        edit_target = target + "/" + old["id"]
        await t4_submit(page, api, drawer, "保存修改", "PATCH", edit_target, edit_body, old["id"], 503)
        await expect(drawer.get_by_role("alert").filter(has_text="模拟服务暂时不可用")).to_be_visible()
        await expect(drawer.get_by_label("用途与备注", exact=True)).to_have_value("T4 编辑草稿")

        await t4_submit(page, api, drawer, "保存修改", "PATCH", edit_target, edit_body, old["id"], 412)
        await expect(drawer.get_by_role("alert").filter(has_text="记录已被更新，当前输入已保留。")).to_be_visible()
        await expect(drawer.get_by_role("button", name="保存修改", exact=True)).to_be_disabled()
        await expect(drawer.get_by_role("button", name="确认作废", exact=True)).to_be_disabled()

        old.update(amountFen="22222", revision="2", etag="mock-t4-latest-22222")
        api.histories[old["id"]].append(copy.deepcopy(old))
        await drawer.get_by_role("button", name="保留输入，读取最新版本", exact=True).click()
        await expect(drawer.get_by_role("status").filter(has_text="已读取最新记录，当前输入已保留")).to_be_visible()
        await expect(drawer.get_by_text("最新记录：¥222.22", exact=False)).to_be_visible()
        await expect(drawer.get_by_label("用途与备注", exact=True)).to_have_value("T4 编辑草稿")
        await expect(drawer.get_by_role("button", name="保存修改", exact=True)).to_be_enabled()
        await t4_submit(page, api, drawer, "保存修改", "PATCH", edit_target, edit_body, old["id"], 200)
        require(api.intent_keys[-1] != api.intent_keys[-2], "T4_NEW_INTENT", "刷新版本后必须使用新幂等意图")

        # 3) 作废 412 冲突恢复
        drawer = await open_expense_drawer(page, "T4 编辑草稿")
        await drawer.locator("summary", has_text="作废这笔开销").click()
        await drawer.get_by_label("作废原因", exact=True).fill("T4 重复支出")
        void_body = dict(note="T4 重复支出")
        await t4_submit(page, api, drawer, "确认作废", "POST", edit_target + "/void", void_body, old["id"], 412)
        await expect(drawer.get_by_role("button", name="确认作废", exact=True)).to_be_disabled()
        old.update(amountFen="33333", revision="4", etag="mock-t4-latest-33333")
        api.histories[old["id"]].append(copy.deepcopy(old))
        await drawer.get_by_role("button", name="保留输入，读取最新版本", exact=True).click()
        await expect(drawer.get_by_role("button", name="确认作废", exact=True)).to_be_enabled()
        await t4_submit(page, api, drawer, "确认作废", "POST", edit_target + "/void", void_body, old["id"], 200)
        await expect(page.locator(".expense-rows > li").filter(has_text="T4 重复支出")).to_contain_text("已作废")
        assert_isolated(api, page, mutations=7)
    finally:
        try:
            assert_isolated(api, page, mutations=api.attempts)
        finally:
            await context.close()

    # 4) 归档账本只读
    context, page, api = await new_page(browser, origin, T4MockApi)
    try:
        report["stage"] = "T4 归档账本只读"
        api.data["book"]["isArchived"] = True
        await baseline.visit_book(page, origin, tab="overview")
        await expect(page.get_by_text("已归档，仅可查看", exact=False)).to_be_visible()
        await expect(page.get_by_role("button", name=re.compile("记一笔"))).to_have_count(0)
        await baseline.visit_book(page, origin)
        drawer = await open_expense_drawer(page, "周末晚餐（模拟）")
        for control in await drawer.locator("input,select,textarea").all():
            await expect(control).to_be_disabled()
        await expect(drawer.get_by_role("button", name="保存修改", exact=True)).to_have_count(0)
        await expect(drawer.locator("summary", has_text="作废这笔开销")).to_have_count(0)
        await drawer.locator("summary", has_text="查看 1 个历史版本").click()
        await expect(drawer.locator(".drawer-history-list li")).to_be_visible()
        assert_isolated(api, page, mutations=0)
        require(api.attempts == 0, "T4_ARCHIVED", "归档账本不得发起业务写请求")
    finally:
        try:
            assert_isolated(api, page, mutations=0)
        finally:
            await context.close()
    report["t4"] = "passed"
    print("[T4] 尾差、503 幂等复用、412 冲突恢复、作废冲突与归档只读全部通过。", flush=True)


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
        raise argparse.ArgumentTypeError("截图目录必须是仓库外的安全目录")
    return directory


async def t5_responsive(browser, origin, report, shots_dir):
    report.update(t5="failed", t5Layouts=[])
    for interface in ("a", "b", "c"):
        for width in (1440, 360, 390):
            context, page, api = await new_page(browser, origin, T4MockApi)
            try:
                report["stage"] = f"T5 {interface}/{width} 响应式与弹窗/抽屉溢出检查"
                await page.set_viewport_size(dict(width=width, height=1000 if width == 1440 else 844))
                await baseline.visit_book(page, origin, tab="overview")
                await baseline.choose(page, interface)
                await baseline.no_overflow(page, f"T5/{interface}/{width}/overview")

                # 总览行点击也可打开右侧详情抽屉
                await page.locator(".overview-row-btn").first.click()
                drawer = page.get_by_role("dialog", name="开销详情", exact=True)
                await expect(drawer).to_be_visible()
                await baseline.no_overflow(page, f"T5/{interface}/{width}/overview-drawer")
                await page.keyboard.press("Escape")
                await expect(drawer).to_be_hidden()

                # 打开极速记账弹窗并展开调整分摊
                modal = await open_expense_modal(page)
                await modal.get_by_role("button", name="调整分摊", exact=True).click()
                await baseline.no_overflow(page, f"T5/{interface}/{width}/modal-expanded")
                if shots_dir and width in (1440, 390):
                    await page.screenshot(path=str(shots_dir / f"{interface}-{width}-expense-modal.png"))
                await page.keyboard.press("Escape")
                await expect(modal).to_be_hidden()
                assert_isolated(api, page, mutations=0)
                report["t5Layouts"].append(dict(interface=interface, width=width, status="passed"))
            finally:
                await context.close()
    report["t5"] = "passed"
    print("[T5] 三套主题 × 1440/360/390px 总览抽屉与极速弹窗零溢出通过。", flush=True)


async def run(origin, report, stage=None, shots_dir=None):
    report["stage"] = "浏览器启动"
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            context, page, api = await new_page(browser, origin)
            try:
                await baseline_and_submit(page, api, report)
                await t2_common_fields_and_edit(browser, origin, report)
                if stage != "t2":
                    report["quickEntry"] = "passed"
                    await t4_regression(browser, origin, report)
                    await t5_responsive(browser, origin, report, shots_dir)
            finally:
                try:
                    report["isolation"] = "failed"
                    assert_isolated(api, page, mutations=len(api.submissions))
                    report["isolation"] = "passed"
                finally:
                    report["requests"] = copy.deepcopy(api.requests)
                    report["submissions"] = copy.deepcopy(api.submissions)
                    report["websocketsMocked"] = api.websockets
                    await context.close()
        finally:
            await browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", type=local_origin, default="http://127.0.0.1:5174")
    parser.add_argument("--stage", choices=("t2",), help="验收基线与弹窗/抽屉路径；默认继续运行 T4 和 T5")
    parser.add_argument("--evidence", type=Path, help="显式指定脱敏 JSON 输出文件；默认不写文件")
    parser.add_argument("--shots-dir", type=shots_directory, help="仅向仓库外目录独占写入 PNG；默认不截图")
    args = parser.parse_args()
    expect.set_options(timeout=baseline.TIMEOUT)
    report = dict(status="failed", baseline="not-run", submission="not-run", t2="not-run", quickEntry="not-run", t4="not-run",
                  t5="not-run", t5Layouts=[], isolation="not-run", scope="本地 Vue；全部 API/WS 隔离；无 MySQL")
    try:
        asyncio.run(run(args.origin, report, args.stage, args.shots_dir))
        report["status"] = "passed"
    except CheckFailure as error:
        report.update(failedCheck=error.code, reason=str(error))
    except Exception as error:
        report.update(failedCheck="HARNESS_OR_ASSERTION",
                      errorType=type(error).__name__,
                      reason="当前阶段未通过；不输出原始异常、页面内容或网络日志，以免泄露敏感信息")
    report["finishedAt"] = datetime.now(timezone.utc).isoformat()
    if args.evidence:
        try:
            with args.evidence.open("x", encoding="utf-8") as output:
                output.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        except OSError:
            report.update(status="failed", evidence="未写入：路径不可写、父目录不存在或文件已存在；不覆盖文件")
    summary = {key: value for key, value in report.items() if key != "requests"}
    summary["apiRequests"] = len(report.get("requests", []))
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
