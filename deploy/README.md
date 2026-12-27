# Production deployment contract

The manually dispatched `Production` workflow is the public, auditable
deployment contract for Baixada Truco. It contains no credentials, private
resource inventory, or licensed files.

Every dispatch verifies the exact protected `main` revision and the complete
public compatibility graph. The `deploy` input defaults to `false`. A real
deployment additionally requires a passing `CI` run for the same revision and
the protected `production` GitHub environment.

## Release construction

A verification-only dispatch runs public checks without cloud access.
For a deployment, choose the scope after reviewing the pinned diff.

- **web-only** (default) requires a new web pin and unchanged non-web inputs
  relative to both serving revisions. The guard checks the deployed stack
  labels against Git history and compares the exact web trees, including
  deletions. Presentation files and assets qualify automatically alongside
  listed tests, docs and CI files. Certain Learn and public Practice changes
  require an additional review in the integration PR.
  The Study Lab entries cover the two views, the client chart helper
  `src/lib/study-data.ts` and its unit test. Review the diff for semantic
  compatibility even in those files. Check chart interpretation and grading
  callers when editing the shared helper.
- **full-stack** explicitly rebuilds and deploys server and web. Use it for
  initial provisioning, coordinated API or runtime changes, or changes outside
  the web-only policy. Plan migrations and recovery separately. Replacing the server
  can interrupt in-memory matches. A refused web release never switches scope
  automatically. Investigate drift before retrying.

Both paths materialize exact sources, use short-lived OIDC credentials,
verify five licensed cues against the public size and SHA-256 lock, and
compare each pushed build digest to Artifact Registry. The workflow rechecks
protected main and its passing push CI before changing services.

### Reviewing Learn and public Practice changes

After web main CI passes, put the tested web SHA in `stack.lock.json` on an
integration branch. Use the full **serving web SHA** as the starting point.
A skipped pin or traffic rollback can make it different from the previous
lock. Run this read-only comparison from the integration root.

```sh
python3 deploy/web_review.py --draft "$SERVING_WEB_SHA"
```

