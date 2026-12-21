# Truco · Baixada

The compatibility and integration root for
[Baixada Truco](https://baixada.cards).

This repository deliberately contains no component source. `stack.lock.json`
selects one immutable, publicly fetchable revision of every contract,
implementation, research, service, design, and product repository that forms a
compatible Truco system.

| Component | Responsibility |
|---|---|
| [`truco-spec`](https://github.com/baixada-cards/truco-spec) | Rules, schemas, and executable fixtures |
| [`truco-engine`](https://github.com/baixada-cards/truco-engine) | Authoritative gameplay implementation |
| [`truco-solver`](https://github.com/baixada-cards/truco-solver) | CFR research and the policy-format contract |
| [`truco-bots`](https://github.com/baixada-cards/truco-bots) | Runtime bot implementations |
| [`truco-server`](https://github.com/baixada-cards/truco-server) | HTTP and hosted-session service |
| [`design-system`](https://github.com/baixada-cards/design-system) | Shared Baixada tokens and marks |
| [`truco-web`](https://github.com/baixada-cards/truco-web) | Browser product and BFF |

## Verify the stack

The offline gate uses Python 3.11 or later, Bash and jq to check manifest shape, immutable
public origins, full Git revisions, full-SHA GitHub Actions and the release
workflow's traffic and rollback behavior.

```sh
make check
```

The public compatibility gate fetches the nested lock files from the exact
revisions and proves all eleven dependency edges agree, including both Git revisions in the offline browser engine manifest.

```sh
make verify
```

To obtain disposable component checkouts:

```sh
python3 scripts/materialize.py
```

They land under ignored `.components/` in dependency order. They are detached
at exact revisions and remain independent Git repositories.

## Assembled smoke test

The smallest real integration test materializes `truco-web`; its frozen
dependency graph builds the exact public design system and its Playwright
server launcher materializes the exact public server. A browser then creates a
real match through the BFF and checks that the match URL survives reload:

```sh
python3 scripts/materialize.py --component web
sfw pnpm --dir .components/web install --frozen-lockfile
pnpm --dir .components/web exec playwright install chromium
make smoke-installed
```

`make smoke` combines materialization, dependency installation through Socket
Firewall, and the final command when Chromium is already available.

## Production release contract

The manually dispatched **Production** workflow always verifies the selected
stack. Its `deploy` switch defaults to false. A real deployment is available
only from the exact current protected `main` revision and through the
`production` GitHub environment.

The workflow:

1. materializes the exact server and web revisions from `stack.lock.json`;
2. authenticates to Google Cloud with short-lived GitHub OIDC credentials;
3. downloads and checksum-verifies the licensed runtime audio directly from
   its private bucket;
4. builds and pushes independent server and web images, then resolves their
   immutable Artifact Registry digests;
5. deploys a private server service and a public web service to Cloud Run; and
6. creates a real match, checks a move and reload, verifies all five cues, and restores
   prior Cloud Run revisions if a deployment check fails.

No licensed file is committed, cached, or uploaded as a GitHub artifact.
Deployment identities, exact resource inventory, environment-secret setup,
DNS migration, and operator procedures remain private in `baixada-ops`. See
[`deploy/README.md`](deploy/README.md) for the public contract and
prerequisites.

## Updating compatibility

1. Merge and verify the component change in its owning repository.
2. Update the relevant full revision in `stack.lock.json`.
3. Run `make check`, `make verify`, and `make smoke`.
4. Merge this repository's protected pull request.

Never point the stack at `main`, a tag without its resolved commit, a sibling
checkout, or an unpublished/private source. Deployment identities, live
inventories, licensed source assets, and production secrets belong in the
private `baixada-ops` repository.
