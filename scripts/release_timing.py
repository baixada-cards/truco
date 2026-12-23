"""Measure release milestones independently of deployment and rollback."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess

from release_web import STACK, WEB, api, elapsed


def workflow(repo, sha, event):
    results = api(repo, f"actions/workflows/ci.yml/runs?event={event}&head_sha={sha}&per_page=1")
    run, = results["workflow_runs"]
    if run["conclusion"] != "success" or run["head_sha"] != sha or run["event"] != event:
        raise ValueError("No matching successful run")
    return run


def report():
    end = datetime.now(timezone.utc).isoformat()
    scope = os.environ["RELEASE_SCOPE"]
    print("### Time through verified smoke checks")
    print("Includes queueing and waits between workflows. Times are in seconds.")
    run = api(STACK, "actions/runs/" + os.environ["GITHUB_RUN_ID"])
    print("- Production dispatch to verification", elapsed(run["created_at"], end))
    web = json.loads(Path("stack.lock.json").read_text())["components"]["web"]["revision"]
    tested = workflow(WEB, web, "push")
    print("- Web main CI completion to verification", elapsed(tested["updated_at"], end))
    repo, sha = (WEB, web) if scope == "web-only" else (STACK, os.environ["GITHUB_SHA"])
    pr, = api(repo, f"commits/{sha}/pulls")
    if pr["merge_commit_sha"] != sha:
        raise ValueError("No unique source PR")
    start = workflow(repo, pr["head"]["sha"], "pull_request")
    print(f"- [{repo} final PR head CI]({start['html_url']}) start to verification",
          elapsed(start["created_at"], end))


if __name__ == "__main__":
    try:
        report()
    except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
        print("Some timing evidence is unavailable. See the Actions run timestamps.")