The command fetches the two public Git trees into a temporary directory.
A presentation-only result needs no record. If it prints JSON, inspect
the entire web diff, including the ordinary presentation files. Copy the
draft to `deploy/web-review.json`, replacing the prior record. Fill in
`reason` with the evidence for compatibility. Commit the record with the
pin through the normal signed, protected PR process. Run `make check`,
`make verify` and the usual stack smoke tests. For this path, use the
[authorized handoff](#authorized-web-handoff) only after that PR merges,
with the new integration SHA and the already pinned web SHA.

Reviewers must check the behavior of the exact revisions. The guard checks
paths and packaging, and cannot establish TypeScript semantics.

- Keep Learn grading and private hand matching in the browser. Check that
  chart requests disclose only public history and published source hashes.
- The only reviewable route and server helper are the Practice v2 GET
  and `src/server/practice-grid.ts`. Verify bounded, read-only lookups of
  pinned public data. Reject writes, new methods, arbitrary paths, session
  access, authentication changes and private data flows.
- Check pin provenance, digest verification and the packer's inputs and
  outputs. The Dockerfile comparison allows only named chart input copies,
  grid directory creation and the Practice grid copy. Ignore files may only
  append a Practice output exclusion. Changes to runtime settings, dependency
  manifests, other routes, persistence, deployment or unknown files stop here.

`make verify` checks a record targeting the locked web commit against the
actual public diff. Production independently uses the serving pin, the locked
target and the record from the protected integration commit. Both SHAs and
the sorted list of every additional path must match exactly. A missing, stale
or incomplete record cannot authorize extra paths. Later presentation-only
pins can leave an old record in place. A record never authorizes a dispatch
or bypasses the serving, continuity or rollback checks.

### Web-only continuity

Before building, the guard verifies both serving digests against their
component tags, revision identities, traffic, runtime templates, IAM, solver
mount and web routing. Keep the expected configuration in `web_only.py` in
sync with reviewed full-stack changes. Secret checks compare references.
Do not rotate secrets during release. The `latest` alias does not identify
the version loaded by an existing instance.

The workflow rechecks the baseline and creates a synthetic hosted match with
its own cookie before staging web without traffic. It verifies the new revision
and unchanged server, promotes the exact candidate, then reloads the original
match with the same cookie immediately and after smoke tests. A failure after
staging restores only web traffic and verifies the old revision, server and
match again. No server build, IAM write, revision update or traffic change
runs in this scope. This protects against deployment-induced replacement.
Independent instance loss or session expiry can still end a game.

The licensed cues exist only in the web image and the ephemeral build
workspace. They are never committed, cached, or uploaded as Actions artifacts.

## Desktop node locking

The web image includes the downloadable 0–0 Study release. The dedicated
lab page requires cross-origin isolation. The image build downloads only the
files listed by the manifest and checks the full SHA-256 of each file.
The release is independent of the private server policy. Never add source
tables, training inputs or credentials to this public inventory.

Advance the Study URL and `STUDY_OPENING_LOCKS_SHA256` together only after
verifying the new inventory anonymously with the pinned web staging script.
The directory suffix is the first 16 hexadecimal digits of the manifest digest.
The first rollout needs the full-stack scope because it adds an API and
runtime packaging. Plan for an interruption to hosted matches.

After promotion the workflow checks isolation, the pinned manifest, executable
assets, catalog and Brotli delivery. A failed check invokes the existing traffic
rollback. Keep the previous revisions and immutable bundles available. For
manual verification, open the desktop lab in a fresh profile, follow a raise,
edit both seats and confirm that the global and worst local gaps are displayed.
Disconnect after setup and verify that a missed solve can refine offline.
To disable this feature in a later build, remove both build arguments, the
digest setting and the matching smoke step together, updating the contract tests.

## Browser Vega release

The web image pins a public Study directory and the full SHA-256 of its catalog. Advance both build arguments together only after checking every object and confirming anonymous byte ranges with the game origin. The web build verifies the catalog, opening data and ordinary and eleven-point reads before push. Do not put private storage paths or access credentials into the browser build.

New Vega games, Practice and the Lab share this inventory. Existing hosted games still need their original service. Keep the existing Study manifest, solver mount and checkpoint key. After promotion check a new local match, one Practice decision and a matching Lab view. If these fail, restore traffic to the previous working revisions. Retain old immutable assets for rollback and saved hands. To disable browser Vega on a subsequent build, remove both Vega arguments together.

## Solver policy release

The server plays its solved-strategy opponent from TPB1 policy tables that are
far too large for a container image. The workflow mounts one immutable
release prefix of a private bucket (`releases/<SOLVER_POLICY_RELEASE>/`) into
the server as a read-only Cloud Storage FUSE volume and points
`SOLVER_POLICY_DIR` at it; the server memory-maps the tables and reads only
the pages a decision touches. This requires the gen2 execution environment.

The bucket name is a `production` environment secret. The release id is
public workflow configuration: bump it only after the new prefix is fully
published and verified, and never rewrite objects under a mounted prefix,
because a running instance memory-maps them. The post-deploy smoke test
requires the solver opponent to report all 225 profiles available, and
creates a real draft-less seeded match that must come back conditioned on
the solved strategy rather than on the deal prior alone. That second check
is what catches a mount which loads but is too slow to serve, since an
over-long seeded create exceeds the request timeout and fails the smoke.

Seeding a study position scores every candidate opponent hand against the
mounted tables, which on a cold instance is dominated by network round
trips: about 22 seconds, then effectively instant once the pages are
resident. `SOLVER_POSTERIOR_BUDGET_MS` bounds that work, and its value must
leave room for a cold pass to finish. A ceiling that aborts partway is worse
than none: the pages are never read, so the instance repeats the same slow
partial attempt on every request and keeps reporting the deal prior. The
server request timeout is set well above the ceiling for the same reason.

## Runtime boundary

`truco-web` is public. `truco-server` requires IAM authentication and accepts
traffic only from the dedicated web runtime identity. The web BFF obtains
short-lived Google identity tokens from the Cloud Run metadata server, so
browser clients never receive the server origin or an invocation credential.

Both services use request-based billing, zero minimum instances, one maximum
instance and one vCPU. The solver server handles one request at a time.
The web service allows 32 concurrent requests so parallel downloads of scripts,
styles and offline assets can finish during a first visit. The deployment
checks a batch of those downloads before completing.

## Checking a game after release

Local matches persist in browser storage. To check the published build, open
the public game in a fresh browser and wait for the offline shell to finish
installing. Disconnect, choose a local opponent and play a card. Return to
the main menu, reload and choose Resume. Check that the match URL and the two
remaining cards match the saved position. In Scorebook, open the replay,
advance one step and resume the same game.

## Hosted recovery and first cutover

Before the first full-stack rollout, provision the dedicated checkpoint secret
and grant the server runtime access through private operations. Version 1 must
contain 32 random bytes in unpadded base64url without a trailing newline. Keep
the existing web cookie secret unchanged. The full-stack workflow pins
`TRUCO_CHECKPOINT_KEY` on the server, checks the revision reference before
promotion and requires an opaque checkpoint in the seeded solver smoke.
Web-only releases require this same reference on the serving server, so
complete the full-stack cutover first.

Allow players to finish before the first switch. The new key cannot open
older process-local saves. Rolling back to an unkeyed revision also loses
recovery. Keep the version enabled across subsequent deployments and
rollbacks. Changing either the checkpoint or cookie key invalidates saves.

In staging, play a card in The Solution or Practice, wait for the updated
browser save, replace the server process, and reload with the original
browser profile. Compare the match ID, score, remaining cards and legal
actions. A reload against warm memory alone cannot prove recovery. Keep
tokens and cookies out of logs. A move whose response never reached
browser storage can be lost. Other hosted bots still use memory only.

## Traffic and rollback

Before deploying either service, the workflow records the revision serving
all traffic for each existing service. A failed lookup or split traffic stops
the release. A new service has no automatic rollback target.

[Cloud Run retains traffic assignments after a rollback](https://docs.cloud.google.com/run/docs/rollouts-rollbacks-traffic-migration).
For each service, the workflow reads the latest created revision and checks
its service identity, image digest and Ready condition directly. It waits up
to 20 checks for pending readiness, even when the old revision still serves
all traffic. It promotes the verified revision and confirms it receives all traffic before
testing the web origin. Each smoke request has a deadline. The checks cover
the page, random-bot match creation, a legal move, a same-browser reload of the updated state, all five cues, solver availability and
a seeded match using the posterior.

On a failed deploy or smoke check, the workflow attempts to restore and
verify each affected service's prior traffic, web first. Check the workflow
log for failed restores or new services that need operator attention.
Traffic rollback cannot restore lost sessions or undo service-level changes.

## Retrying a dispatch

Check the original run's jobs and the serving revisions before retrying.
A queued run can still start later. If GitHub leaves a run stuck before its
first job, a verification-only dispatch (`deploy=false`) can check whether
new jobs start without changing traffic.

Both Verify and Deploy compare the dispatch commit with protected `main`.
Once a newer reviewed revision passes CI on `main`, an older run that has
yet to start will fail that comparison. Check the component pins and workflow
diff before dispatching the new revision. If the earlier run already passed
the Deploy revision check, wait for its outcome and check traffic again.

Run `make check` with Python, Bash and jq to rehearse the release step using
local stand-ins for the CLI and HTTP requests. No cloud credentials are needed.

Exact project identities, resource names, asset generations, DNS cutover, and
operator rollback procedures remain in the private `baixada-ops` repository.

## Authorized web handoff

Use the operator command in a reviewed integration checkout with Python 3.11+,
a Git signing key and the authenticated GitHub CLI. Pass full 40-character
commits. The base is the reviewed integration main revision. The web revision
is the tested web main commit or, with both optional PR flags, the reviewed
head of an open same-repository web PR.

```sh
python3 -I scripts/release_web.py --base "$STACK_SHA" --web "$WEB_SHA" \
  --reason "Describe the approved UI change"
```

This default checks branch identity without writing. Add
`--web-pr "$PR_NUMBER" --web-base "$WEB_BASE_SHA"` to include a web PR.
Only after explicit approval to merge the listed revisions and release to
production, repeat with `--authorize-web-only`. This is a manual operator
action. No push, check, or scheduled job starts Production.

The command checks the tested merge parents and tree, waits for exact web
push CI, signs a lock-only commit in a temporary checkout, opens the stack
PR, waits for the four hosted smoke shards and protected merge, then checks
stack push CI. It dispatches once with the expected stack SHA and monitors
the returned run through Deploy. If the pin already matches it uses the
reviewed stack directly. Branch protection and environment review still apply.
Every real Production dispatch, including full-stack from the GitHub UI,
requires the authorized integration SHA in `expected_sha`.

A stop can leave a merged web change, a signed branch or a pending stack PR.
Inspect the links and both main revisions before resuming. If review is
required, finish the PR through normal protections, then start from the new
reviewed main commits. Never retry a dispatch with an uncertain outcome
until you have inspected Production. No automatic full-stack retry is made.

### Measuring the next release

Read the Production job summary after a real release. The continuity check
covers a match created on the previous version and reloaded after promotion.
The timing report measures dispatch, web main CI completion and the successful
final PR head CI start through verified smoke. It includes waits between runs.
Missing historical evidence leaves a partial report. The operator command
also prints times through workflow completion. Compare routine UI releases
against 8–12 minutes overall and 3–5 minutes after web CI. A long gap before
authorization counts in these totals. For full-stack the PR interval begins
with the integration PR, so include upstream component time separately.
