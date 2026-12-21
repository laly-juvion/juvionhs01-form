#!/usr/bin/env python3
"""Fetch the form answers from Formspree and redraw the charts, unattended.

    python scripts/weekly_update.py              fetch, save the CSV, redraw
    python scripts/weekly_update.py --check      compare Formspree with the CSV
                                                 on disk; changes nothing
    python scripts/weekly_update.py --set-key    store the Formspree API key
    python scripts/weekly_update.py --schedule   run every Monday at 11:30

The charts are drawn by refresh_plots.cmd, so its OPTIONS line stays the only
place where the study's choices are set.

The answers contain names and health data. They go from Formspree to the CSV on
this computer and nowhere else, and this script never prints or logs them. The
status file holds counts only, because Claude reads it before uploading the page.

Needs only the Python standard library (refresh_plots.cmd needs matplotlib).
"""

from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import getpass
import hashlib
import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = REPO_ROOT / "form_answers" / "juvionhs01_satisfaction_form_answers.csv"
# plots/ is in .gitignore, so nothing written there can be committed.
PLOTS = REPO_ROOT / "form_answers" / "plots"
HTML_PATH = PLOTS / "JHS-6_FB_answers_from_participants.html"
STATUS_PATH = PLOTS / "weekly_update_status.json"
REFRESH_CMD = REPO_ROOT / "scripts" / "refresh_plots.cmd"

API_URL = "https://formspree.io/api/0/forms/xgojnzok/submissions"
KEY_NAME = "FORMSPREE_API_KEY"
PAGE_SIZE = 100
TASK_NAME = "Juvion JHS-6 weekly form update"

# What plot_satisfaction.py reads. Without these the charts would be wrong.
PLOTTED = ["participant_id", "assessment_point", "date",
           "section1_q0", "section1_q1", "section1_q2", "section2_q0",
           "section4_q0", "section4_q1", "section6_q0", "section6_q1"]
REQUIRED = ["_date", *PLOTTED]


class UpdateError(Exception):
    """A problem to report in plain words. Must never contain an answer."""


# --- the API key ------------------------------------------------------------

def read_key() -> str:
    key = os.environ.get(KEY_NAME, "")
    if not key and sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as reg:
                key = winreg.QueryValueEx(reg, KEY_NAME)[0]
        except FileNotFoundError:
            pass
    if not key.strip():
        raise UpdateError("No Formspree API key is stored. "
                          "Double-click scripts\\setup_weekly_update.cmd.")
    return key.strip()


def set_key() -> None:
    """Store the key in this Windows user's environment variables."""
    import winreg
    print("Paste the form's READ-ONLY API key from Formspree, then press Enter.")
    print("(Nothing appears while you paste. That is normal.)")
    key = getpass.getpass("Key: ").strip()
    if not key:
        raise UpdateError("No key was entered.")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as reg:
        winreg.SetValueEx(reg, KEY_NAME, 0, winreg.REG_SZ, key)
    print("Key stored.")


# --- Formspree --------------------------------------------------------------

