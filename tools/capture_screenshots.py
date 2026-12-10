"""Capture full-resolution screenshots of every dashboard page.

Used for the questionnaire's synthetic dashboard examples and for Chapter 4 figures.
Needs the dashboard running on http://localhost:8510 and Microsoft Edge installed.

    python tools/capture_screenshots.py
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parents[1] / "outputs" / "screenshots"
BASE = "http://localhost:8510"

PAGES = [
    ("01_start_here", "/", None, 2300),
    ("02_glance_normal", "/glance", None, 1900),
    ("03_glance_shortage", "/glance", "Resource shortage", 1900),
    ("04_patient_flow", "/flow", None, 2200),
    ("05_resources_over_time", "/resources", None, 1900),
    ("06_rule_vs_fcfs", "/compare", None, 2900),
    ("07_data_checks_limits", "/data_limits", None, 1500),
]


def settle(page, ms=4500):
    page.wait_for_selector("h1", timeout=30000)
    page.wait_for_timeout(ms)


def main(only=None):
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        for name, path, scenario, height in PAGES:
            if only and name not in only:
                continue
            ctx = browser.new_context(viewport={"width": 1440, "height": height}, device_scale_factor=1.5)
            page = ctx.new_page()
            page.goto(BASE + path)
            settle(page)
            if scenario:
                page.locator("[data-testid='stSelectbox']").first.click()
                page.get_by_role("option", name=scenario).click()
                settle(page)
            page.screenshot(path=str(OUT / f"{name}.png"))
            print("saved", name, flush=True)
            ctx.close()
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1:] or None)
