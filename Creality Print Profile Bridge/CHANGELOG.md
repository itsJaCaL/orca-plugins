# Changelog: Creality Print Profile Bridge

Versions: `X.0.0` public release · `x.Y.0` feature · `x.x.Z` fix · `0.x.x` internal testing.
Paste the top entry into the Orca Cloud **Changelog** box when you publish.

## 1.2.0 (published 2026-12-22 via GitHub)

- **Em português.** The tab, every setting name, the migration report and the messages are now in Portuguese (Brazil) as well as English. The plugin picks the language by itself from OrcaSlicer's or your computer's language. To choose it yourself, use the new language box at the top, next to the folder box (Auto, English or Português). Technical names like G-code stay as they are. Thanks @lenonmoreschi for asking.
- The version number now shows next to the plugin's name, and the settings filter also finds the Portuguese names.
- Nothing else changes: scanning, the conversion and the presets it writes are exactly as in 1.1.1, and the log stays in English.

## 1.1.1 (published 2026-12-18 via GitHub)

- 🔐 **One short approval.** When OrcaSlicer loads the plugin, it now asks for your Creality Print folder and everything inside it (two lines), instead of listing every profile file and asking again for folders it opens later. Nothing in the folder is read until you say yes.

## 1.1.0 (published 2026-12-04, Orca Cloud review: Low risk)

- 🌗 Follows OrcaSlicer's light or dark theme, and switches live when you change it in Orca.
- ♿ Works with Windows contrast themes: selected items, buttons and focus stay visible.

## 1.0.3 (published 2026-11-30, Orca Cloud review: Low risk)
- **Fix: imported filaments didn't show up in OrcaSlicer.** Creality Print filaments are based on Creality Print's own presets (like "Hyper PLA @Creality K2 Pro 0.4 nozzle"), which OrcaSlicer doesn't have, and OrcaSlicer quietly skips a filament whose base preset is missing. Filaments are now saved standalone, with every setting from Creality Print filled in, not just the ones you changed.
- Imported filaments are no longer tied to Creality Print printer names, so they show for every printer in OrcaSlicer.
- Filament settings are saved in OrcaSlicer's own format (as lists), and Creality Print's empty "" note is ignored. Before, OrcaSlicer could refuse some imported filaments and delete them.

## 1.0.2 (published 2026-11-29, Orca Cloud review: Low risk)
- **New name: Profile Bridge for Creality Print.** Same plugin, same settings. Unofficial, not affiliated with Creality.
- **New look.** Creality green to Orca aqua title, glowing header line, gradient buttons, highlighted active tab.

## 1.0.1 (published 2026-11-20, Orca Cloud review: Low risk)
- New logo and tab icon: a Creality profile bridging into an OrcaSlicer profile.
- Clearer one-line description in OrcaSlicer's Plugins window.
- Rewritten Orca Cloud description.
- No changes to how the plugin works.

## 1.0.0 (published, first public release)
- First public release: auto-discovery of Creality Print profiles, parameter mapping, in-memory editing, colour-coded origins, migration report, and Save & Import to native OrcaSlicer presets.
