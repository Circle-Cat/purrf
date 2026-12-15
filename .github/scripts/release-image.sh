#!/usr/bin/env bash
# Prints the staging-tested image tag a release ships.
#
#   release-image.sh <release-tag>
#
# Cut Release records it as an "Image: <tag>" line in the annotated tag.
# Releases cut before 2026-12-15 are lightweight tags; for those the image is
# the one values-staging.yaml pinned at the tag. A later tag without the line
# is refused: values-staging.yaml no longer follows staging's image, so the
# fallback would hand back a stale one. Needs the tags fetched.
set -euo pipefail

tag="$1"
ref="refs/tags/$tag"

image=""
if [ "$(git cat-file -t "$ref")" = "tag" ]; then
  image=$(git tag -l --format='%(contents)' "$tag" | sed -n 's/^Image: //p' | head -1)
fi
if [ -z "$image" ] && [ "$(git log -1 --format=%cs "$ref" 2>/dev/null)" \< 2026-12-15 ]; then
  image=$(git show "$ref:helm/purrf/values-staging.yaml" 2>/dev/null | yq '.image.tag' || true)
fi
if [ -z "$image" ] || [ "$image" = "null" ]; then
  echo "::error::No image recorded for $tag." >&2
  exit 1
fi
echo "$image"
