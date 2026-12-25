from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from deploy import web_only
from scripts import release_web

with patch.dict("sys.modules", release_web=release_web):
    from scripts import release_timing


class Timing(unittest.TestCase):
    def test_intervals_include_handoffs(self):
        web = json.loads(Path("stack.lock.json").read_text())["components"]["web"]["revision"]
        head = "a" * 40
        evidence = [
            {"created_at": "2026-12-23T01:05:00Z"},
            {"workflow_runs": [dict(head_sha=web, conclusion="success", event="push",
                                    updated_at="2026-12-23T01:03:00Z")]},
            [{"merge_commit_sha": web, "head": {"sha": head}}],
            {"workflow_runs": [dict(head_sha=head, conclusion="success", event="pull_request",
                                    created_at="2026-12-23T01:00:00Z", html_url="example")]},
        ]
        output = StringIO()
        with patch.dict(os.environ, RELEASE_SCOPE="web-only", GITHUB_RUN_ID="1"), \
                patch.object(release_timing, "api", side_effect=evidence), \
                patch.object(release_timing, "datetime") as clock, redirect_stdout(output):
            clock.now.return_value = datetime(2026, 12, 23, 1, 8, tzinfo=timezone.utc)
            release_timing.report()
        self.assertIn("dispatch to verification 180", output.getvalue())
        self.assertIn("completion to verification 300", output.getvalue())
        self.assertIn("start to verification 480", output.getvalue())

    def test_web_workflow_update_alone_cannot_trigger_rollout(self):
        paths = [".github/workflows/ci.yml", ".github/ci/evidence.py", ".github/ci/test_evidence.py",
                 "README.md"]
        def verify():
            raw = b"".join(b":100644 100644 abc1234 def1234 M\0" + path.encode() + b"\0" for path in paths)
            with patch.object(web_only, "command", return_value="b"*40), \
                    patch.object(web_only.subprocess, "check_output", return_value=raw):
                web_only.verify_source("a"*40, "b"*40)
        with self.assertRaisesRegex(ValueError, "no presentation"):
            verify()
        paths.append("src/LiveGame.tsx")
        verify()
        paths.append("src/server/contract.ts")
        with self.assertRaisesRegex(ValueError, "outside web-only"):
            verify()
