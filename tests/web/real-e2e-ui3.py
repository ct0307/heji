"""UI 3.0 新前端 + 真实本地 API (3001) + 真实 MySQL (heji_dev) 全链路端到端联调验收。

注意：
- 本脚本会向已迁移的真实本地 heji_dev 写入并保留本轮虚构测试数据（绝不清库、绝不运行迁移）。
- 仅限本地 127.0.0.1，不打印任何密码、Cookie、CSRF Token 或邀请明文链接。
- 运行前由调用者启动本地 API (3001) 和 Web (5174)。
"""

import argparse
import asyncio
import csv
import http.cookiejar
import io
import json
import re
import secrets
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect


TIMEOUT = 8000


def verify_ready_endpoints(web_origin: str, api_origin: str) -> None:
    """确认前端代理与目标本地 API 均已就绪。"""
    for label, target in (("api", api_origin), ("web-proxy", web_origin)):
        try:
            with urllib.request.urlopen(target + "/api/v1/health/ready", timeout=5) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                if resp.status != 200 or payload.get("data", {}).get("status") != "ready":
                    raise RuntimeError(f"{label} 未就绪: status={resp.status}")
        except urllib.error.URLError as err:
            raise RuntimeError(f"无法连接 {label} /api/v1/health/ready: {err.reason}") from err


def check_csrf_and_origin_guards(api_origin: str, app_origin: str) -> dict:
    """不读取任何 Cookie 原文，使用 CookieJar 验证跨 Origin 403 与缺失 CSRF 403 拦截。"""
    results = {}
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    # 先取得匿名会话 Cookie 与有效 CSRF Token，确保跨 Origin 用例仅检验 Origin 差异
    with opener.open(urllib.request.Request(api_origin + "/api/v1/auth/csrf", method="GET"), timeout=5) as resp:
        csrf_token = json.loads(resp.read().decode("utf-8"))["data"]["csrfToken"]

    # 空注册体通过来源和 CSRF 校验后才会进入字段校验，不会创建账号或更换会话。
    register_body = b"{}"
    for origin, key, expected in (
        (app_origin, "sameOriginAccepted", (422, "INVALID_INPUT")),
        ("https://evil.example", "crossOriginBlocked", (403, "CSRF_INVALID")),
    ):
        req = urllib.request.Request(
            api_origin + "/api/v1/auth/register", data=register_body, method="POST",
            headers={"Content-Type": "application/json", "Origin": origin, "X-CSRF-Token": csrf_token},
        )
        try:
            with opener.open(req, timeout=5):
                raise AssertionError("空注册请求不应成功")
        except urllib.error.HTTPError as err:
            code = json.loads(err.read())["error"]["code"]
            assert (err.code, code) == expected, f"{key} 校验异常 HTTP {err.code}"
            results[key] = f"HTTP {err.code} ({code})"

    # 2) 同源 Origin 但缺失 X-CSRF-Token -> 403 CSRF_INVALID
    req2 = urllib.request.Request(
        api_origin + "/api/v1/auth/logout",
        data=b"{}",
        method="POST",
        headers={"Content-Type": "application/json", "Origin": app_origin},
    )
    try:
        opener.open(req2, timeout=5)
        raise AssertionError("缺失 CSRF Token 的写请求不应成功")
    except urllib.error.HTTPError as err:
        body = json.loads(err.read().decode("utf-8"))
        assert err.code == 403 and body["error"]["code"] == "CSRF_INVALID", err.code
        results["missingCsrfBlocked"] = f"HTTP {err.code} ({body['error']['code']})"

    return results


async def wait_animations(locator):
    await locator.evaluate(
        """el => Promise.all(
          el.getAnimations({ subtree: true })
            .filter(a => a.effect?.getComputedTiming().iterations !== Infinity)
            .map(a => a.finished.catch(() => {}))
        )"""
    )


async def register_user(page, origin: str, nickname: str, email: str, password: str) -> dict:
    before_me = await page.request.get(origin + "/api/v1/auth/me")
    assert before_me.status == 401
    await page.goto(origin + "/register", wait_until="networkidle")
    await expect(page.get_by_role("heading", name="创建你的账号", exact=True)).to_be_visible()
    await page.get_by_label("昵称", exact=True).fill(nickname)
    await page.get_by_label("邮箱", exact=True).fill(email)
    await page.get_by_label("密码", exact=True).fill(password)
    async with page.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path == "/api/v1/auth/register") as resp_info:
        await page.get_by_role("button", name="注册并登录", exact=True).click()
    resp = await resp_info.value
    assert resp.status == 201, f"注册失败: HTTP {resp.status}"
    await expect(page).to_have_url(re.compile(r"/books$"))
    after_me = await page.request.get(origin + "/api/v1/auth/me")
    assert after_me.status == 200
    return {"registered": True, "authStateTransition": "401->200"}