def fetch_page(key: str, offset: int) -> list[dict]:
    query = urllib.parse.urlencode(
        {"limit": PAGE_SIZE, "offset": offset, "order": "asc"})
    token = base64.b64encode(f":{key}".encode()).decode()
    request = urllib.request.Request(f"{API_URL}?{query}", headers={
        "Authorization": f"Basic {token}", "Accept": "application/json",
        "User-Agent": "juvion-weekly-update"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            submissions = json.load(response)["submissions"]
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise UpdateError(f"Formspree refused the API key (error {error.code}). "
                              "Check that the API is enabled for this form, then "
                              "run setup_weekly_update.cmd again.") from None
        raise UpdateError(f"Formspree answered with error {error.code}.") from None
    except (urllib.error.URLError, TimeoutError):
        raise UpdateError("Could not reach Formspree. "
                          "Check the internet connection.") from None
    except (ValueError, KeyError, TypeError):
        raise UpdateError("Formspree sent an answer this script "
                          "does not understand.") from None
    if not isinstance(submissions, list):
        raise UpdateError("Formspree sent an answer this script "
                          "does not understand.")
    return submissions


def fetch_all(key: str) -> list[dict]:
    """Every submission. Pages until an empty page, since the API's own page
    limit is not documented."""
    rows: list[dict] = []
    seen: set[str] = set()
    while True:
        page = fetch_page(key, len(rows))
        if not page:
            return rows
        marks = {json.dumps(row, sort_keys=True) for row in page}
        if marks & seen:
            raise UpdateError("Formspree sent the same submissions twice, so the "
                              "list may be incomplete.")
        seen |= marks
        rows.extend(page)


def flatten(value, name: str, out: dict[str, str]) -> None:
    """Nested answers become the export's column names: ae[0][symptom]."""
    if isinstance(value, dict) and name != "_status":
        for key, item in value.items():
            flatten(item, f"{name}[{key}]", out)
    elif isinstance(value, list) and any(isinstance(i, (dict, list)) for i in value):
        for index, item in enumerate(value):
            flatten(item, f"{name}[{index}]", out)
    elif isinstance(value, list):
        out[name] = ", ".join("" if i is None else str(i) for i in value)
    elif isinstance(value, dict):
        out[name] = json.dumps(value)
    else:
        out[name] = "" if value is None else str(value)


def fix_visit_date(row: dict[str, str]) -> None:
    """Use the day the form was received when the visit date cannot be right.

    Some participants enter their birth date as the visit date. Any date more than
    a year before the form was received is treated the same way. Formspree keeps
    the original.
    """
    try:
        received = dt.date.fromisoformat(row.get("_date", "")[:10])
        visit = dt.date.fromisoformat(row.get("date", "").strip())
    except ValueError:
        return
    if (received - visit).days > 365:
        row["date"] = received.isoformat()


def to_rows(submissions: list[dict]) -> list[dict[str, str]]:
    rows = []
    for submission in submissions:
        row: dict[str, str] = {}
        for name, value in submission.items():
            flatten(value, name, row)
        fix_visit_date(row)
        rows.append(row)
    return rows


# --- the CSV ----------------------------------------------------------------

def read_csv() -> tuple[list[str], list[dict[str, str]]]:
    if not CSV_PATH.exists():
        return [], []
    with CSV_PATH.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def csv_bytes(rows: list[dict[str, str]], old_columns: list[str]) -> bytes:
    """The CSV, keeping the current column order and adding new columns last."""
    present = dict.fromkeys(name for row in rows for name in row)
    columns = [*old_columns, *(n for n in present if n not in old_columns)]
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, columns, restval="")
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode("utf-8-sig")


def replace_file(path: Path, data: bytes) -> None:
    """Write through a temporary file, so a crash never leaves half a file."""
    PLOTS.mkdir(parents=True, exist_ok=True)
    temporary = PLOTS / (path.name + ".tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    except PermissionError:
        raise UpdateError(f"Could not write {path.name}. "
                          "Close it if it is open in Excel.") from None
    finally:
        temporary.unlink(missing_ok=True)


def require_columns(rows: list[dict[str, str]]) -> None:
    present = {name for row in rows for name in row}
    missing = [name for name in REQUIRED if name not in present]
    if missing:
        raise UpdateError("The answers from Formspree lack columns the charts "
                          "need: " + ", ".join(missing))


# --- actions ----------------------------------------------------------------

def plotted_answers(rows: list[dict[str, str]]) -> Counter:
    return Counter(tuple((row.get(name) or "").strip() for name in PLOTTED)
                   for row in rows)


def check() -> bool:
    """Compare Formspree with the CSV on disk, in counts only."""
    rows = to_rows(fetch_all(read_key()))
    require_columns(rows)
    _, old = read_csv()
    now, before = plotted_answers(rows), plotted_answers(old)
    missing = (before - now).total()
    print(f"Formspree has {len(rows)} submissions; the CSV on disk has {len(old)}.")
    print(f"{(before & now).total()} of the {len(old)} on disk match exactly "
          "in every field the charts use.")
    if missing:
        print(f"{missing} do not match. Do not schedule the update yet: tell Claude.")
    return missing == 0


def draw_charts() -> None:
    before = HTML_PATH.stat().st_mtime_ns if HTML_PATH.exists() else 0
    # No keyboard input, so the "pause" at the end of the .cmd returns at once.
    # The .cmd always exits with 0, so failure is read from its own message.
    result = subprocess.run(
        ["cmd", "/c", str(REFRESH_CMD)], cwd=REPO_ROOT, timeout=900,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    output = result.stdout.decode("utf-8", "replace")
    redrawn = HTML_PATH.exists() and HTML_PATH.stat().st_mtime_ns != before
    if result.returncode or "Something went wrong" in output or not redrawn:
        raise UpdateError("The charts could not be redrawn. Double-click "
                          "scripts\\refresh_plots.cmd to see the reason.")


def update(allow_fewer: bool) -> dict:
    rows = to_rows(fetch_all(read_key()))
    if not rows:
        raise UpdateError("Formspree returned no submissions.")
    require_columns(rows)
    columns, old = read_csv()
    if len(rows) < len(old) and not allow_fewer:
        raise UpdateError(f"Formspree has {len(rows)} submissions but the current "
                          f"CSV has {len(old)}. If some were deleted on purpose, "
                          "run weekly_update.py --allow-fewer once.")
    previous = CSV_PATH.read_bytes() if CSV_PATH.exists() else None
    replace_file(CSV_PATH, csv_bytes(rows, columns))
    try:
        draw_charts()
    except BaseException:
        if previous is not None:
            replace_file(CSV_PATH, previous)
        raise
    return {"submissions": len(rows), "new_submissions": len(rows) - len(old),
            "html_sha256": hashlib.sha256(HTML_PATH.read_bytes()).hexdigest()}


def write_status(ok: bool, message: str, **details) -> None:
    status = {"ok": ok, "finished_at": dt.datetime.now().astimezone()
              .isoformat(timespec="seconds"), "message": message, **details}
    replace_file(STATUS_PATH, json.dumps(status, indent=2).encode("utf-8"))


def schedule() -> None:
    """Register the Monday run for this Windows user (no administrator needed)."""
    quote = lambda text: "'" + str(text).replace("'", "''") + "'"
    command = (
        "$ErrorActionPreference='Stop';"
        f"$a=New-ScheduledTaskAction -Execute {quote(sys.executable)} "
        f"-Argument {quote(chr(34) + str(Path(__file__).resolve()) + chr(34))} "
        f"-WorkingDirectory {quote(REPO_ROOT)};"
        "$t=New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At '11:30';"
        "$s=New-ScheduledTaskSettingsSet -StartWhenAvailable "
        "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
        "-ExecutionTimeLimit (New-TimeSpan -Minutes 30);"
        f"Register-ScheduledTask -TaskName {quote(TASK_NAME)} -Action $a "
        "-Trigger $t -Settings $s -Force | Out-Null")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", command])
    if done.returncode:
        raise UpdateError("Windows did not accept the weekly schedule.")
    print("Scheduled: every Monday at 11:30, or as soon as the computer is on.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--set-key", action="store_true")
    action.add_argument("--check", action="store_true")
    action.add_argument("--schedule", action="store_true")
    parser.add_argument("--allow-fewer", action="store_true",
                        help="accept fewer submissions than the current CSV has")
    args = parser.parse_args()

    if args.set_key or args.check or args.schedule:
        try:
            if args.set_key:
                set_key()
            elif args.schedule:
                schedule()
            elif not check():
                sys.exit(1)
        except UpdateError as error:
            sys.exit(str(error))
        return

    try:
        details = update(args.allow_fewer)
    except UpdateError as error:
        write_status(False, str(error))
        sys.exit(str(error))
    except Exception as error:
        # Only the type: the text of an unexpected error could quote an answer.
        write_status(False, f"Unexpected problem ({type(error).__name__}).")
        sys.exit(f"Unexpected problem ({type(error).__name__}).")
    write_status(True, "Answers fetched and charts redrawn.", **details)
    print(f"Done: {details['submissions']} submissions, "
          f"{details['new_submissions']} new.")


if __name__ == "__main__":
    main()
