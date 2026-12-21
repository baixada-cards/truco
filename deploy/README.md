# Production deployment contract

The manually dispatched `Production` workflow is the public, auditable
deployment contract for Baixada Truco. It contains no credentials, private
resource inventory, or licensed files.

Every dispatch verifies the exact protected `main` revision and the complete
public compatibility graph. The `deploy` input defaults to `false`. A real
deployment additionally requires a passing `CI` run for the same revision and
the protected `production` GitHub environment.

## Release construction

The workflow:

1. materializes the exact server and web commits from `stack.lock.json`;
2. obtains short-lived Google credentials through GitHub OIDC;
3. downloads the five licensed runtime cues from private GCS and verifies the
   public byte-size/SHA-256 lock;
4. builds both production containers on the ephemeral runner;
5. pushes them to Artifact Registry and resolves immutable image digests; and
6. deploys those digests to two independent Cloud Run services.

The licensed cues exist only in the web image and the ephemeral build
workspace. They are never committed, cached, or uploaded as Actions artifacts.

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

Hosted matches use server memory. The Solution can also recover an unfinished
game from a checkpoint in the same browser after an idle timeout. Recovery
after instance replacement requires a stable checkpoint key across processes.
The server defaults to a process-local key. A successful reload while the
original instance is running only verifies live session recovery.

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
