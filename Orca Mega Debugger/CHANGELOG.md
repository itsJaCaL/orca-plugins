# Changelog: Orca Mega Debugger

Versions: `X.0.0` public release · `x.Y.0` feature · `x.x.Z` fix · `0.x.x` internal testing.
Paste the top entry into the Orca Cloud **Changelog** box when you publish.

## 1.3.1 (published 2026-12-28 via GitHub)

- **Button words are back in light mode.** On some computers, buttons such as Refresh, Search, Pause and Clear were blank in OrcaSlicer's light theme (white words on a white button).

## 1.3.0 (published 2026-12-12, Orca Cloud review: Low risk)

- 📄 **Export API docs now covers everything.** It walks the whole `orca` module and writes every module and class it finds, with signatures, full docs and enum values, plus a contents list at the top. Before, it only covered printer agents and preset editing, so newer parts such as `orca.host.Plater`, `orca.host.Model` (`current_plate_index`) and `orca.LifecycleEventContext` were missing. Anything Orca adds in later versions shows up by itself.
- The export notes which OrcaSlicer version it came from. Python modules that Orca links to (such as `os`) are listed by name only.

## 1.2.0 (published 2026-12-04, Orca Cloud review: Low risk)

- 🌗 Follows OrcaSlicer's light or dark theme, and switches live when you change it in Orca.
- ♿ Works with Windows contrast themes: selected items, buttons and focus stay visible.
- 🏷️ API item kinds keep their colours, with darker versions in light mode.

## 1.1.1 (published 2026-11-29, Orca Cloud review: Low risk)
- **New look.** Gradient title, glowing header line, highlighted active section, gradient buttons.

## 1.1.0 (published 2026-11-25, Orca Cloud review: Low risk)
- **Full documentation** for anything in the API Explorer (📖 button), not just the first line. The newer APIs explain their usage only in the full text.
- **Jump to** buttons for the printer-agent API (`orca.printer_agent`) and the preset-editing API (`orca.host.preset`: PresetEditor, PresetTransaction, bundles).
- **Export API docs**: saves the full docs of those APIs to a Markdown file in the plugin's folder and copies it to the clipboard.
- Fixed: long values (folder paths) ran out of their card and under the next one. They now wrap inside the card.

## 1.0.0 (published 2026-11-20, Orca Cloud review: Low risk)
Rebuilt as a full plugin developer toolkit:
- **Overview:** Orca version, build, mode and GPU, the selected printer, every `orca.PluginType` with its base class, lifecycle events, pipeline steps, loaded plugins (real names and versions), threads.
- **API Explorer:** a live tree of the `orca` module with signatures and docs, Call for getters, and copy-as-Python.
- **Live State:** project dirty flags, model stats, objects (size, facets, mesh errors), presets with flags, the selected printer, watched config keys, and a search over every config key.
- **Events:** a live `LifecycleEvent` feed with full context and counts.
- **Pipeline Probe:** a new read-only slicing-pipeline capability that records every step.
- **Orca Log:** OrcaSlicer's log filtered to `[AUDIT]` permission blocks, errors or plugin lines.
- **Bridge Test:** message round-trip timings.
- **Report:** one-click Markdown debug report with the home folder redacted.
- Works with older and newer Orca builds: methods that don't exist show "n/a".

## 0.9.0 (internal testing, not published)
- Renumbered from 9.0.0 to follow the version rules (internal tools stay on `0.x.x`).
- Added a tab icon and the standard header.
