"""Publish a scheduled report using its workflow run's creation date."""

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from zoneinfo import ZoneInfo


REPORTS = {
    "goroot": ("GOROOT periodic", r"GOROOT (?:daily|periodic)"),
    "std": ("STD daily", "STD daily"),
}
SHANGHAI = ZoneInfo("Asia/Shanghai")


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True).strip()


def publish(kind, report, repo, server_url, run_id):
    label, report_pattern = REPORTS[kind]
    endpoint = f"repos/{repo}"
    run = json.loads(gh("api", f"{endpoint}/actions/runs/{run_id}"))
    created = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00")).astimezone(SHANGHAI)
    report_date = created.date().isoformat()
    title = f"[{label}] {report_date}"
    pattern = re.compile(rf"\[{report_pattern}\] (\d{{4}}-\d{{2}}-\d{{2}})")
    pages = json.loads(gh("api", "--paginate", "--slurp", f"{endpoint}/issues?state=open&per_page=100"))
    existing = []
    for page in pages:
        for issue in page:
            if issue["user"]["login"] == "github-actions[bot]" and (match := pattern.fullmatch(issue["title"])):
                existing.append((match[1], issue["number"]))
    if any(day > report_date for day, _ in existing):
        print(f"A newer {label} report is open. Skipping publication for {report_date}.")
        return

    run_url = f"{server_url}/{repo}/actions/runs/{run_id}"
    body = f"Workflow created {created:%Y-%m-%d %H:%M} Asia/Shanghai ([run]({run_url})).\n\n"
    body += report.read_text(encoding="utf-8")
    if len(body.encode("utf-8")) > 60000:
        body = body.encode("utf-8")[:60000].decode("utf-8", errors="ignore").rsplit("\n", 1)[0]
        body += f"\n\n[Full report and artifacts]({run_url}).\n"

    same_date = [number for day, number in existing if day == report_date]
    keep = min(same_date, default=None)
    with tempfile.TemporaryDirectory() as directory:
        body_file = Path(directory) / "report.md"
        body_file.write_text(body, encoding="utf-8")
        if keep is None:
            print(gh("issue", "create", "--repo", repo, "--title", title, "--body-file", str(body_file)))
        else:
            print(gh("issue", "edit", str(keep), "--repo", repo, "--title", title, "--body-file", str(body_file)))
    for _, number in existing:
        if number != keep:
            gh("issue", "close", str(number), "--repo", repo)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=REPORTS)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    publish(args.kind, args.report, os.environ["GITHUB_REPOSITORY"],
            os.environ["GITHUB_SERVER_URL"], os.environ["GITHUB_RUN_ID"])


if __name__ == "__main__":
    main()
