"""Run the built UI against a disposable library in Windows Edge (Issue #79)."""

import argparse
from contextlib import contextmanager
from io import BytesIO
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
from unittest.mock import patch

import uvicorn
from PIL import Image
from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def temporary_server():
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise RuntimeError("Build frontend/dist before running this test")
    with TemporaryDirectory(prefix="hamsterbox-79-") as folder, patch.dict(os.environ):
        os.environ.pop("HAMSTERBOX_DB_URL", None)
        os.environ["HAMSTERBOX_DB_PATH"] = str(Path(folder) / "test.db")
        os.environ["HAMSTERBOX_PLUGINS_DIR"] = str(Path(folder) / "plugins")
        os.environ["HAMSTERBOX_COVERS_DIR"] = str(Path(folder) / "covers")
        # The backend resolves its engine on import, after selecting the test library.
        sys.path.insert(0, str(ROOT / "backend"))
        from app.main import app
        from app.db.session import engine

        if Path(engine.url.database).resolve() != Path(folder).resolve() / "test.db":
            raise RuntimeError("Expected a disposable library")
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            for _ in range(100):
                if not worker.is_alive():
                    raise RuntimeError("Temporary API exited during startup")
                if server.started:
                    break
                time.sleep(0.1)
            else:
                raise TimeoutError("Temporary API did not start")
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            sock.close()
            engine.dispose()


def seed(api):
    category = api.get("/api/tag-categories").json()[0]
    tags = [
        api.post("/api/tags", data={"name": name, "category_id": category["id"]}).json()
        for name in ("科幻", "画面")
    ]
    scores = [(7, 8), (6, 10), (10, 7), (10, 10), (None, 9)]
    for index in range(40):
        entry = {"title": f"样本{index:02d}", "type": "book", "description": "长简介。" * 600}
        if index == 0:
            entry = {"title": "样本00", "types": ["game", "audio"]}
        elif index in (1, 2):
            entry["type"] = "game" if index == 1 else "audio"
        created = api.post("/api/entries", data=entry).json()
        if index < len(scores):
            for tag, rating in zip(tags, scores[index]):
                api.put(f"/api/entries/{created['id']}/tags/{tag['id']}", data={"rating": rating})
    for mode, count in (("and", 1), ("or", 3)):
        result = api.get(f"/api/entries?type=game&type=audio&type_mode={mode}&page_size=1").json()
        assert result["total"] == count and len(result["items"]) == 1
        if mode == "and":
            assert result["items"][0]["title"] == "样本00"


