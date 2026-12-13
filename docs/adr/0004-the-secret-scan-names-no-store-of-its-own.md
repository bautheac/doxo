# The secret scan names no store, and says so when it did not run

> **Superseded in part.** The third behaviour below, unset means notice and go on, was replaced: an unset `DOXO_SECRETS_FILE` now fails the hook with exit 2, and the message names both fixes, setting `DOXO_SECRETS_FILE` to an encrypted file of credentials or setting `DOXO_SKIP_SECRET_SCAN=1` to skip the scan on purpose. A deliberate skip prints `secret scan SKIPPED on purpose` and goes on. A notice that scrolls past let an unscanned commit through unnoticed; a stranger is stopped once, with the way out in the message. The scan still names no store of its own, and a set but missing file still fails with exit 2. The "Fail when no store is configured" option below was rejected then and is taken now, with the explicit skip as the bypass.

The pre-commit hook scans staged content for credential values, and used to default to the path one machine keeps them at. On any other machine that path does not exist, so the hook would fail every commit, or scan nothing and look clean. The first punishes a stranger who did nothing wrong; the second is worse, because a clean line that scanned nothing is a false claim.

The scan stays, because it is a useful gate for anyone who keeps credentials in an encrypted file. The store is named by `DOXO_SECRETS_FILE`, with no default. The hook behaves in three ways:

- **Set, and a file:** the scan runs, and a hit blocks the commit.
- **Set, but not a file:** the hook fails with exit 2 and says which path. A store someone named and got wrong is a mistake to surface, not to skip.
- **Unset:** the hook prints one line to stderr, `secret scan NOT RUN`, then goes on to the other checks. The commit is not blocked, and the output never reads as a pass.

## Considered Options

- **Remove the scan.** Safest for a stranger, but it drops a gate the owner relies on, for a cost the notice avoids.
- **Fail when no store is configured.** Loud, but every contributor without credentials would have to bypass the hook, and a habit of bypassing hooks defeats the others in it.
- **A generic pattern scan with no store.** It would guess at what a credential looks like, and its clean result would claim more than it knows.
