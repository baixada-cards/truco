"""Exercise the same tree comparison used by CI and the production guard."""
from contextlib import chdir, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from deploy import web_review as review

PREVIOUS, CURRENT = "a"*40, "b"*40
ROUTE = "app/practice/v2/[source]/[key]/route.ts"
READER = "src/server/practice-grid.ts"
LEARN = "src/lib/learn.ts"
EXTRA = [ROUTE, LEARN, READER]
RECORD = dict(previous=PREVIOUS, current=CURRENT, paths=EXTRA,
              reason="Public pinned charts only. The lookup uses no session state.")


class WebReviewTests(unittest.TestCase):
    def test_review_is_required_for_named_files_only(self):
        self.assertEqual(review.review_paths(["src/StudyLab.tsx", "docs/learn.md", *EXTRA]), EXTRA)
        for path in ("src/lib/practice-pins.ts", "scripts/pack-practice.mjs", "scripts/pin-practice.mjs",
                     "scripts/audit-learn.mjs", "src/lib/use-learn.ts", "src/lib/study-link.test.ts",
                     ".dockerignore", ".gitignore", "Dockerfile"):
            with self.subTest(path=path):
                self.assertEqual(review.review_paths([path]), [path])

    def test_review_cannot_extend_scope(self):
        for path in ("app/api/game/session/route.ts", "app/practice/v2/other/route.ts",
                     "app/practice/v2/[source]/[key]/other.ts", "src/server/other.ts",
                     "src/server/anonymous-subject.ts", "src/lib/session-api.ts", "src/lib/offline-store.ts",
                     "src/components/Auth.tsx", "src/components/api/Route.tsx", "public/private/a.png",
                     "src/components/Cookie.tsx", "src/lib/learn.worker.ts", "src/lib/practice-admin.ts",
                     "scripts/sync_private_audio.py", "private-audio.lock.json", "public/sw.js",
                     ".github/workflows/production.yml", "deploy/web_only.py", "next.config.mjs",
                     "package.json", "pnpm-lock.yaml", ".env", "scripts/pack-other.mjs"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                review.review_paths([*EXTRA, path])

    def test_exact_pair_and_complete_path_list(self):
        record = review.parse_review(json.dumps(RECORD))
        review.check_review(record, PREVIOUS, CURRENT, EXTRA)
        for previous, current in ((CURRENT, PREVIOUS), ("c"*40, CURRENT), (PREVIOUS, "c"*40)):
            with self.subTest(previous=previous, current=current), self.assertRaises(ValueError):
                review.check_review(record, previous, current, EXTRA)
        for paths in ([], EXTRA[:-1], EXTRA + [LEARN], ["*"], EXTRA + ["src/lib/session-api.ts"]):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                review.check_review(dict(record, paths=paths), PREVIOUS, CURRENT, EXTRA)

    def test_incomplete_or_ambiguous_reviews_fail(self):
        for text in ("", "null", "{}", json.dumps(dict(RECORD, override=True)),
                     json.dumps(dict(RECORD, reason=" ")), json.dumps(dict(RECORD, reason=True)),
                     '{"reason":"other",' + json.dumps(RECORD)[1:]):
            with self.subTest(text=text), self.assertRaises(ValueError):
                review.parse_review(text)

    def test_invalid_pins_and_unreviewable_paths_fail_before_fetch(self):
        for change in (dict(current="main"), dict(previous=CURRENT), dict(previous="a"*39),
                       dict(paths=["*"]), dict(paths=[ROUTE, ROUTE]), dict(paths=None),
                       dict(paths=["src/lib/session-api.ts"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                review.parse_review(json.dumps(dict(RECORD, **change)))

    def test_draft_is_incomplete_and_ci_recomputes_the_diff(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp), patch.object(subprocess, "run") as run, \
                patch.object(review, "inspect_diff", return_value=EXTRA) as diff, redirect_stdout(StringIO()) as out:
            Path("stack.lock.json").write_text(json.dumps({
                "components": {"web": {"repository": review.WEB, "revision": CURRENT}}
            }))
            with patch.object(sys, "argv", ["web_review", "--draft", PREVIOUS]):
                review.main()
            self.assertEqual(json.loads(out.getvalue()), dict(RECORD, reason=""))
            self.assertFalse(review.RECORD.exists())
            review.RECORD.parent.mkdir()
            review.RECORD.write_text(json.dumps(RECORD))
            with patch.object(sys, "argv", ["web_review"]):
                review.main()
                diff.return_value = [LEARN]
                with self.assertRaisesRegex(ValueError, "does not match"):
                    review.main()
                run.reset_mock()
                review.RECORD.write_text(json.dumps(dict(RECORD, current="d"*40)))
                review.main()
                run.assert_not_called()

    def test_packaging_cannot_change_runtime_or_expand_build_context(self):
        old = (b"COPY src/lib/learn.ts src/lib/\n"
               b'RUN mkdir -p out/practice && if [ -n "$NEXT_PUBLIC_STUDY_MANIFEST_URL" ]; then \\\n'
               b"    node scripts/pack-practice.mjs; fi\n"
               b"COPY --from=practice --chown=node:node /pack/out/practice ./public/practice\n"
               b"USER node\n")
        new = old.replace(b"COPY src", b"COPY src/lib/practice-pins.ts src").replace(
            b"out/practice &&", b"out/practice out/practice-grid &&").replace(
            b"USER", b"COPY --from=practice --chown=node:node /pack/out/practice-grid ./practice-grid\nUSER")
        review.check_packaging("Dockerfile", old, new)
        for edited in (new.replace(b"USER node", b"USER root"), new + b"RUN echo extra\n",
                       new.replace(b"practice-pins", b"session-api"), new.replace(b"./practice-grid\n", b"./public/\n")):
            with self.subTest(edited=edited), self.assertRaises(ValueError):
                review.check_packaging("Dockerfile", old, edited)
        for path in (".gitignore", ".dockerignore"):
            review.check_packaging(path, b".env\n", b".env\npractice-grid/\n")
            for edited in (b"practice-grid/\n", b".env\n!.env\n", b".env\npractice-grid/\n!private\n"):
                with self.subTest(path=path, edited=edited), self.assertRaises(ValueError):
                    review.check_packaging(path, b".env\n", edited)

    def test_real_git_trees_include_both_sides_of_renames_and_file_modes(self):
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            def git(*args):
                return subprocess.check_output(["git", *args], text=True).strip()

            def tree():
                git("add", "-A")
                return git("write-tree")

            git("init", "-q")
            Path("src/server").mkdir(parents=True)
            Path("src/StudyLab.tsx").write_text("view")
            blocked = Path("src/server/game-session.ts")
            blocked.write_text("server")
            previous = tree()
            Path("README.md").write_text("docs only")
            with self.assertRaisesRegex(ValueError, "no presentation"):
                review.inspect_diff(".", previous, tree())
            Path("src/StudyLab.tsx").write_text("changed")
            self.assertEqual(review.inspect_diff(".", previous, tree()), [])
            blocked.rename(READER)
            with self.assertRaisesRegex(ValueError, "outside web-only"):
                review.inspect_diff(".", previous, tree())
            Path(READER).rename(blocked)
            Path(READER).write_text("public reader")
            current = tree()
            self.assertEqual(review.inspect_diff(".", previous, current), [READER])
            with self.assertRaisesRegex(ValueError, "remove"):
                review.inspect_diff(".", current, previous)
            Path("src/StudyLab.tsx").unlink()
            Path("src/StudyLab.tsx").symlink_to(blocked)
            with self.assertRaisesRegex(ValueError, "mode"):
                review.inspect_diff(".", previous, tree())
