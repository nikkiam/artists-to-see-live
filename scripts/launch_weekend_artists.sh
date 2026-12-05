#!/usr/bin/env bash
# Launch the weekend-artists agent as a background Claude session.
#
# Usage: scripts/launch_weekend_artists.sh [START END]   (YYYY-MM-DD, both or neither)
#   Without dates the agent computes the upcoming Fri-Sun in America/New_York.
# Set DRY_RUN=1 to print the command instead of launching.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

if [ "$#" -ne 0 ] && [ "$#" -ne 2 ]; then
  echo "usage: $0 [START END]" >&2
  exit 2
fi

if [ "$#" -eq 2 ]; then
  prompt="Report matching artists for the NYC weekend window ${1} through ${2} (inclusive, America/New_York)."
else
  prompt="Report matching artists for the upcoming NYC weekend (Fri-Sun, America/New_York; the current one if today is Fri, Sat, or Sun)."
fi

name="artists-weekend-$(TZ=America/New_York date +%Y%m%d-%H%M)"

cmd=(command claude --bg -n "$name" --model claude-sonnet-5 --permission-mode auto --agent weekend-artists "$prompt")

if [ "${DRY_RUN:-0}" = "1" ]; then
  printf '%q ' "${cmd[@]}"
  printf '\n'
  exit 0
fi

"${cmd[@]}"
