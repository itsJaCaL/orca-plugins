# Creality Cloud Browser

> Browse and search Creality Cloud models in a full OrcaSlicer tab and put them on the build plate in one click.

| | |
| :--- | :--- |
| **Version** | 1.6.0 |
| **Type** | Pages tab ("Creality Cloud") |
| **File** | `Creality_Cloud_Browser_any_any.py` |
| **Orca Cloud** | [Plugin page](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58125aac-0db4-4f11-891a-692891cb2708) |

## What it does
- Searches Creality Cloud (keywords, categories, Free/VIP/Paid filters, Trending/Newest).
- Shows model details, image galleries, and the print settings inside each 3MF profile.
- Signs in through the browser (Google, Apple, Facebook, X or email), with email/password, or with UID & token, to unlock personal and VIP downloads.
- Downloads the chosen file to plugin storage and hands it to the running OrcaSlicer, which opens it on the plate.
- In English or Portuguese (Brazil), picked from OrcaSlicer's or the computer's language, or chosen in the language box (since 1.5.0).

## Install
- **From Orca Cloud:** subscribe, then OrcaSlicer → Plugins → **Refresh** → tick **Activate**.
- **Local test:** Plugins → arrow next to Install plugin → **Install local plugin** → pick the `.py` → Activate.

## Permissions it asks for
| Permission | Why |
| :--- | :--- |
| `network_http` (Creality hosts only) | Search, sign-in and downloads |
| `fs_readwrite` | Saving downloads and the tab icon in plugin storage |
| `threading` | Downloads run in the background so OrcaSlicer doesn't freeze |

## Files
| File | What it is |
| :--- | :--- |
| `Creality_Cloud_Browser_any_any.py` | The plugin |
| `DESCRIPTION.md` | Paste into the Orca Cloud description box |
| `CHANGELOG.md` | Version history |
| `tests/test_reprint.py` | Reprint and CFS slot checks (`python tests/test_reprint.py`) |
| `tests/test_language.py` | Checks every text on the tab has Portuguese and English is unchanged |
| `branding/logo.png` | Upload as the Orca Cloud plugin image |
| `branding/mini_logo.svg` | Tab icon (already inside the `.py`) |
| `branding/original/` | Previous artwork |

## Notes
- Sign-in details are kept in OrcaSlicer's plugin config, on this PC only.
- Opening files on the plate uses the same hand-off as launching a second OrcaSlicer (`WM_COPYDATA` on Windows, `open -a` on macOS, D-Bus on Linux).
