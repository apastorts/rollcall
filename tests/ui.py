"""Use the interface in a real browser, in demo mode. Needs: pip install playwright && playwright install chromium"""
import os
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
URL = "http://127.0.0.1:8793/"
problems = []


def watch(page):
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)


server = subprocess.Popen([sys.executable, "-u", os.path.join(ROOT, "rollcall.py"), "--demo", "--no-browser", "--port", "8793"], stdout=subprocess.PIPE)
server.stdout.readline()  # printed once it is listening
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROME"))
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        watch(page)
        page.goto(URL)
        expect(page.locator("#summary")).to_have_text("23 devices on your network, checked just now.", timeout=30000)
        expect(page.locator(".row")).to_have_count(23)
        expect(page.locator(".cell.on")).to_have_count(23)

        page.click(".cell[data-ip='192.168.1.199']")
        expect(page.locator(".detail h2")).to_have_text("ubuntu-server")
        page.click("text=Rename")
        page.fill(".edit input", "<b>Home</b> server")
        page.click(".edit >> text=Save")
        expect(page.locator(".detail h2")).to_have_text("<b>Home</b> server")  # shown as text, never as HTML
        page.keyboard.press("Escape")
        expect(page.locator("#detail")).to_be_hidden()

        page.fill("#search", "554")
        expect(page.locator(".row")).to_have_count(3)
        page.fill("#search", "")
        page.click("[data-id=printers]")
        expect(page.locator(".row")).to_have_count(1)

        page.click("[data-id=all]")
        page.select_option("#sort", "mac")
        expect(page.locator(".row .mac").first).to_have_text("00:11:32:8c:3f:12")
        page.click("#pin")
        page.mouse.move(700, 800)
        page.mouse.wheel(0, 900)
        page.wait_for_timeout(400)
        assert page.evaluate("() => scrollY > 100 && document.getElementById('field').getBoundingClientRect().top === 0"), "the top is not pinned"
        page.click("#map")
        expect(page.locator("#board")).to_be_hidden()
        page.reload()
        expect(page.locator("#board")).to_be_hidden()  # both choices are remembered
        expect(page.locator("#pin")).to_have_attribute("aria-pressed", "true")
        page.click("#range")
        page.fill("#to", "192.168.1.999")
        page.click("#scope-form >> text=/^Scan$/")
        expect(page.locator("#scope-wrong")).to_be_visible()
        assert len(problems) == 1 and "400" in problems.pop(), problems  # the browser logs the refusal
        page.fill("#from", "192.168.1.40")
        page.fill("#to", "192.168.1.70")
        page.click("#scope-form >> text=/^Scan$/")
        expect(page.locator("#summary")).to_have_text("7 devices in this range, checked just now.", timeout=30000)
        page.click("#range")
        page.click("[data-kind=subnet]")
        page.fill("#subnet", "192.168.20.0")
        page.click("#scope-form >> text=/^Scan$/")
        expect(page.locator("#empty h2")).to_have_text("Nothing answered", timeout=30000)
        expect(page.locator("#network")).to_have_value("192.168.20.0/24")
        page.click("#range")
        page.locator("#saved button[aria-label^=Remove]").first.click()
        expect(page.locator("#saved li")).to_have_count(1)
        page.keyboard.press("Escape")

        phone = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True).new_page()
        watch(phone)
        phone.goto(URL)
        expect(phone.locator(".row")).to_have_count(23)
        assert phone.evaluate("() => document.documentElement.scrollWidth") <= 390, "the page is wider than a phone"
        phone.locator(".row button").first.click()
        expect(phone.locator("#detail")).to_be_visible()
        phone.click("text=Rename")
        sizes = phone.evaluate("() => [...document.querySelectorAll('input, select')].map((e) => parseFloat(getComputedStyle(e).fontSize))")
        assert min(sizes) >= 16, "an iPhone zooms in on small text boxes: %s" % sizes

        # an open folding iPhone shows the list and the details side by side; turned, the details slide over
        for width, height, beside in ((951, 669, True), (669, 951, False)):
            fold = browser.new_page(viewport={"width": width, "height": height})
            watch(fold)
            fold.goto(URL)
            fold.locator(".row button").first.click()
            expect(fold.locator("#detail")).to_be_visible()
            assert fold.evaluate("() => document.documentElement.scrollWidth") <= width, "the page is wider than the screen"
            assert fold.locator("#scrim").is_visible() != beside
        browser.close()
finally:
    server.kill()
assert not problems, problems
print("The interface works")
