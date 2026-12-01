# T11 Mobile Book Navigation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the five-slot mobile book navigation available in both A and B interface styles while keeping the full balance summary confined to the overview.

**Architecture:** Reuse `BookView.vue`, its query-parameter navigation, the existing mobile nav markup and the `appearance-ui.py` mock API/WS browser harness. The fix only removes B's mobile CSS overrides that re-enable the horizontal tabs and hide the mobile nav; no balance component or financial behavior changes are needed.

**Tech Stack:** Vue 3, TypeScript, CSS, Python 3 with the already-installed Playwright package, Node.js test/typecheck/build scripts.

---

### Task 1: Add an isolated failing regression

**Files:**
- Create: `tests/web/mobile-book-navigation-ui.py`
- Read: `tests/web/appearance-ui.py`
- Read: `apps/web/src/views/BookView.vue`
- Read: `apps/web/src/components/OverviewPanel.vue`

- [ ] **Step 1: Create the isolated regression runner**

Use the existing mock harness. The runner creates no evidence files and never calls API mutation endpoints.

```python
import argparse
import asyncio
import importlib.util
import re
from pathlib import Path

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "appearance_baseline", Path(__file__).with_name("appearance-ui.py")
)
baseline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(baseline)
BOOK = baseline.BOOK

async def check_nav(browser, origin, interface, width, tab="overview", mode="normal"):
    context, page, api = await baseline.new_page(browser, origin, mode=mode)
    try:
        await baseline.visit_book(page, origin, tab)
        await baseline.choose(page, interface)
        await page.set_viewport_size({"width": width, "height": 844})
        mobile = width <= 700
        nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
        tabs = page.get_by_role("navigation", name="账本导航", exact=True)
        if mobile:
            await expect(nav).to_be_visible()
            await expect(tabs).to_be_hidden()
            await expect(nav.get_by_role("button")).to_have_count(5)
            nav_height = (await nav.bounding_box())["height"]
            bottom_padding = await page.locator(".book-content").evaluate(
                "element => parseFloat(getComputedStyle(element).paddingBottom)"
            )
            assert bottom_padding >= nav_height
        else:
            await expect(nav).to_be_hidden()
            await expect(tabs).to_be_visible()
        await baseline.no_overflow(page, f"{interface}/{width}/{tab}/{mode}")
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", default="http://127.0.0.1:5174")
    origin = parser.parse_args().origin.rstrip("/")
    assert origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:")
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            for interface in ("a", "b"):
                for width in (1440, 390, 360):
                    await check_nav(browser, origin, interface, width)
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 2: Run the test against the current UI and verify RED**

Run: `python -X utf8 tests/web/mobile-book-navigation-ui.py --origin http://127.0.0.1:5182`

Expected: A passes; B at 390px fails because `手机快捷导航` is hidden while `账本导航` remains visible. If Vite is not already listening, start only the web workspace with `npm run dev:web`; the test intercepts all `/api` requests and closes WebSocket connections. Do not start the API or database.

### Task 2: Align B mobile CSS with the agreed navigation

**Files:**
- Modify: `apps/web/src/appearance.css`

- [ ] **Step 1: Remove the B-only mobile navigation overrides**

Inside the existing `@media(max-width:760px)` block, remove `display:flex` from B's `.book-tabs` rule, remove the rule that sets `.mobile-book-nav` to `display:none`, and remove the B `.book-content { padding-bottom:0; }` override. Keep B's other mobile typography and visual rules. The base mobile rules in `m3.css` then own navigation visibility and reserve enough content space for the fixed bar at widths up to 700px.

- [ ] **Step 2: Rerun the focused regression**

Run: `python -X utf8 tests/web/mobile-book-navigation-ui.py --origin http://127.0.0.1:5182`

Expected: A and B both show five mobile items at 360px and 390px; the content bottom padding is at least the fixed nav height; both show desktop tabs and hide the mobile nav at 1440px; every checked viewport has no horizontal overflow; mock API reports no mutation, external request, or page error.

### Task 3: Extend route and state coverage

**Files:**
- Modify: `tests/web/mobile-book-navigation-ui.py`

- [ ] **Step 1: Verify route and overview-balance states**

For each A/B viewport, verify the normal route and overview-only balance. Add the following to the runner:

