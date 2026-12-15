#!/usr/bin/env bash
# Changes one environment's values on the deploy-config branch and pushes it.
#
#   update-deploy-config.sh <env> <yq-expression> <commit-subject>
#
# Run from a checkout of the code that is being deployed: its helm/purrf is the
# chart the change is checked against, with check-env.sh from deploy-config.
# The expression may read exported variables with strenv(), e.g.
#   TAG=abc update-deploy-config.sh test '.image.tag = strenv(TAG)' 'test: deploy abc'
# The push needs a token that bypasses the deploy-config ruleset (purrf-bot).
# Another workflow may push in between; the change is reapplied on top and
# pushed again, up to three times.
set -euo pipefail

env="$1"
expr="$2"
subject="$3"

chart="$PWD/helm/purrf"
dir=$(mktemp -d)
git fetch -q origin deploy-config
git worktree add -q --detach "$dir" FETCH_HEAD
cd "$dir"

for attempt in 1 2 3; do
  yq -i "$expr" "envs/$env.yaml"
  if git diff --quiet; then
    echo "envs/$env.yaml already has this change; nothing to push."
    exit 0
  fi
  .github/scripts/check-env.sh "$env" "$chart"
  git commit -qam "$subject"
  if git push -q origin HEAD:deploy-config; then
    echo "Pushed to deploy-config: $subject"
    exit 0
  fi
  echo "deploy-config moved on (attempt $attempt); reapplying."
  git fetch -q origin deploy-config
  git reset -q --hard FETCH_HEAD
done
echo "::error::Could not push to deploy-config after 3 attempts."
exit 1
