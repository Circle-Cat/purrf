#!/usr/bin/env bash
# Prints the staging-tested image tag a release ships.
#
#   release-image.sh <release-tag>
#
# Cut Release records it as an "Image: <tag>" line in the annotated tag.
# Releases cut before that are lightweight tags; for those the image is the
# one values-staging.yaml pinned at the tag. Needs the tags fetched.
set -euo pipefail

tag="$1"
ref="refs/tags/$tag"

image=""
if [ "$(git cat-file -t "$ref")" = "tag" ]; then
  image=$(git tag -l --format='%(contents)' "$tag" | sed -n 's/^Image: //p' | head -1)
fi
if [ -z "$image" ]; then
  image=$(git show "$ref:helm/purrf/values-staging.yaml" 2>/dev/null | yq '.image.tag' || true)
fi
if [ -z "$image" ] || [ "$image" = "null" ]; then
  echo "::error::No image recorded for $tag." >&2
  exit 1
fi
echo "$image"