async def relogin_user(page, origin: str, email: str, password: str) -> dict:
    await page.locator(".account-trigger").click()
    await page.locator(".account-menu-signout").click()
    await expect(page).to_have_url(re.compile(r"/login$"))
    after_logout = await page.request.get(origin + "/api/v1/auth/me")
    assert after_logout.status == 401
    await page.get_by_label("邮箱", exact=True).fill(email)
    await page.get_by_label("密码", exact=True).fill(password)
    async with page.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path == "/api/v1/auth/login") as resp_info:
        await page.get_by_role("button", name="登录", exact=True).click()
    resp = await resp_info.value
    assert resp.status == 200, f"登录失败: HTTP {resp.status}"
    await expect(page).to_have_url(re.compile(r"/books$"))
    after_login = await page.request.get(origin + "/api/v1/auth/me")
    assert after_login.status == 200
    return {"reloggedIn": True, "authStateTransition": "401->200"}


async def switch_tab(page, label: str):
    await page.locator(".book-tabs").get_by_role("button", name=re.compile(re.escape(label))).click()


async def open_modal_and_save_expense(page, amount: str, note: str, expect_status: int = 201):
    await page.locator(".book-heading .record-expense").click()
    modal = page.get_by_role("dialog", name="记一笔", exact=True)
    await expect(modal).to_be_visible()
    await wait_animations(modal)
    await modal.get_by_role("textbox", name="开销金额（元）", exact=True).fill(amount)
    await modal.get_by_role("textbox", name="用途", exact=True).fill(note)
    async with page.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path.endswith("/expenses")) as resp_info:
        await modal.get_by_role("button", name="保存这笔", exact=True).click()
    resp = await resp_info.value
    payload = await resp.json()
    assert resp.status == expect_status, f"记账响应不符: 期望 {expect_status}, 实际 {resp.status}, code={payload.get('error', {}).get('code')}"
    if expect_status < 400:
        await expect(modal).to_be_hidden()
    return modal, resp.status, payload


async def enter_demo(page, origin: str) -> str:
    await page.goto(origin + "/login", wait_until="networkidle")
    async with page.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path == "/api/v1/auth/demo") as response:
        await page.get_by_role("button", name="一键体验演示账本", exact=True).click()
    assert (await response.value).status == 201
    await expect(page).to_have_url(re.compile(r"/books/[0-9a-f-]{36}$"))
    await expect(page.locator(".demo-mode-banner")).to_be_visible()
    return page.url.rsplit("/", 1)[-1]


