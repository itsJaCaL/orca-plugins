# Dynamic Flow Temp

> Raise and lower nozzle temperature automatically with volumetric flow: fast prints without under-extrusion.

| | |
| :--- | :--- |
| **Version** | 1.5.0 |
| **Type** | Slicing pipeline step ("Dynamic Flow Temp Adjuster") + a **Flow Temp** tab (settings, materials, last export, viewer button). Tab icon: `branding/mini_logo.svg` (embedded in the .py). |
| **File** | `Dynamic_Flow_Temp_any_any.py` |
| **Orca Cloud** | [Plugin page](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5e8d3425-234e-488e-8a09-c62d048597db) |

## What it does
- Runs after slicing, on export or print.
- Works out the volumetric flow of each move from the G-code and the filament diameter.
- Adds `M104` commands, with heating and cooling lookahead, a deadband, peak hold, and a first-layer bypass.
- In English or Portuguese (Brazil), picked from OrcaSlicer's or the computer's language, or chosen in the language box (since 1.5.0).

## How the temperature is worked out
Two straight lines that meet at the base point:

| Flow | Temperature |
| :--- | :--- |
| Max flow or more | Max temperature |
| Between base and max flow | Rises from base to max |
| Base flow | Base temperature |
| Between min and base flow | Falls from base to min (only if cooling is on) |
| Min flow or less | Min temperature |

| Mode | Base | Max | Min |
| :--- | :--- | :--- | :--- |
| Follow filament preset (`TEMP_MODE: filament`) | filament nozzle temp | filament + `MAX_BOOST`, capped at `MAX_TEMP` | filament − `MAX_DROP` |
| Fixed values (`TEMP_MODE: fixed`) | `BASE_TEMP` | `MAX_TEMP` | `MIN_TEMP` |

- `MAX_TEMP` is a ceiling in both modes (1.4.0 ignored it in filament mode, so max was always filament + boost).
- Cooling is off when `MAX_DROP` / `MIN_TEMP` is 0 (the default). `MIN_FLOW` (default 2 mm³/s) is clamped below `BASE_FLOW`.
- Cooling only uses extruding moves (a separate averaging window), so travel never counts as slow. Travel keeps the last target.
- Peak hold also delays cooling below base if a faster section is coming within the window.
- Every value can be overridden per material row (`MATERIAL_KEYS` in the .py). Test: run `resolve_settings` / `process_file` with `dev/fake_orca` on the path (see `dev/run_test.py`).

## Install and use
1. **From Orca Cloud:** subscribe, then OrcaSlicer → Plugins → **Refresh** → tick **Activate**.
   **Local test:** Plugins → arrow next to Install plugin → **Install local plugin** → pick the `.py`.
2. Process settings → **Others** → Slicing Pipeline → **Add plugin** → **Dynamic Flow Temp Adjuster**.
   (or open the **Flow Temp** tab and click **Turn on for this process**, then save the process preset).
3. Set everything in the **Flow Temp** tab. Settings are saved in `plugin_data/<plugin>/settings.json`, shared by every process. Until the tab is saved once, the old per-process **Configure...** values are used.

## Permissions it asks for
| Permission | Why |
| :--- | :--- |
| `fs_readwrite` | Reading and rewriting the exported G-code; its own settings and a copy of the last result in plugin_data |
| `fs_read` | OrcaSlicer's temp folder (`orcaslicer_model`), where the current slice is kept, for **Check current slice** |
| `process` | Only OrcaSlicer itself (plus the exact viewer command), for **Check current slice**. Nothing starts unless the user clicks it. Not `--no-single-instance`: Orca 2.5 quits at once with it. The "Single instance" setting can't be checked first (reading OrcaSlicer.conf rated Medium in 1.3.0), so if it hands the file to the open Orca, the copy is kept (deleting it crashed Orca in 1.4.2) and a pop-up says to untick it. |
| `threading` | One thread that waits for the viewer window to close, then deletes the preview copy |

## Files
| File | What it is |
| :--- | :--- |
| `Dynamic_Flow_Temp_any_any.py` | The plugin |
| `DESCRIPTION.md` | Paste into the Orca Cloud description box (keeps your 3 hosted screenshots) |
| `CHANGELOG.md` | Version history |
| `tests/test_language.py` | Checks every text on the tab has Portuguese and English is unchanged (`python tests/test_language.py`) |
| `branding/logo.png` | Upload as the Orca Cloud plugin image |
| `branding/original/` | Previous artwork |