```python
async def check_routes(browser, origin, interface):
    context, page, api = await baseline.new_page(browser, origin)
    try:
        await page.set_viewport_size({"width": 390, "height": 844})
        await baseline.visit_book(page, origin, "overview")
        await baseline.choose(page, interface)
        nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
        await expect(page.locator(".ledger-overview")).to_be_visible()
        await expect(nav.get_by_role("button", name="结算", exact=False)).to_contain_text("1")
        await nav.get_by_role("button", name="结算", exact=False).click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=settlement(?:&|$)"))
        await expect(nav.locator("[aria-current='page']")).to_have_text(re.compile("结算"))
        await expect(page.locator(".ledger-overview")).to_have_count(0)
        await nav.get_by_role("button", name="总览").click()
        await expect(page.locator(".ledger-overview")).to_be_visible()
        await nav.get_by_role("button", name="更多").click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=more(?:&|$)"))
        await page.get_by_role("button", name=re.compile("统计分析")).click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=reports(?:&|$)"))
        await expect(nav.locator("button[aria-current='page']")).to_have_text("更多")
        await nav.get_by_role("button", name="更多").click()
        await page.get_by_role("button", name=re.compile("成员与记录")).click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=members(?:&|$)"))
        await expect(nav.locator("button[aria-current='page']")).to_have_text("更多")
        await nav.get_by_role("button", name=re.compile("记一笔")).click()
        await expect(page).to_have_url(re.compile(r"[?&]tab=expenses(?:&|$)"))
        await expect(page.locator('section[aria-label="开销录入表单"]')).to_be_visible()
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

async def check_empty_and_archived(browser, origin):
    context, page, api = await baseline.new_page(browser, origin, mode="empty")
    try:
        await page.goto(origin + "/books/" + BOOK, wait_until="networkidle")
        await baseline.choose(page, "b")
        await page.set_viewport_size({"width": 390, "height": 844})
        await expect(page.get_by_text("暂时没有共同开销", exact=True)).to_be_visible()
        await expect(page.get_by_text("已结清", exact=True)).to_have_count(0)
        nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
        await expect(nav.get_by_text("1", exact=True)).to_have_count(0)
        baseline.assert_isolated(api, page)
    finally:
        await context.close()

    context, page, api = await baseline.new_page(browser, origin)
    try:
        api.data["book"]["isArchived"] = True
        await page.goto(origin + "/books/" + BOOK, wait_until="networkidle")
        await baseline.choose(page, "b")
        await page.set_viewport_size({"width": 390, "height": 844})
        nav = page.get_by_role("navigation", name="手机快捷导航", exact=True)
        await expect(nav.get_by_role("button")).to_have_count(4)
        await expect(nav.get_by_role("button", name=re.compile("记一笔"))).to_have_count(0)
        baseline.assert_isolated(api, page)
    finally:
        await context.close()
```

For the error fixture, navigate to the same book with `mode="error"`, assert `role="alert"` contains “模拟账本暂不可用”, click “重新加载”, assert the alert remains and `baseline.assert_isolated(api, page)` holds.

```python
async def check_error(browser, origin):
    context, page, api = await baseline.new_page(browser, origin, mode="error")
    try:
        await page.goto(origin + "/books/" + BOOK, wait_until="networkidle")
        alert = page.get_by_role("alert")
        await expect(alert).to_contain_text("模拟账本暂不可用")
        await page.get_by_role("button", name="重新加载").click()
        await expect(alert).to_contain_text("模拟账本暂不可用")
        baseline.assert_isolated(api, page)
    finally:
        await context.close()
```

- [ ] **Step 2: Run all isolation states**

Run: `python -X utf8 tests/web/mobile-book-navigation-ui.py --origin http://127.0.0.1:5182`

Expected: all route/state assertions pass with zero non-GET API calls and zero unmocked/external requests. Call `check_routes` for both `a` and `b`, then `check_empty_and_archived` and the error case from `main()` before closing Chromium.

### Task 4: Run project checks and request independent review

**Files:**
- Verify: `tests/web/mobile-book-navigation-ui.py`
- Verify: `apps/web/src/appearance.css`
- Verify: `docs/TASKS.md`

- [ ] **Step 1: Run the required project checks**

Run: `npm test`

Expected: exit code 0 and no failed tests.

Run: `npm run typecheck`

Expected: exit code 0 for API and web TypeScript checks.

Run: `npm run build`

Expected: exit code 0 for typecheck and Vite production build.

- [ ] **Step 2: Review only T11's scoped increment**

Record the T11 starting file hashes before implementation. Ask an independent read-only Reviewer to compare the final CSS/test increment with that snapshot, using `.agents/skills/strict-review/SKILL.md`; explicitly exclude unrelated pre-existing worktree files. Do not stage or commit pre-existing user changes.

- [ ] **Step 3: Update the T11 record**

Record the focused browser command, npm commands and actual results, Reviewer conclusion, changed files and any remaining limitations in `docs/TASKS.md`. Keep T11 `进行中` or `待审查` unless every Done When item is supported by evidence and review has no P0/P1.
