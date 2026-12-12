#!/usr/bin/env bash
# Print the reviewer bot's review of a pull request's current head, asking for one if there is none.
# Usage: bash scripts/pr-review.sh <pr number> [minutes to wait, default 15]
# A review can take 10 minutes. Exits 1 if none arrives in time, or if local commits are not pushed.
set -euo pipefail

pr=${1:?usage: pr-review.sh <pr number> [minutes]}
minutes=${2:-15}
bot='bautheac-pr-reviewer[bot]'

# GitHub can take a few seconds after a push to move the pull request's head.
for attempt in 1 2 3 4 5 6; do
  read -r head branch < <(gh pr view "$pr" --json headRefOid,headRefName --jq '"\(.headRefOid) \(.headRefName)"')
  [[ $(git branch --show-current) == "$branch" && $(git rev-parse HEAD) != "$head" ]] || break
  if ((attempt == 6)); then
    echo "PR #$pr is at ${head:0:7}, not at your HEAD. Push or pull first." >&2
    exit 1
  fi
  sleep 5
done

# The newest review of this head, or nothing.
review() {
  gh api --paginate "repos/{owner}/{repo}/pulls/$pr/reviews" |
    jq -rs --arg bot "$bot" --arg mark "pr-review-head: $head" \
      'add | map(select(.user.login == $bot and (.body | contains($mark)))) | last | .body // empty'
}

# The bot starts by itself on a new pull request; asking again would review the head twice.
running() {
  gh pr view "$pr" --json statusCheckRollup --jq \
    '.statusCheckRollup[] | select((.context // .name) == "PR Review") | .state // .status' |
    grep -qE 'PENDING|QUEUED|IN_PROGRESS'
}

body=$(review)
if [[ -z $body ]]; then
  sleep 30 # a run the bot started itself takes a few seconds to appear
  # Look for the run before the review: one that ends in between has then left its review.
  active=false
  if running; then active=true; fi
  body=$(review)
  if [[ -z $body && $active == false ]]; then
    gh pr edit "$pr" --remove-label pr-review >/dev/null
    gh pr edit "$pr" --add-label pr-review >/dev/null
  fi
  echo "Waiting up to $minutes minutes for a review of ${head:0:7}." >&2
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
