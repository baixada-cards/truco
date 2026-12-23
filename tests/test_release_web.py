"""Rehearse the operator command without network, Git writes or dispatches."""
import json
from pathlib import Path
import subprocess
import sys
import textwrap
import unittest
from unittest.mock import patch

from scripts import release_web as release

BASE, HEAD, MERGE, WEB, STACK = [c*40 for c in "abcde"]
ARGS = ["release_web", "--base", BASE, "--web", HEAD, "--reason", "test"]


class Release(unittest.TestCase):
    def test_plan_cannot_mutate(self):
        with patch.object(sys, "argv", ARGS), patch.object(release, "command") as cmd:
            cmd.side_effect = [json.dumps(dict(protected=True, commit=dict(sha=s))) for s in (BASE, HEAD)]
            release.main()
            self.assertEqual(cmd.call_count, 2)
            for call in cmd.call_args_list:
                self.assertEqual(call.args[:2], ("gh", "api"))
                self.assertTrue(call.args[-1].endswith("/branches/main"))

    def test_moved_main_or_failed_ci_stops_before_pin(self):
        for protected, sha in ((False, BASE), (True, HEAD)):
            with patch.object(release, "api", return_value=dict(protected=protected, commit=dict(sha=sha))), \
                    self.assertRaises(SystemExit):
                release.current(release.STACK, BASE)
        with patch.object(sys, "argv", ARGS + ["--authorize-web-only"]), \
                patch.object(release, "current"), patch.object(release, "ci", side_effect=SystemExit), \
                patch.object(release, "pin") as pin, patch.object(release, "dispatch") as dispatch:
            with self.assertRaises(SystemExit):
                release.main()
            pin.assert_not_called()
            dispatch.assert_not_called()

    def test_authorization_orders_both_ci_gates_before_dispatch(self):
        calls = []
        def ci(repo, sha):
            calls.append((repo, sha))
            return {"updated_at": "2026-01-01T00:00:00Z"}
        def dispatch(stack, web, reason):
            calls.append((stack, web, reason))
            return dict(html_url="example", created_at="2026-01-01T00:02:00Z",
                        updated_at="2026-01-01T00:04:00Z")
        args = ARGS + ["--web-pr", "3", "--web-base", MERGE, "--authorize-web-only"]
        with patch.object(sys, "argv", args), patch.object(release, "current"), \
                patch.object(release, "merge", return_value=WEB), patch.object(release, "ci", ci), \
                patch.object(release, "pin", return_value=STACK) as pin, patch.object(release, "dispatch", dispatch):
            release.main()
            pin.assert_called_once_with(BASE, WEB)
        self.assertEqual(calls, [(release.WEB, WEB), (release.STACK, STACK), (STACK, WEB, "test")])

    def test_mismatched_merge_tree_stops(self):
        pr = dict(state="open", draft=False, head=dict(repo=dict(full_name=release.WEB), sha=HEAD),
                  base=dict(ref="main", sha=BASE), merged=True, merge_commit_sha=WEB)
        tested = dict(parents=[dict(sha=BASE), dict(sha=HEAD)], tree=dict(sha="tree"))
        merged = dict(parents=[dict(sha=BASE)], tree=dict(sha="other"))
        with patch.object(release, "api", side_effect=[pr, tested, pr, merged]), \
                patch.object(release, "command") as cmd, patch.object(release, "current"), \
                patch.object(release, "ci", return_value={"display_title": f"CI {MERGE} PR 2"}):
            with self.assertRaisesRegex(SystemExit, "merge result"):
                release.merge(release.WEB, 2, HEAD, BASE)
            self.assertIn("--match-head-commit", cmd.call_args.args)

    def test_dispatch_is_exact_and_never_repeated(self):
        url = "https://github.com/baixada-cards/truco/actions/runs/42"
        run = dict(head_sha=STACK, event="workflow_dispatch", path=".github/workflows/production.yml",
                   head_branch="main", status="completed", conclusion="success", html_url=url)
        for result in ("unknown", url):
            with patch.object(release, "command", return_value=result) as cmd, patch.object(release, "current"), \
                    patch.object(release, "api", side_effect=[run, {"jobs": [dict(name="Deploy", conclusion="skipped")]}]):
                with self.assertRaises(SystemExit):
                    release.dispatch(STACK, WEB, "test")
                self.assertEqual(cmd.call_count, 1)
                self.assertIn("expected_sha=" + STACK, cmd.call_args.args)
                self.assertIn("scope=web-only", cmd.call_args.args)

    def test_real_production_gate_rejects_stale_or_missing_authorization(self):
        workflow = Path(".github/workflows/production.yml").read_text()
        step = textwrap.dedent(workflow.split("- name: Require the exact protected main revision")[1]
                               .split("run: |\n")[1].split("\n      - ")[0])
        for deploy, expected, ok in (("true", "", False), ("true", HEAD, False),
                                     ("false", "", True), ("true", BASE, True)):
            result = subprocess.run(["bash", "-c", 'git() { echo "$GITHUB_SHA"; }\n' + step],
                                    env=dict(DEPLOY=deploy, EXPECTED_SHA=expected, GITHUB_SHA=BASE,
                                             GITHUB_REF="refs/heads/main", GITHUB_REF_PROTECTED="true"),
                                    capture_output=True)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