async def run_e2e(web_origin: str, api_origin: str) -> dict:
    run_tag = f"{int(time.time())}-{secrets.token_hex(3)}"
    email_a = f"e2e-a-{run_tag}@example.invalid"
    email_b = f"e2e-b-{run_tag}@example.invalid"
    pwd_a = "HejiE2E-" + secrets.token_hex(8)
    pwd_b = "HejiE2E-" + secrets.token_hex(8)
    name_a = f"林清A-{run_tag[-4:]}"
    name_b = f"许宁B-{run_tag[-4:]}"
    book_name = f"UI3真库联调-{run_tag[-6:]}"

    verify_ready_endpoints(web_origin, api_origin)
    summary = {
        "scope": f"本地 Vue 前端 ({web_origin}) + 已就绪本地 API ({api_origin}, /health/ready=200)",
        "runTag": run_tag,
        "checks": {},
    }

    # 1) CSRF & Origin 服务端校验
    summary["checks"]["1_csrf_origin"] = check_csrf_and_origin_guards(api_origin, web_origin)
    print("PASS 1. CSRF & Origin guards", flush=True)

    expect.set_options(timeout=TIMEOUT)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        ctx_a = await browser.new_context(viewport={"width": 1440, "height": 960})
        ctx_b = await browser.new_context(viewport={"width": 1440, "height": 960})
        page_a = await ctx_a.new_page()
        page_b = await ctx_b.new_page()
        book_id = None
        changes_b = 0

        def count_change(data):
            nonlocal changes_b
            try:
                msg = json.loads(data)
            except (ValueError, UnicodeError):
                return
            if (book_id and isinstance(msg, dict) and msg.get("type") == "BOOK_CHANGED"
                    and str(msg.get("bookId")) == str(book_id)):
                changes_b += 1

        def listen_to_book(ws):
            if urlsplit(ws.url).path.endswith("/ws"):
                ws.on("framereceived", count_change)

        page_b.on("websocket", listen_to_book)
        page_a_errors: list[str] = []
        page_b_errors: list[str] = []
        page_a.on("pageerror", lambda err: page_a_errors.append(type(err).__name__))
        page_b.on("pageerror", lambda err: page_b_errors.append(type(err).__name__))

        try:
            # 2) 注册、注销重登与认证状态迁移
            reg_a = await register_user(page_a, web_origin, name_a, email_a, pwd_a)
            relog_a = await relogin_user(page_a, web_origin, email_a, pwd_a)
            reg_b = await register_user(page_b, web_origin, name_b, email_b, pwd_b)
            summary["checks"]["2_authStateTransition"] = {
                "accountA": {**reg_a, **relog_a},
                "accountB": reg_b,
            }
            print("PASS 2. 注册、重新登录与认证状态迁移（401→200，不读取 Cookie 原文）", flush=True)

            # 3) 创建账本 + 一次性邀请加入 + 本地二维码回环提示
            await page_a.get_by_role("button", name=re.compile("新建一本账")).click()
            create_dialog = page_a.get_by_role("dialog", name="新建一本账", exact=True)
            await expect(create_dialog).to_be_visible()
            await create_dialog.get_by_label("账本名称", exact=True).fill(book_name)
            await create_dialog.get_by_role("button", name="创建账本", exact=True).click()
            await expect(page_a).to_have_url(re.compile(r"/books/[0-9a-f-]{36}$"))
            book_url = page_a.url
            book_id = book_url.rsplit("/", 1)[-1]

            await switch_tab(page_a, "成员与记录")
            await page_a.get_by_role("button", name="生成一次性邀请", exact=True).click()
            invite_input = page_a.get_by_label("邀请链接", exact=True)
            await expect(invite_input).to_be_visible()
            invite_link = await invite_input.input_value()
            assert invite_link.startswith(web_origin + "/join#"), "邀请链接格式异常"

            await page_a.get_by_role("button", name="显示二维码", exact=True).click()
            await expect(page_a.locator("#invitation-qr-box svg")).to_be_visible()
            await expect(page_a.locator("#invitation-qr-box")).to_contain_text("仅本机可用")

            # 账号 B 通过账本页「加入账本」弹窗进入 /join 预览并明确确认加入
            await page_b.get_by_role("button", name="加入账本", exact=True).click()
            join_dialog = page_b.get_by_role("dialog", name="加入账本", exact=True)
            await expect(join_dialog).to_be_visible()
            await join_dialog.get_by_label("邀请链接", exact=True).fill(invite_link)
            await join_dialog.get_by_role("button", name="继续", exact=True).click()
            await expect(page_b).to_have_url(re.compile(r"/join$"))
            await expect(page_b.get_by_role("heading", name=book_name, exact=True)).to_be_visible()
            await expect(page_b.get_by_text("查看邀请不会用掉链接", exact=False)).to_be_visible()
            await page_b.get_by_role("button", name="确认加入账本", exact=True).click()
            await expect(page_b).to_have_url(re.compile(rf"/books/{re.escape(book_id)}"))
            await expect(page_b.locator(".book-heading")).to_contain_text("2位成员")
            summary["checks"]["3_invitation_join_and_qr"] = {
                "bookCreated": True,
                "localQrLoopbackNotice": True,
                "joinedByPreviewAndConfirm": True,
                "membersCount": 2,
            }
            print("PASS 3. Book create, local QR notice & invitation join", flush=True)

            # 4) UI 3.0 记账 (100.01 元尾差) + 真实 /ws BOOK_CHANGED 刷新且保留草稿
            await switch_tab(page_b, "开销明细")
            await expect(page_b.locator(".topbar-sync")).to_contain_text("已同步")
            await page_b.locator(".date-filter-toggle").click()
            draft_date_b = page_b.get_by_label("开始日期", exact=True)
            await draft_date_b.fill("2026-12-01")

            await switch_tab(page_a, "开销明细")
            await expect(page_a.locator(".topbar-sync")).to_contain_text("已同步")
            before_create = changes_b
            _, status_create, create_payload = await open_modal_and_save_expense(page_a, "100.01", "真实联调晚餐", 201)
            created_expense_id = create_payload["data"]["id"]
            shares_sorted = sorted(create_payload["data"]["shares"], key=lambda s: s["memberId"])
            assert all(isinstance(s["amountFen"], str) for s in shares_sorted), "分摊金额须为十进制字符串"
            share_fens = [int(s["amountFen"]) for s in shares_sorted]
            assert share_fens == [5001, 5000], f"100.01 按 memberId 字典序均分尾差应为 [5001, 5000]: {shares_sorted}"
            expected_b_cents = next(s["amountFen"] for s in shares_sorted if s["memberId"] != create_payload["data"]["paidByMemberId"])
            expected_b_yuan = f"{int(expected_b_cents) // 100}.{int(expected_b_cents) % 100:02d}"
            await expect(page_a.locator(".expense-rows > li").first).to_contain_text("真实联调晚餐")
            await expect(page_a.locator(".expense-rows > li").first).to_contain_text("¥100.01")

            # 账号 B 不手动刷新，验证通过真实 /ws BOOK_CHANGED 自动补查刷新并保留日期筛选草稿
            await expect(page_b.locator(".expense-rows > li").first).to_contain_text("真实联调晚餐", timeout=10000)
            await expect(page_b.locator(".expense-rows > li").first).to_contain_text("¥100.01")
            assert changes_b > before_create, "新建开销后未收到目标账本 BOOK_CHANGED"
            await expect(draft_date_b).to_have_value("2026-12-01")
            summary["checks"]["4_expense_and_ws_sync"] = {
                "createStatus": status_create,
                "equalSplitFen": share_fens,
                "wsAutoRefreshOnB": True,
                "unsubmittedDraftPreservedOnB": True,
            }
            print("PASS 4. Expense 100.01 split & real /ws refresh keeping draft", flush=True)

            # 5) 并发编辑 If-Match 412 保留草稿（原录入者 A 双标签页）+ 非录入者 B 只读权限校验
            page_a2 = await ctx_a.new_page()
            try:
                await page_a2.goto(f"{web_origin}/books/{book_id}?tab=expenses", wait_until="networkidle")
                await page_a.locator(".expense-rows > li").first.locator(".expense-row-trigger").click()
                drawer_a1 = page_a.get_by_role("dialog", name="开销详情", exact=True)
                await expect(drawer_a1).to_be_visible()
                await expect(drawer_a1.get_by_label("用途与备注", exact=True)).to_have_value("真实联调晚餐")

                await page_a2.locator(".expense-rows > li").first.locator(".expense-row-trigger").click()
                drawer_a2 = page_a2.get_by_role("dialog", name="开销详情", exact=True)
                await expect(drawer_a2).to_be_visible()
                await expect(drawer_a2.get_by_label("用途与备注", exact=True)).to_have_value("真实联调晚餐")

                # A2 先写好本地未提交草稿，再由 A1 保存推进 ETag 到 v2（触发 /ws BOOK_CHANGED）
                await drawer_a2.get_by_label("用途与备注", exact=True).fill("A2并发冲突草稿")

                # A1 先保存，推进 ETag 到 v2
                await drawer_a1.get_by_label("用途与备注", exact=True).fill("真实联调晚餐-版本2")
                before_update = changes_b
                async with page_a.expect_response(lambda r: r.request.method == "PATCH" and r.url.endswith(created_expense_id)) as p1:
                    await drawer_a1.get_by_role("button", name="保存修改", exact=True).click()
                assert (await p1.value).status == 200
                await expect(drawer_a1).to_be_hidden()

                # 等待 A2 经 /ws 刷新背景列表后，确认抽屉内未提交草稿未被覆盖，且用旧 ETag 提交返回真实 412
                await expect(page_a2.locator(".expense-rows > li").first).to_contain_text("真实联调晚餐-版本2", timeout=10000)
                await expect(page_b.locator(".expense-rows > li").first).to_contain_text("真实联调晚餐-版本2")
                assert changes_b > before_update, "修改开销后未收到目标账本 BOOK_CHANGED"
                await expect(drawer_a2.get_by_label("用途与备注", exact=True)).to_have_value("A2并发冲突草稿")
                async with page_a2.expect_response(lambda r: r.request.method == "PATCH" and r.url.endswith(created_expense_id)) as p2:
                    await drawer_a2.get_by_role("button", name="保存修改", exact=True).click()
                resp_412 = await p2.value
                stale_if_match = resp_412.request.headers.get("if-match")
                body_412 = await resp_412.json()
                assert resp_412.status == 412 and body_412["error"]["code"] == "ETAG_MISMATCH", (resp_412.status, body_412)
                await expect(drawer_a2.get_by_role("alert")).to_contain_text("当前输入已保留")
                await expect(drawer_a2.get_by_label("用途与备注", exact=True)).to_have_value("A2并发冲突草稿")

                # A2 点击「保留输入，读取最新版本」恢复并再次保存成功，验证新 If-Match 与旧请求不同
                await drawer_a2.get_by_role("button", name="保留输入，读取最新版本", exact=True).click()
                await expect(drawer_a2.get_by_role("status")).to_contain_text("已读取最新记录")
                await expect(drawer_a2.get_by_label("用途与备注", exact=True)).to_have_value("A2并发冲突草稿")
                async with page_a2.expect_response(lambda r: r.request.method == "PATCH" and r.url.endswith(created_expense_id)) as p3:
                    await drawer_a2.get_by_role("button", name="保存修改", exact=True).click()
                resp_200 = await p3.value
                assert resp_200.status == 200
                recovered_if_match = resp_200.request.headers.get("if-match")
                assert stale_if_match and recovered_if_match and stale_if_match != recovered_if_match
                await expect(drawer_a2).to_be_hidden()
            finally:
                await page_a2.close()

            # 同步验证账号 B（非原录入者）打开详情抽屉为只读且可见 3 个历史版本
            await page_b.locator(".expense-rows > li").first.locator(".expense-row-trigger").click()
            drawer_b = page_b.get_by_role("dialog", name="开销详情", exact=True)
            await expect(drawer_b).to_be_visible()
            await expect(drawer_b.get_by_role("button", name="保存修改", exact=True)).to_have_count(0)
            await expect(drawer_b.get_by_role("button", name="确认作废", exact=True)).to_have_count(0)
            await expect(drawer_b).to_contain_text("查看 3 个历史版本")
            await page_b.keyboard.press("Escape")
            await expect(drawer_b).to_be_hidden()

            summary["checks"]["5_concurrent_if_match_412_and_acl"] = {
                "sameRecorderDualTab412": "HTTP 412 (ETAG_MISMATCH)",
                "draftPreservedAndRecovered": True,
                "historyVersionsCount": 3,
                "otherMemberReadOnlyInDrawer": True,
            }
            print("PASS 5. Concurrent If-Match 412 recovery & non-recorder read-only", flush=True)

            # 6) 30 秒结算锁窗倒计时 + 旁路写 409 拦截 + 双边确认入账
            await switch_tab(page_b, "结算与确认")
            await expect(page_b.locator(".suggestion-list > li")).to_have_count(1)
            fill_btn = page_b.locator(".suggestion-list").get_by_role("button", name="填入登记表", exact=True)
            await fill_btn.click()
            filled_amount = await page_b.get_by_label("转账金额（元）", exact=True).input_value()
            assert filled_amount == expected_b_yuan, f"建议回填金额不匹配实际分摊: 期望 {expected_b_yuan}, 实际 {filled_amount}"
            await page_b.get_by_label("转账说明", exact=True).fill("真实联调结清转账")
            async with page_b.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path.endswith("/transfer-requests")) as tr_resp:
                await page_b.get_by_role("button", name="确认已转出", exact=True).click()
            assert (await tr_resp.value).status == 201
            await expect(page_b.locator(".pending-transfers .transfer-list > li")).to_have_count(1)

            await switch_tab(page_a, "结算与确认")
            await expect(page_a.locator(".pending-transfers .transfer-list > li")).to_have_count(1)
            await page_a.locator(".pending-transfers").get_by_role("button", name="核对并预览", exact=True).click()
            preview_panel = page_a.locator('[aria-label="转账确认预览"]')
            await expect(preview_panel).to_be_visible()

            # 申请 30 秒短时结算窗口 -> 201 + 倒计时 + 进度条
            window_toggle = page_a.get_by_role("button", name=re.compile("高并发核对保护"))
            if await window_toggle.get_attribute("aria-expanded") == "false":
                await window_toggle.click()
            async with page_a.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path.endswith("/settlement-window")) as win_resp:
                await preview_panel.get_by_role("button", name="申请短时结算窗口", exact=True).click()
            assert (await win_resp.value).status == 201
            await expect(preview_panel).to_contain_text(re.compile(r"窗口剩余 \d+ 秒"))
            await expect(preview_panel.locator(".window-progress-fill")).to_be_visible()

            # 窗口有效期内，账号 B 发起旁路写 -> 被服务端 409 SETTLEMENT_WINDOW_ACTIVE 拦截
            modal_b, bypass_status, bypass_payload = await open_modal_and_save_expense(page_b, "10.00", "窗口期旁路写入", 409)
            assert bypass_payload["error"]["code"] == "SETTLEMENT_WINDOW_ACTIVE", bypass_payload
            await expect(modal_b.get_by_role("alert")).to_be_visible()
            await modal_b.get_by_role("button", name="关闭记一笔弹窗", exact=True).click()
            await modal_b.locator(".discard-bar").get_by_role("button", name="放弃", exact=True).click()
            await expect(modal_b).to_be_hidden()

            # 账号 A 勾选并绑定确认入账 -> 200，余额结清且窗口关闭
            await preview_panel.locator('input[type="checkbox"]').check()
            async with page_a.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path.endswith("/confirm")) as conf_resp:
                await preview_panel.get_by_role("button", name="确认收到款项", exact=True).click()
            assert (await conf_resp.value).status == 200
            await expect(preview_panel).to_have_count(0)
            await expect(page_a.locator(".balance-strip")).to_contain_text("当前已结清")
            await expect(page_a.locator(".confirmed-transfer-list > li")).to_have_count(1)
            summary["checks"]["6_settlement_window_and_confirm"] = {
                "transferAmountYuan": filled_amount,
                "windowAcquireStatus": 201,
                "countdownAndProgressVisible": True,
                "bypassWriteBlocked": f"HTTP {bypass_status} ({bypass_payload['error']['code']})",
                "boundConfirmStatus": 200,
                "bookSettledAfterConfirm": True,
            }
            print("PASS 6. 30s settlement window, 409 bypass block & bound confirm", flush=True)

            # 7) 双方确认独立反向冲正 + 消费统计口径隔离校验
            await expect(page_b.locator(".confirmed-transfer-list > li")).to_have_count(1, timeout=10000)
            await page_b.locator(".confirmed-transfer-list").get_by_role("button", name="撤销错误登记", exact=True).click()
            rev_panel = page_b.locator("section.confirmation-panel").filter(has=page_b.get_by_role("heading", name="撤销错误登记", exact=True))
            await expect(rev_panel).to_be_visible()
            await rev_panel.get_by_label("错误登记说明", exact=True).fill("真实联调反向冲正核验")
            async with page_b.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path.endswith("/reversals")) as rev_req:
                await rev_panel.get_by_role("button", name="请求对方确认撤销", exact=True).click()
            assert (await rev_req.value).status == 201

            await expect(page_a.locator(".pending-transfers .transfer-list > li")).to_have_count(1, timeout=10000)
            await expect(page_a.locator(".pending-transfers .transfer-list > li").first).to_contain_text("撤销错误登记")
            await page_a.locator(".pending-transfers").get_by_role("button", name="核对并预览", exact=True).click()
            rev_preview = page_a.locator('[aria-label="转账确认预览"]')
            await expect(rev_preview).to_be_visible()
            await rev_preview.locator('input[type="checkbox"]').check()
            async with page_a.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path.endswith("/confirm")) as rev_conf:
                await rev_preview.get_by_role("button", name="确认撤销错误登记", exact=True).click()
            assert (await rev_conf.value).status == 200
            await expect(page_a.locator(".confirmed-transfer-list > li")).to_have_count(2)
            await expect(page_a.locator(".balance-strip")).to_contain_text("仍有待核对的收付")

            # 切到统计分析验证转账与冲正不计入消费总额（仍严格为 ¥100.01）
            await switch_tab(page_a, "统计分析")
            await expect(page_a.locator(".report-total .hero-number")).to_have_text("¥100.01")
            summary["checks"]["7_bilateral_reversal_and_report_isolation"] = {
                "reversalRequestStatus": 201,
                "reversalConfirmStatus": 200,
                "confirmedListCount": 2,
                "reportExpenseTotalUnchanged": "¥100.01",
            }
            print("PASS 7. Bilateral reversal & consumption report isolation", flush=True)

            # 8) 四主题无丢态切换 + 刷新恢复曜石黑
            await switch_tab(page_a, "开销明细")
            await page_a.locator(".date-filter-toggle").click()
            draft_date_a = page_a.get_by_label("开始日期", exact=True)
            await draft_date_a.fill("2026-12-02")
            await expect(page_a.locator("html")).to_have_attribute("data-interface", "a")
            theme_titles = {"b": "云白", "c": "晴日橙", "a": "墨绿账簿", "d": "曜石黑"}
            for key, title in theme_titles.items():
                await page_a.get_by_role("button", name="界面设置", exact=True).click()
                dlg = page_a.get_by_role("dialog", name="界面设置", exact=True)
                await expect(dlg).to_be_visible()
                await dlg.get_by_role("radio", name=re.compile(re.escape(title))).check()
                await expect(page_a.locator("html")).to_have_attribute("data-interface", key)
                await dlg.get_by_role("button", name="完成", exact=True).click()
                await expect(dlg).to_be_hidden()
                await expect(draft_date_a).to_have_value("2026-12-02")
            await expect(page_a.locator("html")).to_have_css("color-scheme", "dark")
            await page_a.reload(wait_until="networkidle")
            await expect(page_a.locator("html")).to_have_attribute("data-interface", "d")
            await expect(page_a.locator("html")).to_have_css("color-scheme", "dark")
            summary["checks"]["8_four_themes_stateless_switch"] = {
                "switchedOrder": ["a", "b", "c", "a", "d"],
                "draftPreservedAcrossThemes": True,
                "darkColorSchemeAfterReload": True,
            }
            print("PASS 8. Four themes switch without losing draft & reload restore", flush=True)

            # 9) 阶段二财务与对账功能：按份数分摊固化 EXACT 提交 + 防公式注入 CSV 导出
            await page_a.locator(".book-heading .record-expense").click()
            modal_w = page_a.get_by_role("dialog", name="记一笔", exact=True)
            await expect(modal_w).to_be_visible()
            await wait_animations(modal_w)
            await modal_w.get_by_role("textbox", name="开销金额（元）", exact=True).fill("10.00")
            formula = '=HYPERLINK("http://evil.invalid","权重分摊")'
            await modal_w.get_by_role("textbox", name="用途", exact=True).fill(formula)
            await modal_w.get_by_role("button", name="调整分摊", exact=True).click()
            await modal_w.get_by_role("button", name="按份数", exact=True).click()
            member_a = create_payload["data"]["createdByMemberId"]
            member_b = next(s["memberId"] for s in shares_sorted if s["memberId"] != member_a)
            expected_shares = {member_a: "250", member_b: "750"}  # 2.50 元和 7.50 元
            for name, weight in ((name_a, "1"), (name_b, "3")):
                row = modal_w.locator(".split-exact-list > li").filter(has=page_a.get_by_text(name, exact=True))
                await row.locator("input").fill(weight)
            async with page_a.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path.endswith("/expenses")) as w_resp_info:
                await modal_w.get_by_role("button", name="保存这笔", exact=True).click()
            w_resp = await w_resp_info.value
            assert w_resp.status == 201
            for source, expense in (("提交", w_resp.request.post_data_json), ("保存", (await w_resp.json())["data"])):
                assert expense.get("splitMode") == "EXACT", f"{source} splitMode 应为 EXACT"
                shares = expense["shares"]
                actual = {s["memberId"]: s["amountFen"] for s in shares}
                assert len(shares) == 2 and actual == expected_shares, f"{source}成员分摊应分别为 250、750 分"
                difference = sum(map(int, actual.values())) - 1000
                assert expense["amountFen"] == "1000" and difference == 0, f"{source}金额异常，分摊差额 {difference} 分"
            await expect(modal_w).to_be_hidden()

            async with page_a.expect_download() as csv_dl_info:
                await page_a.get_by_role("button", name="导出 CSV", exact=True).click()
            csv_dl = await csv_dl_info.value
            from pathlib import Path as _Path
            csv_bytes = _Path(await csv_dl.path()).read_bytes()
            assert csv_bytes.startswith(b"\xef\xbb\xbf")
            rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"), newline=""), strict=True))
            assert not any(cell.lstrip().startswith(("=", "+", "-", "@")) for row in rows for cell in row), "CSV 存在未防护公式"
            header_index = next(i for i, row in enumerate(rows) if "用途备注" in row)
            header = rows[header_index]
            notes = [row[header.index("用途备注")] for row in rows[header_index + 1:]
                     if row and row[header.index("金额(元)")] == "10.00" and row[header.index("分摊方式")] == "指定金额"]
            assert notes == ["'" + formula], "目标开销的用途备注未精确转义"
            summary["checks"]["9_weight_split_and_csv_export"] = {
                "weightSavedAsExact": True,
                "csvBomAndFormulaGuard": True,
            }
            print("PASS 9. Weight split saved as EXACT & formula-guarded CSV export", flush=True)

            # 10) 账号自助管理：改昵称实时同步 B + 修改密码并验证另一登录端被吊销 (401)
            ctx_a_stale = await browser.new_context(viewport={"width": 1280, "height": 800})
            try:
                page_a_stale = await ctx_a_stale.new_page()
                await page_a_stale.goto(web_origin + "/login", wait_until="networkidle")
                await page_a_stale.get_by_label("邮箱", exact=True).fill(email_a)
                await page_a_stale.get_by_label("密码", exact=True).fill(pwd_a)
                async with page_a_stale.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path == "/api/v1/auth/login") as stale_login:
                    await page_a_stale.get_by_role("button", name="登录", exact=True).click()
                assert (await stale_login.value).status == 200
                assert (await page_a_stale.request.get(web_origin + "/api/v1/auth/me")).status == 200

                renamed_a = f"林清改名-{run_tag[-4:]}"
                await switch_tab(page_b, "成员与记录")
                creator_b = page_b.locator(".member-list > li").filter(has_text="创建者").locator("strong")
                await expect(creator_b).to_have_text(name_a)
                await expect(page_b.locator(".topbar-sync")).to_contain_text("已同步")
                await page_a.locator(".account-trigger").click()
                await page_a.get_by_role("button", name="账号设置", exact=True).click()
                acct_dlg = page_a.get_by_role("dialog", name="账号设置", exact=True)
                await expect(acct_dlg).to_be_visible()
                await acct_dlg.get_by_label("显示昵称（1–40 字）", exact=True).fill(renamed_a)
                async with page_a.expect_response(lambda r: r.request.method == "PATCH" and urlsplit(r.url).path == "/api/v1/auth/me") as rn_resp:
                    await acct_dlg.get_by_role("button", name="保存昵称", exact=True).click()
                assert (await rn_resp.value).status == 200
                await expect(page_a.locator(".toast-item", has_text="昵称已更新")).to_be_visible()
                await expect(page_a.locator(".account-trigger")).to_have_attribute("aria-label", "账号菜单：" + renamed_a)
                await expect(creator_b).to_have_text(renamed_a, timeout=10000)

                new_pwd_a = "HejiNewPwd-" + secrets.token_hex(8)
                await acct_dlg.get_by_label("原密码", exact=True).fill(pwd_a)
                await acct_dlg.get_by_label("新密码（至少 10 个字符）", exact=True).fill(new_pwd_a)
                await acct_dlg.get_by_label("确认新密码", exact=True).fill(new_pwd_a)
                assert (await page_a_stale.request.get(web_origin + "/api/v1/auth/me")).status == 200
                async with page_a.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path == "/api/v1/auth/password") as pw_resp:
                    await acct_dlg.get_by_role("button", name="更新密码", exact=True).click()
                assert (await pw_resp.value).status == 200
                await expect(acct_dlg).to_have_count(0)

                # 当前端会话仍保持有效，旧登录端会话已被同事务吊销 (401)
                assert (await page_a.request.get(web_origin + "/api/v1/auth/me")).status == 200
                assert (await page_a_stale.request.get(web_origin + "/api/v1/auth/me")).status == 401
                summary["checks"]["10_account_name_and_password_revocation"] = {
                    "displayNameUpdated": True,
                    "peerNameSynced": True,
                    "otherSessionBeforePasswordChange": 200,
                    "currentSessionKept": 200,
                    "otherSessionRevoked": 401,
                }
                print("PASS 10. DisplayName update, password change & stale session revocation", flush=True)
            finally:
                await ctx_a_stale.close()

            # 11) 若服务端开启 DEMO_MODE_ENABLED，实测一键进入隔离演示沙盒与权限限制
            with urllib.request.urlopen(api_origin + "/api/v1/auth/csrf", timeout=5) as csrf_resp:
                demo_enabled = bool(json.loads(csrf_resp.read().decode("utf-8"))["data"].get("demoEnabled"))
            if demo_enabled:
                ctx_demo = await browser.new_context(viewport={"width": 1440, "height": 900})
                try:
                    page_demo = await ctx_demo.new_page()
                    first_id = await enter_demo(page_demo, web_origin)
                    await page_demo.locator(".account-trigger").click()
                    await page_demo.get_by_role("button", name="账号设置", exact=True).click()
                    await expect(page_demo.get_by_role("dialog", name="账号设置", exact=True)).to_contain_text("体验账号不支持修改密码")
                    ctx_second = await browser.new_context()
                    try:
                        second_id = await enter_demo(await ctx_second.new_page(), web_origin)
                        assert first_id != second_id, "两个体验会话进入了同一账本"
                        books = web_origin + "/api/v1/books/"
                        denied = []
                        for ctx, own, other in ((ctx_demo, first_id, second_id), (ctx_second, second_id, first_id)):
                            assert (await ctx.request.get(books + own)).status == 200
                            status = (await ctx.request.get(books + other, max_redirects=0)).status
                            assert status in (403, 404), f"体验账本跨会话访问异常 HTTP {status}"
                            denied.append(status)
                    finally:
                        await ctx_second.close()

                    # 通过本地 Vite 应用的请求封装自动携带会话和 CSRF，仅返回状态与错误码。
                    rejection = await page_demo.evaluate("""async () => {
                        const { api } = await import('/src/api.ts');
                        try {
                            await api('/auth/password', 'POST', {
                                currentPassword: crypto.randomUUID(), newPassword: crypto.randomUUID()
                            });
                            return null;
                        } catch (err) {
                            return [err.status, err.code];
                        }
                    }""")
                    assert rejection == [403, "DEMO_ACCOUNT_RESTRICTED"], "服务端未按体验账号权限拒绝改密"
                    summary["checks"]["11_demo_sandbox_real_db"] = {
                        "demoEnabled": True, "sandboxEntered": True,
                        "crossAccessDenied": denied, "passwordChangeDenied": rejection[0],
                    }
                    print("PASS 11. Demo sandbox real DB flow", flush=True)
                finally:
                    await ctx_demo.close()
            else:
                summary["checks"]["11_demo_sandbox_real_db"] = {"demoEnabled": False, "skipped": True}

            assert not page_a_errors and not page_b_errors, (page_a_errors, page_b_errors)
            summary["status"] = "passed"
            summary["finishedAt"] = datetime.now(timezone.utc).isoformat()
            return summary
        finally:
            await ctx_a.close()
            await ctx_b.close()
            await browser.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-origin", default="http://127.0.0.1:5174")
    parser.add_argument("--api-origin", default="http://127.0.0.1:3001")
    args = parser.parse_args()
    for origin, port in ((args.web_origin, 5174), (args.api_origin, 3001)):
        allowed = {f"http://{host}:{port}{suffix}" for host in ("127.0.0.1", "localhost") for suffix in ("", "/")}
        if origin not in allowed:
            raise SystemExit("仅允许本机 HTTP 开发端（127.0.0.1 或 localhost，Web 5174 / API 3001）")
    result = asyncio.run(run_e2e(args.web_origin.rstrip("/"), args.api_origin.rstrip("/")))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
