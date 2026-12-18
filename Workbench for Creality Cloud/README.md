# Creality Cloud Workbench

> All your Creality Cloud printers in one OrcaSlicer tab: live status, CFS colours, printer files, history, controls, macros and G-code.

| | |
| :--- | :--- |
| **Version** | 1.1.0 (published 2026-12-03) |
| **Type** | Pages tab ("Creality Cloud Workbench"). Folder and file keep the old name. |
| **File** | `Workbench_for_Creality_Cloud_any_any.py` |
| **Cloud calls** | See [CAPTURE.md](CAPTURE.md) |

## What it does
- Lists every printer on the account (`ctl/getAvailableDevices`) and polls live status for all of them in one call (`devices/pollState`) every 5 s while the tab is visible.
- Shows CFS slots (`boxsInfo`), the printer's own files (`retGcodeFileInfo`) and print history (`v3/print/record/list`).
- Controls through `rpc/twoway/<tbId>` `set`:
  - `pause`, `stop`, `led`
  - `nozzleTemp`, `bedTemp`
  - `modelFanPct`, `setFeedratePct`
  - `gcodeCmd`, which carries homing, relative jogs, saved macros and typed G-code.
- Saved macros live in the plugin's own config (`MACROS`): `[{id, label, gcode, dn}]`, where `dn` "" means every printer.

## Install
- **Local test:** Plugins → arrow next to Install plugin → **Install local plugin** → pick the `.py` → Activate.
  - Or copy the `.py` into `%APPDATA%\OrcaSlicer\orca_plugins\Workbench_for_Creality_Cloud_any_any.py\`.

## Permissions it asks for
| Permission | Why |
| :--- | :--- |
| `network_http` (Creality hosts only) | Printer list, status, history, controls, sign-in, printer pictures |
| `network_socket` 127.0.0.1 / localhost | The short-lived browser sign-in listener |
| `threading` | Cloud calls run in the background so the tab never freezes, plus the once-a-minute printer check for Orca pop-ups (only when the tab isn't refreshing) |
| `fs_read`: `<temp>\orcaslicer_model` and `<temp>\orcaslicer_model\*` | Sending a sliced plate to printers (one approval at load since 1.3.1) |
| `fs_readwrite` (plugin storage only) | The tab icon |
