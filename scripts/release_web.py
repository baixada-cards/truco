"""Operator command for one explicitly authorized web-only release."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

WEB = "baixada-cards/truco-web"
STACK = "baixada-cards/truco"
SHA = r"[0-9a-f]{40}"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def command(*args, cwd=None):
    return subprocess.check_output(args, text=True, cwd=cwd, timeout=180).strip()


def api(repo, path):
    return json.loads(command("gh", "api", "--hostname", "github.com", f"repos/{repo}/{path}"))


def current(repo, sha):
    branch = api(repo, "branches/main")
    require(branch["protected"] and branch["commit"]["sha"] == sha,
            f"{repo} protected main moved or is unprotected. Review before retrying.")


def ci(repo, sha, pr=None):
    event = "pull_request" if pr else "push"
    for _ in range(150):
        runs = api(repo, f"actions/workflows/ci.yml/runs?event={event}&head_sha={sha}&per_page=1")
        if runs["workflow_runs"]:
            run = runs["workflow_runs"][0]
            require(run["event"] == event and run["head_sha"] == sha and
                    run["path"] == ".github/workflows/ci.yml" and
                    run["head_repository"]["full_name"] == repo and
                    (run["display_title"].endswith(f" PR {pr}") if pr else run["head_branch"] == "main"),
                    "Unexpected CI identity")
            if run["status"] == "completed":
                require(run["conclusion"] == "success", "CI failed: " + run["html_url"])
                print("Passed", run["html_url"], flush=True)
                return run
        time.sleep(12)
    raise SystemExit("Timed out waiting for CI")


def merge(repo, number, head, base):
    pr = api(repo, f"pulls/{number}")
    require(pr["state"] == "open" and not pr["draft"] and pr["head"]["repo"]["full_name"] == repo
            and pr["head"]["sha"] == head and pr["base"]["ref"] == "main" and pr["base"]["sha"] == base,
            "Review the PR head and base")
    run = ci(repo, head, number)
    match = re.fullmatch(rf"CI ({SHA}) PR {number}", run["display_title"])
    require(match, "Missing tested merge revision")
    tested = api(repo, "git/commits/" + match[1])
    require([p["sha"] for p in tested["parents"]] == [base, head], "Stale tested PR base")
    current(repo, base)
    command("gh", "pr", "merge", str(number), "--repo", repo, "--squash", "--match-head-commit", head)
    result = api(repo, f"pulls/{number}")
    require(result["merged"] and result["head"]["sha"] == head, "Merge pending or unexpected")
    sha = result["merge_commit_sha"]
    merged = api(repo, "git/commits/" + sha)
    require([p["sha"] for p in merged["parents"]] == [base] and merged["tree"] == tested["tree"],
            "Unexpected merge result. No dispatch.")
    current(repo, sha)
    return sha


def pin(base, web):
    branch = f"release/web-{web[:12]}-{base[:8]}"
    with tempfile.TemporaryDirectory() as tmp:
        def git(*args):
            return command("git", *args, cwd=tmp)

        git("clone", "--depth=1", "--branch", "main", f"https://github.com/{STACK}.git", ".")
        require(git("rev-parse", "HEAD") == base, "Integration base changed")
        path = Path(tmp, "stack.lock.json")
        original = path.read_text()
        old = json.loads(original)["components"]["web"]["revision"]
        if old == web:
            return base
        require(re.fullmatch(SHA, old) and original.count(old) == 1, "Ambiguous web pin")
        path.write_text(original.replace(old, web))
        command("make", "check", cwd=tmp)
        command("make", "verify", cwd=tmp)
        git("add", "stack.lock.json")
        git("commit", "-S", "-m", f"Pin tested web {web[:12]}", "--", "stack.lock.json")
        require(git("diff", "--name-only", base, "HEAD") == "stack.lock.json" and
                git("show", "HEAD:stack.lock.json") == original.replace(old, web).strip(), "Unexpected pin diff")
        head = git("rev-parse", "HEAD")
        current(WEB, web)
        current(STACK, base)
        git("push", "origin", f"HEAD:refs/heads/{branch}")
        url = command("gh", "pr", "create", "--repo", STACK, "--base", "main", "--head", branch,
                      "--title", f"Pin tested web {web[:12]}", "--body", f"Web-only release of {web}.")
        print(url, flush=True)
        number = int(url.rsplit("/", 1)[1])
    return merge(STACK, number, head, base)


def dispatch(stack, web, reason):
    current(WEB, web)
    current(STACK, stack)
    result = command("gh", "workflow", "run", "production.yml", "--repo", STACK, "--ref", "main",
                     "-f", "deploy=true", "-f", "scope=web-only", "-f", f"expected_sha={stack}",
                     "-f", f"reason={reason}")
    print(result, flush=True)
    match = re.search(r"https://github.com/baixada-cards/truco/actions/runs/(\d+)", result)
    require(match, "Dispatch may have succeeded. Inspect Production before any retry.")
    run_id = match[1]
    for _ in range(300):
        run = api(STACK, f"actions/runs/{run_id}")
        require(run["head_sha"] == stack and run["event"] == "workflow_dispatch" and
                run["path"] == ".github/workflows/production.yml" and run["head_branch"] == "main",
                "Unexpected dispatch. Inspect Production.")
        if run["status"] == "completed":
            require(run["conclusion"] == "success", "Inspect deployment and rollback: " + run["html_url"])
            jobs = api(STACK, f"actions/runs/{run_id}/jobs")["jobs"]
            require(any(j["name"] == "Deploy" and j["conclusion"] == "success" for j in jobs),
                    "No successful Deploy job")
            return run
        time.sleep(15)
    raise SystemExit("Inspect Production before retrying. The run may still be active.")


def elapsed(start, end):
    return int((datetime.fromisoformat(end.replace("Z", "+00:00")) -
                datetime.fromisoformat(start.replace("Z", "+00:00"))).total_seconds())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="Reviewed integration main SHA")
    parser.add_argument("--web", required=True, help="Reviewed web main SHA or open PR head SHA")
    parser.add_argument("--web-pr", type=int, help="Also squash this reviewed web PR")
    parser.add_argument("--web-base", help="Reviewed web main SHA before PR merge")
    parser.add_argument("--reason", required=True)
    parser.add_argument("--authorize-web-only", action="store_true",
                        help="Authorize merges and manual web-only production dispatch")
    args = parser.parse_args()
    require(args.reason.strip() and re.fullmatch(SHA, args.web) and re.fullmatch(SHA, args.base),
            "Supply a reason and exact 40-character revisions")
    if args.web_pr is not None:
        require(args.web_pr > 0 and re.fullmatch(SHA, args.web_base or ""), "Pin the web PR base")
    else:
        require(args.web_base is None, "--web-base requires --web-pr")
    current(STACK, args.base)
    current(WEB, args.web_base or args.web)
    if not args.authorize_web_only:
        print("Plan only. Merge web PR if specified, verify web CI, pin web through protected PR, "
              "verify stack CI, dispatch web-only and monitor smoke checks.")
        return
    web = merge(WEB, args.web_pr, args.web, args.web_base) if args.web_pr else args.web
    tested = ci(WEB, web)
    current(WEB, web)
    current(STACK, args.base)
    stack = pin(args.base, web)
    ci(STACK, stack)
    result = dispatch(stack, web, args.reason)
    print("Production passed", result["html_url"])
    print("Web CI completion to verified production (s):", elapsed(tested["updated_at"], result["updated_at"]))
    print("Dispatch to verified production (s):", elapsed(result["created_at"], result["updated_at"]))


if __name__ == "__main__":
    main()
