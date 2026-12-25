"""Check the public web diff or print a draft for protected integration review."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

RECORD = Path("deploy/web-review.json")
WEB = "https://github.com/baixada-cards/truco-web.git"

# These require semantic review of the exact diff. Never grant an entire
# directory, all route handlers, or a generic build/configuration exception.
REVIEWABLE = frozenset({
    "scripts/audit-learn.mjs",
    "src/lib/learn.ts",
    "src/lib/use-learn.ts",
    "src/lib/study-link.test.ts",
    "src/lib/practice-page.ts",
    "src/lib/practice-page.test.ts",
    "src/lib/practice-review.ts",
    "src/lib/practice-source.ts",
    "src/lib/practice-pins.ts",
    "scripts/pack-practice.mjs",
    "scripts/pin-practice.mjs",
    "app/practice/v2/[source]/[key]/route.ts",
    "src/server/practice-grid.ts",
})
PACKAGING = {"Dockerfile", ".dockerignore", ".gitignore"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_pins(previous, current):
    require(all(isinstance(sha, str) and re.fullmatch("[0-9a-f]{40}", sha)
                for sha in (previous, current)), "expected full web commits")
    require(previous != current, "web revision already serving")


def review_paths(paths):
    """Reject unsupported files and return the exact subset needing review."""
    allowed = re.compile(
        r"(?:src/(?:components/.*|arrival/.*|LiveGame|ScorebookReplay|LocalHistory)\.(?:tsx|css|module\.css)"
        r"|src/(?:StudyLab|StudyTableView)\.tsx|src/lib/study-data(?:\.test)?\.ts"
        r"|src/[^/]+\.css|messages/[^/]+\.json|public/.*\.(?:png|webp|jpg|avif|woff2|svg|m4a|wav)"
        r"|[^/]+\.md)"
    )
    extra = []
    for path in paths:
        if path in REVIEWABLE or path in PACKAGING:
            extra.append(path)
            continue
        # .github is excluded from the web Docker build context.
        if path in {".github/workflows/ci.yml", ".github/ci/evidence.py", ".github/ci/test_evidence.py"}:
            continue
        if path.startswith(("tests/", "docs/")):
            continue
        require(allowed.fullmatch(path) and not re.search(
            r"migrat|schema|checkpoint|session|storage|service.worker|auth|cookie|private|secret|credential|token|/api/",
            path, re.I
        ), f"outside web-only scope: {path!r}")
    return sorted(extra)


def runtime_instructions(dockerfile):
    # Keep every other byte, including the stage boundaries and line continuations.
    # Only the named chart inputs and the optional grid output may differ.
    inputs = rb"(?:practice-(?:pins|source|page|review)|learn|study-(?:link|string|data))"
    dockerfile = re.sub(rb"(?m)^COPY (?:src/lib/" + inputs + rb"\.ts )+src/lib/\n",
                        b"COPY <chart inputs> src/lib/\n", dockerfile)
    dockerfile = dockerfile.replace(
        b'\nRUN mkdir -p out/practice out/practice-grid && if [ -n "$NEXT_PUBLIC_STUDY_MANIFEST_URL" ]; then \\\n',
        b'\nRUN mkdir -p out/practice && if [ -n "$NEXT_PUBLIC_STUDY_MANIFEST_URL" ]; then \\\n')
    practice = b"\nCOPY --from=practice --chown=node:node /pack/out/practice ./public/practice\n"
    grid = b"COPY --from=practice --chown=node:node /pack/out/practice-grid ./practice-grid\n"
    return dockerfile.replace(practice + grid, practice)


def check_packaging(path, old, new):
    if path == "Dockerfile":
        require(runtime_instructions(old) == runtime_instructions(new),
                "Dockerfile changes outside Practice packaging")
    else:
        require(old.endswith(b"\n") and new.startswith(old) and
                new[len(old):] in (b"public/practice/\n", b"practice-grid/\n"),
                "only appending a Practice output exclusion is permitted")


def inspect_diff(repo, previous, current):
    check_pins(previous, current)

    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], timeout=45)

    raw = git("diff", "--raw", "-z", "--no-renames", "--ignore-submodules=none", previous, current, "--")
    require(raw.endswith(b"\0"), "empty or incomplete web diff")
    fields = raw[:-1].decode("utf-8").split("\0")
    paths = []
    for info, path in zip(fields[::2], fields[1::2], strict=True):
        old, new, _, _, status = info.removeprefix(":").split()
        require((old, new, status) in {
            ("000000", "100644", "A"), ("100644", "100644", "M"), ("100644", "000000", "D")
        }, "unexpected web file mode or type")
        if path in REVIEWABLE or path in PACKAGING:
            require(status != "D", "cannot remove reviewed web files")
        if path in PACKAGING:
            require(status == "M", "expected existing packaging files")
            check_packaging(path, git("show", f"{previous}:{path}"), git("show", f"{current}:{path}"))
        paths.append(path)
    extra = review_paths(paths)
    require(any(path.startswith(("src/", "public/", "messages/")) for path in paths),
            "no presentation changes to release")
    return extra


def parse_review(text):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate web review key")
        return dict(pairs)

    record = json.loads(text, object_pairs_hook=unique)
    require(isinstance(record, dict) and set(record) == {"previous", "current", "paths", "reason"}
            and isinstance(record["reason"], str) and record["reason"].strip(),
            "expected exact web review fields and a review reason")
    check_pins(record["previous"], record["current"])
    paths = record["paths"]
    require(isinstance(paths, list) and paths and all(isinstance(p, str) for p in paths)
            and paths == sorted(set(paths)) and set(paths) <= REVIEWABLE | PACKAGING,
            "expected a sorted, unique list of reviewable files")
    return record


def check_review(record, previous, current, paths):
    require(paths and record["previous"] == previous and record["current"] == current
            and record["paths"] == paths, "web review does not match the serving pin, target and changed paths")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", metavar="SERVING_WEB_SHA", help="print an incomplete review for the locked target")
    args = parser.parse_args()
    web = json.loads(Path("stack.lock.json").read_text())["components"]["web"]
    current = web["revision"]
    if args.draft is None:
        if not RECORD.exists():
            return
        record = parse_review(RECORD.read_text())
        if record["current"] != current:
            print("No review for this pin. Only presentation changes qualify for web-only.")
            return
        previous = record["previous"]
    else:
        previous = args.draft

    require(web["repository"] == WEB, "unexpected public web repository")
    check_pins(previous, current)
    with tempfile.TemporaryDirectory() as repo:
        def git(*args):
            subprocess.run(["git", "-C", repo, *args], check=True, timeout=60)

        git("init", "--quiet", "--bare")
        git("remote", "add", "origin", WEB)
        git("fetch", "--quiet", "--depth=1", "--filter=blob:none", "--no-tags", "origin", previous, current)
        paths = inspect_diff(repo, previous, current)
    if args.draft is None:
        check_review(record, previous, current, paths)
        print("Verified web review against both public trees")
    elif paths:
        print(json.dumps(dict(previous=previous, current=current, paths=paths, reason=""), indent=2))
    else:
        print("Presentation changes only. No additional review record needed.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Web review failed: {error}") from None
