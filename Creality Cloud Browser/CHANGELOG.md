# Changelog: Creality Cloud Browser

Versions: `X.0.0` public release · `x.Y.0` feature · `x.x.Z` fix · `0.x.x` internal testing.
Paste the top entry into the Orca Cloud **Changelog** box when you publish.

## 1.6.0 (published 2026-12-22 via GitHub)

- CFS slot matching for G-code reprints and the browser sign-in now use the same shared code as Workbench and the Cloud Uploader, so all three pick slots the same way. Slots with nothing loaded are no longer picked.
- The page your browser shows after signing in is now in Portuguese too.

## 1.5.0 (not published separately, included in 1.6.0)

- **Em português.** The tab, the sign-in window, the G-code reprint window and the messages are now in Portuguese (Brazil) as well as English. The plugin picks the language by itself from OrcaSlicer's or your computer's language. To choose it yourself, use the new language box next to Sign In (Auto, English or Português). Technical names like G-code stay as they are. Thanks @lenonmoreschi for asking.
- Nothing else changes: searching, downloads and reprints work the same, model names and descriptions from Creality Cloud stay as Creality sends them, and the log stays in English.

## 1.4.1 (published 2026-12-20 via GitHub)

- **Fixed: multi-colour (CFS) prints from My G-code library could pull filament from the wrong slot.** If a colour wasn't in the slot matching its place in the file, the printer ignored your choice and used the slots in order, even an empty one. The plugin now tells the printer which filament in the file each slot is for, the same way Creality Print does. Thanks @lenonmoreschi, who found this in Cloud Uploader.
- **The log shows the slot mapping.** The exact filament list sent with each print is now in OrcaSlicer's log. Your account details are left out.
- The version number now shows next to the plugin's name.

## 1.4.0 (published 2026-12-08, Orca Cloud review: Low risk)

- ❤️ New **My Account** list in the sidebar: your Likes, Downloads, Browsing History, all favourites and each of your favourite folders (public and private) from Creality Cloud, shown in the normal model grid (sign-in needed).
- 🗂️ Categories now come live from Creality Cloud, with their sub-categories, and show that category's real models instead of a keyword search.
- 🏷️ Model tags keep the hand-picked set and add Creality's current popular tags (holiday tags only in their season).
- 💻 Fits small laptop screens (1366×768): the top bar wraps to a second row instead of running off the edge.

## 1.3.0 (published 2026-12-04, Orca Cloud review: Low risk)

- 🌗 Follows OrcaSlicer's light or dark theme, and switches live when you change it in Orca.
- ♿ Works with Windows contrast themes: selected items, buttons and focus stay visible.
- 🖼️ Models without a picture show a plain outline that suits either theme.

## 1.2.1 (published 2026-11-29, Orca Cloud review: Low risk)
- **New name: Model Browser for Creality Cloud.** Same plugin, same settings. Unofficial, not affiliated with Creality.
- **New look.** Gradient title, glowing header line, gradient buttons and selected filters, highlighted cards on hover.

## 1.2.0 (published 2026-11-25, Orca Cloud review: Low risk)
- New **🖨 My G-code** button: your Creality Cloud G-code library, with thumbnails, print time, weight and material, 20 per page.
- Pick a G-code and a printer and press **Print** to reprint it. No need to slice or upload again.
- **CFS colour mapping** for multi-colour printers (K2 series, Creality Hi, SPARKX i7): the plugin reads what's loaded in the CFS and matches each filament to a slot (same material first, then closest colour). Change any slot by hand. It's sent the same way Creality Print sends it.

## 1.1.0 (published 2026-11-23, Orca Cloud review: Low risk)
- New **Sign in with Google, Apple, Facebook, X or email** button in the Sign In window. It opens Creality's own login page in your web browser, and after you sign in there the plugin is signed in automatically.
- Works for accounts that were made with Google or Apple and have no Creality password.
- If the browser doesn't open, the window shows the link to copy. Email & password and UID/token sign-in still work.
- The plugin briefly listens on this PC only (127.0.0.1, port 18765 or nearby) to receive the sign-in, then stops. OrcaSlicer may ask you to allow "Network sockets" for 127.0.0.1.
- Narrower permissions: file access only to the plugin's own folder, and macOS/Linux declare the system tool used to open downloads in OrcaSlicer. (The first 1.1.0 review rated the old broad permissions Medium risk.)

## 1.0.1 (published 2026-11-20, Orca Cloud review: Low risk)
- New logo and tab icon, matching the rest of the 3D Royal Lab plugins.
- Clearer one-line description in OrcaSlicer's Plugins window.
- Rewritten Orca Cloud description.
- No changes to how the plugin works.

## 1.0.0 (published)
- First public release: full-tab Creality Cloud browser with search, filters, model details, print profile inspector, sign-in, and one-click Download & Open onto the build plate.
