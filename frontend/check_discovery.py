"""Run against the populated local preview with Playwright and Chrome."""

import sys
from playwright.sync_api import sync_playwright


def check(browser, url):
    page = browser.new_page(
        reduced_motion="reduce",
        permissions=[],
        geolocation={"latitude": 37.8715, "longitude": -122.273},
    )
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/api/homepage?*", lambda route: route.abort(), times=2)
    page.goto(url)
    page.get_by_role("alert").wait_for()
    page.unroute("**/api/homepage?*")
    page.get_by_role("button", name="Try again").click()
    page.locator("#featured-title").wait_for()
    page.get_by_text("Recently checked menus").wait_for()
    for theme in ["light", "dark"]:
        if theme == "dark":
            page.get_by_label("Use dark theme").click()
        for width in [320, 375, 390, 650, 768, 820, 1024, 1440]:
            page.set_viewport_size({"width": width, "height": 844})
            page.evaluate("document.fonts.ready")
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            ), width
            assert page.evaluate("""[...document.querySelectorAll('.shortcut')].every(
                node => node.scrollWidth <= node.clientWidth + 1)"""), width
    page.set_viewport_size({"width": 375, "height": 812})
    page.get_by_text("Nearby", exact=True).click()
    page.get_by_text("Location access is blocked.", exact=False).wait_for()
    page.context.grant_permissions(["geolocation"])
    page.get_by_text("Nearby", exact=True).click()
    page.get_by_text("Closest to you", exact=True).wait_for()
    page.get_by_label("Distance", exact=True).select_option("2")
    page.locator(".meal-card .distance").first.wait_for()
    page.get_by_label("Clear location").click()
    page.locator("#featured-title").wait_for()
    page.get_by_role("button", name="Tacos", exact=True).click()
    page.locator(".restaurant-result").first.wait_for()
    page.get_by_role("searchbox").fill("nonexistent_dish_999")
    page.get_by_role("searchbox").press("Enter")
    page.get_by_text("No matches in Berkeley").wait_for()
    page.get_by_text("Show all restaurants").click()
    page.locator(".restaurant-result").first.wait_for()
    assert not errors, errors
    print(
        "Responsive layouts, themes, retry, location, category and empty search passed"
    )


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        check(browser, sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:15191")
        browser.close()
