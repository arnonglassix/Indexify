import json
from pathlib import Path
from typing import Any, Dict

from playwright.sync_api import sync_playwright


def run_dashboard_qa(dashboard_path: Path, screenshot_path: Path) -> Dict[str, Any]:
    url = dashboard_path.resolve().as_uri()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 980})
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector("text=HolyCrawler Pipeline Monitor", timeout=15000)

        run_id = page.locator("#run-id").inner_text().strip()
        mode = page.locator("#mode").inner_text().strip()
        status = page.locator("#status-pill").inner_text().strip()

        mode_select = page.locator("#transfer-mode")
        state = page.locator("#transfer-state")
        cmd = page.locator("#cmd-preview")

        before_state = state.inner_text().strip()
        before_cmd = cmd.inner_text().strip()

        mode_select.select_option("on")
        page.wait_for_timeout(120)
        on_mode = mode_select.input_value()
        on_state = state.inner_text().strip()
        on_cmd = cmd.inner_text().strip()

        mode_select.select_option("off")
        page.wait_for_timeout(120)
        off_mode = mode_select.input_value()
        off_state = state.inner_text().strip()
        off_cmd = cmd.inner_text().strip()

        page.screenshot(path=str(screenshot_path), full_page=True)
        browser.close()

    checks = {
        "header_visible": True,
        "run_id_present": run_id not in ("", "-"),
        "mode_present": mode not in ("", "-"),
        "status_ok_or_failed": status in ("OK", "FAILED"),
        "force_on_selected": on_mode == "on",
        "force_off_selected": off_mode == "off",
        "transfer_state_changes": (on_state != off_state) or (before_state != on_state),
        "contains_sync_flag": "--sync-to-glassix" in on_cmd,
        "contains_no_sync_flag": "--no-sync-to-glassix" in off_cmd or ("--no-sync-to-glassix" in before_cmd),
    }

    return {
        "dashboard": str(dashboard_path),
        "screenshot": str(screenshot_path),
        "checks": checks,
        "all_passed": all(checks.values()),
    }


def main() -> int:
    base = Path("./out_catalogs")
    if len(__import__("sys").argv) > 1:
        base = Path(__import__("sys").argv[1])

    dashboard = base / "dashboard.html"
    if not dashboard.exists():
        print(json.dumps({"error": f"dashboard not found: {dashboard}"}, ensure_ascii=False, indent=2))
        return 2

    screenshot = base / "dashboard_qa.png"
    result = run_dashboard_qa(dashboard, screenshot)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
