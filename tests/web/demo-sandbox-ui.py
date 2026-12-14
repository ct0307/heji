"""T34 演示沙盒隔离 UI 回归：仅访问本地 Vue，所有 API/WS 均隔离模拟。"""
import argparse
import asyncio
import importlib.util
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect

SPEC = importlib.util.spec_from_file_location(
    "appearance_baseline", Path(__file__).with_name("appearance-ui.py")
)
baseline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(baseline)
BOOK = baseline.BOOK
USER = baseline.USER


class DemoMockApi(baseline.MockApi):
    def __init__(self, origin, *, demo_enabled=True, demo_status=201):
        super().__init__(origin, mode="normal")
        self.demo_enabled = demo_enabled
        self.demo_status = demo_status
        self.logged_in = False

    async def route(self, route):
        request = route.request
        parsed = urlsplit(request.url)
        if parsed.path.startswith("/api/"):
            path = parsed.path.removeprefix("/api/v1")
            method = request.method
            self.requests.append(dict(method=method, path=path))
            if method == "GET" and path == "/auth/csrf":
                await route.fulfill(
                    status=200,
                    json={"data": {"csrfToken": "mock-csrf-only", "demoEnabled": self.demo_enabled}},
                )
                return
            if method == "GET" and path == "/auth/me":
                if not self.logged_in:
                    await route.fulfill(
                        status=401,
                        json={"error": {"code": "AUTH_REQUIRED", "message": "请先登录", "requestId": "req-1"}},
                    )
                    return
                await route.fulfill(
                    status=200,
                    json={
                        "data": {
                            "id": USER,
                            "email": "demo-abcd@demo.heji.invalid",
                            "displayName": "林小合（体验者）",
                        }
                    },
                )
                return
            if method == "POST" and path == "/auth/demo":
                if self.demo_status == 429:
                    await route.fulfill(
                        status=429,
                        json={"error": {"code": "RATE_LIMITED", "message": "尝试次数较多，请稍后再试", "requestId": "req-2"}},
                    )
                    return
                self.logged_in = True
                await route.fulfill(
                    status=201,
                    json={
                        "data": {
                            "user": {
                                "id": USER,
                                "email": "demo-abcd@demo.heji.invalid",
                                "displayName": "林小合（体验者）",
                            },
                            "book": self.data["book"],
                            "csrfToken": "mock-csrf-demo",
                        }
                    },
                )
                return
        await super().route(route)


async def open_demo_page(browser, origin, *, demo_enabled=True, demo_status=201):
    context = await browser.new_context(viewport={"width": 1440, "height": 900}, service_workers="block")
    context.set_default_timeout(baseline.TIMEOUT)
    api = DemoMockApi(origin, demo_enabled=demo_enabled, demo_status=demo_status)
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
            # 1. demoEnabled=false 时登录页隐藏体验入口
            ctx, page, api = await open_demo_page(browser, origin, demo_enabled=False)
            try:
                await page.goto(f"{origin}/login", wait_until="networkidle")
                await expect(page.get_by_role("button", name="一键体验演示账本")).to_have_count(0)
                baseline.assert_isolated(api, page)
            finally:
                await ctx.close()

            # 2. demoEnabled=true 时四主题 × 1440/390/360 登录页显示且无溢出，注册页隐藏
            for theme in ("a", "b", "c", "d"):
                for width in (1440, 390, 360):
                    ctx, page, api = await open_demo_page(browser, origin, demo_enabled=True)
                    try:
                        await page.set_viewport_size({"width": width, "height": 844})
                        await page.goto(f"{origin}/login", wait_until="networkidle")
                        await baseline.choose(page, theme)
                        btn = page.get_by_role("button", name="一键体验演示账本")
                        await expect(btn).to_be_visible()
                        await baseline.no_overflow(page, f"demo-login-{theme}-{width}")
                        await page.get_by_role("link", name="创建账号").click()
                        await expect(page.get_by_role("button", name="一键体验演示账本")).to_have_count(0)
                        baseline.assert_isolated(api, page)
                    finally:
                        await ctx.close()

            # 3. 429 限流错误提示可读且不跳转
            ctx, page, api = await open_demo_page(browser, origin, demo_enabled=True, demo_status=429)
            try:
                await page.goto(f"{origin}/login", wait_until="networkidle")
                await page.get_by_role("button", name="一键体验演示账本").click()
                await expect(page.get_by_role("alert").filter(has_text="尝试次数较多")).to_be_visible()
                await expect(page).to_have_url(f"{origin}/login")
            finally:
                await ctx.close()

            # 4. 点击「一键体验演示账本」直达演示账本并展示体验模式提示条
            for width in (1440, 390, 360):
                ctx, page, api = await open_demo_page(browser, origin, demo_enabled=True, demo_status=201)
                try:
                    await page.set_viewport_size({"width": width, "height": 844})
                    await page.goto(f"{origin}/login", wait_until="networkidle")
                    await page.get_by_role("button", name="一键体验演示账本").click()
                    await expect(page).to_have_url(f"{origin}/books/{BOOK}")
                    banner = page.locator(".demo-mode-banner")
                    await expect(banner).to_be_visible()
                    await expect(banner).to_contain_text("体验模式")
                    await expect(banner).to_contain_text("2 小时后自动清理")
                    await baseline.no_overflow(page, f"demo-book-{width}")
                    assert api.mutations() == [{"method": "POST", "path": "/auth/demo"}]
                    baseline.assert_isolated(api, page, mutations=1)
                finally:
                    await ctx.close()
        finally:
            await browser.close()
    print("DEMO_SANDBOX_UI_PASS")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", default="http://127.0.0.1:5174")
    args = parser.parse_args()
    asyncio.run(run_suite(args.origin))


if __name__ == "__main__":
    main()
