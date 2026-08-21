import os
import re
import threading
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


pytestmark = pytest.mark.skipif(
    os.getenv("RUN_E2E") != "1",
    reason="Set RUN_E2E=1 to run browser tests.",
)


@pytest.fixture()
def live_server(app):
    app.config.update(SESSION_COOKIE_SECURE=False, KIOSK_RESET_DELAY=100)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join(timeout=5)


@pytest.fixture()
def browser_page():
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        page.on(
            "console",
            lambda message: errors.append(f"console: {message.text}")
            if message.type == "error"
            else None,
        )
        page.on("pageerror", lambda error: errors.append(f"page: {error}"))
        yield page
        context.close()
        browser.close()
    assert not errors, "\n".join(errors)


def _unlock_kiosk(page, live_server):
    page.goto(f"{live_server}/site/alpha")
    expect(page).to_have_url(re.compile(r"/site/alpha/unlock(?:\?|$)"))
    page.get_by_label("Site password").fill("alpha-pass")  # pragma: allowlist secret
    page.get_by_role("button", name="Unlock kiosk").click()
    expect(page.locator("#scan-title")).to_have_text("Scan device")


def _unlock_admin(page):
    page.get_by_role("link", name="Admin").click()
    expect(page.get_by_role("heading", name="Admin access")).to_be_visible()
    page.get_by_label("Your name or operator ID").fill("Browser Operator")
    page.get_by_label("Admin password").fill("alpha-admin")  # pragma: allowlist secret
    page.get_by_role("button", name="Unlock admin").click()
    expect(page.get_by_role("heading", name="Site status")).to_be_visible()


def test_checkout_return_admin_edit_and_csv_import(live_server, browser_page):
    page = browser_page
    _unlock_kiosk(page, live_server)

    page.locator("#barcode").fill("DEV-001")
    page.locator("#barcode").press("Enter")
    expect(page.locator("#employee-step")).to_be_visible()
    page.locator("#employee-number").fill("EMP-123")
    page.locator("#employee-number").press("Enter")
    expect(page.locator("#result-message")).to_contain_text(
        "DEV-001 checked out to employee EMP-123"
    )

    page.keyboard.press("Escape")
    expect(page.locator("#scan-step")).to_be_visible()
    page.locator("#barcode").fill("DEV-001")
    page.locator("#barcode").press("Enter")
    expect(page.locator("#result-message")).to_contain_text(
        "DEV-001 checked in from employee EMP-123"
    )

    page.keyboard.press("Escape")
    _unlock_admin(page)
    page.get_by_role("link", name="Manage devices").click()
    page.get_by_role("link", name="DEV-001", exact=True).click()
    page.get_by_label("Asset tag").fill("BROWSER-ASSET")
    page.get_by_label("Notes").fill("Updated by the browser regression suite")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_role("alert")).to_contain_text("DEV-001 updated")
    expect(page.get_by_text("BROWSER-ASSET", exact=True)).to_be_visible()

    page.get_by_role("link", name="Import CSV").click()
    page.get_by_label("CSV file").set_input_files(
        {
            "name": "browser-import.csv",
            "mimeType": "text/csv",
            "buffer": (
                b"barcode,asset_tag,serial_number,device_type,status,notes\n"
                b"BROWSER-NEW,WEB-2,SERIAL-WEB,Tablet,AVAILABLE,Imported in browser test\n"
            ),
        }
    )
    page.get_by_role("button", name="Import devices").click()
    expect(page.get_by_role("alert")).to_contain_text("Imported 1 devices")
    expect(page.get_by_role("link", name="BROWSER-NEW", exact=True)).to_be_visible()

    page.get_by_role("link", name="Settings").click()
    page.get_by_label("Color palette").select_option("custom")
    expect(page.locator("[data-custom-colors]")).to_be_visible()
    page.locator("#primary_color").fill("#5a2f40")
    page.locator("#accent_color").fill("#8a5a20")
    page.locator("#header_color").fill("#201a1c")
    page.get_by_label("Admin content width").select_option("wide")
    page.get_by_label("Interface density").select_option("compact")
    page.get_by_label("Corner style").select_option("rounded")
    page.get_by_label("Text size").select_option("large")
    page.get_by_label("Panel style").select_option("elevated")
    page.get_by_label("Kiosk layout").select_option("split")
    assert page.locator("html").get_attribute("data-color-theme") == "custom"
    assert page.locator("html").get_attribute("data-content-width") == "wide"
    assert page.locator("html").get_attribute("data-interface-density") == "compact"
    assert page.locator("html").get_attribute("data-corner-style") == "rounded"
    assert page.locator("html").get_attribute("data-type-scale") == "large"
    assert page.locator("html").get_attribute("data-surface-style") == "elevated"
    assert page.locator("html").get_attribute("data-kiosk-layout") == "split"
    assert page.evaluate(
        "getComputedStyle(document.documentElement).getPropertyValue('--primary').trim()"
    ) == "#5a2f40"
    if capture_directory := os.getenv("E2E_CAPTURE_DIR"):
        Path(capture_directory).mkdir(parents=True, exist_ok=True)
        page.screenshot(
            path=str(Path(capture_directory) / "appearance-settings.png"),
            full_page=True,
        )
    page.get_by_role("button", name="Save design").click()
    expect(page.get_by_role("alert")).to_contain_text("Appearance updated")
    expect(page.locator("html")).to_have_attribute("data-color-theme", "custom")
    page.get_by_role("link", name="Kiosk").click()
    expect(page.locator("html")).to_have_attribute("data-color-theme", "custom")
    expect(page.locator("html")).to_have_attribute("data-kiosk-layout", "split")
    if capture_directory := os.getenv("E2E_CAPTURE_DIR"):
        page.screenshot(
            path=str(Path(capture_directory) / "kiosk-split-layout.png"),
            full_page=True,
        )


def test_mobile_pages_do_not_overflow_viewport(live_server, browser_page):
    page = browser_page
    page.set_viewport_size({"width": 390, "height": 844})
    _unlock_kiosk(page, live_server)
    _unlock_admin(page)

    paths = [
        "/site/alpha",
        "/site/alpha/admin",
        "/site/alpha/admin/devices",
        "/site/alpha/admin/exceptions",
        "/site/alpha/admin/settings",
        "/site/alpha/admin/system",
        "/site/alpha/admin/import",
    ]
    for path in paths:
        page.goto(f"{live_server}{path}")
        expect(page.locator("h1").first).to_be_visible()
        overflow = page.evaluate(
            "document.documentElement.scrollWidth - window.innerWidth"
        )
        assert overflow <= 1, f"{path} overflows the mobile viewport by {overflow}px"
        if path.endswith("/settings") and (
            capture_directory := os.getenv("E2E_CAPTURE_DIR")
        ):
            Path(capture_directory).mkdir(parents=True, exist_ok=True)
            page.screenshot(
                path=str(Path(capture_directory) / "appearance-settings-mobile.png"),
                full_page=True,
            )
