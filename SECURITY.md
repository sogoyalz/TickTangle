# Security and private data

Report suspected exposure using [private vulnerability reporting](https://github.com/sogoyalz/TickTangle/security/advisories/new). Include the affected component, revision and a synthetic reproduction. Do not paste credentials, market records, screenshots of private sessions, local paths or full logs into issues.

## Before a commit

Keep raw feeds under `data/` and generated output under `build/` or `results/`. Protect these folders with owner-only permissions. Historical HTML pages can contain complete replay windows. Keep them, derived tables, database sidecars, release archives, local bindings and research evidence out of Git. A private remote is still an external copy.

Review the actual index from the repository root.

```sh
git diff --cached --stat
git diff --cached --check
python3 -B tools/repo_guard.py
python3 -B tools/repo_guard.py --history
```

The default check scans indexed blobs, including staged files. History mode checks locally reachable objects, with one representative path per object. Neither mode scans ignored files, external backups, remote-only refs or hosting logs. Pattern checks can miss embedded records or novel credentials. Inspect the diff before pushing. Do not bypass a finding by renaming a private file.

To opt into automatic local checks, first check for existing hooks with `git config --get core.hooksPath` and inspect `.git/hooks/`. If no custom hooks are in use, run `git config --local core.hooksPath .githooks`. The synthetic workflow also checks each checkout.

## Local use

Keep the desktop launcher on loopback. Do not forward its port or share the temporary browser URL. Saved views use plaintext SQLite. Disable history when it is unnecessary. Never run a downloaded replacement binding file or regenerate a release seal just to suppress an integrity failure.

If a credential enters Git, revoke or rotate it immediately. Restrict access, notify the owner and review affected revisions and downloads. Removing the latest copy leaves earlier revisions available. Coordinate any history rewrite with the owner and all collaborators.

For the historical desktop installation, retain a reviewed inventory outside Git. Run `python3 -B tools/check_install_inventory.py /path/to/reviewed.json --pin REVIEWED_SHA256` with the separately retained review digest. The check requires a permission reference and distinct source identifiers for all eight dates and matches each file, provider and both hashes to the installed source list. It cannot establish the authenticity or scope of an agreement. Do not edit frozen source lists to fill these fields.

## Public demo

Run `python3 -B website/secure_site.py build/public-site` with an existing build directory and a new destination. Only deploy the generated directory. Never deploy the repository root or the entire build tree. The builder includes two synthetic pages and hosting headers. It accepts no report or session inputs.

The landing page pins its inline script and stylesheet by SHA-256. Review changes before updating either hash. The replay bundle pins scripts during generation. Hosting headers block framing and outbound connections, disable sensitive browser features and suppress referrers. Open only synthetic or approved inputs. Use the offline build for private sessions.
