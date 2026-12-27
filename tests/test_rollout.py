"""Exercise the actual release step offline, including its shell error handling."""

from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = (ROOT / ".github/workflows/production.yml").read_text()
DEPLOY = textwrap.dedent(
    WORKFLOW.split("- name: Deploy, smoke-test, and roll back on failure", 1)[1]
    .split("run: |\n", 1)[1]
    .split("\n      - ", 1)[0]
)

# No cloud CLI, network or sleeps. Each service starts pinned to an earlier
# revision, as it would after a rollback. Files model state across subshells.
FAKES = r"""
sleep() { :; }
python3() {
  [[ "$1" == deploy/web_only.py ]] || return 95
  echo "verify $2" >> "$RUNNER_TEMP/log"
  if [[ "$2" == candidate ]]; then
    echo '{"name":"web-new"}' > "$RUNNER_TEMP/candidate.json"
  fi
  [[ "$SCENARIO" != "drift-$2" ]]
}
gcloud() {
  case "$1 $2" in
    "run deploy")
      echo "deploy $3" >> "$RUNNER_TEMP/log"
      if [[ "$SCENARIO" == failed-server && "$3" == server ]]; then return 7; fi
      touch "$RUNNER_TEMP/$3.deployed"
      return 0 ;;
    "run revisions")
      [[ "$3" == describe ]] || return 80
      local service="${4%-new}" image ready=True
      image="$service-image"
      if [[ "$service" == web ]]; then
        case "$SCENARIO" in
          wrong-image) image=old ;;
          wrong-service) service=other ;;
          not-ready) ready=False ;;
          timeout) ready=Unknown ;;
          unreadable-revision) return 8 ;;
          pending)
            if [[ ! -e "$RUNNER_TEMP/polled" ]]; then
              ready=Unknown
              touch "$RUNNER_TEMP/polled"
              echo waiting >> "$RUNNER_TEMP/log"
            fi ;;
        esac
      fi
      local env='[]'
      if [[ "$service" == server && "$SCENARIO" != missing-key ]]; then
        env='[{"name":"TRUCO_CHECKPOINT_KEY","valueFrom":{"secretKeyRef":{"name":"truco-checkpoint-key","key":"1"}}}]'
        if [[ "$SCENARIO" == floating-key ]]; then env="${env/1/latest}"; fi
      fi
      printf '{"metadata":{"name":"%s","labels":{"serving.knative.dev/service":"%s"}},"spec":{"containers":[{"image":"%s","env":%s}]},"status":{"conditions":[{"type":"Ready","status":"%s"}]}}\n' \
        "$4" "$service" "$image" "$env" "$ready"
      return 0 ;;
    "run services") ;;
    *) return 80 ;;
  esac
  if [[ "$RELEASE_SCOPE" == web-only && ( "$3" == add-iam-policy-binding || ( "$4" == server && "$3" != describe ) ) ]]; then
    echo "unexpected server mutation" >> "$RUNNER_TEMP/log"
    return 91
  fi
  case "$3" in
    update)
      [[ "$4" == web && "$*" == *"--no-traffic"* && "$*" == *"--image web-image"* ]] || return 92
      echo "stage web" >> "$RUNNER_TEMP/log"
      touch "$RUNNER_TEMP/web.deployed"
      return 0 ;;
    list)
      case "$SCENARIO" in
        unreadable) return 4 ;;
        initial) echo '[]' ;;
        *) echo '[{"metadata":{"name":"server"}},{"metadata":{"name":"web"}}]' ;;
      esac ;;
    describe)
      local service="$4" traffic revision image
      revision="$service-old"
      traffic='[{"percent":100,"revisionName":"'$service'-old"}]'
      image="old"
      if [[ -e "$RUNNER_TEMP/$service.deployed" ]]; then
        revision="$service-new"
        image="$service-image"
        if [[ "$SCENARIO" == wrong-image && "$service" == web ]]; then image=old; fi
      elif [[ "$SCENARIO" == split && "$service" == web ]]; then
        traffic='[{"percent":40,"revisionName":"web-a"},{"percent":60,"revisionName":"web-b"}]'
      elif [[ "$SCENARIO" == bad-description && "$service" == web ]]; then
        return 8
      fi
      if [[ -e "$RUNNER_TEMP/$service.promoted" && ! -e "$RUNNER_TEMP/$service.restored" ]]; then
        traffic='[{"percent":100,"revisionName":"'$service'-new"}]'
      fi
      if [[ "$*" == *"value(status.url)"* ]]; then echo "https://$service.invalid"; return; fi
      printf '{"spec":{"template":{"spec":{"containers":[{"image":"%s"}]}}},"status":{"traffic":%s,"latestCreatedRevisionName":"%s","latestReadyRevisionName":"%s","url":"https://%s.invalid"}}\n' \
        "$image" "$traffic" "$revision" "$service-old" "$service" ;;
    update-traffic)
      if [[ "$*" == *"--to-revisions=$4-new=100"* ]]; then
        echo "promote $4" >> "$RUNNER_TEMP/log"
        if [[ "$SCENARIO" != stuck || "$4" != web ]]; then touch "$RUNNER_TEMP/$4.promoted"; fi
      elif [[ "$*" == *"--to-revisions=$4-old=100"* ]]; then
        echo "restore $4" >> "$RUNNER_TEMP/log"
        if [[ "$SCENARIO" == failed-rollback && "$4" == web ]]; then return 9; fi
        if [[ "$SCENARIO" != stale-rollback || "$4" != web ]]; then touch "$RUNNER_TEMP/$4.restored"; fi
      else
        return 81
      fi ;;
    add-iam-policy-binding) return 0 ;;
    *) return 82 ;;
  esac
}
node() {
  if [[ "$1" == scripts/smoke_node_locks.mjs ]]; then
    [[ "$2" == https://web.invalid && "$3" == test-pin ]] || return 83
    echo locks >> "$RUNNER_TEMP/log"
    [[ "$SCENARIO" != failed-locks ]]
    return
  fi
  [[ "$1" == scripts/smoke_web_assets.mjs && "$2" == https://web.invalid ]] || return 83
  echo assets >> "$RUNNER_TEMP/log"
  [[ "$SCENARIO" != failed-assets ]]
}
curl() {
  if [[ "$*" == *"probe.json"* || "$*" == *"probe-read.json"* ]]; then
    if [[ "$*" == *"probe-read.json"* ]]; then
      [[ "$*" == *"--cookie $RUNNER_TEMP/probe.cookies"* ]] || return 90
      echo "read probe" >> "$RUNNER_TEMP/log"
      cp "$RUNNER_TEMP/probe.json" "$RUNNER_TEMP/probe-read.json"
      if [[ -e "$RUNNER_TEMP/web.promoted" && ! -e "$RUNNER_TEMP/web.restored" ]]; then
        if [[ "$SCENARIO" == lost-session ]]; then return 22; fi
        if [[ "$SCENARIO" == wrong-state ]]; then echo '{}' > "$RUNNER_TEMP/probe-read.json"; fi
      fi
    else
      echo "open probe" >> "$RUNNER_TEMP/log"
      echo "identity" > "$RUNNER_TEMP/probe.cookies"
      echo '{"matchId":"old","humanPlayer":0,"publicView":{},"playerView":{},"state":{"turn":0},"legalActions":[]}' > "$RUNNER_TEMP/probe.json"
    fi
    return 0
  fi
  echo smoke >> "$RUNNER_TEMP/log"
  if [[ "$SCENARIO" == failed-smoke || "$SCENARIO" == *-rollback && "$SCENARIO" != after-rollback ]]; then return 22; fi
  while [[ "$#" -gt 0 ]]; do
    if [[ "$1" == --output ]]; then
      case "$2" in
        */smoke-match.json)
          echo '{"matchId":"sample","state":{"turn":0},"legalActions":[{"type":"play_face_up","card_id":"a"}]}' > "$2" ;;
        */smoke-move.json|*/smoke-reload.json)
          local turn=1
          if [[ "$SCENARIO" == no-change || ( "$SCENARIO" == stale-read && "$2" == */smoke-reload.json ) ]]; then turn=0; fi
          echo '{"matchId":"sample","state":{"turn":'"$turn"'},"publicView":{},"playerView":{},"legalActions":[]}' > "$2" ;;
        */smoke-seeded.json)
          if [[ "$SCENARIO" == no-save ]]; then
            echo '{"villainSampling":"posterior"}' > "$2"
          else
            echo '{"villainSampling":"posterior","checkpoint":"example"}' > "$2"
          fi ;;
        *) echo '{"enabled":true,"profiles":225}' > "$2" ;;
      esac
      return
    fi
    shift
  done
}
"""


