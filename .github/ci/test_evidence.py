import unittest
from datetime import datetime, timezone
from unittest.mock import patch
import evidence


class EvidenceTests(unittest.TestCase):
    def fixture(self, gate):
        repo = "baixada-cards/truco" + ("-web" if gate == "Browser" else "")
        self.repo = repo
        self.sha, self.base, head, merge, tree = [c * 40 for c in "abcde"]
        identity = {"full_name": repo}
        self.pr = dict(merged_at="now", merge_commit_sha=self.sha, number=12,
                       base=dict(repo=identity, ref="main"), head=dict(repo=identity, sha=head))
        self.run = dict(event="pull_request", head_sha=head, head_repository=identity, repository=identity,
                        workflow_id=42, path=".github/workflows/ci.yml", run_attempt=1, id=100,
                        status="completed", conclusion="success", display_title=f"CI {merge} PR 12",
                        created_at=datetime.now(timezone.utc).isoformat())
        self.commit = dict(sha=merge, parents=[dict(sha=self.base), dict(sha=head)], tree=dict(sha=tree))
        names = [gate, "Check"] + [f"{gate} shard {i}/4" for i in range(1, 5)]
        if gate == "Browser":
            names.append("Container")
        self.jobs = [dict(name=n, conclusion="success", steps=[
            dict(name="Run browser shard" if n != gate else "Require all four shards and exact coverage",
                 conclusion="success")]) for n in names]
        self.answers = [[self.pr], dict(id=42), dict(workflow_runs=[self.run]), self.commit,
                        dict(total_count=len(names), jobs=self.jobs)]
        self.local = [self.sha, self.base, "", tree]

    def prove(self):
        with patch.object(evidence, "git", side_effect=self.local):
            return evidence.prove(self.repo, self.sha, self.base, unittest.mock.Mock(side_effect=self.answers))

    def test_both_suites(self):
        for gate in ("Integration", "Browser"):
            self.fixture(gate)
            self.assertEqual(self.prove(), (100, "d"*40))

    def test_fail_closed(self):
        for change in (
            lambda: self.pr.update(merge_commit_sha="f"*40),
            lambda: self.pr["head"].update(repo=dict(full_name="fork/truco")),
            lambda: self.run.update(event="push"),
            lambda: self.run.update(workflow_id=12),
            lambda: self.run.update(run_attempt=2),
            lambda: self.run.update(created_at="2020-01-01T00:00:00Z"),
            lambda: self.run.update(display_title="CI other"),
            lambda: self.run.update(conclusion="failure"),
            lambda: self.commit["tree"].update(sha="f"*40),
            lambda: self.commit["parents"].reverse(),
            lambda: self.jobs.pop(2),
            lambda: self.jobs[0]["steps"][0].update(conclusion="skipped"),
            lambda: self.jobs[2].update(conclusion="cancelled"),
            lambda: self.local.__setitem__(2, ".github/workflows/ci.yml"),
            lambda: self.local.__setitem__(1, "different base"),
        ):
            self.fixture("Browser")
            change()
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.prove()
