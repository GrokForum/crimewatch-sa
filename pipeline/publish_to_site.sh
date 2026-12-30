#!/bin/sh
# RFC-016: copy a built CrimeWatch tree into a crimewatch-site checkout.
# Does not commit, push, or set CW_INDEXABLE. A later, named deploy GO runs those steps.
set -eu

usage() {
  echo "usage: pipeline/publish_to_site.sh SRC/ DEST/" >&2
  exit 2
}

[ "${1:-}" ] && [ "${2:-}" ] || usage
src=$1
dst=$2
[ -d "$src" ] || { echo "source is not a directory: $src" >&2; exit 1; }
[ -d "$dst" ] || { echo "destination is not a directory: $dst" >&2; exit 1; }

# Keep site-repo paths that a --delete must not remove. Do not pass --delete-excluded.
# Preserve the site repository's records, configuration, licence files, README.md,
# CNAME, STATUS.md and .git, plus its root .github/, tests/, .gitignore and .gitleaks.toml.
exec rsync -a --delete \
  --exclude .git \
  --exclude CNAME \
  --exclude README.md \
  --exclude LICENSE \
  --exclude LICENSE-DATA \
  --exclude COMMERCIAL.md \
  --exclude STATUS.md \
  --exclude _config.yml \
  --exclude changes/ \
  --exclude /.github \
  --exclude /tests \
  --exclude /.gitignore \
  --exclude /.gitleaks.toml \
  "$src"/ "$dst"/
