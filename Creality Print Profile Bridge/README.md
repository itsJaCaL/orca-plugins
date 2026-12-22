# Creality Print Profile Bridge

> Convert your Creality Print machine, filament and process profiles into native OrcaSlicer presets.

| | |
| :--- | :--- |
| **Version** | 1.0.1 (1.0.0 is live on Orca Cloud) |
| **Type** | Pages tab ("Profile Bridge") |
| **File** | `Creality_Profile_Bridge_any_any.py` |
| **Orca Cloud** | [Plugin page](https://cloud.orcaslicer.com/app/plugins/shared-plugins/52f6c3bb-a15e-40a9-9d78-bc07eaa9778f) |

## What it does
- Finds Creality Print's user and base profile folders (`%APPDATA%\Creality\Creality Print\<version>`).
- Resolves inherited base profiles and maps Creality settings to OrcaSlicer keys.
- Lets you review and edit every value in memory, colour-coded by origin.
- Writes OrcaSlicer presets only when you click Save & Import.
- In English or Portuguese (Brazil), picked from OrcaSlicer's or the computer's language, or chosen in the language box (since 1.2.0).

## Install
- **From Orca Cloud:** subscribe, then OrcaSlicer → Plugins → **Refresh** → tick **Activate**.
- **Local test:** Plugins → arrow next to Install plugin → **Install local plugin** → pick the `.py` → Activate.

## Permissions it asks for
| Permission | Why |
| :--- | :--- |
| `fs_read`: the Creality Print folder and `folder\*` | Reading your Creality Print profiles. One approval when OrcaSlicer loads the plugin (1.1.1+). A different folder you pick with **Browse** is asked about when you pick it. |

## Files
| File | What it is |
| :--- | :--- |
| `Creality_Profile_Bridge_any_any.py` | The plugin |
| `DESCRIPTION.md` | Paste into the Orca Cloud description box |
| `CHANGELOG.md` | Version history |
| `branding/logo.png` | Upload as the Orca Cloud plugin image |
| `branding/mini_logo.svg` | Tab icon (already inside the `.py`) |
| `branding/original/` | Previous artwork |

## Notes
- An earlier field-mapping report is in `_archive/Profile Bridge field report.txt`.