class RolloutTests(unittest.TestCase):
    def run_step(self, scenario, success=False, scope="full-stack"):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "log"
            log.touch()
            (Path(directory) / "web-only.json").write_text(
                '{"web":{"name":"web-old","url":"https://web.invalid"},"server":{"name":"server-old"}}'
            )
            result = subprocess.run(
                ["bash", "-c", FAKES + DEPLOY],
                cwd=ROOT,
                env=dict(
                    SCENARIO=scenario, RUNNER_TEMP=directory, RELEASE_SCOPE=scope,
                    GITHUB_STEP_SUMMARY=f"{directory}/summary", DEPLOY_SHA="test",
                    SERVER_SERVICE="server", WEB_SERVICE="web", STUDY_OPENING_LOCKS_SHA256="test-pin",
                    SERVER_IMAGE="server-image", WEB_IMAGE="web-image",
                    GCP_PROJECT_ID="example", GCP_REGION="example",
                    SOLVER_POLICY_MOUNT="/example", SOLVER_POLICY_BUCKET="example",
                    SOLVER_POLICY_RELEASE="example", SOLVER_POSTERIOR_BUDGET_MS="40000",
                ),
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode == 0, success, result.stderr)
            return log.read_text().splitlines(), result.stderr

    def test_preflight_requires_a_reliable_rollback_target(self):
        for scenario in ("unreadable", "bad-description", "split"):
            with self.subTest(scenario=scenario):
                calls, _ = self.run_step(scenario)
                self.assertEqual(calls, [])

    def test_rollout_and_first_release_select_new_revisions_before_smoke(self):
        for scenario in ("after-rollback", "initial"):
            with self.subTest(scenario=scenario):
                calls, _ = self.run_step(scenario, success=True)
                self.assertIn("smoke", calls)
                for service in ("server", "web"):
                    self.assertLess(calls.index(f"deploy {service}"), calls.index(f"promote {service}"))
                    self.assertLess(calls.index(f"promote {service}"), calls.index("smoke"))
                self.assertLess(calls.index("promote server"), calls.index("deploy web"))
                self.assertEqual(calls.count("smoke"), 11)

    def test_failed_node_lock_delivery_rolls_back_both_services(self):
        calls, _ = self.run_step("failed-locks")
        self.assertEqual(calls[-3:], ["locks", "restore web", "restore server"])

    def test_failed_parallel_assets_roll_back_both_services(self):
        calls, _ = self.run_step("failed-assets")
        self.assertEqual(calls[-3:], ["assets", "restore web", "restore server"])

    def test_unchanged_move_or_stale_reload_rolls_back_both_services(self):
        for scenario in ("no-change", "stale-read"):
            with self.subTest(scenario=scenario):
                calls, _ = self.run_step(scenario)
                self.assertEqual(calls.count("smoke"), 4)
                self.assertEqual(calls[-2:], ["restore web", "restore server"])

    def test_pending_revision_becomes_ready_before_promotion(self):
        calls, _ = self.run_step("pending", success=True)
        self.assertLess(calls.index("waiting"), calls.index("promote web"))

    def test_stale_traffic_or_invalid_candidate_fails_before_smoke(self):
        for scenario in ("stuck", "wrong-image", "wrong-service", "not-ready",
                         "timeout", "unreadable-revision"):
            with self.subTest(scenario=scenario):
                calls, _ = self.run_step(scenario)
                self.assertNotIn("smoke", calls)
                if scenario != "stuck":
                    self.assertNotIn("promote web", calls)
                self.assertEqual(calls[-2:], ["restore web", "restore server"])

    def test_failed_server_deploy_leaves_web_alone(self):
        calls, _ = self.run_step("failed-server")
        self.assertEqual(calls, ["deploy server", "restore server"])

    def test_server_must_reference_the_pinned_checkpoint_secret(self):
        for scenario in ("missing-key", "floating-key"):
            with self.subTest(scenario=scenario):
                calls, error = self.run_step(scenario)
                self.assertIn("Unexpected checkpoint secret reference", error)
                self.assertEqual(calls, ["deploy server", "restore server"])

    def test_missing_seeded_checkpoint_rolls_back_release(self):
        calls, _ = self.run_step("no-save")
        self.assertEqual(calls[-2:], ["restore web", "restore server"])

    def test_smoke_failure_rolls_both_back_even_if_one_restore_fails(self):
        for scenario in ("failed-smoke", "failed-rollback", "stale-rollback"):
            with self.subTest(scenario=scenario):
                calls, stderr = self.run_step(scenario)
                self.assertIn("smoke", calls)
                self.assertEqual(calls[-2:], ["restore web", "restore server"])
                if scenario == "failed-smoke":
                    self.assertNotIn("Failed to restore", stderr)
                else:
                    self.assertIn("Failed to restore web", stderr)
                self.assertNotIn("Failed to restore server", stderr)

    def test_web_only_preserves_server_and_proves_continuity(self):
        calls, _ = self.run_step("ok", success=True, scope="web-only")
        self.assertEqual(calls[:7], ["verify before", "open probe", "read probe",
                                     "stage web", "verify candidate", "promote web", "read probe"])
        self.assertEqual(calls[-2:], ["verify after", "read probe"])
        self.assertEqual(calls.count("smoke"), 11)
        self.assertIn("assets", calls)
        self.assertFalse(any("server" in call for call in calls))

    def test_web_only_stops_before_mutation_on_drift(self):
        calls, _ = self.run_step("drift-before", scope="web-only")
        self.assertEqual(calls, ["verify before"])

    def test_web_only_rolls_back_only_web_on_failure(self):
        for scenario in ("drift-candidate", "drift-after", "wrong-image", "not-ready",
                         "lost-session", "wrong-state", "failed-assets", "failed-locks", "failed-smoke",
                         "stale-read", "no-change", "failed-rollback", "stale-rollback"):
            with self.subTest(scenario=scenario):
                calls, stderr = self.run_step(scenario, scope="web-only")
                self.assertFalse(any("server" in call for call in calls))
                self.assertEqual(calls[-3:], ["restore web", "verify restored", "read probe"])
                if scenario in ("drift-candidate", "wrong-image", "not-ready"):
                    self.assertNotIn("promote web", calls)
                if scenario.endswith("-rollback"):
                    self.assertIn("Rollback verification failed", stderr)

    def test_unknown_scope_cannot_select_full_stack(self):
        calls, _ = self.run_step("ok", scope="invalid")
        self.assertEqual(calls, [])
