# Publishing to Orca Cloud from GitHub

Orca Cloud only accepts an upload from a run started by a **published GitHub release**, so `workflows/publish-orcacloud.yml` works in two steps:

1. **Release:** when a push to `main` changes a plugin's `*_any_any.py` or `DESCRIPTION.md` and its version went up, the workflow creates a GitHub release tagged like `local-model-library-v1.5.0`, with that version's `CHANGELOG.md` entry as the notes. It never runs on `dev` or on pull requests.
2. **Publish:** any published release with a plugin tag sends that plugin to Orca Cloud.

Tags are the folder name in lower case, spaces as dashes, then `-v` and the version: `creality-cloud-browser-v1.4.1`, `dynamic-flow-temp-v1.4.4`, `workbench-for-creality-cloud-v1.3.1`. The version in the tag must match the version in the `.py`, or nothing is published.

## What it sends

- **File:** the plugin's `.py`, under the same file name Orca Cloud already uses.
- **Version:** from the tag (checked against the `.py`).
- **Changelog:** the release notes.
- **Description:** the whole of `DESCRIPTION.md`. It replaces the Orca Cloud description, so edits made on the website get overwritten by the next release.

A plugin is skipped when:
- its Orca Cloud ID variable isn't set, or
- its version is the same as before the push. Orca Cloud only accepts a higher version, so a description-only change goes out with the next version bump.

## Feature versions need a description update

A feature version (1.8.x to 1.9.0) is only released if that plugin's `DESCRIPTION.md` changed since its last release. Otherwise the run fails with an error naming the plugin, and nothing is published. Fix versions (1.8.1 to 1.8.2) are not checked. If a feature really changes nothing a user would read in the description, add `<!-- description unchanged -->` to that version's entry in `CHANGELOG.md`.

## One-time setup (you do this, about 2 minutes per plugin)

1. On Orca Cloud: **Plugins → Shared → (plugin) → Edit plugin → GitHub publishing**. Enter `itsJaCaL/orca-plugins`, click **Connect**, and copy the **Release workflow URL**. The plugin ID is the part between `/plugins/` and `/releases`.
2. On GitHub: **itsJaCaL/orca-plugins → Settings → Secrets and variables → Actions → Variables tab → New repository variable**. Add one variable per plugin (these are variables, not secrets, because the ID isn't a password):

| Plugin | Variable name |
|---|---|
| Model Browser for Creality Cloud | `ORCA_ID_CREALITY_CLOUD_BROWSER` |
| Cloud Uploader for Creality | `ORCA_ID_CREALITY_CLOUD_UPLOADER` |
| Profile Bridge for Creality Print | `ORCA_ID_CREALITY_PRINT_PROFILE_BRIDGE` |
| Dynamic Flow Temp | `ORCA_ID_DYNAMIC_FLOW_TEMP` |
| Holiday Pop-ups | `ORCA_ID_HOLIDAY_POPUPS` |
| Listing Exporter | `ORCA_ID_LISTING_EXPORTER` |
| Local Model Library | `ORCA_ID_LOCAL_MODEL_LIBRARY` |
| MagForge | `ORCA_ID_MAGFORGE` |
| Orca Mega Debugger | `ORCA_ID_ORCA_MEGA_DEBUGGER` |
| Workbench for Creality Cloud | `ORCA_ID_WORKBENCH_FOR_CREALITY_CLOUD` |

No token or secret is needed. Each run gets a short-lived credential signed by GitHub (OIDC trusted publishing), and Orca Cloud only accepts it from a repo you connected. To stop publishing a plugin, delete its variable or click **Disconnect** on Orca Cloud.

Start with one plugin, check that the run and the Orca Cloud page look right, then add the rest.

## Automatic releases: the RELEASE_TOKEN secret (optional)

GitHub won't let a release made by a workflow's built-in token start another workflow, so step 1 needs a token of yours. Without it, the push run only tells you which release to make by hand.

1. GitHub → your picture → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Name `orca-plugins releases`, expiry up to 1 year, **Only select repositories → itsJaCaL/orca-plugins**.
3. **Repository permissions → Contents: Read and write**. Nothing else.
4. Copy the token, then in the repo: **Settings → Secrets and variables → Actions → Secrets tab → New repository secret**, name `RELEASE_TOKEN`, paste, **Add secret**.

When it expires, the run says so and you make a new one the same way.

## Releasing by hand

- **On GitHub:** **Releases → Draft a new release → Choose a tag**, type the tag (e.g. `local-model-library-v1.5.1`), target `main`, paste the changelog entry, **Publish release**.
- **Run workflow button:** **Actions → Publish to Orca Cloud → Run workflow**, branch `main`, pick the plugin. This makes the release for the version on `main` (needs `RELEASE_TOKEN`).

## Only tested work gets published

Nothing is released from `dev`. A plugin only goes out automatically when all three are true: its change is on `main`, its version went up, and its `ORCA_ID_*` variable is set. A release you make by hand is published straight away, so only tag tested versions. Merge to `main` only after testing, and leave a plugin's variable unset if you never want it sent automatically.

## After each merge to main

Open the **Actions** tab. The push run shows which releases it made; the release run shows the result. Each plugin shows "published", or the reason it was skipped. Orca Cloud no longer gives a review level here, so check the plugin page shows the new version before telling anyone about the update.
