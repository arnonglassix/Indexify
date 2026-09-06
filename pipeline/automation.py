import subprocess
from typing import Dict, List, Optional


VALID_SCHEDULES = {"daily": "DAILY", "weekly": "WEEKLY", "monthly": "MONTHLY"}
VALID_WEEK_DAYS = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}


def clean_vendors(vendors: str) -> str:
    parts = [part.strip() for part in str(vendors or "").split(",")]
    return ",".join([part for part in parts if part])


def build_catalog_command(
    *,
    mode: str,
    out: str,
    vendors: str = "",
    sync_to_glassix: bool = False,
    max_pages: int = 0,
    max_depth: int = 0,
    dashboard: bool = True,
    ignore_robots: bool = True,
    force_playwright: bool = False,
    no_js_fallback: bool = False,
    control_dir: str = "",
) -> List[str]:
    cmd: List[str] = ["catalog_crawler.py", "--mode", mode, "--out", out]
    cleaned = clean_vendors(vendors)
    if cleaned:
        cmd.extend(["--vendors", cleaned])
    cmd.append("--ignore-robots" if ignore_robots else "--respect-robots")
    if force_playwright:
        cmd.append("--force-playwright")
    if no_js_fallback:
        cmd.append("--no-js-fallback")
    if str(control_dir or "").strip():
        cmd.extend(["--control-dir", str(control_dir).strip()])
    cmd.append("--sync-to-glassix" if sync_to_glassix else "--no-sync-to-glassix")
    cmd.append("--dashboard" if dashboard else "--no-dashboard")
    if int(max_pages or 0) > 0:
        cmd.extend(["--max-pages", str(int(max_pages))])
    if int(max_depth or 0) > 0:
        cmd.extend(["--max-depth", str(int(max_depth))])
    return cmd


def build_run_command(project_python: str, catalog_args: List[str]) -> List[str]:
    return [project_python, *catalog_args]


def normalize_schedule(
    *,
    frequency: str,
    time_hhmm: str,
    weekly_day: Optional[str] = None,
    month_day: Optional[int] = None,
) -> Dict[str, str]:
    freq = str(frequency or "").strip().lower()
    if freq not in VALID_SCHEDULES:
        raise ValueError(f"Unsupported schedule frequency: {frequency}")

    time_text = str(time_hhmm or "").strip()
    if len(time_text) != 5 or time_text[2] != ":":
        raise ValueError("time must be in HH:MM format")
    hh, mm = time_text.split(":")
    if not hh.isdigit() or not mm.isdigit():
        raise ValueError("time must be in HH:MM format")
    hhv = int(hh)
    mmv = int(mm)
    if hhv < 0 or hhv > 23 or mmv < 0 or mmv > 59:
        raise ValueError("time must be in HH:MM format")

    output = {"sc": VALID_SCHEDULES[freq], "st": time_text}
    if freq == "weekly":
        day = str(weekly_day or "").strip().upper()
        if day not in VALID_WEEK_DAYS:
            raise ValueError("weekly_day must be one of MON,TUE,WED,THU,FRI,SAT,SUN")
        output["day"] = day
    if freq == "monthly":
        day_num = int(month_day or 1)
        if day_num < 1 or day_num > 31:
            raise ValueError("month_day must be 1..31")
        output["month_day"] = str(day_num)
    return output


def build_task_trigger_command(
    *,
    task_name: str,
    project_root: str,
    run_command: List[str],
    frequency: str,
    time_hhmm: str,
    weekly_day: Optional[str] = None,
    month_day: Optional[int] = None,
) -> List[str]:
    schedule = normalize_schedule(
        frequency=frequency,
        time_hhmm=time_hhmm,
        weekly_day=weekly_day,
        month_day=month_day,
    )
    run_cmd_text = subprocess.list2cmdline(run_command)
    tr = f'cmd /d /c "cd /d {project_root} && {run_cmd_text}"'
    cmd = [
        "schtasks",
        "/Create",
        "/F",
        "/TN",
        task_name,
        "/TR",
        tr,
        "/SC",
        schedule["sc"],
        "/ST",
        schedule["st"],
    ]
    if "day" in schedule:
        cmd.extend(["/D", schedule["day"]])
    if "month_day" in schedule:
        cmd.extend(["/D", schedule["month_day"]])
    return cmd
