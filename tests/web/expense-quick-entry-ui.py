"""T1 快速录入回归：先验证既有提交链路，再验证待实现的快速表单。

由调用者准备本地 Vue 服务；HTTP/WS 全部隔离，不启动 API、不连接数据库。
默认只输出脱敏报告；显式指定 --evidence 才写 JSON，不保存截图或浏览器日志。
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


def assert_isolated(api, page, mutations):
    require(not api.unhandled, "ISOLATION_API", "出现未处理接口，已阻断；不输出接口原文")
    require(not api.external, "ISOLATION_EXTERNAL", "出现非白名单网络请求，已阻断；不输出地址")
    require(not page.ui_errors, "ISOLATION_UI", "出现 console/page error；不输出错误原文")
    require(not api.violations, "MOCK_CONTRACT", "模拟接口或订阅消息不符合契约")
    baseline.assert_isolated(api, page, mutations=mutations)


async def new_page(browser, origin):
    context = await browser.new_context(
        viewport=dict(width=1440, height=1000), service_workers="block", timezone_id="Asia/Shanghai"
    )
    context.set_default_timeout(baseline.TIMEOUT)
    page = await context.new_page()
    today = await page.evaluate("new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Shanghai'}).format(new Date())")
    api = QuickEntryMockApi(origin, today)
    await context.route("**/*", api.route)
    await context.route_web_socket("**/*", api.websocket)
    page.ui_errors = []
    page.on("pageerror", lambda error: page.ui_errors.append("页面运行错误（内容不记录）"))
    page.on("console", lambda message: page.ui_errors.append("控制台错误（内容不记录）")
            if message.type == "error" else None)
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
        category=form.get_by_role("combobox", name="分类", exact=True),
        split=form.get_by_role("combobox", name="分摊方式", exact=True)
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


async def quick_entry(page, api, report):
    report.update(stage="快速录入行为检查", quickEntry="failed")
    form = await open_form(page)
    inputs = fields(form)
    for key in ("amount", "note", "payer"):
        await expect(inputs[key]).to_be_visible()
        await expect(inputs[key]).to_be_enabled()
    more = more_toggle(form, "更多选项")
    require(await more.count() == 1, "QUICK_MORE_OPTIONS",
            "缺少「更多选项」可展开控件：当前仍为完整长表单（预期红灯）")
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


async def run(origin, report):
    report["stage"] = "浏览器启动"
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            context, page, api = await new_page(browser, origin)
            try:
                await baseline_and_submit(page, api, report)
                await quick_entry(page, api, report)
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
    parser.add_argument("--evidence", type=Path, help="显式指定脱敏 JSON 输出文件；默认不写文件")
    args = parser.parse_args()
    expect.set_options(timeout=baseline.TIMEOUT)
    report = dict(status="failed", baseline="not-run", submission="not-run", quickEntry="not-run",
                  isolation="not-run", scope="本地 Vue；全部 API/WS 隔离；无 MySQL")
    try:
        asyncio.run(run(args.origin, report))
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
