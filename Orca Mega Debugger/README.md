# Orca Mega Debugger

> Plugin developer toolkit: explore the orca API, watch events and slicing steps, see plugin output, errors and Orca's log.

| | |
| :--- | :--- |
| **Version** | 1.1.0 (live on Orca Cloud) |
| **Type** | Pages tab ("Mega Debugger") + slicing pipeline step ("Mega Debugger Pipeline Probe") |
| **File** | `Orca_Mega_Debugger_any_any.py` |
| **Orca Cloud** | [Plugin page](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58199527-b821-47ba-abe8-401b34c98155), published 2026-11-20, review: Low risk |

## What it does
| Tab | What you get |
| :--- | :--- |
| 🧭 Overview | OrcaSlicer version/build/mode, GPU, selected printer, every `orca.PluginType` and its base class, all lifecycle events and pipeline steps, loaded plugins with their capabilities, threads |
| 🔎 API Explorer | Browse the live `orca` module as a tree with signatures and docs. **Call** runs zero-argument getters; ⧉ copies the Python expression |
| 📋 Live State | Project (dirty flags), model stats, objects (size, facets, mesh errors), active presets with flags, selected printer, watched config keys, and a search over every config key (787 in 2.5.1) |
| ⚡ Events | Live feed of every `orca.LifecycleEvent` with its context (`name`, `index`, `code`, `msg`, ...) and per-event counts |
| 🧪 Pipeline Probe | Add **Mega Debugger Pipeline Probe** to a process; each slicing step is recorded with its context and sampled config values. Read-only |
| 🗂️ Orca Log | Orca's debug log filtered to permission blocks (`[AUDIT] block path=… plugin=…`), errors, or plugin lines (errors from any plugin) |
| 📡 Bridge Test | Round-trip times for page ⇄ Python messages from 0 B to 4 MB |
| 📝 Report | One-click Markdown debug report (home folder replaced by `~`), also saved to plugin storage |

## Install
Plugins → arrow next to Install plugin → **Install local plugin** → pick the `.py` → **Activate** → allow the prompt.
No Full access is needed.

## Permissions it asks for
| Permission | Why |
| :--- | :--- |
| `fs_read`: OrcaSlicer's `log` folder | The Orca Log tab |
| `fs_readwrite`: its own plugin data folder | Tab icon and saved reports |


## Files
| File | What it is |
| :--- | :--- |
| `Orca_Mega_Debugger_any_any.py` | The plugin |
| `DESCRIPTION.md` | Ready for the Orca Cloud description box |
| `CHANGELOG.md` | Version history |
| `branding/` | Teal logo and tab icon |
| `dev/preview_server.py` | Runs the real plugin code and page in a normal browser against a stand-in `orca` (`python preview_server.py`, then open http://127.0.0.1:8766) |
| `dev/orca-2.5.1-api.json` | Reference: every class, method and first doc line of the OrcaSlicer 2.5.1 plugin API |

## Tested
**Inside OrcaSlicer 2.5.1 Nightly (Windows):**
- install, permissions, the tab icon
- Overview (14 loaded plugins with real names) and Live State
- a real `ObjectAdded` event with its context
- Orca Log showing `[AUDIT]` permission blocks
- Pipeline Probe in a real slice: 18 steps recorded, each with its `PrintObject`, `orca_version` and sampled config values

**With the stand-in `orca` only:** Bridge Test and Report.

## Notes
- All plugins share one Python interpreter. The Debugger only *reads* from it (`sys.modules` for the plugin list) and never hooks `print` or crash handlers. An earlier build did, and Orca Cloud's review rated that **High risk**.
- `ExecutionResult.skipped()` is how the probe stays out of the way. It never edits G-code.

- Removed before publishing to reach a **Low risk** review: global output/crash capture (rated High), the Python Console (`exec`/`eval`), and the home-folder/environment-variable fallbacks.
