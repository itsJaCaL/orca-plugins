# JaCaL's OrcaSlicer Plugins

OrcaSlicer plugins by JaCaL (3D RoyaL Lab). Every plugin lives in its own folder. The rest of this file is the house style: how folders, versions, logos and website descriptions are done.

## Plugins

| Plugin | Version in repo | Type | Orca Cloud |
|---|---|---|---|
| [Model Browser for Creality Cloud](Creality%20Cloud%20Browser/README.md) | 1.6.0 | Pages tab | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58125aac-0db4-4f11-891a-692891cb2708) |
| [Cloud Uploader for Creality](Creality%20Cloud%20Uploader/README.md) | 1.10.1 | Pages tab + slicing pipeline | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56485060-8704-482c-bc19-b7a6ab3368df) |
| [Profile Bridge for Creality Print](Creality%20Print%20Profile%20Bridge/README.md) | 1.2.0 | Pages tab | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/52f6c3bb-a15e-40a9-9d78-bc07eaa9778f) |
| [Creality Cloud Workbench](Workbench%20for%20Creality%20Cloud/README.md) | 1.8.1 | Pages tab | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5f958c86-6a2e-4998-b31f-57b3d1ced411) |
| [Dynamic Flow Temp](Dynamic%20Flow%20Temp/README.md) | 1.5.0 | Slicing pipeline | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5e8d3425-234e-488e-8a09-c62d048597db) |
| [Local Model Library](Local%20Model%20Library/README.md) | 1.6.1 | Pages tab | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/547349b5-7598-40ba-80dc-bc7ed65e0aad) |
| [Orca Mega Debugger](Orca%20Mega%20Debugger/README.md) | 1.3.1 | Pages tab + slicing pipeline | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/58199527-b821-47ba-abe8-401b34c98155) |
| [MagForge](MagForge/README.md) | 1.2.0 | Pages tab + slicing pipeline | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/55759785-848b-4abe-8942-3d4d456f3f01) |
| [Listing Exporter](Listing%20Exporter/README.md) | 1.3.4 | Pages tab | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/56775fdc-ead0-45b8-84ab-c7bf9d11f8e8) |
| [Holiday Pop-ups](Holiday%20Pop-ups/README.md) | 1.0.0 | Script (no tab) | [Open](https://cloud.orcaslicer.com/app/plugins/shared-plugins/5601bbc9-04cb-4a22-84bc-4c0c2a5bd0ce) |

The easiest way to install is from Orca Cloud (links above). The repo can be ahead of Orca Cloud while a new version is being tested.

**Bugs and ideas:** open an issue, and say which plugin and which version (shown next to the plugin's title in Orca).
**Code:** pull requests are welcome. Every one is read and tested before anything is merged.

Licence: GPLv3 (see `LICENSE`).

## Folder layout (every plugin)

```
<Plugin Name>\
  <Plugin_Name>_any_any.py   the plugin (what you upload / install)
  README.md                  for you: what it is, install, permissions, files
  DESCRIPTION.md             paste into the Orca Cloud "Plugin Description" box
  CHANGELOG.md               version history (top entry = Orca Cloud "Changelog" box)
  branding\
    logo.png                 512x512, upload as the Orca Cloud plugin image
    logo.svg                 editable source of the logo
    mini_logo.svg            32px tab icon (embedded in the .py as TAB_ICON_SVG)
    original\                older artwork, kept for reference
_shared\                     tools used by every plugin (logos, header standard, theme, languages)
_archive\                    old copies and the pre-2026-11-20 website descriptions
```

## Rules

**File name:** `Plugin_Name_any_any.py`. The Orca Cloud site needs the `_any_any.py` suffix.

**Header:** every `.py` starts with the same PEP 723 block, then a docstring:
```python
# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.orcaslicer.plugin]
# name = "Plugin Name"
# description = "One plain sentence, under ~120 characters. Orca shows this in its Plugins window."
# author = "JaCaL"
# version = "1.0.1"
# ///
"""Plugin Name for OrcaSlicer (v1.0.1).

What it does, 2-4 lines.

Plugin type: Pages tab. Author: JaCaL.
See README.md (setup), DESCRIPTION.md (Orca Cloud page) and CHANGELOG.md.
"""
```
`_shared\apply_standard.py` applies this, plus the tab icon and version, to every plugin. Run it after changing a version or a logo.

**Versions:**

| Version | Meaning |
|---|---|
| `0.x.x` | Internal testing, never published. |
| `X.0.0` | Public release X. The first number changes only when a release is published. |
| `x.Y.0` | Feature release. |
| `x.x.Z` | Bug fix. |

However many test builds it takes, the public sees `1.0.0` and then `1.0.1`. Bump the version in the header and docstring; `apply_standard.py` does both.

**Logos:** one style for the whole family: a dark rounded tile, with one symbol in the plugin's own colours.
- `_shared\make_logos.py` makes `logo.svg`, `logo.png` and `mini_logo.svg` for every plugin.
- To add a plugin, give it a palette and a symbol there.
- Mini logos must have `width="32" height="32"` and no text, or Orca won't draw them.

**Colours (light, dark and contrast themes):** a tab never uses fixed colours. `_shared\theme.css` defines `--rl-*` colours (surfaces, borders, accent, warning colours) worked out from the colours Orca injects (`--orca-bg/fg/muted/border`), switched by the `data-orca-theme="light|dark"` attribute Orca sets on the page, plus rules for Windows contrast themes (`forced-colors`). It also holds the shared "3D RoyaL Lab look".
- `python _shared\apply_theme.py "<plugin folder>"` copies it into that plugin's page (replacing the old look block). Safe to re-run.
- The plugin's own CSS then maps its names to `--rl-*` (see Local Model Library's `:root`). Only things drawn on top of a thumbnail (badges, the select box) keep fixed colours.
- A plugin with its own brand colour (Uploader's green) overrides `--rl-accent` etc. under `html:root` and `html:root[data-orca-theme="light"]`, which outrank the shared `:root` rules. See the Uploader's `<style>`.
- Colour data (filament swatches) gets class `sw` or `swatch` so contrast themes don't blank it.
- Check each tab in Orca's light and dark themes and in a Windows contrast theme before publishing.

**Languages (English and Portuguese (Brazil)):** every tab is written in English and translates itself. `_shared\i18n_block.py` (Python) and `_shared\i18n_block.js` (page) are the shared code; each plugin keeps its own `PT_BR` table (English line -> Portuguese line, `{name}` for a part that changes) and `PT_HTML` (whole paragraphs with links or code, for elements marked `data-i18n="key"`). The page translates text as it appears, so the plugin's code keeps sending English and the log stays English. Elements with `translate="no"` (names, files, codes) are left alone. Orca pop-ups go through `tr()`. Language box: Auto (OrcaSlicer's language, else the computer's), English or Português, saved as `LANGUAGE` in the plugin's settings. Cloud Uploader 1.9.0 has its own older copy of this.
- `python _shared\apply_i18n.py "<plugin folder>"` adds or updates both blocks. Safe to re-run. By hand, once: `<span id="rlLangBox"></span>` in the header, `if (rlI18nMessage(msg)) return;` first in `orca.onMessage`, `if i18n_on_message(self, data): return` first in `on_message`, and `i18n_page(...)` around the page HTML.
- Each plugin's `tests\test_language.py` (using `_shared\i18n_check.py`) fails if a text on the page, in the page's code or in a message from the plugin has no Portuguese. `python _shared\i18n_check.py "<plugin folder>"` lists what is missing. `python _shared\i18n_preview.py "<plugin folder>"` writes `dev\lang_preview.html` to look at the page in a browser.

**More plugins button:** every tab's header has a small 🧩 More plugins button. It lists the other plugins (English and Portuguese), and a click opens that plugin's Orca Cloud page in the web browser. `_shared\apply_more_plugins.py` holds the button and the short lines; names and links come from `ITEMS` in `_shared\apply_footer.py`.
- `python _shared\apply_more_plugins.py` updates every plugin. Safe to re-run. After it, rebuild MagForge with `python MagForge\tools\build.py`.
- A new plugin: add it to both lists, then by hand, once: `<span id="rlMoreBox"></span>` in the header and `if more_plugins_on_message(data): return` first in `on_message`.
- Holiday Pop-ups has only a settings page, which Orca doesn't let open web pages, so it lists the names as text.
- Written on 2026-12-28 without raising any version: each plugin's next release brings it out, so give it a line in that CHANGELOG entry.

## Orca Cloud description: what formatting works

Tested in the Orca Cloud editor's Preview on 2026-11-20.

| Works | How to write it |
|---|---|
| Headings | `## Features`, `### Sub heading` |
| Bold / italic / strike | `**bold**`, `*italic*`, `~~old~~` |
| Highlight box | `> **Tagline**` then `> text` (a quote block, the only "box" available) |
| Divider line | `---` |
| Lists | `* item`, `1. step`, `- [ ] task` / `- [x] done` |
| Tables | `\| a \| b \|` then `\|---\|:-:\|` (left, centre and right alignment work) |
| Code | `` `M104` `` inline, or a fenced block with a language: ```` ```gcode ```` |
| Links | `[text](https://...)` |
| Images | toolbar "Add media" or `![name](url){align=center}` |
| Videos | toolbar "Video link" |
| Emoji | paste the character: ✨ 🚀 ⚙️ 💬 (`:rocket:` codes are not converted) |

**Doesn't work:** all HTML is removed, so there's no coloured text, no fonts or font sizes, no coloured or bordered boxes, no `<details>` drop-downs and no `<center>`. Text colour always follows the site's dark theme. To make something stand out, use a `>` quote, **bold**, a table or an emoji at the start of a heading.

**In OrcaSlicer itself**, Plugins → Description shows only the one-line `description` from the `.py` header, as plain text. Keep that line short and clear.

## Release checklist
1. Bump the version in `_shared\apply_standard.py`, then run it. Add a CHANGELOG entry.
2. If the logo changed, run `_shared\make_logos.py` first.
3. Test in Orca: Plugins → arrow → **Install local plugin** → Overwrite → Activate.
4. On Orca Cloud, use **Edit plugin**:
   - Remove the old file, then upload the plugin's `.py`. Each local file already has the name Orca Cloud uses (keeps subscribers' settings), so no renaming: Uploader `creality_cloud_direct_uploader_any_any.py`, Bridge `Creality_Profile_Bridge_any_any.py`, the rest `<Plugin_Name>_any_any.py`.
   - Paste `DESCRIPTION.md` into Plugin Description.
   - Paste the top CHANGELOG entry into Changelog.
   - Upload `branding\logo.png` as the image if it changed.
   - Save changes → wait for the review (1–3 min; if it says "couldn't finish", click Try again) → Publish.
