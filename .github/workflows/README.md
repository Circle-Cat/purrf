# CI & Release Process

GitHub is the single source of truth for this repo. CI and releases are driven
entirely by GitHub Actions.

## Branch model

```
feature PRs ─► main ─promote─► staging ─promote(by tag)─► prod
                │                │                          │
                │ deploys TEST   │ merge = deploy staging:  │ merge = deploy prod:
                │ (deploy-test)  │ ArgoCD staging ns        │ ArgoCD prod ns
                │                │ CF Pages staging alias   │ CF Pages production
```

- `main` — integration branch. All development lands here first (**squash**
  merge). Merging to `main` deploys the **test** environment (`deploy-test.yml`)
  and otherwise accumulates release candidates for staging/prod.
- `staging` / `prod` — environment branches. ArgoCD (backend) and Cloudflare
  Pages (frontend) watch them directly, so **merging into them is the
  deployment**. Their content arrives exclusively via cherry-pick promotions
  (machine-enforced by `promotion-guard`); never push to them directly.
- `deploy-config` — what each environment runs: `envs/test.yaml`,
  `envs/staging.yaml`, `envs/prod.yaml`, read by the ArgoCD Applications
  alongside the chart from `main`/`staging`/`prod`. It shares no history with
  the code branches and is never promoted. The deploy workflows push image
  tags to it (purrf-bot bypass); everything else changes by pull request. See
  its README.

Because promotions are cherry-picks, `staging`/`prod` histories intentionally
diverge from `main`. "What is still unreleased" is computed by patch-id
(`git cherry origin/staging origin/main`), not by branch ancestry.

## Access control

- **`main` PRs** need **2 approvals, who from `@Circle-Cat/purrf-maintainers`**.
- **Promote** (`promote.yml`), **Cut Release** and a manual run of **Deploy
  Prod** can only be run by members of `purrf-maintainers` — an authorize step
  checks the triggering actor's team membership and fails the run otherwise.

## Day-to-day development

1. Branch off `main`, open a PR to `main` titled `[PUR-123] Capitalized message`.
2. CI runs automatically:
   - **PR Title** (`pr-title.yml`) — validates the title format.
   - **Presubmit** (`presubmit.yml`): `changes` classifies the diff;
     `lint-and-test` lints always, runs backend tests
     (`//tests/backend_test/... //tests/tools_test/...` against a Postgres
     service) when backend/build files changed, and frontend tests
     (`//tests/frontend_test/...`) when frontend/build files changed. Skipped
     for changes outside Bazel-built code (`helm/`, `terraform/`, `script/`, docs).
3. Merge when green (squash).

Pushes to `main` re-run the full suite to backfill the Bazel caches.

## Deploy mechanism: images & frontend

**Backend** ships as a container image, built **from the branch being
deployed** — not built once on `main`. Promotions are selective, so
`staging`/`prod` trees are subsets of `main`; an image built from `main` would
contain un-promoted code.

- `main` → `deploy-test.yml` builds the image and writes its tag into
  `envs/test.yaml` on `deploy-config` → ArgoCD test.
- `staging` → `deploy-staging.yml` builds from `staging` and writes its tag
  into `envs/staging.yaml` → ArgoCD staging. The code already passed review in
  the promote PR, so there is no second PR for the image.
- `prod` does **not** build — it **reuses the exact image tested on staging**:
  Cut Release records staging's image on the release tag, and
  `deploy-prod.yml` writes it into `envs/prod.yaml` when the release's promote
  PR merges. So the prod backend binary is byte-identical to what was validated.

