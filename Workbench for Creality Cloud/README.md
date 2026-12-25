# Creality Cloud Workbench

> All your Creality Cloud printers in one OrcaSlicer tab: live status, CFS colours, printer files, history, controls, macros and G-code.

| | |
| :--- | :--- |
| **Version** | 1.8.1 (test build, not published yet; 1.8.0 is the published one) |
| **Type** | Pages tab ("Creality Cloud Workbench"). Folder and file keep the old name. |
| **File** | `Workbench_for_Creality_Cloud_any_any.py` |
| **Cloud calls** | See [CAPTURE.md](CAPTURE.md) |

## What it does
- Lists every printer on the account (`ctl/getAvailableDevices`, cached 90 s) and polls live status for all of them in one call (`devices/pollState`) while the tab is visible: 1.5 s for 12 s after a control, 3 s while printing, 7 s idle, 20 s all offline.
- Targets come from `targetNozzleTemp`/`nozzleTemp2`, `targetBedTemp`/`bedTemp2`, `boxTemp2`; also reads `curFlowratePct`, `caseFanPct`, `auxiliaryFanPct`, `led_state`/`lightSw`, `printStartTime`, `FilamentLen`.
- 📊 Stats: up to 15 pages of `v3/print/record/list`, summed for 7/30/90 days (cached 5 min).
- Objects in the running print: `get printObjects`; skipping sends `excludeObjectIds`. Files: `reqGcodeFile` page by page, 12 pages per ask; "Show 60 more" carries on from the next page (stops at page 400).
- History labels: `printState` 1–6; a record still Printing/Waiting after 4 days, or with an unknown state, is "No result". Records that can't be matched to a printer by `deviceName` or model show the model; CrealityBridge's "Raspberrypi" shows as "Raspberry Pi (CrealityBridge)".
- Shows CFS slots (`boxsInfo`), the printer's own files (`retGcodeFileInfo`) and print history (`v3/print/record/list`).
- Controls through `rpc/twoway/<tbId>` `set`:
  - `pause`, `stop`, `led`
  - `nozzleTemp`, `bedTemp`
  - `modelFanPct`, `setFeedratePct`, `setFlowratePct`, `caseFanPct`, `auxiliaryFanPct`, `boxTemp2`
  - `excludeObjectIds`, and cool down (`nozzleTemp` 0 then `bedTemp` 0)
  - One key per `set` call (stock printers expect that).
  - `gcodeCmd`, which carries homing, relative jogs, saved macros and typed G-code.
