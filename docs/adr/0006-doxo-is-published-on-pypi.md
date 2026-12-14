# doxo is published on PyPI

doxo was installed only from its git repository, at a tag ([ADR 0003](0003-doxo-is-its-own-repo.md)). That suited the one research project it served, but the aim now is that other researchers find and use it, and a git URL is a barrier a package name is not. So each release is published on PyPI, and a research project pins `doxo==<version>`.

**What stays.** A version is still the record of which doxo produced a project's data. Every PyPI version is built from the tag of the same name, by `release.yml`, after `scripts/release-check.sh` proves the tag is on `main`, readable without credentials, and declares that version in `pyproject.toml`. PyPI never takes a version twice, so `doxo==0.2.4` names one build forever, as the tag names one commit. A git pin at the tag keeps working.

**How it publishes.** Trusted publishing: PyPI trusts the `publish` job of `release.yml`, in the `pypi` environment, through OpenID Connect. No token is stored in the repository or its secrets.

## Considered Options

- **Stay git-only.** Nothing to set up, but harder to find and install, and every consumer types a URL.
- **A private index.** Hides the code, which is the opposite of the aim, and is one more service to run.
- **Publish with an API token in a secret.** Works, but a long-lived token can leak; trusted publishing has nothing to leak.

Confirmed by the owner on 2026-12-14: the aim is dissemination, so publish on PyPI.
