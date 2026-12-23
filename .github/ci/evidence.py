"""Check GitHub-owned PR run metadata. Never fetch or execute PR artifacts."""
import json
import os
import re
import subprocess
from datetime import datetime, timezone

SHA = r"[0-9a-f]{40}"


def require(value):
    if not value:
        raise ValueError("insufficient evidence")


def git(*args):
    return subprocess.check_output(["git", *args], text=True, timeout=10).strip()


def prove(repo, sha, before, api):
    require(repo in ("baixada-cards/truco-web", "baixada-cards/truco"))
    require(re.fullmatch(SHA, sha) and re.fullmatch(SHA, before))
    require(git("rev-parse", "HEAD") == sha and git("show", "-s", "--format=%P", sha) == before)
    require(not git("diff", "--name-only", before, sha, "--", ".github"))
    pr, = api(f"commits/{sha}/pulls")
    require(pr["merged_at"] and pr["merge_commit_sha"] == sha and pr["base"]["ref"] == "main")
    require(pr["base"]["repo"]["full_name"] == pr["head"]["repo"]["full_name"] == repo)
    head = pr["head"]["sha"]
    require(re.fullmatch(SHA, head))
    workflow = api("actions/workflows/ci.yml")
    runs = api(f"actions/workflows/ci.yml/runs?event=pull_request&head_sha={head}&per_page=1")
    run, = runs["workflow_runs"]
    require(run["event"] == "pull_request" and run["head_sha"] == head and
            run["head_repository"]["full_name"] == repo and run["repository"]["full_name"] == repo and
            run["workflow_id"] == workflow["id"] and run["path"] == ".github/workflows/ci.yml" and
            run["run_attempt"] == 1 and run["status"] == "completed" and run["conclusion"] == "success")
    age = datetime.now(timezone.utc) - datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
    require(0 <= age.total_seconds() <= 86400)
    # GitHub evaluates the run name from github.sha before executing PR code.
    match = re.fullmatch(rf"CI ({SHA}) PR {pr['number']}", run["display_title"])
    require(match)
    tested = api("git/commits/" + match[1])
    require(tested["sha"] == match[1] and [p["sha"] for p in tested["parents"]] == [before, head])
    require(tested["tree"]["sha"] == git("rev-parse", "HEAD^{tree}"))
    gate = "Browser" if repo.endswith("-web") else "Integration"
    required = ["Check", gate] + [f"{gate} shard {i}/4" for i in range(1, 5)]
    if gate == "Browser":
        required.append("Container")
    jobs = api(f"actions/runs/{run['id']}/attempts/1/jobs?per_page=100")
    require(jobs["total_count"] == len(jobs["jobs"]))
    for name in required:
        job, = [j for j in jobs["jobs"] if j["name"] == name]
        require(job["conclusion"] == "success")
        if name == gate or " shard " in name:
            step = "Run browser shard" if name != gate else "Require all four shards and exact coverage"
            require(any(s["name"] == step and s["conclusion"] == "success" for s in job["steps"]))
    return run["id"], match[1]


def main():
    repo = os.environ["GITHUB_REPOSITORY"]

    def api(path):
        return json.loads(subprocess.check_output(
            ["gh", "api", f"repos/{repo}/{path}"], text=True, timeout=10))

    try:
        run, tested = prove(repo, os.environ["GITHUB_SHA"], os.environ["BEFORE"], api)
    except (ValueError, KeyError, IndexError, TypeError, OSError, subprocess.SubprocessError):
        print("No matching trusted PR evidence. Running all browser shards.")
        return
    print(f"Verified merge {tested} in https://github.com/{repo}/actions/runs/{run}")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"run={int(run)}", file=output)


if __name__ == "__main__":
    main()