**Frontend** is built by Cloudflare Pages directly from the branch code (no
image). It rides the same promotion gating — only cherry-picked frontend code
reaches `staging`/`prod`. Note: prod's frontend is *rebuilt* from the prod
branch (same source as the release tag → functionally equal, not byte-identical
to staging's build).

## Releasing

### 0. Date the What's new entries

If any commit in this release adds an entry to
`frontend/src/whatsNew/entries.js`, open a PR on `main` that sets that entry's
`date` to the day you will cut the tag in step 3 (`YYYY-MM-DD`), merge it, and
include it in the commits you promote in step 1. Entries without a date still
show in the What's new panel, just undated, so a missed entry can be dated in
the next release.

### 1. Promote to staging

Run **Promote** (Actions → Promote → Run workflow):

- `target`: `staging`
- `commits`: a space/comma-separated list of `main` SHAs for a **selective
  release**, or empty to promote everything pending.

It cherry-picks the code oldest-first with `-x` (appending the
`(cherry picked from commit <sha>)` trailer) onto `promote/staging-<run_id>`,
**skipping env image-pin commits** (a commit touching only one
`values-*.yaml`, with the deploy workflows' `chore(<env>): pin image to ...`
subject), and opens a PR. Other changes to a values file, such as test-only
cronjob lists, are promoted like code, so every branch's copy keeps up with
`main`. A values file the target branch does not have (`prod` has no
`values-test.yaml`) is left out of the cherry-pick: a commit that changes only
that file is skipped, and one that also changes other files keeps the rest;
the PR body lists both.
On the PR, `promotion-guard` (every code commit has a trailer tracing to
`main`) and `lint-and-test` run. Review and
merge **with a merge commit** — never squash/rebase (that strips the trailers
the guard depends on).

Merging triggers `deploy-staging.yml`: it builds the image from `staging` and
writes it into `envs/staging.yaml`; ArgoCD then syncs the backend. The
frontend rebuilds from the `staging` branch.

### 2. Verify on staging

Acceptance-test on staging. Fixes go through `main` as normal PRs, then promote
just the fix SHAs to staging.

### 3. Tag the validated point

When a batch passes, run **Cut Release** (Actions → Cut Release → Run
workflow):

- `sha`: the exact staging commit you validated, or empty for the current
  staging tip. The release ships the image staging runs now (`envs/staging.yaml`),
  so the point must be at or after the commit that image was built from, with
  no backend change after it — the workflow refuses a point whose staging
  build has not finished, or that staging has already moved past.
- `notes`: a high-level summary of what the release brings, shown above the
  list of changes. The workflow does not require it, but write one. The
  workflow lists the changes itself: the title of every PR commit between the previous
  `release/*` tag and this point, with promote merges and image pins left out.
- `tag`: empty for `release/<YYYY.MM.DD>` (UTC today); pass e.g.
  `release/2026.07.16.2` for a second cut on the same day.

It validates the point, creates an annotated tag whose message records the
image (`Image: <tag>`), publishes a GitHub Release, and prints the exact
Promote inputs for step 4. Equivalent manual fallback:

```bash
git tag -a release/2026.06.16 <validated-staging-sha> \
  -m "Release 2026.06.16" -m "Image: <staging image tag>"
git push origin refs/tags/release/2026.06.16
gh release create release/2026.06.16 --verify-tag \
  --title "Release 2026.06.16" --notes "<summary of what's in it>"
```

Convention: `release/<date-or-version>`. The tag is **immutable**, so staging
can move on to newer batches without affecting this release — the prod
promotion anchors everything to the tag.

### 4. Promote to prod

Run **Promote** with:

- `target`: `prod`
- `release_tag`: the tag from step 3 (e.g. `release/2026.06.16`)

With `commits` empty it cherry-picks the staging commits **after the release prod
is running, up to the tag**, oldest first by ancestry (skipping staging's
env-pin commits). The running release is the one `envs/prod.yaml` on
`deploy-config` records as `releaseTag`; without one it is the newest
`release/*` tag carrying prod's image. When neither works, or that tag is not
an ancestor of the new one because staging's history was rewritten, the run
stops and asks for `commits` instead. The PR carries only code, with a
`Release: <tag>` line first in its body; its title says the image the release
brings, or `image unchanged`. `promotion-guard` + `lint-and-test` + maintainer
review, then merge with a **merge commit**.

Merging triggers `deploy-prod.yml`: it reads the `Release:` line, takes the
image recorded on the tag, and writes it and the new `releaseTag` into
`envs/prod.yaml`; ArgoCD prod then pulls the exact staging-tested image. The
frontend rebuilds from the `prod` branch. If that run did not happen or
failed, or a release changes only the image (Promote then refuses, as there
is no code to carry), run **Deploy Prod** by hand with the `release_tag`.

To roll prod's image back, open a pull request on `deploy-config` that
changes `image.tag` alone in `envs/prod.yaml`. Leave `releaseTag` as it is:
the next Promote starts from it, and an older one would make it pick
already-released commits again (Deploy Prod refuses an older release for the
same reason). The chart and frontend stay on the newer code.

## Invariants

- Every commit on `prod` traces to `staging`, and every commit on `staging`
  traces to `main` — enforced by `promotion-guard`.
- Merging an environment branch **is** the deployment: the deploy workflows
  follow on their own.
- Only `purrf-maintainers` can promote.
- `prod` runs the **exact** backend image validated on `staging` (reuse, no
  rebuild). The frontend is rebuilt from the same source.
- The manual actions in a release are: trigger Promote to staging, merge the
  staging promotion PR, validate and `release/...`-tag, trigger Promote to
  prod, merge the prod PR.
