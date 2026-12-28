"""Publish one GitHub issue per active check. Never include raw logs or credentials."""

import gzip
import json
import os
from datetime import UTC, datetime, timedelta

import requests


def pipeline_check(runs, now):
    finished = [run for run in runs if run["status"] == "completed"]
    if not finished:
        return True, "No completed collector runs found"
    latest = finished[0]
    if latest["conclusion"] != "success":
        return True, f'Collector run #{latest["run_number"]} ended with {latest["conclusion"]}'
    last = datetime.fromisoformat(latest["created_at"])
    if now - last > timedelta(hours=2):
        return True, "No successful collector run started in two hours"
    return False, f'Collector run #{latest["run_number"]} succeeded'


def forecast_check(grids, now):
    issue = datetime.fromisoformat(grids[0]["issue_utc"])
    if not issue <= now < issue + timedelta(hours=1):
        return True, "Published forecast outside its one-hour lifetime"
    for name, bundle in [("Primary", grids), ("Standby", [g.get("standby") for g in grids])]:
        if len(bundle) == 4 and all(
            grid and grid["mode"] == "live" and grid["horizon_hours"] == horizon
            and datetime.fromisoformat(grid["issue_utc"]) == issue
            and datetime.fromisoformat(grid["expires_utc"]) > now
            and len(grid["cells"]) == grid["grid"]["width"] * grid["grid"]["height"]
            for grid, horizon in zip(bundle, (1, 3, 6, 24))
        ):
            return False, f"{name} forecast available"
    return True, "Published grids incomplete or expired"


def published_forecast():
    url = "https://amansoni045.github.io/VayuPath/data/live.json.gz"
    now = datetime.now(UTC)
    try:
        response = requests.get(url, params={"minute": int(now.timestamp() // 60)}, timeout=20)
        response.raise_for_status()
        data = response.content
        if data.startswith(b"\x1f\x8b"):
            data = gzip.decompress(data)
        return forecast_check(json.loads(data), now)
    except (requests.RequestException, ValueError, KeyError, TypeError, IndexError, OSError, EOFError):
        return True, "Could not read the public forecast"


def sync_issues(api, checks, run_url):
    active = {}
    for page in range(1, 101):
        issues = api("GET", f"issues?state=open&creator=github-actions%5Bbot%5D&per_page=100&page={page}")
        for issue in issues:
            if issue["user"]["login"] == "github-actions[bot]" and "pull_request" not in issue:
                active[issue["title"]] = issue
        if len(issues) < 100:
            break
    for name, (failed, detail) in checks.items():
        title = "[VayuPath monitor] " + name
        issue = active.get(title)
        if failed is None:
            continue
        if failed:
            body = f"{detail}\n\n[Monitoring run]({run_url})"
            if not issue:
                api("POST", "issues", title=title, body=body)
            elif (issue.get("body") or "").split("\n")[0] != detail:
                api("PATCH", f'issues/{issue["number"]}', body=body)
        elif issue:
            api("PATCH", f'issues/{issue["number"]}', state="closed",
                body=(issue.get("body") or "") + f"\n\n[Recovered]({run_url})")


def main():
    from .ml.monitor import run

    repo = os.environ["GITHUB_REPOSITORY"]
    run_url = f'https://github.com/{repo}/actions/runs/{os.environ["GITHUB_RUN_ID"]}'

    def api(method, path, **data):
        response = requests.request(method, f"https://api.github.com/repos/{repo}/{path}",
                                    headers={"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"]},
                                    json=data or None, timeout=20, allow_redirects=False)
        response.raise_for_status()
        return response.json()

    checks = {"Published forecast": published_forecast()}
    try:
        runs = api("GET", "actions/workflows/collect.yml/runs?branch=main&per_page=30")
        checks["Pipeline"] = pipeline_check(runs["workflow_runs"], datetime.now(UTC))
    except requests.RequestException:
        checks["Pipeline"] = (True, "Could not check collector status")
    try:
        checks.update(run())
        checks["Monitor"] = (False, "Neon checks completed")
    except Exception as error:
        checks["Monitor"] = (True, "Could not evaluate live data · " + type(error).__name__)

    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as report:
        print("### VayuPath monitoring\n\n|Check|Status|Details|\n|---|---|---|", file=report)
        for name, (failed, detail) in checks.items():
            status = "Waiting" if failed is None else "Alert" if failed else "OK"
            print(f"|{name}|{status}|{detail}|", file=report)
            if failed:
                print(f"::warning title={name}::{detail}")
    sync_issues(api, checks, run_url)
    if checks["Monitor"][0]:
        raise SystemExit("Live data checks failed")


if __name__ == "__main__":
    main()
