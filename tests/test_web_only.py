"""Exercise production selection and serving evidence without cloud access."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from deploy import web_only as guard

ROOT = Path(__file__).resolve().parents[1]
LOCK = json.loads((ROOT / "stack.lock.json").read_text())
OLD = deepcopy(LOCK)
OLD["components"]["web"]["revision"] = "a" * 40
ENV = dict(GCP_PROJECT_ID="example", GCP_REGION="test", GCP_ARTIFACT_REPOSITORY="images",
           WEB_SERVICE="web", SERVER_SERVICE="server", SOLVER_POLICY_RELEASE="release",
           SOLVER_POLICY_BUCKET="bucket", SOLVER_POLICY_MOUNT="/example",
           SOLVER_POSTERIOR_BUDGET_MS="40000", DEPLOY_SHA="b" * 40)
DIGEST = "sha256:" + "c" * 64
IMAGE = "test-docker.pkg.dev/example/images/server@" + DIGEST
READY = [{"type": "Ready", "status": "True"}]


class WebOnlyTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, ENV)
        env.start()
        self.addCleanup(env.stop)

    def test_all_non_web_inputs_and_web_contracts_must_match(self):
        self.assertEqual(guard.compatible(OLD, LOCK), "a" * 40)
        for name in OLD["components"]:
            changed = deepcopy(OLD)
            field = "repository" if name == "web" else "revision"
            changed["components"][name][field] = "d" * 40
            with self.subTest(name=name), self.assertRaises(ValueError):
                guard.compatible(changed, LOCK)
        guard.check_paths(["src/LiveGame.tsx", "src/components/Hand.css",
                           "public/cards/a.webp", "messages/en.json"])
        for path in ("app/api/game/session/route.ts", "src/server/anonymous-subject.ts",
                     "src/lib/session-api.ts", "src/lib/offline-store.ts", "Dockerfile",
                     "src/components/migration.tsx", "migrations/001.sql", "unknown",
                     "pnpm-lock.yaml", "public/offline/worker.js", "private-audio.lock.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                guard.check_paths([path])

    def test_study_lab_eligibility_is_limited_to_reviewed_files(self):
        views = ["src/StudyLab.tsx", "src/StudyTableView.tsx", "src/lib/study-data.ts",
                 "src/lib/study-data.test.ts"]
        guard.check_paths(views)
        for other in ("src/StudyLab.ts", "src/StudyLab.worker.ts", "src/lib/study-data.worker.ts",
                      "src/lib/study-assets.ts", "src/lib/study-play.ts", "src/lib/learn.ts",
                      "app/api/study/route.ts", "src/server/study-data.ts"):
            with self.subTest(other=other), self.assertRaises(ValueError):
                guard.check_paths([*views, other])

    def test_learn_analysis_only_for_the_reviewed_transition(self):
        previous, current = guard.LEARN_RELEASE
        reviewed = ["scripts/audit-learn.mjs", "src/lib/learn.ts", "src/lib/use-learn.ts",
                    "src/lib/study-link.test.ts"]
        guard.check_paths(["src/LiveGame.tsx", *reviewed], transition=(previous, current))
        for pair in (None, (current, previous), ("b" * 40, current), (previous, "b" * 40)):
            for path in reviewed:
                with self.subTest(pair=pair, path=path), self.assertRaises(ValueError):
                    guard.check_paths([path], transition=pair)
        for path in ("src/lib/learn.worker.ts", "src/lib/session-api.ts", "scripts/build_offline_shell.mjs",
                     "src/lib/use-learn.test.ts", "app/api/game/session/route.ts"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                guard.check_paths([*reviewed, path], transition=(previous, current))

    def test_practice_changes_only_for_the_reviewed_transition(self):
        previous, current = ("3074eddab641b63262b54189a1fffec113e8efac",
                             "ea125e055191f6b7ea7d7980787ddc861a4a0eef")
        reviewed = guard.PRACTICE_FILES
        self.assertEqual(len(reviewed), 17)
        guard.check_paths(["src/LiveGame.tsx", *reviewed], transition=(previous, current))
        for pair in (None, (current, previous), ("a" * 40, current), (previous, "b" * 40)):
            for path in reviewed:
                with self.subTest(pair=pair, path=path), self.assertRaises(ValueError):
                    guard.check_paths([path], transition=pair)
        for path in ("app/api/game/session/route.ts", "src/lib/offline-store.worker.ts",
                     "src/lib/session.ts", "scripts/audit-learn.mjs", "public/service-worker.js"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                guard.check_paths([*reviewed, path], transition=(previous, current))

    def test_compact_practice_only_for_the_approved_web_pair(self):
        previous, current = ("ea125e055191f6b7ea7d7980787ddc861a4a0eef",
                             "b489c8855b6c742b8a30cca755d595a6146c17bd")
        reviewed = guard.COMPACT_PRACTICE_FILES
        self.assertEqual(len(reviewed), 13)
        guard.check_paths(["src/LocalHistory.tsx", *reviewed], transition=(previous, current))
        for pair in (None, (current, previous), ("a" * 40, current), (previous, "b" * 40)):
            for path in reviewed:
                with self.subTest(pair=pair, path=path), self.assertRaises(ValueError):
                    guard.check_paths([path], transition=pair)
        for path in ("app/api/game/session/route.ts", "src/lib/session-api.ts", "pnpm-lock.yaml",
                     "scripts/pack-other.mjs", "public/sw.js", "private-audio.lock.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                guard.check_paths([*reviewed, path], transition=(previous, current))

    def test_practice_grid_only_for_the_reviewed_web_transition(self):
        previous, current = ("b489c8855b6c742b8a30cca755d595a6146c17bd",
                             "c7aaad9e9ab22d125f9231513ba176f30ae5e9fd")
        reviewed = guard.PRACTICE_GRID_FILES
        self.assertEqual(len(reviewed), 12)
        guard.check_paths(["src/StudyLab.tsx", *reviewed], transition=(previous, current))
        for pair in (None, (current, previous), ("a" * 40, current), (previous, "b" * 40)):
            for path in reviewed:
                with self.subTest(pair=pair, path=path), self.assertRaises(ValueError):
                    guard.check_paths([path], transition=pair)
        for path in ("app/api/game/session/route.ts", "app/practice/v2/other/route.ts",
                     "src/lib/offline-store.ts", "src/server/anonymous-subject.ts", "package.json",
                     "src/server/other.ts", "public/sw.js", "private-audio.lock.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                guard.check_paths([*reviewed, path], transition=(previous, current))

    def inspect_server(self, mutation=None):
        spec = guard.expected_spec(True, IMAGE, None)
        annotations = {"autoscaling.knative.dev/maxScale": "1",
                       "run.googleapis.com/cpu-throttling": "true",
                       "run.googleapis.com/startup-cpu-boost": "false",
                       "run.googleapis.com/execution-environment": "gen2"}
        service = {
            "metadata": {"name": "server", "uid": "svc", "generation": 1,
                         "annotations": {"run.googleapis.com/ingress": "all",
                                         "run.googleapis.com/maxScale": "1"}},
            "status": {"traffic": [{"percent": 100, "revisionName": "server-old"}],
                       "url": "https://server.run.app", "conditions": READY,
                       "latestCreatedRevisionName": "server-old",
                       "latestReadyRevisionName": "server-old", "observedGeneration": 1},
            "spec": {"template": {"spec": deepcopy(spec), "metadata": {"annotations": annotations}}},
        }
        revision = {
            "metadata": {"name": "server-old", "uid": "rev", "annotations": annotations,
                         "labels": {"serving.knative.dev/serviceUid": "svc",
                                    "serving.knative.dev/service": "server",
                                    "baixada-component": "server", "baixada-stack": "d" * 40}},
            "status": {"conditions": READY, "imageDigest": IMAGE},
            "spec": spec,
        }
        iam = {"bindings": [{"role": "roles/run.invoker",
                             "members": ["serviceAccount:web-runtime@example.iam.gserviceaccount.com"]}]}
        responses = [service, revision, {"image_summary": {"digest": DIGEST}}, iam]
        if mutation:
            mutation(*responses)
        with patch.object(guard, "cloud", side_effect=responses), patch.object(guard, "stack_at", return_value=OLD):
            return guard.inspect(True, LOCK)

    def test_checkpoint_reference_drift_blocks_web_only_release(self):
        def change_key(service, revision, digest, iam):
            values = revision["spec"]["containers"][0]["env"]
            key = next(item for item in values if item["name"] == "TRUCO_CHECKPOINT_KEY")
            self.assertEqual(key["valueFrom"]["secretKeyRef"], {"name": "truco-checkpoint-key", "key": "1"})
            key["valueFrom"]["secretKeyRef"]["key"] = "latest"

        with self.assertRaisesRegex(ValueError, "runtime contract"):
            self.inspect_server(change_key)

    def test_serving_registry_identity_and_configuration(self):
        self.assertEqual(self.inspect_server()["image"], IMAGE)
        changes = [
            lambda s, r, d, i: d["image_summary"].update(digest="sha256:" + "f" * 64),
            lambda s, r, d, i: r["status"].update(imageDigest="different"),
            lambda s, r, d, i: r["metadata"]["labels"].update({"serving.knative.dev/serviceUid": "bad"}),
            lambda s, r, d, i: r["spec"].update(timeoutSeconds=30),
            lambda s, r, d, i: r["spec"]["containers"][0]["env"].pop(),
            lambda s, r, d, i: r["spec"]["volumes"][0]["csi"].update(readOnly=False),
            lambda s, r, d, i: s["spec"]["template"]["spec"].update(containerConcurrency=2),
            lambda s, r, d, i: s["metadata"]["annotations"].update({"run.googleapis.com/invoker-iam-disabled": "true"}),
            lambda s, r, d, i: i["bindings"][0]["members"].append("allUsers"),
            lambda s, r, d, i: s["status"].update(observedGeneration=0),
            lambda s, r, d, i: s["status"]["traffic"].append({"percent": 0, "tag": "other"}),
        ]
        for n, change in enumerate(changes):
            with self.subTest(change=n), self.assertRaises(ValueError):
                self.inspect_server(change)

    def test_staged_web_is_verified_directly_while_old_revision_serves(self):
        image = IMAGE.replace("/server@", "/web@")
        url = "https://server.run.app"
        spec = guard.expected_spec(False, image, url)
        annotations = {"autoscaling.knative.dev/maxScale": "1",
                       "run.googleapis.com/cpu-throttling": "true",
                       "run.googleapis.com/startup-cpu-boost": "false",
                       "run.googleapis.com/execution-environment": "gen1"}
        service = {
            "metadata": {"name": "web", "uid": "svc", "generation": 2,
                         "annotations": {"run.googleapis.com/ingress": "all",
                                         "run.googleapis.com/maxScale": "1"}},
            "status": {"traffic": [{"percent": 100, "revisionName": "web-old"}],
                       "url": "https://web.run.app", "conditions": READY,
                       "latestCreatedRevisionName": "web-new",
                       "latestReadyRevisionName": "web-old", "observedGeneration": 2},
            "spec": {"template": {"spec": deepcopy(spec), "metadata": {"annotations": annotations}}},
        }
        revision = {
            "metadata": {"name": "web-new", "uid": "rev", "annotations": annotations,
                         "labels": {"serving.knative.dev/serviceUid": "svc",
                                    "serving.knative.dev/service": "web",
                                    "baixada-component": "web", "baixada-stack": ENV["DEPLOY_SHA"]}},
            "status": {"conditions": READY, "imageDigest": image},
            "spec": spec,
        }
        iam = {"bindings": [{"role": "roles/run.invoker", "members": ["allUsers"]}]}

        def inspect():
            responses = [service, revision, {"image_summary": {"digest": DIGEST}}, iam]
            with patch.object(guard, "cloud", side_effect=deepcopy(responses)), patch.object(
                guard, "stack_at", return_value=LOCK
            ):
                return guard.inspect(False, LOCK, url, candidate=True)

        self.assertEqual(inspect()["name"], "web-new")
        for variable in spec["containers"][0]["env"]:
            if variable["name"] in ("TRUCO_ENGINE_SERVICE_AUDIENCE", "TRUCO_ANON_COOKIE_SECRET"):
                with patch.dict(variable, value="drift"), self.assertRaises(ValueError):
                    inspect()
        revision["status"]["conditions"] = [{"type": "Ready", "status": "False"}]
        with self.assertRaises(ValueError):
            inspect()

    def test_recheck_across_promotion_and_rollback(self):
        server = dict(name="server-old", url="https://server.run.app", uid="rev")
        web = dict(name="web-old", url="https://web.run.app", pin="a"*40, serving="web-old")
        staged = dict(web, name="web-new", stack=ENV["DEPLOY_SHA"], image="web-image")
        live = dict(staged, serving="web-new")
        state = {True: server, False: web}
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, RUNNER_TEMP=temp, WEB_IMAGE="web-image"), \
                patch.object(guard, "verify_source") as source, \
                patch.object(guard, "inspect", side_effect=lambda server, *a, **k: state[server]):
            guard.guard("prepare")
            source.assert_called_once()
            guard.guard("before")
            state[False] = live
            with self.assertRaises(ValueError):
                guard.guard("candidate")
            state[False] = staged
            guard.guard("candidate")
            state[False] = live
            guard.guard("after")
            state[True] = dict(server, uid="replacement")
            with self.assertRaises(ValueError):
                guard.guard("after")
            state[True] = server
            with self.assertRaises(ValueError):
                guard.guard("restored")
            state[False] = web
            guard.guard("restored")

    def test_build_scope_and_registry_race(self):
        workflow = (ROOT / ".github/workflows/production.yml").read_text()
        step = textwrap.dedent(workflow.split("- name: Build and push immutable images", 1)[1]
                               .split("run: |\n", 1)[1].split("\n      - ", 1)[0])
        fakes = '''
docker() {
  echo "$*" >> "$RUNNER_TEMP/builds"
  while [[ "$1" != --metadata-file ]]; do shift; done
  printf '{"containerimage.digest":"%s"}' "$DIGEST" > "$2"
}
gcloud() {
  if [[ "$1" == artifacts ]]; then echo "$REGISTRY_DIGEST"; fi
}
'''
        for scope, race in (("full-stack", False), ("full-stack", True), ("web-only", False), ("web-only", True)):
            with self.subTest(scope=scope, race=race), tempfile.TemporaryDirectory() as temp:
                result = subprocess.run(
                    ["bash", "-c", fakes + step], cwd=ROOT,
                    env=dict(ENV, RELEASE_SCOPE=scope, RUNNER_TEMP=temp, GITHUB_ENV=temp+"/env",
                             SERVER_IMAGE=IMAGE, DIGEST=DIGEST,
                             REGISTRY_DIGEST="sha256:"+"f"*64 if race else DIGEST),
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode == 0, not race, result.stderr)
                builds = Path(temp, "builds").read_text()
                self.assertEqual(".components/server" in builds, scope == "full-stack")
                self.assertEqual(".components/web" in builds, not (scope == "full-stack" and race))
