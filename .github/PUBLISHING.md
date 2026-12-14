# Publishing to Orca Cloud from GitHub

`workflows/publish-orcacloud.yml` publishes a plugin to Orca Cloud when a push to `main` changes its `*_any_any.py` or `DESCRIPTION.md`. It never runs on `dev` or on pull requests.

## What it sends

- **File:** the plugin's `.py`, under the same file name Orca Cloud already uses.
- **Version:** read from the `.py` (`VERSION = "x.y.z"` or the `# version = "x.y.z"` header line).
- **Changelog:** the `## x.y.z` section of the plugin's `CHANGELOG.md`, or "Version x.y.z" if there isn't one.
- **Description:** the whole of `DESCRIPTION.md`. It replaces the Orca Cloud description, so edits made on the website get overwritten by the next release.

A plugin is skipped when:
- its Orca Cloud ID variable isn't set, or
- its version is the same as before the push. Orca Cloud only accepts a higher version, so a description-only change goes out with the next version bump.

## One-time setup (you do this, about 2 minutes per plugin)

1. On Orca Cloud: **Plugins → Shared → (plugin) → Edit plugin → GitHub publishing**. Enter `itsJaCaL/orca-plugins`, click **Connect**, and copy the **Release workflow URL**. The plugin ID is the part between `/plugins/` and `/releases`.
2. On GitHub: **itsJaCaL/orca-plugins → Settings → Secrets and variables → Actions → Variables tab → New repository variable**. Add one variable per plugin (these are variables, not secrets, because the ID isn't a password):

| Plugin | Variable name |
|---|---|
| Model Browser for Creality Cloud | `ORCA_ID_CREALITY_CLOUD_BROWSER` |
| Cloud Uploader for Creality | `ORCA_ID_CREALITY_CLOUD_UPLOADER` |
| Profile Bridge for Creality Print | `ORCA_ID_CREALITY_PRINT_PROFILE_BRIDGE` |
| Dynamic Flow Temp | `ORCA_ID_DYNAMIC_FLOW_TEMP` |
| Listing Exporter | `ORCA_ID_LISTING_EXPORTER` |
| Local Model Library | `ORCA_ID_LOCAL_MODEL_LIBRARY` |
| MagForge | `ORCA_ID_MAGFORGE` |
| Orca Mega Debugger | `ORCA_ID_ORCA_MEGA_DEBUGGER` |
| Workbench for Creality Cloud | `ORCA_ID_WORKBENCH_FOR_CREALITY_CLOUD` |

No token or secret is needed. Each run gets a short-lived credential signed by GitHub (OIDC trusted publishing), and Orca Cloud only accepts it from a repo you connected. To stop publishing a plugin, delete its variable or click **Disconnect** on Orca Cloud.

Start with one plugin, check that the run and the Orca Cloud page look right, then add the rest.

## Publishing by hand (Run workflow button)

**Actions → Publish to Orca Cloud → Run workflow**, leave the branch on `main`, pick the plugin, then click **Run workflow**. This sends whatever version is on `main`, even if nothing changed in the last push. It does nothing if you start it from `dev`.

## Only tested work gets published

Nothing publishes from `dev`. A plugin only goes out when all three are true: its change is on `main`, its version went up, and its `ORCA_ID_*` variable is set. Merge to `main` only after testing, and leave a plugin's variable unset if you never want it sent automatically.

## After each merge to main

Open the **Actions** tab, then the "Publish to Orca Cloud" run. Each plugin shows "published" with its review level, or the reason it was skipped. If a level isn't Low, the run adds a warning: check the plugin page before telling anyone about the update.
