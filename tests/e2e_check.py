"""Headless-browser smoke test (needs `pip install playwright` + chromium).
Usage: python tests/e2e_check.py [screenshot_dir]"""
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SHOTS = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/kg_shots")
SHOTS.mkdir(parents=True, exist_ok=True)
PORT = 8791


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        check.failed = True
check.failed = False


server = subprocess.Popen([sys.executable, "-m", "kgraph", "serve", str(ROOT / "kgraph" / "example_notes"), "--port", str(PORT)], cwd=ROOT,
                          stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
try:
    time.sleep(1.0)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{PORT}/")
        page.wait_for_selector("g.node")
        page.wait_for_timeout(600)

        n_nodes = page.locator("g.node").count()
        check(n_nodes == 27, f"27 nodes rendered (24 notes + 3 unresolved) -> {n_nodes}")
        check(page.locator("line.edge.link").count() > 30, "link edges drawn")
        check(page.locator("line.edge.mention").count() > 0, "mention edges drawn")
        page.screenshot(path=str(SHOTS / "1_overview.png"))

        # search
        page.fill("#q", "replay sleep")
        page.wait_for_selector("#results li[data-id]")
        first = page.locator("#results li").first.get_attribute("data-id")
        check(first == "concepts/memory-consolidation", f"search ranks memory-consolidation first -> {first}")
        check(page.locator("g.node.match").count() >= 2, "matching nodes highlighted")
        check(page.locator("#results mark").count() > 0, "snippet highlighting present")
        page.screenshot(path=str(SHOTS / "2_search.png"))
        page.keyboard.press("Enter")
        page.wait_for_selector("#detail header h1")
        check("Memory Consolidation" in page.inner_text("#detail header h1"), "Enter opens top result")
        check(page.locator("#detail a.wl").count() > 0, "wikilinks rendered clickable in note body")
        check(page.locator("#detail h3.sec", has_text="Suggested links").count() == 1, "suggested links section")
        page.screenshot(path=str(SHOTS / "3_detail.png"))

        # follow a wikilink inside the note
        page.locator("#detail .body a.wl:not(.ghost)").first.click()
        page.wait_for_timeout(400)
        check(page.locator("#detail header h1").inner_text() != "Memory Consolidation", "wikilink navigates to another note")

        # clear search, then tag filter
        page.fill("#q", "")
        page.wait_for_timeout(300)
        page.locator("#taglist .chip[data-tag='electrophysiology']").click()
        page.wait_for_timeout(300)
        n = page.locator("g.node").count()
        check(0 < n <= 6, f"tag filter narrows graph -> {n} nodes")
        page.screenshot(path=str(SHOTS / "4_tag_filter.png"))
        page.click("#tags-clear")

        # edge-type toggle + ghost toggle
        before = page.locator("line.edge").count()
        page.uncheck("#f-link")
        page.wait_for_timeout(200)
        check(page.locator("line.edge.link").count() == 0 and page.locator("line.edge").count() < before, "edge-type toggle works")
        page.check("#f-link")
        page.uncheck("#f-ghost")
        page.wait_for_timeout(200)
        check(page.locator("g.node.ghost").count() == 0, "ghost toggle hides unresolved nodes")
        page.check("#f-ghost")

        # orphan + min-degree
        page.uncheck("#f-orphans")
        page.wait_for_timeout(200)
        check(page.locator("g.node").count() == 26, "hiding isolated notes removes the orphan")
        page.check("#f-orphans")

        # focus mode
        page.locator("g.node", has_text="Hebbian Learning").first.click()
        page.select_option("#f-depth", "1")
        page.wait_for_timeout(500)
        n = page.locator("g.node").count()
        check(3 < n < 20, f"1-hop focus shows ego network -> {n} nodes")
        page.screenshot(path=str(SHOTS / "5_focus.png"))
        page.select_option("#f-depth", "0")
        page.keyboard.press("Escape")

        # community filter
        page.locator("#commlist [data-comm]").nth(1).click()
        page.wait_for_timeout(300)
        n = page.locator("g.node").count()
        check(0 < n < 27, f"community filter narrows graph -> {n}")
        page.click("#comm-clear")

        # deep link + rescan
        page.goto(f"http://127.0.0.1:{PORT}/#n=concepts%2Fdopamine")
        page.wait_for_selector("#detail header h1")
        check(page.inner_text("#detail header h1") == "Dopamine", "deep link opens note")
        page.click("#btn-reload")
        page.wait_for_timeout(500)

        check(not errors, f"no console/page errors {errors[:3]}")
        b.close()
finally:
    server.terminate()
sys.exit(1 if check.failed else 0)