def check_ratings(page, output):
    page.locator(".card").filter(has_text="样本00").click()
    row = page.locator(".tag-row").filter(has_text="科幻")
    scale = row.locator(".scale")
    widths = []
    for score in range(1, 11):
        with page.expect_response(lambda r: r.request.method == "PUT" and "/tags/" in r.url) as saved:
            row.get_by_role("button", name=f"{score} 分", exact=True).click()
        assert saved.value.ok and saved.value.json()["rating"] == score
        page.mouse.move(0, 0)
        star = scale.locator(".star").nth((score - 1) // 2)
        clip = "inset(0px 50% 0px 0px)" if score % 2 else "inset(0px)"
        expect(star.locator(".fill")).to_have_css("clip-path", clip)
        if output:
            scale.screenshot(path=output / f"score-{score}.png")
        image = Image.open(BytesIO(star.screenshot())).convert("RGB")
        # Count columns containing gold pixels, excluding the unlit grey star.
        gold = {x for x in range(image.width) for y in range(image.height)
                if image.getpixel((x, y))[0] - image.getpixel((x, y))[2] > 60}
        widths.append(len(gold))
    print("Gold widths (device pixels):", widths)
    for half, full in zip(widths[::2], widths[1::2]):
        assert full > 0 and abs(2 * half - full) <= 2
    row.get_by_role("button", name="10 分", exact=True).click()
    expect(scale).to_contain_text("未评分")
    page.get_by_title("关闭详情").click()


def check_layout(page):
    search = page.get_by_placeholder("搜索标题或简介")
    body = page.locator(".library > .body")
    for layout, selector in (("列表", ".card"), ("图标", ".tile")):
        page.locator(".view-btn").get_by_text(layout, exact=True).click()
        items = page.locator(selector)
        expect(items).to_have_count(40)
        item = items.filter(has_text="样本00")
        before = item.bounding_box()
        assert body.evaluate("el => el.scrollHeight > el.clientHeight")
        gutter = body.evaluate("el => el.offsetWidth - el.clientWidth")
        assert gutter > 0, "Use classic Windows scrollbars for this check"
        search.fill("样本00")
        expect(items).to_have_count(1)
        assert body.evaluate("el => el.scrollHeight <= el.clientHeight")
        after = item.bounding_box()
        print(layout, "gutter", gutter, [(box["width"], box["height"]) for box in (before, after)])
        # Fractional grid tracks can differ by a layout unit when the card changes columns.
        for axis in ("width", "height"):
            assert abs(before[axis] - after[axis]) < 0.5
        search.clear()
        expect(items).to_have_count(40)
    page.reload()
    expect(page.locator(".tile")).to_have_count(40)
    expect(page.locator(".list-pane.expanded")).to_be_visible()
    search.fill("样本")
    expect(page.locator(".heading-title")).to_contain_text("样本")
    body.evaluate("el => el.scrollTop = 160")
    offset = body.evaluate("el => el.scrollTop")
    assert offset > 0
    page.locator(".tile").nth(12).click()
    expect(page.locator(".tile.selected")).to_have_count(1)
    expect(page.locator(".list-pane.expanded")).to_have_count(0)
    selected = page.locator(".tile.selected").get_attribute("title")
    page.get_by_title("列表视图", exact=True).click()
    expect(page.locator(".card.selected")).to_contain_text(selected)
    page.get_by_title("图标视图（封面网格）").click()
    expect(page.locator(".tile.selected")).to_have_attribute("title", selected)
    detail = page.locator(".detail .scroll")
    expect(detail).to_be_visible()
    pane = page.locator(".list-pane")
    width = pane.bounding_box()["width"]
    detail.evaluate("el => el.scrollTop = el.scrollHeight")
    assert detail.evaluate("el => el.scrollTop > 0")
    assert pane.bounding_box()["width"] == width
    page.get_by_title("关闭详情").click()
    expect(page.locator(".list-pane.expanded")).to_be_visible()
    expect(search).to_have_value("样本")
    assert body.evaluate("el => el.scrollTop") == offset


def check_ranges(page):
    page.locator(".category-row").first.click()
    for name in ("科幻", "画面"):
        page.locator(".sidebar .chip").filter(has_text=name).click()
    expect(page.locator(".tile")).to_have_count(5)
    for name, minimum, count in (("科幻", 7, 3), ("画面", 8, 2)):
        tag = page.locator(".tag-filter").filter(has_text=name)
        tag.locator(".range-text").click()
        tag.get_by_label("评分下限").fill(str(minimum))
        expect(page.locator(".tile")).to_have_count(count)
        expect(page.locator(".heading")).to_contain_text(f"共 {count} 个条目")
    assert set(page.locator(".tile").evaluate_all("els => els.map(el => el.title)")) == {"样本00", "样本03"}
    for name, count in (("画面", 3), ("科幻", 5)):
        tag = page.locator(".tag-filter").filter(has_text=name)
        if not tag.get_by_label("评分下限").count():
            tag.locator(".range-text").click()
        tag.get_by_label("评分下限").fill("1")
        expect(page.locator(".tile")).to_have_count(count)

    # Let an older range query finish after the user has already cleared it.
    held = []
    page.route("**/api/entries/*/tags", held.append)
    minimum = page.get_by_label("评分下限")
    with page.expect_request("**/api/entries/*/tags"):
        minimum.fill("7")
    expect(page.locator(".heading")).to_contain_text("加载中")
    minimum.fill("1")
    expect(page.locator(".heading")).to_contain_text("共 5 个条目")
    assert len(held) == 5
    # Removing the route releases the pending requests in Playwright 1.66.
    page.unroute("**/api/entries/*/tags")
    page.wait_for_load_state("networkidle")
    assert all(route.request.response().ok for route in held)
    expect(page.locator(".tile")).to_have_count(5)
    expect(page.locator(".heading")).to_contain_text("共 5 个条目")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with temporary_server() as base, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", args=["--disable-features=OverlayScrollbar"])
        print("Edge", browser.version)
        page = browser.new_page(base_url=base, viewport={"width": 1440, "height": 900},
                                color_scheme="light", device_scale_factor=2)
        page.set_default_timeout(6000)
        seed(playwright.request.new_context(base_url=base, fail_on_status_code=True))
        page.goto("/")
        check_layout(page)
        check_ranges(page)
        page.reload()
        page.get_by_title("列表视图", exact=True).click()
        check_ratings(page, args.screenshots)
        browser.close()
