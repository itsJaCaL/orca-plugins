# Creality Cloud Uploader & Dispatcher

> Upload sliced G-code to Creality Cloud and start prints on your Creality printers without leaving OrcaSlicer.

| | |
| :--- | :--- |
| **Version** | 1.10.1 (test build, not published yet; 1.10.0 is the published one) |
| **Type** | Pages tab ("Creality Cloud Uploader") + slicing pipeline step |
| **File** | `creality_cloud_direct_uploader_any_any.py` |
| **Orca Cloud** | [Plugin page](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56485060-8704-482c-bc19-b7a6ab3368df) |

## What it does
- Signs in to Creality Cloud and lists your bound printers.
- Reads print time, layer height, filament and temperatures from the G-code to build the file name.
- Uploads the final G-code (after other post-processing plugins) and starts the print on the chosen printer.
- If the printer is offline or busy, the file stays in your Creality Cloud library.
- 📋 Add to Workbench queue (since 1.10.0): saves to Cloud Files, then adds `{kind: cloud, gcodeId, name, filaments, from: uploader}` to `orca_plugins/creality_workbench_data/queue.json` for the chosen printer (same file and lock as Creality Cloud Workbench 1.8.0+). Nothing is sent to the printer.
- Shared code: CFS matching, the browser sign-in and Workbench's queue file are copied from `_shared/*_block.py` by `_shared/build_shared.py`.
- In English or Portuguese (Brazil), picked from OrcaSlicer's or the computer's language, or chosen in the language box (since 1.9.0).

## Install
- **From Orca Cloud:** subscribe, then OrcaSlicer → Plugins → **Refresh** → tick **Activate**.
- **Local test:** Plugins → arrow next to Install plugin → **Install local plugin** → pick the `.py` → Activate.

## Permissions it asks for
| Permission | Why |
| :--- | :--- |
| `network_http` (Creality and upload hosts) | Sign-in, printer list, upload, starting the print |
| `fs_read`, `fs_readwrite`: `<temp>\orcaslicer_model` and `<temp>\orcaslicer_model\*` | Reading the sliced G-code and writing the post-processed copy that is uploaded (overwritten, never deleted, so no per-upload prompt) |
| `fs_readwrite`: `orca_plugins/creality_workbench_data` and its files | 📋 Add to Workbench queue (Workbench's queue, kept on reinstall) |
| `threading` | Uploads run in the background |

## Files
| File | What it is |
| :--- | :--- |
| `creality_cloud_direct_uploader_any_any.py` | The plugin |
| `DESCRIPTION.md` | Paste into the Orca Cloud description box |
| `CHANGELOG.md` | Version history |
| `branding/logo.png` | Upload as the Orca Cloud plugin image |
| `branding/mini_logo.svg` | Tab icon (already inside the `.py`) |

## Notes
- Sign-in token, UID and printer presets are kept in OrcaSlicer's plugin config, on this PC only.
- Older versions are in `_archive/`.
