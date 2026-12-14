"""UI 3.0 新前端 + 真实本地 API (3001) + 真实 MySQL (heji_dev) 全链路端到端联调验收。

注意：
- 本脚本会向已迁移的真实本地 heji_dev 写入并保留本轮虚构测试数据（绝不清库、绝不运行迁移）。
- 仅限本地 127.0.0.1，不打印任何密码、Cookie、CSRF Token 或邀请明文链接。
- 运行前由调用者启动本地 API (3001) 和 Web (5174)。
"""

import argparse
import asyncio
import hashlib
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


def sha256_short(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def check_csrf_and_origin_guards(api_origin: str, app_origin: str) -> dict:
    """直接向真实本地 API 验证跨 Origin 403 与缺失 CSRF 403 拦截。"""
    results = {}

    # 1) 错误 Origin 写请求 -> 403 CSRF_INVALID
    req1 = urllib.request.Request(
        api_origin + "/api/v1/auth/register",
        data=b"{}",
        method="POST",
        headers={"Content-Type": "application/json", "Origin": "https://evil.example"},
    )
    try:
        urllib.request.urlopen(req1, timeout=5)
        raise AssertionError("跨 Origin 写请求不应成功")
    except urllib.error.HTTPError as err:
        body = json.loads(err.read().decode("utf-8"))
        assert err.code == 403 and body["error"]["code"] == "CSRF_INVALID", (err.code, body)
        results["crossOriginBlocked"] = f"HTTP {err.code} ({body['error']['code']})"

    # 2) 先取匿名会话 Cookie，再用同源 Origin 但缺 X-CSRF-Token 发写请求 -> 403 CSRF_INVALID
    req_csrf = urllib.request.Request(api_origin + "/api/v1/auth/csrf", method="GET")
    with urllib.request.urlopen(req_csrf, timeout=5) as resp:
        set_cookie = resp.headers.get("Set-Cookie", "")
        cookie_pair = set_cookie.split(";", 1)[0]
        assert cookie_pair.startswith("heji_sid="), "未收到匿名会话 Cookie"

    req2 = urllib.request.Request(
        api_origin + "/api/v1/auth/logout",
        data=b"{}",
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Origin": app_origin,
            "Cookie": cookie_pair,
        },
    )
    try:
        urllib.request.urlopen(req2, timeout=5)
        raise AssertionError("缺失 CSRF Token 的写请求不应成功")
    except urllib.error.HTTPError as err:
        body = json.loads(err.read().decode("utf-8"))
        assert err.code == 403 and body["error"]["code"] == "CSRF_INVALID", (err.code, body)
        results["missingCsrfBlocked"] = f"HTTP {err.code} ({body['error']['code']})"

    return results


async def get_sid_hash(context) -> str:
    cookies = await context.cookies()
    sid = next((c["value"] for c in cookies if c["name"].endswith("heji_sid")), "")
    return sha256_short(sid) if sid else ""


async def wait_animations(locator):
    await locator.evaluate("el => Promise.all(el.getAnimations({ subtree: true }).map(a => a.finished.catch(() => {})))")


async def register_user(context, page, origin: str, nickname: str, email: str, password: str) -> dict:
    await page.goto(origin + "/register", wait_until="networkidle")
    await expect(page.get_by_role("heading", name="创建你的账号", exact=True)).to_be_visible()
    anon_sid_hash = await get_sid_hash(context)
    await page.get_by_label("昵称", exact=True).fill(nickname)
    await page.get_by_label("邮箱", exact=True).fill(email)
    await page.get_by_label("密码", exact=True).fill(password)
    async with page.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path == "/api/v1/auth/register") as resp_info:
        await page.get_by_role("button", name="注册并登录", exact=True).click()
    resp = await resp_info.value
    assert resp.status == 201, f"注册失败: HTTP {resp.status}"
    await expect(page).to_have_url(re.compile(r"/books$"))
    authed_sid_hash = await get_sid_hash(context)
    assert authed_sid_hash and authed_sid_hash != anon_sid_hash, "注册后会话 Cookie 未发生轮换"
    return {"registered": True, "sessionRotated": True}


async def relogin_user(context, page, origin: str, email: str, password: str) -> dict:
    before_logout_hash = await get_sid_hash(context)
    await page.locator(".account-trigger").click()
    await page.locator(".account-menu-signout").click()
    await expect(page).to_have_url(re.compile(r"/login$"))
    await page.get_by_label("邮箱", exact=True).fill(email)
    await page.get_by_label("密码", exact=True).fill(password)
    async with page.expect_response(lambda r: r.request.method == "POST" and urlsplit(r.url).path == "/api/v1/auth/login") as resp_info:
        await page.get_by_role("button", name="登录", exact=True).click()
    resp = await resp_info.value
    assert resp.status == 200, f"登录失败: HTTP {resp.status}"
    await expect(page).to_have_url(re.compile(r"/books$"))
    after_login_hash = await get_sid_hash(context)
    assert after_login_hash and after_login_hash != before_logout_hash, "重新登录后会话 Cookie 未轮换"
    return {"reloggedIn": True, "sessionRotated": True}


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


