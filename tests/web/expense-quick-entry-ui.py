"""T1–T5 快速录入回归：验证常用区、折叠选项、草稿、响应式及既有链路。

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
                        splitMode=expected["splitMode"], shares=copy.deepcopy(expected["shares"]),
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
        # Chromium 会为刻意模拟的 4xx/5xx 输出资源加载错误；仅豁免对应 URL/状态/次数。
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
        # 复用既有模拟器的请求体、If-Match、成功响应和历史更新校验。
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


def more_toggle(form, title):
    return form.locator("summary").filter(has_text=re.compile(f"^{re.escape(title)}$")).or_(
        form.get_by_role("button", name=title, exact=True)
    )


def fields(form):
    return dict(
        amount=form.get_by_role("textbox", name="开销金额（元）", exact=True),
        note=form.get_by_role("textbox", name=re.compile("^(备注|用途)$")),
        payer=form.get_by_role("combobox", name="实际付款人", exact=True),
        date=form.get_by_label("发生日期", exact=True),
        category=form.get_by_role("combobox", name="分类", exact=True, include_hidden=True),
        split=form.get_by_role("combobox", name="分摊方式", exact=True, include_hidden=True)
    )


async def open_form(page):
    await page.get_by_role("button", name=re.compile("记一笔")).click()
    form = page.get_by_role("region", name="开销录入表单", exact=True)
    await expect(form).to_be_visible()
    await expect(fields(form)["amount"]).to_be_focused()
    return form


async def baseline_and_submit(page, api, report):
    report["stage"] = "基线与提交链路检查"
    await baseline.visit_book(page, api.origin)
    await expect(page.locator(".expense-list").get_by_text("还没有共同开销", exact=True)).to_be_visible()
    form = await open_form(page)
    inputs = fields(form)
    await expect(inputs["amount"]).to_have_value("")
    await expect(inputs["note"]).to_have_value("")
    more = more_toggle(form, "更多选项")
    expanded_for_defaults = await more.count() == 1 and not await inputs["date"].is_visible()
    if expanded_for_defaults:
        await more.click()
    for key, value in (("payer", baseline.OWN), ("split", "EQUAL"),
                       ("date", api.today), ("category", "FOOD")):
        await expect(inputs[key]).to_have_value(value)
    await expect(form.get_by_role("checkbox")).to_have_count(3)
    for member in api.data["members"]:
        await expect(form.get_by_role("checkbox", name=member["displayName"], exact=True)).to_be_checked()
    if expanded_for_defaults:
        await more.click()
    assert_isolated(api, page, mutations=0)
    report["baseline"] = "passed"
    print("[基线] 已打开新建表单；聚焦、付款人、均分、今天、餐饮及三名参与者通过。", flush=True)
    report["stage"] = "基线与提交链路检查：保存与刷新"
    await inputs["amount"].fill("12.00")
    await inputs["note"].fill(TEST_NOTE)
    before_reads = sum(item["path"] == BASE + "/expenses" for item in api.requests)
    async with page.expect_response(lambda response: response.request.method == "POST"
                                    and urlsplit(response.url).path == "/api/v1" + BASE + "/expenses") as response:
        await form.get_by_role("button", name="保存开销", exact=True).click()
    require((await response.value).status == 201, "POST_CONTRACT", "模拟 POST 未返回规范的支出成功响应")
    await expect(form).to_be_hidden()
    await expect(page.get_by_role("status").filter(has_text="支出已保存")).to_be_visible()
    await expect(page.locator(".expense-rows > li")).to_have_count(1)
    await expect(page.locator(".expense-rows")).to_contain_text(TEST_NOTE)
    await expect(page.locator(".expense-rows .row-amount")).to_have_text("¥12.00")
    await page.wait_for_load_state("networkidle")
    require(api.submissions == [expected_body(api.today)], "POST_CONTRACT", "脱敏提交记录与契约不一致")
    require(sum(item["path"] == BASE + "/expenses" for item in api.requests) > before_reads,
            "LIST_REFRESH", "成功保存未刷新开销列表")
    require(api.data["snapshot"]["expenseTotalFen"] == "1200"
            and sum(int(item["balanceFen"]) for item in api.data["snapshot"]["balances"]) == 0,
            "MOCK_SNAPSHOT", "内存开销及余额快照未同步")
    assert_isolated(api, page, mutations=1)
    report["submission"] = "passed"
    print("[提交] JSON 契约全部字段通过；201 后关闭表单、刷新列表，内存快照同步。", flush=True)


async def t2_common_fields(page, api, report):
    form = await open_form(page)
    primary = form.locator(".quick-entry-primary")
    require(await primary.count() == 1, "T2_COMMON_FIELDS", "新建表单缺少独立常用区（T2 红灯）")
    await expect(primary).to_be_visible()
    inputs = fields(form)
    for key in ("amount", "note", "payer"):
        await expect(inputs[key]).to_be_visible()
        await expect(inputs[key]).to_be_enabled()
        await expect(fields(primary)[key]).to_be_visible()
    await expect(primary.get_by_role("textbox", name="用途", exact=True)).to_have_attribute("maxlength", "1000")
    await expect(inputs["note"]).to_have_attribute("placeholder", "记下用途，便于大家核对")
    await expect(inputs["amount"]).to_have_attribute("inputmode", "decimal")
    await expect(inputs["payer"]).to_have_value(baseline.OWN)
    await expect(inputs["payer"].locator('option[value="' + api.left + '"]')).to_have_attribute("disabled", "")
    summary = primary.locator(".quick-entry-summary")
    await expect(summary).to_be_visible()
    for value in (api.today, "餐饮", "3人", "均分"):
        await expect(summary).to_contain_text(value)
    more = more_toggle(form, "更多选项")
    details = more_toggle(form, "查看分摊明细")
    for toggle in (more, details):
        await expect(toggle).to_have_count(1)
        require(await toggle.evaluate("element => element.parentElement.tagName === 'DETAILS' && !element.parentElement.open"),
                "T3_NATIVE_COLLAPSED", "新建折叠区必须为默认收起的原生 details")
    for key in ("date", "category", "split"):
        await expect(inputs[key]).to_be_hidden()
    await expect(form.locator(".split-preview li:visible")).to_have_count(0)
    await expect(summary).to_contain_text("输入金额后查看分摊预览")
    await baseline.no_overflow(page, "T3 默认收起")
    await more.focus()
    await page.keyboard.press("Enter")
    await expect(more).to_be_focused()
    require(await more.evaluate("element => getComputedStyle(element).outlineStyle !== 'none'"),
            "T3_FOCUS", "折叠控件缺少键盘焦点样式")
    await details.focus()
    await page.keyboard.press("Space")
    await expect(details).to_be_focused()
    require(await details.evaluate("element => getComputedStyle(element).outlineStyle !== 'none'"),
            "T3_FOCUS", "明细控件缺少键盘焦点样式")
    for key in ("date", "category", "split"):
        await expect(inputs[key]).to_be_visible()
        await expect(inputs[key]).to_be_enabled()
    await inputs["amount"].fill("100.01")
    await inputs["note"].fill(TEST_NOTE + " T2")
    # preview.issue 同样必须在两个折叠区收起时可见并阻止保存。
    await inputs["split"].select_option("EXACT")
    selected_members = [member for member in api.data["members"] if member["status"] == "ACTIVE"]
    for member in selected_members:
        await form.get_by_role("checkbox", name=member["displayName"], exact=True).uncheck()
    await more.click()
    await details.click()
    await expect(summary).to_contain_text("请至少选择一位分摊成员")
    await expect(summary).to_be_visible()
    await form.get_by_role("button", name="保存开销", exact=True).click()
    await expect(page.get_by_role("alert").filter(has_text="请至少选择一位分摊成员")).to_be_visible()
    require(not api.writes, "T3_COLLAPSED_ISSUE_SAVE", "preview.issue 存在时不得发送保存请求")
    await expect(inputs["amount"]).to_have_value("100.01")
    await expect(inputs["note"]).to_have_value(TEST_NOTE + " T2")
    await more.click()
    await details.click()
    for member in selected_members:
        await form.get_by_role("checkbox", name=member["displayName"], exact=True).check()
    await inputs["split"].select_option("EQUAL")
    preview = form.locator(".split-preview")
    await expect(preview.locator("li")).to_have_count(3)
    for member_id, value in zip(MEMBER_IDS, ("33.34", "33.34", "33.33")):
        member = next(item for item in api.data["members"] if item["id"] == member_id)
        await expect(preview.locator("li").filter(has_text=member["displayName"])).to_contain_text("¥" + value)
    await expect(summary).to_contain_text("100.01")
    await inputs["payer"].select_option(baseline.OTHER)
    payer = next(item for item in api.data["members"] if item["id"] == baseline.OTHER)
    await expect(summary).to_contain_text(payer["displayName"])
    await inputs["date"].fill("2026-11-30")
    await expect(summary).to_contain_text("2026-11-30")
    await inputs["category"].select_option("TRANSPORT")
    await expect(summary).to_contain_text("交通")
    await form.get_by_role("checkbox", name=payer["displayName"], exact=True).uncheck()
    await expect(summary).to_contain_text("2人")
    await expect(preview.locator("li")).to_have_count(2)
    await expect(preview.locator("li").filter(has_text=payer["displayName"])).to_have_count(0)
    await inputs["split"].select_option("EXACT")
    await expect(summary).to_contain_text("指定金额")
    await form.get_by_role("textbox", name="林清（模拟）承担金额（元）", exact=True).fill("60.00")
    await form.get_by_role("textbox", name="周禾（模拟）承担金额（元）", exact=True).fill("40.00")
    await expect(summary).to_contain_text("还差")
    await expect(summary).to_contain_text("0.01")
    await expect(preview).to_contain_text("还差 ¥0.01")
    await form.get_by_role("button", name="保存开销", exact=True).click()
    await expect(page.get_by_role("alert").filter(has_text="指定分摊合计须等于支出金额")).to_be_visible()
    require(not api.writes, "T2_INVALID_SAVE", "分摊不平衡不应发送请求")
    await expect(inputs["amount"]).to_have_value("100.01")
    await expect(inputs["note"]).to_have_value(TEST_NOTE + " T2")
    await baseline.no_overflow(page, "T3 指定金额展开")
    # 折叠仅改变可见性：差额仍在常用区，保存继续由原 save 阻止。
    await more.click()
    await details.click()
    await expect(form.locator(".split-preview li:visible")).to_have_count(0)
    await expect(summary).to_contain_text("还差 ¥0.01")
    await form.get_by_role("button", name="保存开销", exact=True).click()
    await expect(page.get_by_role("alert").filter(has_text="指定分摊合计须等于支出金额")).to_be_visible()
    require(not api.writes, "T3_COLLAPSED_INVALID_SAVE", "收起后不平衡分摊仍不得发送请求")
    for key, value in (("amount", "100.01"), ("note", TEST_NOTE + " T2"), ("payer", baseline.OTHER),
                       ("date", "2026-11-30"), ("category", "TRANSPORT"), ("split", "EXACT")):
        await expect(inputs[key]).to_have_value(value)
    await baseline.no_overflow(page, "T3 指定金额收起")
    await more.focus()
    await page.keyboard.press("Space")
    await details.focus()
    await page.keyboard.press("Enter")
    await expect(form.get_by_role("checkbox", name=payer["displayName"], exact=True)).not_to_be_checked()
    for member_name, value in (("林清（模拟）", "60.00"), ("周禾（模拟）", "40.00")):
        await expect(form.get_by_role("checkbox", name=member_name, exact=True)).to_be_checked()
        await expect(form.get_by_role("textbox", name=member_name + "承担金额（元）", exact=True)).to_have_value(value)
    await inputs["amount"].fill("100.00")
    await expect(summary).not_to_contain_text("还差")
    await expect(summary).to_contain_text("合计与金额一致")
    await expect(preview.locator("li").filter(has_text="林清（模拟）")).to_contain_text("¥60.00")
    await expect(preview.locator("li").filter(has_text="周禾（模拟）")).to_contain_text("¥40.00")
    await baseline.no_overflow(page, "T2 常用区")
    require(await primary.evaluate("element => element.scrollWidth <= element.clientWidth + 1"),
            "T2_PRIMARY_OVERFLOW", "常用区发生横向溢出")
    require(await summary.evaluate("element => element.scrollWidth <= element.clientWidth + 1"),
            "T2_SUMMARY_OVERFLOW", "日期、金额或姓名摘要发生横向溢出")
    expected = dict(amountFen="10000", paidByMemberId=baseline.OTHER, splitMode="EXACT",
                    shares=[dict(memberId=THIRD, amountFen="4000"), dict(memberId=baseline.OWN, amountFen="6000")],
                    category="TRANSPORT", occurredOn="2026-11-30", note=TEST_NOTE + " T2")
    target = "/api/v1" + BASE + "/expenses"
    api.expected_write = ("POST", target, expected, "00000000-0000-4000-8000-000000000315")
    before_reads = sum(item["path"] == BASE + "/expenses" for item in api.requests)
    before_rows = len(api.data["expenses"])
    async with page.expect_response(lambda response: response.request.method == "POST"
                                    and urlsplit(response.url).path == target) as response:
        await form.get_by_role("button", name="保存开销", exact=True).click()
    require((await response.value).status == 201, "T2_POST_CONTRACT", "常用区提交未返回 201")
    await expect(form).to_be_hidden()
    await expect(page.locator(".expense-rows > li")).to_have_count(before_rows + 1)
    await expect(page.locator(".expense-rows")).to_contain_text(TEST_NOTE + " T2")
    await page.wait_for_load_state("networkidle")
    require(sum(item["path"] == BASE + "/expenses" for item in api.requests) > before_reads,
            "T2_LIST_REFRESH", "常用区成功提交未刷新列表")
    require(api.writes == [dict(method="POST", body=expected)], "T2_POST_CONTRACT", "常用区未提交修改后的精确契约")


async def t2_edit_paths(page, api):
    async def detail(note):
        row = page.locator(".expense-rows > li").filter(has_text=note)
        await row.get_by_role("button", name="查看详情", exact=True).click()
        form = page.get_by_role("region", name="开销录入表单", exact=True)
        await expect(form).to_be_visible()
        await expect(form.locator(".quick-entry-primary, .quick-entry-summary")).to_have_count(0)
        await expect(more_toggle(form, "更多选项")).to_have_count(0)
        await expect(more_toggle(form, "查看分摊明细")).to_have_count(0)
        await expect(form.locator(".split-preview")).to_be_visible()
        await expect(form.locator(".split-preview li:visible")).to_have_count(2)
        history = form.locator("details").filter(has=page.locator("summary", has_text="历史版本"))
        await expect(history.locator("summary")).to_be_visible()
        await history.locator("summary").click()
        await expect(history.locator("li")).to_have_count(1)
        return form

    form = await detail("周末晚餐（模拟）")
    inputs = fields(form)
    for control in inputs.values():
        await expect(control).to_be_enabled()
    await expect(form.get_by_role("textbox", name="备注", exact=True)).to_be_visible()
    await expect(form.locator("summary", has_text="作废这笔开销")).to_be_visible()
    await inputs["note"].fill("编辑旧支出备注（模拟）")
    await inputs["category"].select_option("OTHER")
    old = next(item for item in api.data["expenses"] if item["id"].endswith("311"))
    expected = dict(amountFen=old["amountFen"], paidByMemberId=old["paidByMemberId"], splitMode="EQUAL",
                    participantMemberIds=[baseline.OWN, baseline.OTHER], category="OTHER",
                    occurredOn=old["occurredOn"], note="编辑旧支出备注（模拟）")
    api.expected_write = ("PATCH", "/api/v1" + BASE + "/expenses/" + old["id"], expected, old["id"])
    await form.get_by_role("button", name="保存修改", exact=True).click()
    await expect(form).to_be_hidden()
    require(api.writes[-1] == dict(method="PATCH", body=expected), "T2_EDIT_SAVE", "完整编辑表单保存契约不符")

    form = await detail("冻结开销（模拟）")
    await expect(form.get_by_text("涉及已退出成员", exact=False)).to_be_visible()
    inputs = fields(form)
    for key in ("amount", "payer", "date", "category", "split"):
        await expect(inputs[key]).to_be_disabled()
    for checkbox in await form.get_by_role("checkbox").all():
        await expect(checkbox).to_be_disabled()
    await expect(inputs["note"]).to_be_enabled()
    await expect(form.locator("summary", has_text="作废这笔开销")).to_have_count(0)
    await inputs["note"].fill("冻结后仅补备注（模拟）")
    frozen = next(item for item in api.data["expenses"] if item["id"].endswith("312"))
    finances = {key: copy.deepcopy(frozen[key]) for key in ("amountFen", "paidByMemberId", "shares", "category", "occurredOn")}
    expected = dict(note="冻结后仅补备注（模拟）")
    api.expected_write = ("PATCH", "/api/v1" + BASE + "/expenses/" + frozen["id"], expected, frozen["id"])
    await form.get_by_role("button", name="保存修改", exact=True).click()
    await expect(form).to_be_hidden()
    require(api.writes[-1] == dict(method="PATCH", body=expected)
            and all(frozen[key] == value for key, value in finances.items()),
            "T2_FROZEN_NOTE", "冻结记录必须仅提交备注，不得修改财务信息")

    for note in ("他人录入（模拟）", "已作废开销（模拟）"):
        form = await detail(note)
        for control in fields(form).values():
            await expect(control).to_be_disabled()
        await expect(form.get_by_role("button", name="保存修改", exact=True)).to_have_count(0)
        await expect(form.locator("summary", has_text="作废这笔开销")).to_have_count(0)
        await form.get_by_role("button", name="关闭表单", exact=True).click()

    row = page.locator(".expense-rows > li").filter(has_text="编辑旧支出备注（模拟）")
    await row.get_by_role("button", name="查看详情", exact=True).click()
    form = page.get_by_role("region", name="开销录入表单", exact=True)
    await form.locator("summary", has_text="历史版本").click()
    await expect(form.locator(".history-section ol li")).to_have_count(2)
    await form.locator("summary", has_text="作废这笔开销").click()
    await form.get_by_role("textbox", name="作废原因", exact=True).fill("重复录入作废（模拟）")
    expected = dict(note="重复录入作废（模拟）")
    api.expected_write = ("POST", "/api/v1" + BASE + "/expenses/" + old["id"] + "/void", expected, old["id"])
    await form.get_by_role("button", name="确认作废", exact=True).click()
    await expect(form).to_be_hidden()
    await expect(page.locator(".expense-rows > li").filter(has_text="重复录入作废（模拟）")).to_contain_text("已作废")
    require(old["isVoided"] and len(api.writes) == 4, "T2_VOID", "作废未保持原行为或出现多余写请求")


async def t2_common_fields_and_edit(browser, origin, report):
    report.update(stage="T2 常用区与编辑路径检查", t2="failed", t2Layouts=[])
    for interface in ("a", "b"):
        for width in (1440, 360, 390):
            report["stage"] = f"T2 {interface.upper()}/{width} 常用区与编辑路径检查"
            context, page, api = await new_page(browser, origin, T2MockApi)
            try:
                await page.set_viewport_size(dict(width=width, height=1000 if width == 1440 else 844))
                await baseline.visit_book(page, origin)
                await baseline.choose(page, interface)
                await t2_common_fields(page, api, report)
                await t2_edit_paths(page, api)
                await page.wait_for_load_state("networkidle")
                assert_isolated(api, page, mutations=4)
                report["t2Layouts"].append(dict(interface=interface, width=width, status="passed"))
                print(f"[T2] {interface.upper()}/{width}：常用区、实时摘要、预览提交、编辑/历史/作废/冻结/只读及隔离通过。", flush=True)
            finally:
                try:
                    assert_isolated(api, page, mutations=len(api.writes))
                finally:
                    await context.close()
    report["t2"] = "passed"


async def quick_entry(page, api, report):
    report.update(stage="快速录入行为检查", quickEntry="failed")
    form = await open_form(page)
    inputs = fields(form)
    for key in ("amount", "note", "payer"):
        await expect(inputs[key]).to_be_visible()
        await expect(inputs[key]).to_be_enabled()
    more = more_toggle(form, "更多选项")
    require(await more.count() == 1, "QUICK_MORE_OPTIONS",
            "缺少「更多选项」可展开控件")
    for key in ("date", "category", "split"):
        await expect(inputs[key]).to_be_hidden()
    for member in api.data["members"]:
        await expect(form.get_by_role("checkbox", name=member["displayName"], exact=True)).to_be_hidden()
    visible_text = await form.inner_text()
    require(api.today in visible_text and "餐饮" in visible_text
            and "均分" in visible_text and re.search(r"3\s*人", visible_text),
            "QUICK_SUMMARY", "常用区缺少可见日期、分类、三人均分摘要")
    await inputs["amount"].fill("12.00")
    await inputs["note"].fill(TEST_NOTE)
    details = more_toggle(form, "查看分摊明细")
    require(await details.count() == 1, "QUICK_SPLIT_TOGGLE", "缺少「查看分摊明细」切换控件")
    preview_rows = form.locator(".split-preview li")
    require(await form.locator(".split-preview li:visible").count() == 0,
            "QUICK_SPLIT_COLLAPSED", "逐成员分摊明细必须默认收起")
    await details.focus()
    await page.keyboard.press("Enter")
    await expect(preview_rows).to_have_count(3)
    for member in api.data["members"]:
        row = preview_rows.filter(has_text=member["displayName"])
        await expect(row).to_be_visible()
        await expect(row).to_contain_text("¥4.00")
    await inputs["amount"].fill("6.00")
    for member in api.data["members"]:
        await expect(preview_rows.filter(has_text=member["displayName"])).to_contain_text("¥2.00")
    await inputs["amount"].fill("12.00")
    await details.click()
    require(await form.locator(".split-preview li:visible").count() == 0,
            "QUICK_SPLIT_COLLAPSED", "再次切换应收起逐成员明细")
    await more.focus()
    await page.keyboard.press("Enter")
    for key in ("date", "category", "split"):
        await expect(inputs[key]).to_be_visible()
        await expect(inputs[key]).to_be_enabled()
    await inputs["date"].fill("2026-11-30")
    await inputs["category"].select_option("TRANSPORT")
    third = form.get_by_role("checkbox", name="周禾（模拟）", exact=True)
    await third.uncheck()
    await inputs["split"].select_option("EXACT")
    share = form.get_by_role("textbox", name="林清（模拟）承担金额（元）", exact=True)
    await share.fill("7.00")
    await more.click()
    for control in (inputs["date"], inputs["category"], inputs["split"], third, share):
        await expect(control).to_be_hidden()
    await expect(inputs["amount"]).to_have_value("12.00")
    await expect(inputs["note"]).to_have_value(TEST_NOTE)
    await expect(inputs["payer"]).to_have_value(baseline.OWN)
    await more.click()
    for key, value in (("date", "2026-11-30"), ("category", "TRANSPORT"), ("split", "EXACT")):
        await expect(inputs[key]).to_have_value(value)
    await expect(third).not_to_be_checked()
    for member in api.data["members"]:
        if member["id"] != THIRD:
            await expect(form.get_by_role("checkbox", name=member["displayName"], exact=True)).to_be_checked()
    await expect(share).to_have_value("7.00")
    assert_isolated(api, page, mutations=1)
    report["quickEntry"] = "passed"


async def t4_draft(form):
    """读取 DOM 属性，包含折叠后不可见的值；不读取页面或网络凭据。"""
    return await form.evaluate("""element => ({
        controls: [...element.querySelectorAll('input,select,textarea')].map(x =>
            ({tag:x.tagName, type:x.type, value:x.value, checked:x.checked})),
        disclosures: [...element.querySelectorAll('details')].map(x => x.open)
    })""")


async def t4_keep(form, draft):
    await expect(form).to_be_visible()
    require(await t4_draft(form) == draft, "T4_DRAFT", "失败或读取最新版本后草稿/展开状态改变")


async def t4_submit(page, api, form, button, method, target, body, expense_id, status):
    before = api.attempts
    api.arrange(method, target, body, expense_id, status)
    async with page.expect_response(lambda response: response.request.method == method
                                    and urlsplit(response.url).path == target) as response:
        await form.get_by_role("button", name=button, exact=True).click()
    require((await response.value).status == status, "T4_RESPONSE", "模拟响应状态不符")
    await page.wait_for_load_state("networkidle")
    # 给静默重试一个观察窗口；未安排的重复请求也会被白名单拒绝并记录违规。
    await page.wait_for_timeout(350)
    require(api.attempts == before + 1 and api.expected_write is None,
            "T4_NO_RETRY", "单次点击必须严格只有一次写请求")
    if status >= 400:
        await expect(form).to_be_visible()
    else:
        await expect(form).to_be_hidden()


async def t4_detail(page, note):
    await page.locator(".expense-rows > li").filter(has_text=note).get_by_role(
        "button", name="查看详情", exact=True).click()
    form = page.get_by_role("region", name="开销录入表单", exact=True)
    await expect(form).to_be_visible()
    await expect(form.locator(".quick-entry-primary")).to_have_count(0)
    for title in ("更多选项", "查看分摊明细"):
        await expect(more_toggle(form, title)).to_have_count(0)
    for control in fields(form).values():
        await expect(control).to_be_visible()
    return form


async def t4_latest(page, api, form, old, draft, amount):
    old.update(amountFen=amount, revision=str(int(old["revision"]) + 1), etag="mock-t4-latest-" + amount)
    api.histories[old["id"]].append(copy.deepcopy(old))
    detail_path = BASE + "/expenses/" + old["id"]
    counts = {path: sum(item["path"] == path for item in api.requests)
              for path in (detail_path, detail_path + "/history")}
    await form.get_by_role("button", name="保留输入，读取最新版本", exact=True).click()
    await expect(page.get_by_role("status").filter(
        has_text="已读取最新记录，输入已保留。请对照最新金额后再保存。")).to_be_visible()
    await expect(form.get_by_role("button", name="保留输入，读取最新版本", exact=True)).to_have_count(0)
    await expect(form.get_by_role("alert").filter(has_text="当前输入已保留")).to_have_count(0)
    await expect(form.get_by_text("最新记录：¥", exact=False)).to_contain_text(
        f"¥{int(amount) // 100}.{int(amount) % 100:02d}")
    for path, count in counts.items():
        require(sum(item["path"] == path for item in api.requests) == count + 1,
                "T4_REFRESH_VERSION", "读取最新版本必须请求详情及历史各一次")
    await t4_keep(form, draft)
    await expect(form.get_by_role("button", name="保存修改", exact=True)).to_be_enabled()


async def t4_scenarios(page, api, report):
    target = "/api/v1" + BASE + "/expenses"
    report["stage"] = "T4 两人尾差与提交一致"
    form = await open_form(page)
    inputs = fields(form)
    await inputs["amount"].fill("100.01")
    await inputs["note"].fill("T4 两人尾差")
    await more_toggle(form, "更多选项").click()
    own = next(item for item in api.data["members"] if item["id"] == baseline.OWN)
    await form.get_by_role("checkbox", name=own["displayName"], exact=True).uncheck()
    await inputs["split"].select_option("EQUAL")
    await more_toggle(form, "查看分摊明细").click()
    participants = sorted(member for member in MEMBER_IDS if member != baseline.OWN)
    rows = form.locator(".split-preview li")
    await expect(rows).to_have_count(2)
    for index, (member_id, amount) in enumerate(zip(participants, ("¥50.01", "¥50.00"))):
        member = next(item for item in api.data["members"] if item["id"] == member_id)
        await expect(rows.nth(index)).to_contain_text(member["displayName"])
        await expect(rows.nth(index).locator("strong")).to_have_text(amount)
    body = dict(amountFen="10001", paidByMemberId=baseline.OWN, splitMode="EQUAL",
                participantMemberIds=participants, category="FOOD", occurredOn=api.today, note="T4 两人尾差")
    await t4_submit(page, api, form, "保存开销", "POST", target, body, "mock-t4-equal", 201)
    await expect(page.locator(".expense-rows")).to_contain_text("T4 两人尾差")

    for expanded in (True, False):
        report["stage"] = "T4 新建 503 草稿与手动重试：" + ("展开" if expanded else "收起")
        form = await open_form(page)
        inputs = fields(form)
        for key, value in (("amount", "100.00"), ("note", "T4 服务错误草稿")):
            await inputs[key].fill(value)
        await inputs["payer"].select_option(baseline.OTHER)
        await more_toggle(form, "更多选项").click()
        await inputs["date"].fill("2026-11-29")
        await inputs["category"].select_option("TRANSPORT")
        await inputs["split"].select_option("EXACT")
        payer = next(item for item in api.data["members"] if item["id"] == baseline.OTHER)
        await form.get_by_role("checkbox", name=payer["displayName"], exact=True).uncheck()
        shares = []
        for member_id, amount, fen in ((THIRD, "40.00", "4000"), (baseline.OWN, "60.00", "6000")):
            member = next(item for item in api.data["members"] if item["id"] == member_id)
            await form.get_by_role("textbox", name=member["displayName"] + "承担金额（元）", exact=True).fill(amount)
            shares.append(dict(memberId=member_id, amountFen=fen))
        await more_toggle(form, "查看分摊明细").click()
        if not expanded:
            for title in ("更多选项", "查看分摊明细"):
                await more_toggle(form, title).click()
        draft = await t4_draft(form)
        require(draft["disclosures"] == [expanded, expanded], "T4_DETAILS", "两个 details 展开状态不符")
        body = dict(amountFen="10000", paidByMemberId=baseline.OTHER, splitMode="EXACT", shares=shares,
                    category="TRANSPORT", occurredOn="2026-11-29", note="T4 服务错误草稿")
        expense_id = "mock-t4-draft-" + str(expanded)
        await t4_submit(page, api, form, "保存开销", "POST", target, body, expense_id, 503)
        await expect(page.get_by_role("alert").filter(has_text="模拟服务暂时不可用")).to_be_visible()
        await t4_keep(form, draft)
        reads = sum(item["path"] == BASE + "/expenses" for item in api.requests)
        await t4_submit(page, api, form, "保存开销", "POST", target, body, expense_id, 201)
        require(api.intent_keys[-1] == api.intent_keys[-2], "T4_RETRY_INTENT", "同内容手动重试必须沿用幂等意图")
        require(sum(item["path"] == BASE + "/expenses" for item in api.requests) > reads,
                "T4_LIST_REFRESH", "成功后未刷新列表")
        await expect(page.locator(".expense-rows > li").filter(has_text="T4 服务错误草稿")).to_have_count(1 if expanded else 2)

    report["stage"] = "T4 编辑 503 与 412 恢复"
    old = next(item for item in api.data["expenses"] if item["id"].endswith("311"))
    form = await t4_detail(page, old["note"])
    inputs = fields(form)
    await inputs["amount"].fill("100.01")
    await inputs["note"].fill("T4 编辑草稿")
    await inputs["category"].select_option("OTHER")
    await inputs["payer"].select_option(baseline.OTHER)
    await inputs["date"].fill("2026-11-28")
    await form.locator("summary", has_text="作废这笔开销").click()
    draft = await t4_draft(form)
    body = dict(amountFen="10001", paidByMemberId=baseline.OTHER, splitMode="EQUAL",
                participantMemberIds=sorted((baseline.OWN, baseline.OTHER)), category="OTHER",
                occurredOn="2026-11-28", note="T4 编辑草稿")
    edit_target = target + "/" + old["id"]
    await t4_submit(page, api, form, "保存修改", "PATCH", edit_target, body, old["id"], 503)
    await expect(page.get_by_role("alert").filter(has_text="模拟服务暂时不可用")).to_be_visible()
    await t4_keep(form, draft)
    await t4_submit(page, api, form, "保存修改", "PATCH", edit_target, body, old["id"], 412)
    await expect(form.get_by_role("alert").filter(has_text="记录已被更新，当前输入已保留。")).to_be_visible()
    for title in ("保存修改", "确认作废"):
        await expect(form.get_by_role("button", name=title, exact=True)).to_be_disabled()
    await t4_keep(form, draft)
    await t4_latest(page, api, form, old, draft, "22222")
    await t4_submit(page, api, form, "保存修改", "PATCH", edit_target, body, old["id"], 200)
    require(api.intent_keys[-1] != api.intent_keys[-2], "T4_NEW_INTENT", "刷新版本后必须使用新幂等意图")
    row = page.locator(".expense-rows > li").filter(has_text="T4 编辑草稿")
    await expect(row.locator(".row-amount")).to_have_text("¥100.01")

    report["stage"] = "T4 作废 412 恢复"
    form = await t4_detail(page, "T4 编辑草稿")
    await form.locator("summary", has_text="作废这笔开销").click()
    await form.get_by_role("textbox", name="作废原因", exact=True).fill("T4 重复支出")
    draft = await t4_draft(form)
    body = dict(note="T4 重复支出")
    await t4_submit(page, api, form, "确认作废", "POST", edit_target + "/void", body, old["id"], 412)
    await t4_keep(form, draft)
    await expect(form.get_by_role("button", name="确认作废", exact=True)).to_be_disabled()
    await t4_latest(page, api, form, old, draft, "33333")
    await expect(form.get_by_role("button", name="确认作废", exact=True)).to_be_enabled()
    await t4_submit(page, api, form, "确认作废", "POST", edit_target + "/void", body, old["id"], 200)
    await expect(page.locator(".expense-rows > li").filter(has_text="T4 重复支出")).to_contain_text("已作废")
    assert_isolated(api, page, mutations=10)


async def t4_regression(browser, origin, report):
    report.update(t4="failed", stage="T4 草稿与旧支出回归")
    context, page, api = await new_page(browser, origin, T4MockApi)
    try:
        await baseline.visit_book(page, origin)
        await t4_scenarios(page, api, report)
    finally:
        try:
            assert_isolated(api, page, mutations=api.attempts)
        finally:
            await context.close()
    context, page, api = await new_page(browser, origin, T4MockApi)
    try:
        report["stage"] = "T4 归档账本只读"
        api.data["book"]["isArchived"] = True
        await baseline.visit_book(page, origin, tab="overview")
        await expect(page.get_by_text("已归档，仅可查看", exact=False)).to_be_visible()
        await expect(page.get_by_role("button", name=re.compile("记一笔"))).to_have_count(0)
        await baseline.visit_book(page, origin)
        form = await t4_detail(page, "周末晚餐（模拟）")
        for control in await form.locator("input,select,textarea").all():
            await expect(control).to_be_disabled()
        await expect(form.get_by_role("button", name="保存修改", exact=True)).to_have_count(0)
        await expect(form.locator("summary", has_text="作废这笔开销")).to_have_count(0)
        await form.locator("summary", has_text="查看 1 个历史版本").click()
        await expect(form.locator(".history-section ol li")).to_be_visible()
        await page.wait_for_load_state("networkidle")
        assert_isolated(api, page, mutations=0)
        require(api.attempts == 0, "T4_ARCHIVED", "归档账本不得发起业务写请求")
    finally:
        try:
            assert_isolated(api, page, mutations=0)
        finally:
            await context.close()
    report["t4"] = "passed"
    print("[T4] 两人尾差、新建展开/收起 503、编辑 503/412、作废 412、归档只读及隔离通过。", flush=True)


def shots_directory(value):
    """解析真实路径，拒绝仓库内目录（含指向仓库的链接）及目录根。"""
    root = Path(__file__).resolve().parents[2]
    try:
        directory = Path(value).expanduser().resolve()
        valid = (directory != directory.parent and directory != root
                 and root not in directory.parents and directory not in root.parents
                 and (not directory.exists() or directory.is_dir()))
    except (OSError, RuntimeError, ValueError):
        valid = False
    if not valid:
        raise argparse.ArgumentTypeError("截图目录必须是仓库外的安全目录，不允许仓库路径或其上级目录")
    return directory


async def t5_shot(page, directory, name):
    if directory is None:
        return
    # 文件名仅来自固定场景和视口；独占创建，拒绝覆盖既有文件或链接。
    require(re.fullmatch(r"[ab]-(1440|360|390)-[a-z0-9-]+", name) is not None,
            "T5_SHOT_NAME", "截图文件名不在固定白名单内")
    directory = shots_directory(str(directory))
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (name + ".png")
    require(not target.exists() and not target.is_symlink(), "T5_SHOT_EXISTS", "截图已存在，不覆盖")
    # 视口截图保留底部固定导航与实际滚动关系，供后续人工目检。
    png = await page.screenshot(type="png", animations="disabled")
    with target.open("xb") as output:
        output.write(png)


async def t5_uncovered(page, locator, width):
    await expect(locator).to_be_visible()
    await locator.evaluate("e => e.scrollIntoView({block:'center', inline:'nearest', behavior:'instant'})")
    metrics = await locator.evaluate("""e => {
        const r = e.getBoundingClientRect();
        const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return {top:r.top, bottom:r.bottom, left:r.left, right:r.right,
            hit:!!hit && (hit === e || e.contains(hit)), height:innerHeight, width:innerWidth};
    }""")
    require(metrics["top"] >= 0 and metrics["bottom"] <= metrics["height"]
            and metrics["left"] >= 0 and metrics["right"] <= metrics["width"] and metrics["hit"],
            "T5_OCCLUDED", "提示或操作未完整进入视口，或中心点被其他元素遮挡")
    if width < 701:
        nav = page.locator(".mobile-book-nav")
        await expect(nav).to_be_visible()
        nav_box = await nav.bounding_box()
        require(nav_box is not None and metrics["bottom"] <= nav_box["y"],
                "T5_NAV_OVERLAP", "底部导航遮挡提示或操作按钮")
    return dict(bottom=round(metrics["bottom"], 2), centerHit=metrics["hit"],
                navTop=round(nav_box["y"], 2) if width < 701 else None)


async def t5_layout(page, form=None):
    dimensions = await baseline.no_overflow(page, "T5")
    require(dimensions["body"] <= dimensions["width"] + 1, "T5_BODY_OVERFLOW", "页面主体横向溢出")
    if form is not None:
        await expect(form).to_be_visible()
        for locator in (form, *[form.locator(selector) for selector in (
                ".quick-entry-primary", ".quick-entry-summary")]):
            if await locator.count():
                require(await locator.evaluate("e => e.scrollWidth <= e.clientWidth + 1"),
                        "T5_FORM_OVERFLOW", "表单、常用区或分摊摘要横向溢出")
        # 只检查已呈现内容，排除 sr-only 标签；同时覆盖金额输入、长昵称、逐人金额。
        for locator in await form.locator(
                ".amount-input, .share-entry input, .participant-row .check-label span, "
                ".split-preview li > span, .split-preview li > strong, .quick-entry-summary p"
        ).all():
            if await locator.is_visible():
                require(await locator.evaluate("e => e.scrollWidth <= e.clientWidth + 1"),
                        "T5_TEXT_CLIPPED", "金额、长昵称或分摊摘要被截断")
    return dimensions


async def t5_responsive(browser, origin, report, shots_dir):
    report.update(t5="failed", t5Layouts=[])
    target = "/api/v1" + BASE + "/expenses"
    for interface in ("a", "b"):
        for width in (1440, 360, 390):
            context, page, api = await new_page(browser, origin, T4MockApi)
            prefix = f"{interface}-{width}"
            states = []
            try:
                report["stage"] = f"T5 {prefix} 空状态"
                # 同一隔离账本先空列表，冲突场景再恢复固定的旧支出。
                old_expenses = copy.deepcopy(api.data["expenses"])
                api.data["expenses"] = []
                await page.set_viewport_size(dict(width=width, height=1000 if width == 1440 else 844))
                await baseline.visit_book(page, origin)
                await baseline.choose(page, interface)
                await expect(page.locator(".expense-list").get_by_text("还没有共同开销", exact=True)).to_be_visible()
                states.append(dict(state="empty", dimensions=await t5_layout(page)))
                await page.evaluate("scrollTo(0,0)")
                await t5_shot(page, shots_dir, prefix + "-empty")
                form = await open_form(page)
                draft = await t4_draft(form)
                require(draft["disclosures"] == [False, False], "T5_COLLAPSED", "新建默认必须收起")
                save = form.get_by_role("button", name="保存开销", exact=True)
                states.append(dict(state="new-collapsed", dimensions=await t5_layout(page, form),
                                   save=await t5_uncovered(page, save, width)))
                await t5_shot(page, shots_dir, prefix + "-new-collapsed")
                for title in ("更多选项", "查看分摊明细"):
                    await more_toggle(form, title).click()
                states.append(dict(state="new-expanded", dimensions=await t5_layout(page, form),
                                   save=await t5_uncovered(page, save, width)))

                report["stage"] = f"T5 {prefix} 正常展开与指定金额"
                inputs = fields(form)
                await inputs["amount"].fill("100.01")
                await inputs["note"].fill("T5 响应式长昵称与指定金额")
                await inputs["payer"].select_option(baseline.OTHER)
                await inputs["split"].select_option("EXACT")
                shares = []
                amounts = dict(zip(MEMBER_IDS, ("33.34", "33.34", "33.33")))
                for member_id in (m["id"] for m in api.data["members"] if m["status"] == "ACTIVE"):
                    amount = amounts[member_id]
                    member = next(item for item in api.data["members"] if item["id"] == member_id)
                    await form.get_by_role("textbox", name=member["displayName"] + "承担金额（元）", exact=True).fill(amount)
                    row = form.locator(".split-preview li").filter(has_text=member["displayName"])
                    await expect(row.locator("strong")).to_have_text("¥" + amount)
                    shares.append(dict(memberId=member_id, amountFen=amount.replace(".", "")))
                await expect(form.locator(".quick-entry-summary")).to_contain_text("合计与金额一致")
                dimensions = await t5_layout(page, form)
                states.append(dict(state="normal-expanded", dimensions=dimensions,
                                   save=await t5_uncovered(page, save, width)))
                await t5_shot(page, shots_dir, prefix + "-normal-expanded")
                # 另存包含长昵称与逐人金额的视口；主按钮截图保留导航关系。
                await form.locator(".split-preview").evaluate(
                    "e => e.scrollIntoView({block:'center', behavior:'instant'})")
                await t5_shot(page, shots_dir, prefix + "-split-details")

                report["stage"] = f"T5 {prefix} 503 错误"
                draft = await t4_draft(form)
                require(draft["disclosures"] == [True, True], "T5_EXPANDED", "正常与错误场景必须展开两区")
                body = dict(amountFen="10001", paidByMemberId=baseline.OTHER, splitMode="EXACT", shares=shares,
                            category="FOOD", occurredOn=api.today, note="T5 响应式长昵称与指定金额")
                await t4_submit(page, api, form, "保存开销", "POST", target, body, "mock-t5-new", 503)
                await t4_keep(form, draft)
                alert = page.get_by_role("alert").filter(has_text="模拟服务暂时不可用")
                dimensions = await t5_layout(page, form)
                alert_metrics = await t5_uncovered(page, alert, width)
                await t5_shot(page, shots_dir, prefix + "-503-error")
                states.append(dict(state="503-error", dimensions=dimensions, alert=alert_metrics,
                                   save=await t5_uncovered(page, save, width)))
                await t5_shot(page, shots_dir, prefix + "-503-save")

                report["stage"] = f"T5 {prefix} 412 冲突"
                await form.get_by_role("button", name="关闭表单", exact=True).click()
                api.data["expenses"] = old_expenses
                await baseline.visit_book(page, origin)
                old = next(item for item in api.data["expenses"] if item["id"].endswith("311"))
                form = await t4_detail(page, old["note"])
                await fields(form)["note"].fill("T5 冲突草稿")
                draft = await t4_draft(form)
                body = dict(amountFen=old["amountFen"], paidByMemberId=old["paidByMemberId"],
                            splitMode="EQUAL", participantMemberIds=sorted(s["memberId"] for s in old["shares"]),
                            category=old["category"], occurredOn=old["occurredOn"], note="T5 冲突草稿")
                await t4_submit(page, api, form, "保存修改", "PATCH", target + "/" + old["id"], body, old["id"], 412)
                await t4_keep(form, draft)
                alert = form.get_by_role("alert").filter(has_text="当前输入已保留")
                retry = form.get_by_role("button", name="保留输入，读取最新版本", exact=True)
                states.append(dict(state="412-conflict", dimensions=await t5_layout(page, form),
                                   alert=await t5_uncovered(page, alert, width),
                                   action=await t5_uncovered(page, retry, width)))
                await t5_shot(page, shots_dir, prefix + "-412-conflict")
                assert_isolated(api, page, mutations=2)
                report["t5Layouts"].append(dict(interface=interface, width=width, status="passed", states=states))
                print(f"[T5] {prefix}：空/收起/展开/指定金额/503/412 无溢出，提示与按钮无遮挡及隔离通过。", flush=True)
            finally:
                try:
                    assert_isolated(api, page, mutations=api.attempts)
                finally:
                    await context.close()
    report["t5"] = "passed"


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
                    await quick_entry(page, api, report)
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
    parser.add_argument("--stage", choices=("t2",), help="验收 T1 基线与 T2/T3 公共字段；默认继续运行 quick_entry、T4 和 T5")
    parser.add_argument("--evidence", type=Path, help="显式指定脱敏 JSON 输出文件；默认不写文件")
    parser.add_argument("--shots-dir", type=shots_directory, help="仅向仓库外目录独占写入固定英文名 PNG；默认不截图")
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
