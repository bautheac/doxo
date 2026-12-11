#!/usr/bin/env bash
# Print the reviewer bot's review of a pull request's current head, asking for one if there is none.
# Usage: bash scripts/pr-review.sh <pr number> [minutes to wait, default 15]
# A review can take 10 minutes. Exits 1 if none arrives in time, or if local commits are not pushed.
set -euo pipefail

pr=${1:?usage: pr-review.sh <pr number> [minutes]}
minutes=${2:-15}
bot='bautheac-pr-reviewer[bot]'

read -r head branch < <(gh pr view "$pr" --json headRefOid,headRefName --jq '"\(.headRefOid) \(.headRefName)"')
if [[ $(git branch --show-current) == "$branch" && $(git rev-parse HEAD) != "$head" ]]; then
  echo "PR #$pr is at ${head:0:7}, not at your HEAD. Push or pull first." >&2
  exit 1
fi

review() {
  gh api --paginate "repos/{owner}/{repo}/pulls/$pr/reviews" \
    --jq ".[] | select(.user.login == \"$bot\" and (.body | contains(\"pr-review-head: $head\"))) | .body"
}

body=$(review)
if [[ -z $body ]]; then
  gh pr edit "$pr" --remove-label pr-review >/dev/null
  gh pr edit "$pr" --add-label pr-review >/dev/null
  echo "Asked for a review of ${head:0:7}. Waiting up to $minutes minutes." >&2
  while [[ -z $body ]]; do
    if ((SECONDS > minutes * 60)); then
      echo "No review of ${head:0:7} after $minutes minutes." >&2
      exit 1
    fi
    sleep 30
    body=$(review)
  done
fi
printf '%s\n' "$body"
