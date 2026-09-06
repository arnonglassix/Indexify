import subprocess

from pipeline.automation import (
    build_catalog_command,
    build_run_command,
    build_task_trigger_command,
    clean_vendors,
    normalize_schedule,
)


def test_clean_vendors() -> None:
    assert clean_vendors(" A, B , ,C ") == "A,B,C"


def test_build_catalog_command() -> None:
    cmd = build_catalog_command(
        mode="crawl-sync",
        out="./out_catalogs",
        vendors="Nightstick,Brady",
        sync_to_glassix=True,
        max_pages=10,
        max_depth=2,
        dashboard=True,
    )
    assert cmd[:4] == ["catalog_crawler.py", "--mode", "crawl-sync", "--out"]
    assert "--vendors" in cmd
    assert "--ignore-robots" in cmd
    assert "--sync-to-glassix" in cmd
    assert "--max-pages" in cmd
    assert "--max-depth" in cmd


def test_build_catalog_command_render_flags() -> None:
    cmd = build_catalog_command(
        mode="crawl",
        out="./out_catalogs",
        ignore_robots=False,
        force_playwright=True,
        no_js_fallback=True,
        control_dir="./out_catalogs/_control",
    )
    assert "--respect-robots" in cmd
    assert "--force-playwright" in cmd
    assert "--no-js-fallback" in cmd
    assert "--control-dir" in cmd


def test_build_run_command() -> None:
    run = build_run_command("python", ["catalog_crawler.py", "--mode", "crawl"])
    assert run == ["python", "catalog_crawler.py", "--mode", "crawl"]


def test_normalize_schedule_weekly() -> None:
    schedule = normalize_schedule(frequency="weekly", time_hhmm="07:30", weekly_day="fri")
    assert schedule == {"sc": "WEEKLY", "st": "07:30", "day": "FRI"}


def test_normalize_schedule_monthly() -> None:
    schedule = normalize_schedule(frequency="monthly", time_hhmm="06:15", month_day=5)
    assert schedule == {"sc": "MONTHLY", "st": "06:15", "month_day": "5"}


def test_build_task_trigger_command() -> None:
    run_command = ["python", "catalog_crawler.py", "--mode", "crawl"]
    cmd = build_task_trigger_command(
        task_name="HolyCrawlerPipeline_Default",
        project_root="C:\\repo\\holycrawler",
        run_command=run_command,
        frequency="daily",
        time_hhmm="08:00",
    )
    assert cmd[0] == "schtasks"
    assert "/Create" in cmd
    assert "/TR" in cmd
    tr_index = cmd.index("/TR") + 1
    assert "catalog_crawler.py" in cmd[tr_index]
    # Ensure command is renderable by Windows quoting rules.
    assert subprocess.list2cmdline(cmd)


def test_build_task_trigger_command_monthly_has_day() -> None:
    run_command = ["python", "catalog_crawler.py", "--mode", "crawl"]
    cmd = build_task_trigger_command(
        task_name="HolyCrawlerPipeline_Default",
        project_root="C:\\repo\\holycrawler",
        run_command=run_command,
        frequency="monthly",
        time_hhmm="08:00",
        month_day=12,
    )
    assert "/D" in cmd
    day_index = cmd.index("/D") + 1
    assert cmd[day_index] == "12"
