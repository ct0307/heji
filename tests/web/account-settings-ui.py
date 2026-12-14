"""T35 账号设置（改昵称与改密码）隔离 UI 回归；仅访问本地 Vue。"""
import argparse
import asyncio
import importlib.util
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect

SPEC = importlib.util.spec_from_file_location(
    "appearance_baseline", Path(__file__).with_name("appearance-ui.py")
)
baseline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(baseline)
USER = baseline.USER


class AccountMockApi(baseline.MockApi):
    def __init__(self, origin, *, demo_user=False):
        super().__init__(origin, mode="normal")
        self.demo_user = demo_user
        self.display_name = "模拟界面用户"
        self.csrf_token = "mock-csrf-v1"
        self.password_calls = []
        self.name_calls = []

    async def route(self, route):
        request = route.request
        parsed = urlsplit(request.url)
        if parsed.path.startswith("/api/"):
            path = parsed.path.removeprefix("/api/v1")
            method = request.method
            self.requests.append(dict(method=method, path=path))
            if method == "GET" and path == "/auth/csrf":
                await route.fulfill(status=200, json={"data": {"csrfToken": self.csrf_token}})
                return
            if method == "GET" and path == "/auth/me":
                email = "demo-user@demo.heji.invalid" if self.demo_user else "mock@example.invalid"
                await route.fulfill(
                    status=200,
                    json={"data": {"id": USER, "email": email, "displayName": self.display_name}},
                )
                return
            if method == "PATCH" and path == "/auth/me":
                payload = json.loads(request.post_data or "{}")
                self.name_calls.append(dict(payload=payload, csrf=request.headers.get("x-csrf-token")))
                self.display_name = payload["displayName"]
                await route.fulfill(
                    status=200,
                    json={"data": {"id": USER, "email": "mock@example.invalid", "displayName": self.display_name}},
                )
                return
            if method == "POST" and path == "/auth/password":
                payload = json.loads(request.post_data or "{}")
                self.password_calls.append(dict(payload=payload, csrf=request.headers.get("x-csrf-token")))
                if payload.get("currentPassword") != "OldStrongPass!2026":
                    await route.fulfill(
                        status=403,
                        json={"error": {"code": "INVALID_CURRENT_PASSWORD", "message": "原密码不正确", "requestId": "req-err"}},
                    )
                    return
                self.csrf_token = "mock-csrf-rotated"
                await route.fulfill(status=200, json={"data": {"csrfToken": self.csrf_token}})
                return
        await super().route(route)


async def open_account_page(browser, origin, *, demo_user=False):
    context = await browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
    context.set_default_timeout(baseline.TIMEOUT)
    api = AccountMockApi(origin, demo_user=demo_user)
    await context.route("**/*", api.route)
    await context.route_web_socket("**/*", lambda socket: socket.close())
    page = await context.new_page()
    page.ui_errors = []
    page.on("pageerror", lambda error: page.ui_errors.append(str(error)))
    return context, page, api


async def run_suite(origin):
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        try:
            # 1. 四主题 × 1440/390/360 键盘菜单、弹窗布局、改昵称与改密轮换 CSRF
            for theme in ("a", "b", "c", "d"):
                for width in (1440, 390, 360):
                    ctx, page, api = await open_account_page(browser, origin)
                    try:
                        await page.set_viewport_size({"width": width, "height": 844})
                        await baseline.visit_book(page, origin, "overview")
                        await baseline.choose(page, theme)

                        trigger = page.locator("button.account-trigger")
                        await trigger.focus()
                        await page.keyboard.press("Enter")
                        menu = page.locator(".account-menu")
                        await expect(menu).to_be_visible()

                        # Escape 关闭并恢复焦点到头像触发器
                        await page.keyboard.press("Escape")
                        await expect(menu).to_have_count(0)
                        await expect(trigger).to_be_focused()

                        # 重新打开进入账号设置弹窗
                        await page.keyboard.press("Enter")
                        await page.get_by_role("button", name="账号设置").click()
                        dialog = page.get_by_role("dialog", name="账号设置")
                        await expect(dialog).to_be_visible()
                        await baseline.no_overflow(page, f"account-modal-{theme}-{width}")

                        # 修改昵称（只在首个组合做全链路改密，避免重复耗时）
                        await dialog.get_by_label("显示昵称（1–40 字）").fill("  新名字林合  ")
                        await dialog.get_by_role("button", name="保存昵称").click()
                        await expect(page.locator(".toast-item", has_text="昵称已更新")).to_be_visible()
                        await expect(page.locator("button.account-trigger")).to_have_attribute("aria-label", "账号菜单：新名字林合")

                        if theme == "a" and width == 1440:
                            # 两次密码不一致：客户端拦截，不发请求
                            await dialog.get_by_label("原密码").fill("OldStrongPass!2026")
                            await dialog.get_by_label("新密码（至少 10 个字符）").fill("NewStrongPass!2026")
                            await dialog.get_by_label("确认新密码").fill("MismatchPass!2026")
                            await dialog.get_by_role("button", name="更新密码").click()
                            await expect(dialog.get_by_role("alert")).to_contain_text("不一致")
                            assert len(api.password_calls) == 0

                            # 原密码错误 403：保持弹窗并提示错误
                            await dialog.get_by_label("原密码").fill("WrongOldPass!2026")
                            await dialog.get_by_label("确认新密码").fill("NewStrongPass!2026")
                            await dialog.get_by_role("button", name="更新密码").click()
                            await expect(dialog.get_by_role("alert")).to_contain_text("原密码不正确")
                            await expect(dialog).to_be_visible()

                            # 正确更新密码并验证 CSRF 轮换：关闭后再次保存昵称应携带新 CSRF
                            await dialog.get_by_label("原密码").fill("OldStrongPass!2026")
                            await dialog.get_by_role("button", name="更新密码").click()
                            await expect(dialog).to_have_count(0)
                            await expect(page.locator(".toast-item", has_text="密码已更新")).to_be_visible()
                            await expect(trigger).to_be_focused()

                            await trigger.click()
                            await page.get_by_role("button", name="账号设置").click()
                            await dialog.get_by_label("显示昵称（1–40 字）").fill("轮换后昵称")
                            async with page.expect_response(lambda r: r.request.method == "PATCH" and r.url.endswith("/api/v1/auth/me")) as patch_resp:
                                await dialog.get_by_role("button", name="保存昵称").click()
                            assert (await patch_resp.value).status == 200
                            assert api.name_calls[-1]["csrf"] == "mock-csrf-rotated"
                        else:
                            await page.keyboard.press("Escape")
                            await expect(dialog).to_have_count(0)
                    finally:
                        await ctx.close()

            # 2. 体验账号展示禁止改密提示，不渲染改密表单
            ctx, page, api = await open_account_page(browser, origin, demo_user=True)
            try:
                await baseline.visit_book(page, origin, "overview")
                await page.locator("button.account-trigger").click()
                await page.get_by_role("button", name="账号设置").click()
                dialog = page.get_by_role("dialog", name="账号设置")
                await expect(dialog).to_contain_text("体验账号不支持修改密码")
                await expect(dialog.get_by_role("button", name="更新密码")).to_have_count(0)
            finally:
                await ctx.close()
        finally:
            await browser.close()
    print("ACCOUNT_SETTINGS_UI_PASS")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", default="http://127.0.0.1:5174")
    args = parser.parse_args()
    asyncio.run(run_suite(args.origin))


if __name__ == "__main__":
    main()
