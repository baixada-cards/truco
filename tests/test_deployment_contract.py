from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DeploymentContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.workflow = (ROOT / ".github/workflows/production.yml").read_text()

    def test_workflow_is_manual_and_dry_by_default(self) -> None:
        self.assertIn("workflow_dispatch:", self.workflow)
        self.assertNotIn("\n  push:", self.workflow)
        self.assertIn("default: false", self.workflow)
        self.assertIn("environment:\n      name: production", self.workflow)

    def test_workflow_uses_ephemeral_cloud_identity_and_private_audio(self) -> None:
        self.assertIn("id-token: write", self.workflow)
        self.assertIn("google-github-actions/auth@", self.workflow)
        self.assertIn("audio:sync-private", self.workflow)
        self.assertIn("audio:verify-private", self.workflow)
        self.assertNotIn("upload-artifact", self.workflow)
        self.assertNotIn("service-account-key", self.workflow)

    def test_workflow_deploys_bounded_private_server_and_public_web(self) -> None:
        server, web = self.workflow.split('gcloud run deploy "$WEB_SERVICE"')
        self.assertIn("--concurrency 1 ", server)
        self.assertIn("--cpu 1 ", web)
        self.assertIn("--concurrency 32 ", web)
        self.assertIn('node scripts/smoke_web_assets.mjs "$web_url"', web)
        self.assertEqual(self.workflow.count("--max-instances 1"), 2)
        self.assertEqual(self.workflow.count("--min-instances 0"), 2)
        self.assertEqual(self.workflow.count("--max 1"), 2)
        self.assertEqual(self.workflow.count("--min 0"), 2)
        self.assertIn("--no-allow-unauthenticated", self.workflow)
        self.assertIn("--allow-unauthenticated", self.workflow)
        self.assertIn("roles/run.invoker", self.workflow)
        self.assertIn("TRUCO_ENGINE_SERVICE_AUDIENCE", self.workflow)

    def test_browser_vega_uses_one_pinned_public_catalog(self):
        import re
        pins = re.findall(r'--build-arg NEXT_PUBLIC_VEGA_SHA256=([a-f0-9]{64}) ', self.workflow)
        self.assertEqual(len(pins), 1)
        urls = re.findall(r'--build-arg NEXT_PUBLIC_VEGA_URL=(\S+) ', self.workflow)
        self.assertEqual(urls, [
            'https://storage.googleapis.com/truco-study-artifacts/releases/vega-v2-' + pins[0][:16]
        ])

    def test_node_locks_use_the_same_pin_for_packaging_and_rollout(self):
        import re
        pins = re.findall(r'STUDY_OPENING_LOCKS_SHA256: "([a-f0-9]{64})"', self.workflow)
        self.assertEqual(len(pins), 1)
        urls = re.findall(r'--build-arg STUDY_OPENING_LOCKS_URL=(\S+) ', self.workflow)
        self.assertEqual(urls, [
            'https://storage.googleapis.com/truco-study-artifacts/releases/locks-0-0-six-v2-' + pins[0][:16]
        ])
        self.assertIn('--build-arg STUDY_OPENING_LOCKS_SHA256="$STUDY_OPENING_LOCKS_SHA256"', self.workflow)
        rollout = self.workflow.split('trap rollback EXIT', 1)[1].split('trap - EXIT', 1)[0]
        self.assertIn('node scripts/smoke_node_locks.mjs "$web_url" "$STUDY_OPENING_LOCKS_SHA256"', rollout)

    def test_checkpoint_key_is_pinned_and_server_only(self) -> None:
        server, web = self.workflow.split('gcloud run deploy "$WEB_SERVICE"')
        self.assertIn("--set-secrets OPENROUTER_API_KEY=truco-openrouter-api-key:latest,"
                      "TRUCO_CHECKPOINT_KEY=truco-checkpoint-key:1 ", server)
        self.assertNotIn("TRUCO_CHECKPOINT_KEY", web)
        self.assertIn("--set-secrets TRUCO_ANON_COOKIE_SECRET=truco-anonymous-cookie-secret:latest", web)

    def test_workflow_mounts_solver_policy_read_only_and_smokes_it(self) -> None:
        self.assertIn("--execution-environment gen2", self.workflow)
        self.assertIn("type=cloud-storage", self.workflow)
        self.assertIn("readonly=true", self.workflow)
        self.assertIn("only-dir=releases/${SOLVER_POLICY_RELEASE}", self.workflow)
        self.assertIn("SOLVER_POLICY_DIR=${SOLVER_POLICY_MOUNT}", self.workflow)
        self.assertIn("secrets.BAIXADA_SOLVER_POLICY_BUCKET", self.workflow)
        self.assertIn("/api/game/session/solver-bot", self.workflow)
        self.assertIn(".enabled == true", self.workflow)
        self.assertIn("/api/game/session/seeded", self.workflow)
        self.assertIn('.villainSampling == "posterior"', self.workflow)

    def test_posterior_budget_leaves_room_for_a_cold_pass(self) -> None:
        budget_ms = int(
            self.workflow.split("SOLVER_POSTERIOR_BUDGET_MS: \"")[1].split('"')[0]
        )
        timeouts = [int(part.split("s")[0]) for part in self.workflow.split("--timeout ")[1:]]
        # A cold pass measured about 22s against the mounted release. Aborting
        # partway is worse than not bounding it at all, because the profile
        # pages never load and every later request repeats the slow attempt.
        self.assertGreaterEqual(budget_ms, 30_000)
        # The request must outlive the ceiling, or the ceiling never applies.
        self.assertEqual(len(timeouts), 2)
        self.assertGreater(min(timeouts) * 1000, budget_ms)

    def test_workflow_smokes_real_session_and_rolls_back_traffic(self) -> None:
        self.assertIn("/api/game/session", self.workflow)
        self.assertIn("botKind", self.workflow)
        self.assertIn('smoke-match.json', self.workflow)
        self.assertGreaterEqual(self.workflow.count("for attempt in $(seq 1 30)"), 2)
        self.assertIn("trap rollback EXIT", self.workflow)
        for line in self.workflow.split("source deploy/traffic.sh", 1)[1].splitlines():
            if "curl " in line:
                self.assertIn("--max-time ", line)

    def test_droplet_mechanics_are_not_part_of_the_public_deploy(self) -> None:
        self.assertNotIn("DROPLET_", self.workflow)
        self.assertNotIn("ssh", self.workflow.lower())
        self.assertNotIn("rsync", self.workflow)


if __name__ == "__main__":
    unittest.main()
