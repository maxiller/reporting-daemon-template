#!/usr/bin/env bash
# Rename the template placeholder "mydaemon" to your daemon's name.
#
# usage: ./scripts/init.sh NAME ["One-line description"]
#   NAME: lowercase, letters/digits/dashes, e.g. jira-monitor
#
# Replaces, in file contents and paths:
#   mydaemon  -> NAME              (CLI, image, units, ~/.config/NAME)
#   mydaemon  -> NAME_with_underscores  (Python package)
#   MYDAEMON_ -> NAME_UPPER_       (environment variables)
# Run once, right after creating the repository from the template; the
# script deletes itself afterwards.
set -euo pipefail

name="${1:-}"
desc="${2:-}"
if [[ ! "$name" =~ ^[a-z][a-z0-9-]*$ ]]; then
  echo "usage: $0 NAME [\"description\"]   (NAME: lowercase letters, digits, dashes)" >&2
  exit 1
fi
pkg="${name//-/_}"
env_prefix="$(printf '%s' "$pkg" | tr '[:lower:]' '[:upper:]')"

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

if [[ ! -d src/mydaemon ]]; then
  echo "error: src/mydaemon not found - already initialized?" >&2
  exit 1
fi

# GNU and BSD sed differ in -i syntax.
if sed --version >/dev/null 2>&1; then sedi=(sed -i); else sedi=(sed -i ''); fi

mapfile -t files < <(git ls-files 2>/dev/null || find . -type f -not -path './.git/*' | sed 's#^\./##')
for f in "${files[@]}"; do
  [[ -f "$f" && "$f" != scripts/init.sh ]] || continue
  grep -qE 'mydaemon|MYDAEMON' "$f" || continue
  # Python identifiers (import paths, package-data key) first, then the rest.
  "${sedi[@]}" -e "s/from mydaemon/from $pkg/g; s/import mydaemon/import $pkg/g" \
               -e "s/files(\"mydaemon\")/files(\"$pkg\")/g; s/^mydaemon = \[/$pkg = [/" \
               -e "s/mydaemon\.cli:main/$pkg.cli:main/g; s/python -m mydaemon/python -m $pkg/g" \
               -e "s/MYDAEMON_/${env_prefix}_/g; s/mydaemon/$name/g" "$f"
done

git mv src/mydaemon "src/$pkg" 2>/dev/null || mv src/mydaemon "src/$pkg"
for f in deploy/mydaemon.container deploy/mydaemon-data.volume deploy/mydaemon.timer; do
  new="${f//mydaemon/$name}"
  git mv "$f" "$new" 2>/dev/null || mv "$f" "$new"
done

if [[ -n "$desc" ]]; then
  "${sedi[@]}" "s|^description = .*|description = \"$desc\"|" pyproject.toml
fi

rm -f scripts/init.sh
echo "Initialized as '$name' (package $pkg, env ${env_prefix}_*)."
echo "Next: describe the daemon in openspec/project.md and start the first change (see AGENTS.md)."