async def run_e2e(web_origin: str, api_origin: str) -> dict:
    run_tag = f"{int(time.time())}-{secrets.token_hex(3)}"
    email_a = f"e2e-a-{run_tag}@example.invalid"
    email_b = f"e2e-b-{run_tag}@example.invalid"
    pwd_a = "HejiE2E-" + secrets.token_hex(8)
    pwd_b = "HejiE2E-" + secrets.token_hex(8)
    name_a = f"林清A-{run_tag[-4:]}"
    name_b = f"许宁B-{run_tag[-4:]}"
    book_name = f"UI3真库联调-{run_tag[-6:]}"

    summary = {
        "scope": "UI 3.0 真实前端 (5174) + 真实本地 API (3001) + 真实 MySQL (heji_dev)",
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
        page_a_errors: list[str] = []
        page_b_errors: list[str] = []
        page_a.on("pageerror", lambda err: page_a_errors.append(type(err).__name__))
        page_b.on("pageerror", lambda err: page_b_errors.append(type(err).__name__))

        try:
            # 2) 注册、注销重登与会话轮换
            reg_a = await register_user(ctx_a, page_a, web_origin, name_a, email_a, pwd_a)
            relog_a = await relogin_user(ctx_a, page_a, web_origin, email_a, pwd_a)
            reg_b = await register_user(ctx_b, page_b, web_origin, name_b, email_b, pwd_b)
            summary["checks"]["2_auth_session_rotation"] = {
                "accountA": {**reg_a, **relog_a},
                "accountB": reg_b,
            }
            print("PASS 2. Register, re-login & session cookie rotation", flush=True)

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

            # 4) UI 3.0 记账 (100.01 元尾差) + 真实 /ws 实时失效刷新且保留草稿
            await switch_tab(page_b, "开销明细")
            await expect(page_b.locator(".topbar-sync")).to_contain_text("已同步")
            await page_b.locator(".date-filter-toggle").click()
            draft_date_b = page_b.get_by_label("开始日期", exact=True)
            await draft_date_b.fill("2026-12-01")

            await switch_tab(page_a, "开销明细")
            await expect(page_a.locator(".topbar-sync")).to_contain_text("已同步")
            _, status_create, create_payload = await open_modal_and_save_expense(page_a, "100.01", "真实联调晚餐", 201)
            created_expense_id = create_payload["data"]["id"]
            shares = create_payload["data"]["shares"]
            share_fens = sorted(int(s["amountFen"]) for s in shares)
            assert share_fens == [5000, 5001], f"100.01 两人均分尾差不符: {shares}"
            await expect(page_a.locator(".expense-rows > li").first).to_contain_text("真实联调晚餐")
            await expect(page_a.locator(".expense-rows > li").first).to_contain_text("¥100.01")

            # 账号 B 不手动刷新，验证通过真实 /ws BOOK_CHANGED 自动补查刷新并保留日期筛选草稿
            await expect(page_b.locator(".expense-rows > li").first).to_contain_text("真实联调晚餐", timeout=10000)
            await expect(page_b.locator(".expense-rows > li").first).to_contain_text("¥100.01")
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
                async with page_a.expect_response(lambda r: r.request.method == "PATCH" and r.url.endswith(created_expense_id)) as p1:
                    await drawer_a1.get_by_role("button", name="保存修改", exact=True).click()
                assert (await p1.value).status == 200
                await expect(drawer_a1).to_be_hidden()

                # 等待 A2 经 /ws 刷新背景列表后，确认抽屉内未提交草稿未被覆盖，且用旧 ETag 提交返回真实 412
                await expect(page_a2.locator(".expense-rows > li").first).to_contain_text("真实联调晚餐-版本2", timeout=10000)
                await expect(drawer_a2.get_by_label("用途与备注", exact=True)).to_have_value("A2并发冲突草稿")
                async with page_a2.expect_response(lambda r: r.request.method == "PATCH" and r.url.endswith(created_expense_id)) as p2:
                    await drawer_a2.get_by_role("button", name="保存修改", exact=True).click()
                resp_412 = await p2.value
                body_412 = await resp_412.json()
                assert resp_412.status == 412 and body_412["error"]["code"] == "ETAG_MISMATCH", (resp_412.status, body_412)
                await expect(drawer_a2.get_by_role("alert")).to_contain_text("当前输入已保留")
                await expect(drawer_a2.get_by_label("用途与备注", exact=True)).to_have_value("A2并发冲突草稿")

                # A2 点击「保留输入，读取最新版本」恢复并再次保存成功
                await drawer_a2.get_by_role("button", name="保留输入，读取最新版本", exact=True).click()
                await expect(drawer_a2.get_by_role("status")).to_contain_text("已读取最新记录")
                await expect(drawer_a2.get_by_label("用途与备注", exact=True)).to_have_value("A2并发冲突草稿")
                async with page_a2.expect_response(lambda r: r.request.method == "PATCH" and r.url.endswith(created_expense_id)) as p3:
                    await drawer_a2.get_by_role("button", name="保存修改", exact=True).click()
                assert (await p3.value).status == 200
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
            assert filled_amount in ("50.00", "50.01"), f"建议回填金额异常: {filled_amount}"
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
            theme_titles = {"b": "云白", "c": "晴日橙", "d": "曜石黑"}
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
                "switchedOrder": ["a", "b", "c", "d"],
                "draftPreservedAcrossThemes": True,
                "darkColorSchemeAfterReload": True,
            }
            print("PASS 8. Four themes switch without losing draft & reload restore", flush=True)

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
    for url in (args.web_origin, args.api_origin):
        assert urlsplit(url).hostname in ("127.0.0.1", "localhost"), f"仅允许本机地址: {url}"
    result = asyncio.run(run_e2e(args.web_origin.rstrip("/"), args.api_origin.rstrip("/")))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
