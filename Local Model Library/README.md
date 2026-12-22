# Local Model Library

> Browse every 3D model on your PC by folder and put it on the OrcaSlicer build plate in one click.

| | |
| :--- | :--- |
| **Version** | 1.6.0 |
| **Type** | Pages tab ("Model Library") |
| **File** | `Local_Model_Library_any_any.py` |
| **Orca Cloud** | [Plugin page](https://cloud.orcaslicer.com/app/plugins/shared-plugins/547349b5-7598-40ba-80dc-bc7ed65e0aad), published 2026-11-20, review: Low risk |

## What it does
- Indexes model files (STL, 3MF, OBJ, STEP, AMF, PLY, and models inside `.zip` files) on the whole PC or in folders you choose.
- Shows them grouped by folder, with search, type filters, sorting, favourites and "recently loaded".
- Adds one or many models to the plate. Show in folder opens Explorer on the file.
- In English or Portuguese (Brazil), picked from OrcaSlicer's or the computer's language, or chosen in the language box (since 1.6.0).

## Install
1. OrcaSlicer main menu (☰) → **Plugins**.
2. Click the arrow next to **Install plugin**, choose **Install local plugin**, and pick `Local_Model_Library_any_any.py`.
3. Tick **Activate** and allow the prompt. It asks for the plugin's own data folder, `explorer.exe` for "Show in folder", and background threads.
4. Add your model folders in the tab, restart OrcaSlicer once, and click **Allow** on the short approval it shows. Full access isn't needed (1.1.0+).

### Why Orca needs approval per folder
Orca checks file access per exact path:
- Allowing a folder does not cover its subfolders.
- `"*"` is saved as a literal path, not a wildcard.
- Without a declaration, a scan raises one prompt per folder and file.

**Since 1.1.0:** when OrcaSlicer loads the plugin, it declares each library folder plus `folder\*` with `orca.request_permissions(fs_read=[...])`. Tested in Orca 2.5 with a Permission Lab plugin: `folder\*` (or `folder/*`) covers the folder, every sub-folder at any depth and every file; `**`, a trailing slash and the bare folder do not. Orca asks the user once at start-up (a couple of lines, e.g. `D:\` and `D:\*`), so Full access isn't needed. Orca refuses `request_permissions` once the plugin has loaded (`ValueError`), so a folder added later is scanned after one restart; until then the scan skips it and the tab says so. Folders Orca refuses anyway (its protected paths, Windows system folders) are stored as blocked in the index and skipped by later scans: each refusal can stall ~18 s.

The plugin only ever *writes* inside its own data folder.

Even with Full access, Orca still blocks some paths it considers configuration, for example a folder named `Config`. Those folders are skipped, any models already indexed from them are kept, and the status bar shows how many were blocked (hover the warning to see which).

**Reinstalling (Overwrite) resets the plugin's approvals**, so OrcaSlicer shows the short approval again at the next start.

## Permissions it asks for
| Permission | Why |
| :--- | :--- |
| Full access (optional) | Not needed since 1.1.0 |
| `fs_read` (each library folder + `folder\*`) | Scanning, thumbnails and loading models with one approval at start-up |
| `fs_readwrite` (plugin data folder) | The SQLite index, thumbnail cache and extracted zip members |
| `threading` | Scans and previews run in the background so OrcaSlicer never freezes |
| `process: explorer.exe` | The "Show in folder" button |

## How it works
- **Index:** `library.sqlite3` in the plugin storage folder holds files, folders and settings.
- **Fast refresh:** each folder's modified time is stored. A folder whose time hasn't changed is not listed again; its entries come from the index. Adding, removing or renaming files changes the folder's time, so new files are found in seconds. A file edited in place is only picked up by **Full rescan**.
- **When it refreshes:** when you open the tab, every *N* minutes while Orca is open (set in Settings), or when you click Refresh.
- **Whole PC mode:** scans every fixed drive. It skips Windows, Program Files, AppData, recycle bin, game libraries, `node_modules` and hidden/system folders. The skip list can be edited.
- **Cloud files** (OneDrive placeholders) are listed with a badge but never downloaded during a scan.
- **Zips:** models inside `.zip` files appear under the zip as if it were a folder. They are extracted to storage when loaded.
- **Thumbnails:**
  - 3MF files use their embedded preview.
  - STEP files (under 40 MB) are read in plain Python: flat faces filled exactly, cylinders and cones in thin strips around the axis, other surfaces filled across their outline. (STEP section of the .py; a standalone copy for testing is in `dev/step_mesh.py`.)
  - STL, OBJ, 3MF, PLY, AMF and STEP meshes are sampled to at most 120,000 triangles, rendered in the page, and cached as PNG.
  - Edges are widened on heavily sampled meshes so large models don't look see-through.
- **Loading:** paths go to the running Orca the same way a second Orca launch does (`WM_COPYDATA` on Windows, `open -a` on macOS, D-Bus on Linux).

## Files
| File | What it is |
| :--- | :--- |
| `Local_Model_Library_any_any.py` | The plugin: one file, standard library only. Needs a current OrcaSlicer Nightly. |
| `DESCRIPTION.md` | Ready for the Orca Cloud description box |
| `CHANGELOG.md` | Version history |
| `tests/test_language.py` | Checks every text on the tab has Portuguese and English is unchanged |
| `branding/logo.png` | Upload as the Orca Cloud plugin image |
| `branding/mini_logo.svg` | Tab icon (already inside the `.py`) |
| `dev/ui_preview.html` | The page UI with a fake Orca bridge, so it opens in a normal browser for UI tweaks. Rebuild it after changing `PAGE_HTML`. |

## Tested
**Outside Orca**
- Indexer, rescans, blocked folders, queries, thumbnails and zip extraction were tested with Orca's bundled Python 3.12.
- A scan of a user folder found 904 models in 2,870 folders: 0.7 s the first time and 0.1 s to refresh.

**Inside OrcaSlicer Nightly (Windows)**
- Install, activate and the permission prompts.
- Scanning a Desktop folder: 878 models in 807 folders.
- Folder tree, search, thumbnails, and Add to plate (3DBenchy).
- Show in folder, and the "Recently loaded" list.

**Not yet tested:** the Browse… folder picker, Whole PC mode, and multi-select Add to plate.

## Ideas for next versions
- Duplicate finder (hash files of equal size)
- Keep favorites when a file is moved (match by size and hash)
- Tags and collections
- `.rar` / `.7z` (not in the standard library)
- An Orca-version guard
- A real-time folder watcher (`ReadDirectoryChangesW`) instead of the periodic refresh
