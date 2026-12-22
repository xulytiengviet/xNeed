"""Real-browser integration checks, executed separately from the Python suite."""
import json
import shutil
from itertools import product
from pathlib import Path

from playwright.sync_api import sync_playwright

from xneed.protocol import handle, PROFILES

BASE = Path(__file__).resolve().parents[1]
EXAMPLE = json.loads((BASE / "examples" / "guard.json").read_text(encoding="utf8"))


def check():
    errors = []
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    with sync_playwright() as session:
        browser = session.chromium.launch(executable_path=chrome, headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000},
                                reduced_motion="reduce")
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(6000)
        page.goto((BASE / "docs" / "index.html").as_uri())
        read = lambda selector: page.locator(selector).text_content()
        assert read("#policy") == "ADAPTIVE", errors
        assert json.loads(read("#request")) == EXAMPLE
        assert "3.75" in read("#bars")
        for width in (1440, 1024, 901, 768, 390, 320):
            page.set_viewport_size({"width": width, "height": 1000})
            assert page.evaluate("document.documentElement.scrollWidth") <= width, width
            if width in (1440, 390):
                page.screenshot(path=f"layout-{width}.png", full_page=True)
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 940})
            for name in PROFILES:
                page.click(f"[data-flow={name}]")
                def check_wire():
                    message = json.loads(read("#flow-request"))
                    assert message["request"]["profile"] == name
                    response = json.loads(read("#flow-response"))
                    assert response == handle(message)
                    assert read("#flow-state") == response["status"]
                    assert page.evaluate("document.documentElement.scrollWidth") <= width
                    return response

                assert check_wire()["status"] == "ASK"
                page.check("#flow-tight")
                assert check_wire()["status"] == "HOLD"
                assert not page.is_visible("#flow-yes")
                page.click("#flow-restart")
                keep = "#flow-yes" if name == "data" else "#flow-no"
                stop = "#flow-no" if name == "data" else "#flow-yes"
                page.click(stop)
                assert check_wire()["status"] == "DONE"
                page.click("#flow-restart")
                for _ in range(2 if name == "paid-api" else 3):
                    assert check_wire()["status"] == "ASK"
                    page.click(keep)
                assert check_wire()["status"] == "DONE"
            page.click("[data-flow=paid-api]")
        for width in (390, 1440):
            page.set_viewport_size({"width": width, "height": 940})
            for bits in product([-1, 1], repeat=3):
                page.click("#replay")
                cost = 0
                seen = set()
                while page.is_visible("#pass"):
                    tool = "ABC".index(read("#prompt").split()[2])
                    assert tool not in seen
                    seen.add(tool)
                    cost += tool + 1
                    page.click("#pass" if bits[tool] == 1 else "#fail")
                assert read("#meter") == f"{cost} / 6 credits"
                assert read("#prompt") == ("Accept the record" if sum(bits) > 0 else "Reject the record")
        page.click("[data-preset=uncertain]")
        assert read("#policy") == "FIXED"
        page.click("[data-preset=limited]")
        assert read("#policy") == "HOLD"
        page.click("#reset")
        page.locator("#price2").press("ArrowRight")
        assert read("#policy") == "HOLD"
        page.locator("#budget").press("End")
        assert json.loads(read("#request"))["prices"] == [1, 2, 4]
        page.locator("#rate2").press("ArrowRight")
        assert json.loads(read("#request"))["positive_pct"] == [50, 90, 15]
        page.check("#wide")
        assert json.loads(read("#request"))["bounds"][1:] == [[10, 90], [10, 90]]
        page.click("#reset")
        assert json.loads(read("#request")) == EXAMPLE
        for element in page.locator("details").all():
            element.locator("summary").click()
            assert element.get_attribute("open") is not None
        for width in (1440, 1024, 901, 768, 690, 390, 320):
            page.set_viewport_size({"width": width, "height": 940})
            assert page.evaluate("document.documentElement.scrollWidth") <= width, width
        assert not errors, errors
        print(f"Chrome {browser.version} passed layout, workflows, wire parity, tree, input and preset checks.")
        browser.close()


if __name__ == "__main__":
    check()
