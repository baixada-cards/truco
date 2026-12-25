"""Read-only Cloud Run checks for an explicitly scoped web release.

Only the job-local baseline goes to disk. Never print service JSON or cookies.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SHA = r"[0-9a-f]{40}"
DIGEST = r"sha256:[0-9a-f]{64}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def command(*args):
    return subprocess.check_output(args, text=True, timeout=45).strip()


def cloud(*args):
    return json.loads(command("gcloud", *args, "--project", os.environ["GCP_PROJECT_ID"],
                              "--format=json", "--quiet"))


def registry_image(service, revision):
    env = os.environ
    path = (f"{env['GCP_REGION']}-docker.pkg.dev/{env['GCP_PROJECT_ID']}/"
            f"{env['GCP_ARTIFACT_REPOSITORY']}/{service}")
    require(re.fullmatch(SHA, revision), "invalid component revision")
    digest = cloud("artifacts", "docker", "images", "describe",
                   f"{path}:{revision}")["image_summary"]["digest"]
    require(re.fullmatch(DIGEST, digest), "invalid registry digest")
    return f"{path}@{digest}"


def stack_at(sha):
    require(re.fullmatch(SHA, sha), "invalid deployed stack label")
    command("git", "merge-base", "--is-ancestor", sha, os.environ["DEPLOY_SHA"])
    return json.loads(command("git", "show", f"{sha}:stack.lock.json"))


def compatible(old, current):
    # Includes every non-web pin, lock format, roles, versions and repository URLs.
    expected = json.loads(json.dumps(current))
    previous = old["components"]["web"]["revision"]
    require(re.fullmatch(SHA, previous), "invalid previous web revision")
    expected["components"]["web"]["revision"] = previous
    require(old == expected, "non-web stack changes require full-stack review")
    return previous


# The extra files in web PR 123 are client analysis, its test and an offline
# audit tool. Limit this review to the specific transition from PR 122.
LEARN_RELEASE = ("00bc023d2bc09f5b4c89da07452e341fecf2bb62",
                 "9b680ab9766e390174b928c0f609f226537e1959")
LEARN_FILES = frozenset({"scripts/audit-learn.mjs", "src/lib/learn.ts",
                         "src/lib/study-link.test.ts", "src/lib/use-learn.ts"})

# Web PRs 125–127 change the opening canvas, grading, rival selection and
# browser history. The session client passes Practice to local recording only.
PRACTICE_RELEASE = ("3074eddab641b63262b54189a1fffec113e8efac",
                    "ea125e055191f6b7ea7d7980787ddc861a4a0eef")
PRACTICE_FILES = frozenset({
    "src/arrival/player.js",
    "src/lib/learn.ts",
    "src/lib/learn.worker.ts",
    "src/lib/live-bot-selection.test.ts",
    "src/lib/live-bot-selection.ts",
    "src/lib/live-game-status.ts",
    "src/lib/live-match-setup-preferences.ts",
    "src/lib/live-recent-match.test.ts",
    "src/lib/live-recent-match.ts",
    "src/lib/offline-store.ts",
    "src/lib/scorebook.test.ts",
    "src/lib/scorebook.ts",
    "src/lib/session-api.ts",
    "src/lib/study-link.test.ts",
    "src/lib/use-learn.ts",
    "src/lib/use-live-shortcuts.ts",
    "src/lib/use-rival-name.ts",
})


# Web PR 128 packages pinned public Study positions in the web image and
# adds optional local Scorebook data. No server, session or API changes.
COMPACT_PRACTICE_RELEASE = ("ea125e055191f6b7ea7d7980787ddc861a4a0eef",
                            "b489c8855b6c742b8a30cca755d595a6146c17bd")
COMPACT_PRACTICE_FILES = frozenset({
    ".dockerignore",
    ".gitignore",
    "Dockerfile",
    "next.config.mjs",
    "package.json",
    "scripts/pack-practice.mjs",
    "src/lib/offline-store.ts",
    "src/lib/practice-page.test.ts",
    "src/lib/practice-page.ts",
    "src/lib/practice-review.ts",
    "src/lib/practice-source.ts",
    "src/lib/scorebook.ts",
    "src/lib/use-learn.ts",
})


# Web PR 129 adds a read-only lookup of pinned public Study positions.
# Its build and routing changes apply only to this reviewed web transition.
PRACTICE_GRID_RELEASE = ("b489c8855b6c742b8a30cca755d595a6146c17bd",
                         "c7aaad9e9ab22d125f9231513ba176f30ae5e9fd")
PRACTICE_GRID_FILES = frozenset({
    ".dockerignore",
    ".gitignore",
    "Dockerfile",
    "app/practice/v2/[source]/[key]/route.ts",
    "scripts/pack-practice.mjs",
    "scripts/pin-practice.mjs",
    "src/lib/learn.ts",
    "src/lib/practice-page.test.ts",
    "src/lib/practice-page.ts",
    "src/lib/practice-pins.ts",
    "src/lib/use-learn.ts",
    "src/server/practice-grid.ts",
})


def check_paths(paths, *, transition=None):
    # Restrict automatic eligibility to presentation, tests and documentation.
    # Unknown files, BFF, persistence, worker, build and migration changes stop here.
    allowed = re.compile(
        r"(?:src/(?:components/.*|arrival/.*|LiveGame|ScorebookReplay|LocalHistory)\.(?:tsx|css|module\.css)"
        r"|src/(?:StudyLab|StudyTableView)\.tsx|src/lib/study-data(?:\.test)?\.ts"
        r"|src/[^/]+\.css|messages/[^/]+\.json|public/.*\.(?:png|webp|jpg|avif|woff2|svg|m4a|wav)"
        r"|[^/]+\.md)"
    )
    for path in paths:
        if transition == LEARN_RELEASE and path in LEARN_FILES:
            continue
        if transition == PRACTICE_RELEASE and path in PRACTICE_FILES:
            continue
        if transition == COMPACT_PRACTICE_RELEASE and path in COMPACT_PRACTICE_FILES:
            continue
        if transition == PRACTICE_GRID_RELEASE and path in PRACTICE_GRID_FILES:
            continue
        # .github is excluded from the web Docker build context.
        if path in {".github/workflows/ci.yml", ".github/ci/evidence.py", ".github/ci/test_evidence.py"}:
            continue
        if path.startswith(("tests/", "docs/")):
            continue
        require(allowed.fullmatch(path) and not re.search(
            r"migrat|schema|checkpoint|session|storage|service.worker", path, re.I
        ), "web changes outside presentation scope")


def verify_source(previous, current):
    require(previous != current, "web revision already serving")
    web = ("git", "-C", ".components/web")
    require(command(*web, "rev-parse", "HEAD") == current, "unexpected web checkout")
    # Materialization uses a shallow fetch. Resolve both exact public trees.
    command(*web, "fetch", "--no-tags", "--depth=1", "origin", previous)
    names = subprocess.check_output(
        [*web, "diff", "--no-renames", "--name-only", "-z", previous, current],
        text=True, timeout=45,
    )
    paths = names.rstrip("\0").split("\0") if names else []
    check_paths(paths, transition=(previous, current))
    require(any(path.startswith(("src/", "public/", "messages/")) for path in paths),
            "no presentation changes to release")


def check_annotations(meta, *, service, server):
    annotations = meta["annotations"]
    expected = ({"run.googleapis.com/ingress": "all", "run.googleapis.com/maxScale": "1"}
                if service else {
                    "autoscaling.knative.dev/maxScale": "1",
                    "run.googleapis.com/cpu-throttling": "true",
                    "run.googleapis.com/startup-cpu-boost": "false",
                    "run.googleapis.com/execution-environment": "gen2" if server else "gen1",
                })
    ignored = {"run.googleapis.com/" + name for name in (
        "client-name", "client-version", "operation-id", "ingress-status", "urls")}
    ignored.update(("serving.knative.dev/creator", "serving.knative.dev/lastModifier"))
    require({k: v for k, v in annotations.items() if k not in ignored} == expected,
            "unexpected Cloud Run scaling, ingress or runtime annotations")


def expected_spec(server, image, url):
    env = os.environ
    service = env["SERVER_SERVICE" if server else "WEB_SERVICE"]
    values = {"NODE_ENV": "production"}
    if server:
        values.update(
            TRUCO_SESSION_IDLE_TTL_SECONDS="1800",
            TRUCO_SESSION_MAX_ACTIVE_PER_SUBJECT="5",
            TRUCO_SESSION_CREATE_RATE_LIMIT_WINDOW_SECONDS="300",
            TRUCO_SESSION_CREATE_RATE_LIMIT_MAX="10",
            TRUCO_OPENROUTER_MODEL="google/gemini-3.1-flash-lite",
            TRUCO_OPENROUTER_REFERER="https://truco.baixada.cards",
            TRUCO_OPENROUTER_TITLE="Baixada Truco",
            SOLVER_POLICY_DIR=env["SOLVER_POLICY_MOUNT"],
            TRUCO_SEED_POSTERIOR_BUDGET_MS=env["SOLVER_POSTERIOR_BUDGET_MS"],
        )
        secrets = {
            "OPENROUTER_API_KEY": ("truco-openrouter-api-key", "latest"),
            "TRUCO_CHECKPOINT_KEY": ("truco-checkpoint-key", "1"),
        }
    else:
        values.update(TRUCO_ENGINE_SERVICE_URL=url, TRUCO_ENGINE_SERVICE_AUDIENCE=url,
                      STUDY_LAB_MODE="public",
                      STUDY_MANIFEST_URL="https://storage.googleapis.com/truco-study-artifacts/releases/20260717-full-225-v1/manifest.json")
        secrets = {"TRUCO_ANON_COOKIE_SECRET": ("truco-anonymous-cookie-secret", "latest")}
    variables = [{"name": k, "value": v} for k, v in values.items()]
    for name, (ref, version) in secrets.items():
        variables.append({"name": name, "valueFrom": {"secretKeyRef": {"key": version, "name": ref}}})
    container = {
        "image": image,
        "env": sorted(variables, key=lambda e: e["name"]),
        "ports": [{"containerPort": 8080, "name": "http1"}],
        "resources": {"limits": {"cpu": "1", "memory": "1Gi" if server else "512Mi"}},
        "startupProbe": {"failureThreshold": 1, "periodSeconds": 240,
                         "tcpSocket": {"port": 8080}, "timeoutSeconds": 240},
    }
    spec = {
        "containers": [container], "containerConcurrency": 1 if server else 32,
        "serviceAccountName": f"{service}-runtime@{env['GCP_PROJECT_ID']}.iam.gserviceaccount.com",
        "timeoutSeconds": 120 if server else 60,
    }
    if server:
        container["volumeMounts"] = [{"name": "solver-policy", "mountPath": env["SOLVER_POLICY_MOUNT"]}]
        spec["volumes"] = [{"name": "solver-policy", "csi": {
            "driver": "gcsfuse.run.googleapis.com", "readOnly": True,
            "volumeAttributes": {"bucketName": env["SOLVER_POLICY_BUCKET"],
                                 "mountOptions": "only-dir=releases/" + env["SOLVER_POLICY_RELEASE"]},
        }}]
    return spec


def ready(resource):
    conditions = resource["status"]["conditions"]
    return [c["status"] for c in conditions if c["type"] == "Ready"] == ["True"]


def inspect(server, lock, server_url=None, candidate=False, restored=False):
    env = os.environ
    name = env["SERVER_SERVICE" if server else "WEB_SERVICE"]
    region = ("--region", env["GCP_REGION"])
    service = cloud("run", "services", "describe", name, *region)
    meta, status = service["metadata"], service["status"]
    require(meta["name"] == name and ready(service) and
            str(meta["generation"]) == str(status["observedGeneration"]), "service not settled")
    check_annotations(meta, service=True, server=server)
    traffic = status["traffic"]
    require(len(traffic) == 1 and traffic[0]["percent"] == 100 and not traffic[0].get("tag"),
            "expected one untagged revision serving all traffic")
    serving = traffic[0]["revisionName"]
    target = status["latestCreatedRevisionName"] if candidate else serving
    require(re.fullmatch(re.escape(name) + r"-[a-z0-9-]+", target), "invalid revision")
    # Traffic rollback leaves the failed web template in place. Validate its
    # settings below, but use the actual serving revision for the old digest.
    pinned_web = not server and not candidate and target != status["latestCreatedRevisionName"]
    # While traffic is pinned, latestReady can still refer to the old web.
    # Check the staged revision's own Ready condition and digest below.
    if not restored and not pinned_web and not candidate:
        require(target == status["latestReadyRevisionName"] == status["latestCreatedRevisionName"],
                "pending or unexpected revision")
    revision = cloud("run", "revisions", "describe", target, *region)
    labels = revision["metadata"]["labels"]
    require(ready(revision) and revision["metadata"]["name"] == target and
            labels["serving.knative.dev/service"] == name and
            labels["serving.knative.dev/serviceUid"] == meta["uid"] and
            labels["baixada-component"] == name, "wrong or unready revision")
    stack = labels["baixada-stack"]
    old = stack_at(stack)
    previous = compatible(old, lock)
    pin = old["components"]["server"]["revision"] if server else previous
    image = registry_image(name, pin)
    require(revision["status"]["imageDigest"] == image, "serving digest differs from registry")
    check_annotations(revision["metadata"], service=False, server=server)
    expected = expected_spec(server, image, server_url)
    resources = [revision]
    if not restored:
        template = service["spec"]["template"]
        check_annotations(template["metadata"], service=False, server=server)
        if pinned_web:
            template["spec"]["containers"][0]["image"] = image
        resources.append(template)
    for resource in resources:
        spec = resource["spec"]
        container = spec["containers"][0]
        container.pop("name", None)  # generated on revisions only
        container["env"].sort(key=lambda e: e["name"])
        require(spec == expected, "runtime contract or image drift")
    policy = cloud("run", "services", "get-iam-policy", name, *region)
    member = (f"serviceAccount:{env['WEB_SERVICE']}-runtime@{env['GCP_PROJECT_ID']}.iam.gserviceaccount.com"
              if server else "allUsers")
    require(policy["bindings"] == [{"role": "roles/run.invoker", "members": [member]}],
            "unexpected invocation policy")
    require(re.fullmatch(r"https://[a-z0-9.-]+\.run\.app", status["url"]), "unexpected service URL")
    return dict(name=target, uid=revision["metadata"]["uid"], serving=serving, stack=stack,
                image=image, pin=pin, url=status["url"])


def guard(phase):
    env = os.environ
    root = Path(env["RUNNER_TEMP"])
    baseline = root / "web-only.json"
    candidate = root / "candidate.json"
    lock = json.loads(Path("stack.lock.json").read_text())
    if phase == "prepare":
        server = inspect(True, lock)
        web = inspect(False, lock, server["url"])
        verify_source(web["pin"], lock["components"]["web"]["revision"])
        baseline.write_text(json.dumps(dict(server=server, web=web)))
        return
    saved = json.loads(baseline.read_text())
    with ThreadPoolExecutor(max_workers=2) as pool:
        checking_server = pool.submit(inspect, True, lock)
        web = inspect(False, lock, saved["server"]["url"], candidate=phase == "candidate",
                      restored=phase == "restored")
        server = checking_server.result()
    require(server == saved["server"], "server changed during release")
    if phase in ("before", "restored"):
        require(web == saved["web"], "unexpected web rollback target")
    elif phase == "candidate":
        require(web["serving"] == saved["web"]["name"] and web["name"] != web["serving"]
                and web["stack"] == env["DEPLOY_SHA"] and web["image"] == env["WEB_IMAGE"]
                and web["url"] == saved["web"]["url"], "unexpected web candidate or early traffic")
        web["serving"] = web["name"]
        candidate.write_text(json.dumps(web))
    elif phase == "after":
        require(web == json.loads(candidate.read_text()), "unexpected serving web revision")
    else:
        raise ValueError("invalid verification phase")


if __name__ == "__main__":
    try:
        guard(sys.argv[1])
    except (KeyError, TypeError, IndexError, OSError, subprocess.SubprocessError, json.JSONDecodeError):
        sys.exit("Web-only verification failed: unavailable or malformed release evidence")
    except ValueError as error:
        sys.exit(f"Web-only verification failed: {error}")