- Optional LAN extras, no cloud: a private-network address (RFC 1918 / link-local / `.local`) is checked for Moonraker (`/server/info`, `/server/webcams/list`) or a plain camera. Shows the camera in the printer window (MJPEG stream in the page, or snapshots through Python) and a small snapshot camera on each card (every 1.5 s, only while the Printers tab is visible and no printer window is open), Klipper messages, bed mesh profiles and `/server/history/totals`. Saved in plugin storage `lan_hosts.json`.
- Last printer list saved to plugin storage `last_printers.json` (at most every 2 min) so the tab fills at once next time.
- Print queue: `queue.json` in `orca_plugins/creality_workbench_data/` (since 1.8.0, shared with Creality Cloud Uploader, with a `.lock` file while saving; moved from plugin storage on first start), `{deviceName: [{id, kind: printer_file|cloud, name, folder|gcodeId, filaments?, usage?, added}]}`, at most 50 per printer, re-checked on every read. Starting needs the printer in state 0/2/4 and a confirm in the page. A printer file goes out as `opGcodeFile`; a cloud file gets its link from `gcodev2/detail`, CFS slots from the file's settings (stored when queued from Send, otherwise read from the end of the cloud file, Creality file hosts only), then `addSingleTask`.
- Print again: history records' `gcodeId` (or `gcodeInfo.id`), same path as a queued cloud file.
- Filament: Moonraker `/server/history/list` (filament_used × filament_weight_total ÷ filament_total; estimated from length at 1.75 mm when the file has no weight), history records with a weight field (field name not confirmed), and `creality_workbench_data/prints_log.json` (slicer's `filament used [g]` for prints sent from Workbench). Prices: your own (config `FIL_PRICES`, `type:PLA` keys for a material), then the Orca preset's `filament_cost`, then the file's.
- Time-lapses: Moonraker `/server/files/list?root=timelapse` (covers fetched through Python), and `/api/cxy/v2/device/localRecordVideoList` (not confirmed; the reply is logged). ⬇ Save opens only Moonraker timelapse URLs on saved addresses or https Creality/Aliyun hosts.
- Alerts (config `ALERTS`, off by default): the once-a-minute background check runs only while they're on.
- Saved macros live in the plugin's own config (`MACROS`): `[{id, label, gcode, dn}]`, where `dn` "" means every printer.
- K1 / K1C / K1 Max camera (since 1.8.0): no MJPEG, so when the model is a K1 and `http://<ip>:8000/` answers, the entry gets `webrtc`. The page makes a receive-only offer (no STUN, all candidates in the offer). Python keeps only the first H.264 codec, replaces `<uuid>.local` candidates with this PC's LAN address (UDP route lookup towards the printer, no packets sent), and POSTs the offer as base64 JSON to `/call/webrtc_local`. One viewer per printer: the page sends a keep-alive every 5 s, and the slot is freed after 20 s. Card pictures are canvas grabs of the video.
- Printers panel (since 1.8.0): `orca.host.ui.create_dock_panel` (right) or `create_window`, posting `panel_state` every 15 s. Config `PANEL_AT_START` (dock/window/""). A `panel_opening.flag` in plugin storage is written before opening and removed when the panel loads; if it's still there at the next start, the panel isn't opened by itself.
- Pop-ups (since 1.8.0): `push_notification(level, text, "Show printer", on_click)`. On TypeError (older Orca) it falls back to `push_notification(level, text)`. Paused uses SeriousWarning.
- Camera view (since 1.8.0): config `CAM_VIEW` `{dn: {z, x, y}}`. Snapshots go to `~/Pictures/Workbench snapshots/` (PNG from the page's canvas, or the camera's JPEG fetched by Python when the page can't read the picture).
- Preset sets (since 1.8.0): config `PRESET_SETS` `{modelKey: {model, printer, process, filaments, nozzle}}`. Applied with `orca.host.preset.*.begin_update(name).commit()` from a worker; on Orca builds with `orca.host.tools.call`, it then tries `view_set` to go back to Prepare (arguments not confirmed; nothing depends on it). Nozzle: Moonraker `configfile.settings.extruder.nozzle_diameter`, else the set's, compared with the plate's `nozzle_diameter`.
- File pictures (since 1.8.0, printers with a LAN address): Moonraker `/server/files/metadata` thumbnails, else CrealityBridge's `/downloads/thumbnail/<stock path>/<file>.png`.
- Shared code: the queue/data folder, CFS matching, file pictures and browser sign-in are copied from `_shared/*_block.py` by `_shared/build_shared.py` (marked `# >>> shared:` … `# <<< shared:`).
- In English or Portuguese (Brazil), picked from OrcaSlicer's or the computer's language, or chosen in the language box (since 1.7.0).

## Install
- **Local test:** Plugins → arrow next to Install plugin → **Install local plugin** → pick the `.py` → Activate.
  - Or copy the `.py` into `%APPDATA%\OrcaSlicer\orca_plugins\Workbench_for_Creality_Cloud_any_any.py\`.

## Permissions it asks for
| Permission | Why |
| :--- | :--- |
| `network_http` (Creality hosts only) | Printer list, status, history, controls, sign-in, printer pictures |
| `network_socket` 127.0.0.1 / localhost | The short-lived browser sign-in listener |
| `threading` | Cloud calls run in the background so the tab never freezes, plus the once-a-minute printer check for Orca pop-ups (only with 🔔 Alerts on and the tab not refreshing) |
| `fs_read`: `<temp>\orcaslicer_model` and `<temp>\orcaslicer_model\*` | Sending a sliced plate to printers (one approval at load since 1.3.1) |
| `network_http` (your own network, only addresses you type) | Optional camera, Klipper messages and bed mesh. Asked once per address; saved addresses are added at load. Public and loopback addresses are refused. |
| `fs_readwrite` (plugin storage, `orca_plugins/creality_workbench_data`, `Pictures/Workbench snapshots`) | The tab icon, last printer list and saved LAN addresses; the print queue and the log of prints sent from Workbench (kept on reinstall, shared with Cloud Uploader); 📸 snapshots |
| `network_socket` (saved K1 addresses) | Working out which of this PC's addresses reaches a K1, for its WebRTC camera (a UDP route lookup, nothing is sent) |
| `network_http` `http://<K1>:8000` | The K1 camera's WebRTC offer and answer |
